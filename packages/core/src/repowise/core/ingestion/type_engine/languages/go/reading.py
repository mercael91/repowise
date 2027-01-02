"""Reads the body of a Go function, or what a variable of a package holds.

Every name has one type for as long as it is in scope, so a body is read once, from top to
bottom. The forms are those of :mod:`.....parser.flow.go_body`.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ...evaluate import OUTSIDE, Answer
from ...facts import REST, Body, Expr, TRef
from ...index import MemberInfo
from ...types import Type
from .calling import each, first_typed, item, of_language, of_other_module, received, result
from .known import (
    BASIC,
    BOOL,
    BUILTINS,
    ELSEWHERE,
    HOLDS,
    basic,
    function,
    may_hold_repo_type,
    settled,
)
from .members import Members
from .names import UNKNOWN, Found, Imported, Names

#: The blocks around a place, innermost last, each with its variables.
Scopes = list[dict[str, Found]]

#: Steps one body may take.
_MAX_STEPS = 400_000
#: Of ``v, ok := x[i]`` and the like the first is what ``x[i]`` alone is.
_COMMA_OK = frozenset({"assert", "index", "recv"})
_SHIFTS = frozenset({"<<", ">>"})
_COMPARISONS = frozenset({"==", "!=", "<", "<=", ">", ">=", "&&", "||"})


class GoReader:
    def __init__(self, names: Names, members: Members, member: MemberInfo) -> None:
        self.names = names
        self.members = members
        self.index = names.index
        self.member = member
        self.at = member.place
        self.path = member.place.path
        self.home = names.repo.home(self.path)
        self.answers: dict[int, Answer] = {}
        #: The locals that are assigned later, and may then hold another function.
        self._several: frozenset[str] = frozenset()
        self._steps = 0

    def walk(self, body: Body) -> dict[int, Answer]:
        """The answer of each site of *body*."""
        if body.root is not None:
            _, results, several, root = body.root
            self._several = frozenset(several)
            scope = self._given()
            scope.update(self._declared(results))
            for statement in root[1]:
                self.statement(statement, [scope])
        for site in range(len(body.sites)):
            self.answers.setdefault(site, Answer(unknown="limit"))
        return self.answers

    def value(self, expr: Expr) -> Type:
        """The type of *expr*, the value of a variable of a package."""
        return self.type_of(expr, [{}])

    def _given(self) -> dict[str, Found]:
        """The receiver and the parameters."""
        decl = self.member.decl
        taken = {p.name: self._parameter(p.type, p.mode) for p in decl.params}
        for mod in decl.mods:
            if mod.startswith("recv:") and self.at.owner is not None:
                taken[mod.removeprefix("recv:")] = Found(
                    "value", self.names.receiver(self.at.owner, self.path)
                )
        return taken

    def _parameter(self, written: TRef, mode: str | None) -> Found:
        t = self._resolve(written)
        return Found("value", ("a", t) if mode == REST else t)

    def _declared(self, named: Sequence[tuple[str, TRef]]) -> dict[str, Found]:
        return {name: Found("value", self._resolve(written)) for name, written in named}

    def _resolve(self, ref: TRef) -> Type:
        return self.index.resolve(ref, self.at)

    # -- Statements ----------------------------------------------------------

    def statement(self, s: Expr, scopes: Scopes) -> None:
        if s is None:
            return
        reader = getattr(self, f"_do_{s[0]}", None)
        if reader is not None:
            reader(s, scopes)
        else:
            self.type_of(s, scopes)

    def _do_block(self, s: Any, scopes: Scopes) -> None:
        inner: Scopes = [*scopes, {}]
        for statement in s[1]:
            self.statement(statement, inner)

    def _do_seq(self, s: Any, scopes: Scopes) -> None:
        for statement in s[1]:
            self.statement(statement, scopes)

    def _do_define(self, s: Any, scopes: Scopes) -> None:
        _, names, values = s
        scope = scopes[-1]
        for name, value in zip(names, self._values(names, values, scopes), strict=True):
            # One that is in this block already is assigned, and keeps its type.
            scope[name] = Found("value", scope[name].type) if name in scope else value

    def _do_var(self, s: Any, scopes: Scopes) -> None:
        _, names, written, values = s
        held = self._values(names, values, scopes) if values else [Found("value")] * len(names)
        if written is not None:
            t = self._resolve(written)
            held = [one._replace(type=t) for one in held]
        scopes[-1].update(zip(names, held, strict=True))

    def _do_range(self, s: Any, scopes: Scopes) -> None:
        _, names, over, body, assigned = s
        values = each(self.names, self.type_of(over, scopes), self.path)
        self.statement(assigned, scopes)
        given = {name: Found("value", t) for name, t in zip(names, values, strict=False)}
        self.statement(body, [*scopes, given])

    def _do_tswitch(self, s: Any, scopes: Scopes) -> None:
        _, name, value, cases = s
        held = self.type_of(value, scopes)
        for written, body in cases:
            # Under ``case nil`` and under several types it stays what it is.
            one = written[0] if len(written) == 1 else None
            t = self._resolve(one) if one is not None else held
            self.statement(body, [*scopes, {name: Found("value", t)}] if name else scopes)

    def _values(self, names: tuple[str, ...], exprs: Any, scopes: Scopes) -> list[Found]:
        """What each of the variables *names* holds that start with *exprs*."""
        if len(exprs) == len(names):
            return [self._held_by(n, e, scopes) for n, e in zip(names, exprs, strict=True)]
        types = self._apart(exprs[0], len(names), scopes) if len(exprs) == 1 else ()
        return [Found("value", t) for t in types] or [Found("value")] * len(names)

    def _held_by(self, name: str, expr: Expr, scopes: Scopes) -> Found:
        found = self.find(expr, scopes)
        t = settled(self._as_value(found))
        if found.kind in ("func", "bound") and name not in self._several:
            return Found("bound", t, found.member)
        return Found("value", t)

    def _apart(self, expr: Expr, count: int, scopes: Scopes) -> Sequence[Type]:
        """The *count* values that the one *expr* gives."""
        t = self.type_of(expr, scopes)
        if count == 2 and expr is not None and expr[0] in _COMMA_OK:
            return (t, BOOL)
        if t is not None and t[0] == "t" and len(t[1]) == count:
            return t[1]  # type: ignore[no-any-return]
        return (t if t == ELSEWHERE else None,) * count

    # -- Names ---------------------------------------------------------------

    def find(self, e: Expr, scopes: Scopes) -> Found:
        """What the expression *e* stands for."""
        if e is None:
            return UNKNOWN
        self._steps += 1
        if self._steps > _MAX_STEPS:
            return UNKNOWN
        found: Found | Type = getattr(self, f"_read_{e[0]}")(e, scopes)
        return found if isinstance(found, Found) else Found("value", found)

    def type_of(self, e: Expr, scopes: Scopes) -> Type:
        """The type of *e* as a value, ``l`` for a constant that has none yet."""
        return self._as_value(self.find(e, scopes))

    def _as_value(self, found: Found) -> Type:
        if found.kind in ("value", "bound"):
            return found.type
        if found.kind == "func":
            return self.names.function(found)
        if found.name in HOLDS and found.type is not None:
            return found.type[2][0]  # type: ignore[no-any-return]
        if found.type is not None and may_hold_repo_type(found.type):
            return None
        return ELSEWHERE if found.kind in ("outside", "method") else None

    def _read_id(self, e: Any, scopes: Scopes) -> Found:
        name = e[1]
        for scope in reversed(scopes):
            if name in scope:
                return scope[name]
        found = self.names.declared(self.home, name, self.path)
        if found is not None:
            return found
        imports = self.names.imports(self.path)
        if name in imports.by_name:
            imported = imports.by_name[name]
            return Found("package", name=imported.path, home=imported.home)
        return self._universal(name) or self._dotted(name, imports.dotted)

    @staticmethod
    def _universal(name: str) -> Found | None:
        if name in BASIC:
            return Found("type", basic(name))
        return Found("builtin", name=name) if name in BUILTINS else None

    def _dotted(self, name: str, imports: Sequence[Imported]) -> Found:
        for imported in imports:
            if imported.home is None:
                return UNKNOWN
            if not imported.home:
                return Found("outside", name=f"{imported.path}.{name}")
            found = self.names.declared(imported.home, name, self.path)
            if found is not None:
                return found
        return UNKNOWN

    def _read_sel(self, e: Any, scopes: Scopes) -> Found:
        on, name = self.find(e[1], scopes), e[2]
        if on.kind == "package":
            if on.home == "":
                return Found("outside", name=f"{on.name}.{name}")
            return (on.home and self.names.declared(on.home, name, self.path)) or UNKNOWN
        if on.kind == "outside":
            return Found("outside")
        t = settled(on.type if on.kind == "type" else self._as_value(on))
        if t is None:
            return UNKNOWN
        found = self.members.find(t, name, self.path)
        if on.kind == "type" and found.kind == "func":
            return self._method_of_type(t, found)
        return found

    def _method_of_type(self, t: Type, found: Found) -> Found:
        """``T.Method``, a function that takes the receiver first."""
        held = self.names.function(found)
        taken = function((t, *held[1]), held[2]) if held is not None else None
        return Found("bound", taken, found.member)

    def _read_type(self, e: Any, _scopes: Scopes) -> Found:
        t = self._resolve(e[1])
        return Found("type", t) if t is not None else UNKNOWN

    def _read_inst(self, e: Any, scopes: Scopes) -> Found:
        return self._instantiated(self.find(e[1], scopes), tuple(map(self._resolve, e[2])))

    def _instantiated(self, found: Found, arguments: tuple[Type, ...]) -> Found:
        if found.kind == "type" and found.type is not None and found.type[0] == "c":
            return found._replace(type=self.names.applied(found.type, arguments, self.path))
        if found.kind == "func" and found.member is not None:
            own = zip(found.member.params, arguments, strict=False)
            return found._replace(fixed={**found.fixed, **dict(own)})
        if found.kind == "outside":
            return found._replace(type=("x", found.name, arguments))
        return found

    def _read_index(self, e: Any, scopes: Scopes) -> Found:
        _, on, index, written = e
        held = self.find(on, scopes)
        if held.kind in ("type", "func") or (held.kind == "outside" and held.name):
            return self._instantiated(held, (self._resolve(written),))
        self.type_of(index, scopes)
        return Found("value", item(self.names, self._as_value(held), self.path))

    # -- Values --------------------------------------------------------------

    def _read_lit(self, e: Any, _scopes: Scopes) -> Type:
        return ("l", basic(e[1][1]), ())

    def _read_null(self, _e: Any, _scopes: Scopes) -> Type:
        return None

    def _read_seq(self, e: Any, scopes: Scopes) -> Type:
        self._do_seq(e, scopes)
        return None

    def _read_slice(self, e: Any, scopes: Scopes) -> Type:
        t = self.type_of(e[1], scopes)
        self.statement(e[2], scopes)
        return t

    def _read_spread(self, e: Any, scopes: Scopes) -> Type:
        return self.type_of(e[1], scopes)

    def _read_recv(self, e: Any, scopes: Scopes) -> Type:
        return received(self.names, self.type_of(e[1], scopes), self.path)

    def _read_bool(self, e: Any, scopes: Scopes) -> Type:
        for part in e[1]:
            self.type_of(part, scopes)
        return BOOL

    def _read_bin(self, e: Any, scopes: Scopes) -> Type:
        t = self.type_of(e[1], scopes)
        for operator, right in e[2]:
            other = self.type_of(right, scopes)
            if operator in _COMPARISONS:
                t = BOOL
            elif operator not in _SHIFTS:
                t = first_typed((t, other))
        return t

    def _read_assert(self, e: Any, scopes: Scopes) -> Type:
        self.type_of(e[1], scopes)
        return self._resolve(e[2])

    def _read_conv(self, e: Any, scopes: Scopes) -> Type:
        self.type_of(e[2], scopes)
        return self._resolve(e[1])

    def _read_made(self, e: Any, scopes: Scopes) -> Type:
        self.statement(e[2], scopes)
        return self._resolve(e[1])

    def _read_part(self, e: Any, scopes: Scopes) -> Type:
        _, expr, which, count = e
        return self._apart(expr, count, scopes)[which]

    def _read_func(self, e: Any, scopes: Scopes) -> Type:
        _, params, gives, results, body = e
        taken = [(name, self._parameter(written, mode)) for name, written, mode in params]
        scope = {**dict(taken), **self._declared(results)}
        for statement in body[1] if body is not None else ():
            self.statement(statement, [*scopes, scope])
        return function(tuple(found.type for _, found in taken), self._resolve(gives))

    def _read_handed(self, e: Any, scopes: Scopes) -> Type:
        """A name that is passed on: a function it stands for may run."""
        _, expr, site = e
        found = self.find(expr, scopes)
        local = expr is not None and expr[0] == "id" and any(expr[1] in s for s in scopes)
        if site is not None:
            self.answers[site] = OUTSIDE if local else self._reference(found)
        return self._as_value(found)

    def _reference(self, found: Found) -> Answer:
        if found.kind == "unknown":
            return Answer(unknown="name")
        if found.kind == "type":
            return self._type_answer(found)
        if found.member is not None and found.member.decl.symbol_id is not None:
            return Answer((found.member.decl.symbol_id,))
        if found.kind == "outside" and found.name:
            return Answer(outside=(found.name,))
        return OUTSIDE

    def _type_answer(self, found: Found) -> Answer:
        info = found.info or self.index.info(found.type)
        if info is None:
            return OUTSIDE
        fragment = self.names.declaration(info, self.path)
        return _symbol(fragment.decl.symbol_id if fragment is not None else None)

    # -- Calls ---------------------------------------------------------------

    def _read_call(self, e: Any, scopes: Scopes) -> Type:
        _, callee, arguments, values, site = e
        found = self.find(callee, scopes)
        if arguments:
            found = self._instantiated(found, tuple(map(self._resolve, arguments)))
        if site is not None:
            named = callee is not None and callee[0] == "sel"
            self.answers[site] = self._runs(found, "receiver" if named else "name")
        if found.kind == "builtin" and found.name in ("make", "new"):
            return self._allocated(values, scopes)
        given = [self.type_of(value, scopes) for value in values]
        spread = bool(values) and values[-1] is not None and values[-1][0] == "spread"
        return self._given_by(found, given, spread)

    def _runs(self, found: Found, missing: str) -> Answer:
        """What a call of *found* runs. *missing* is what nobody knows where that is open."""
        if found.kind in ("func", "bound") and found.member is not None:
            return _symbol(found.member.decl.symbol_id)
        if found.kind == "type":
            return self._type_answer(found)
        if found.kind == "value" and found.member is not None:
            # A variable of a package stands for what it holds. A field is no symbol.
            symbol = found.member.decl.symbol_id
            return Answer((symbol,)) if symbol else Answer(unknown="no_symbol", closed=True)
        if found.kind == "outside" and found.name:
            return Answer(outside=(found.name,))
        if found.kind == "unknown":
            return Answer(unknown=missing)
        if found.kind == "value" and found.type is None:
            return Answer(unknown="name")
        # Whoever gave a local its function named it there.
        return OUTSIDE

    def _given_by(self, found: Found, given: list[Type], spread: bool) -> Type:
        """What a call of *found* gives for arguments of the types *given*."""
        if found.kind == "func":
            return result(self.names, found, given, spread, self.path)
        if found.kind in ("outside", "method"):
            return of_other_module(self.names, found, given, self.path)
        if found.kind == "builtin":
            return of_language(found.name, given)
        if found.kind == "type":
            return found.type
        t = self.names.underlying(found.type, self.path)
        if t is not None and t[0] == "f":
            return t[2]  # type: ignore[no-any-return]
        foreign = t is not None and t[0] == "x" and not may_hold_repo_type(t)
        return ELSEWHERE if foreign else None

    def _allocated(self, values: tuple[Expr, ...], scopes: Scopes) -> Type:
        """What ``make(T, n)``, ``new(T)`` and ``new(value)`` give."""
        made, *sizes = values or (None,)
        for size in sizes:
            self.type_of(size, scopes)
        found = self.find(made, scopes)
        return found.type if found.kind == "type" else settled(self._as_value(found))


def _symbol(symbol: str | None) -> Answer:
    return Answer((symbol,)) if symbol is not None else Answer(unknown="no_symbol")
