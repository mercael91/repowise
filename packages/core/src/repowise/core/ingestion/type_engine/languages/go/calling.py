"""What a call of a Go function gives: its result with the type parameters put in, and what
the functions of the language and its standard library give."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ...facts import REST
from ...types import Type, mentions, substitute
from .known import (
    ANY,
    BASIC,
    BOOL,
    ELSEWHERE,
    GIVES,
    INT,
    NOTHING,
    basic,
    function,
    may_hold_repo_type,
    settled,
)
from .names import Found, Names

_COUNTS = frozenset({"cap", "copy", "len"})


def each(names: Names, t: Type, at: str) -> tuple[Type, Type]:
    """The two values a loop over a *t* gives each time."""
    t = names.underlying(t, at)
    if t is None:
        return None, None
    if t[0] == "a":
        return INT, t[1]
    if t[0] == "f":
        # ``func(yield func(K, V) bool)``
        taken = t[1][0] if t[1] else None
        given = taken[1] if taken is not None and taken[0] == "f" else ()
        return (*given, None, None)[:2]
    if t[0] != "x":
        return None, None
    if t[1] in ("map", "iter.Seq2"):
        return t[2]  # type: ignore[no-any-return]
    if t[1] in ("chan", "iter.Seq"):
        return t[2][0], None
    if t[1] == "string":
        return INT, basic("rune")
    if t[1] in BASIC:
        return t, None
    return (None, None) if may_hold_repo_type(t) else (ELSEWHERE, ELSEWHERE)


def item(names: Names, t: Type, at: str) -> Type:
    """What ``x[i]`` is on a *t*."""
    t = names.underlying(t, at)
    if t is None or t[0] not in ("a", "x"):
        return None
    if t[0] == "a":
        return t[1]  # type: ignore[no-any-return]
    if t[1] == "map":
        return t[2][1]  # type: ignore[no-any-return]
    if t[1] == "string":
        return basic("byte")
    return None if may_hold_repo_type(t) else ELSEWHERE


def received(names: Names, t: Type, at: str) -> Type:
    """What ``<-x`` is on a *t*."""
    t = names.underlying(t, at)
    if t is None or t[0] != "x":
        return None
    if t[1] == "chan":
        return t[2][0]  # type: ignore[no-any-return]
    return None if may_hold_repo_type(t) else ELSEWHERE


def first_typed(types: Sequence[Type]) -> Type:
    """The type that operands of one type have: a constant without one takes the others'."""
    return next((t for t in types if t is None or t[0] != "l"), types[0] if types else None)


def of_language(name: str, types: Sequence[Type]) -> Type:
    """What the function *name* of the language gives for arguments of these *types*."""
    if name == "append":
        return types[0] if types else None
    if name in ("min", "max"):
        return first_typed(types)
    if name == "recover":
        return ANY
    return INT if name in _COUNTS else NOTHING


def of_other_module(names: Names, found: Found, types: Sequence[Type], at: str) -> Type:
    """What a function of another module gives. It may be generic and hand back what it was
    given, so its result is foreign only where nothing of the repo went in."""
    t = found.type
    known = GIVES.get(found.name)
    if known is not None:
        return _of_library(names, known, t[2] if t is not None else (), types, at)
    if (t is not None and may_hold_repo_type(t)) or any(map(may_hold_repo_type, map(settled, types))):
        return None
    return ELSEWHERE


def _of_library(
    names: Names, known: str, arguments: tuple[Type, ...], types: Sequence[Type], at: str
) -> Type:
    """See :data:`~.known.GIVES`."""
    if known == "found":
        return ("t", (arguments[0] if arguments else None, BOOL), ())
    if known == "held":
        return arguments[0] if arguments else None
    first = settled(types[0]) if types else None
    if known == "same" or first is None:
        return first
    if known == "item":
        under = names.underlying(first, at)
        return under[1] if under is not None and under[0] == "a" else None
    key, value = each(names, first, at)
    if known == "list":
        return ("a", key)
    taken = {"keys": (key,), "values": (value,), "both": (key, value)}[known]
    return function((function(taken, BOOL),), NOTHING)


def result(names: Names, found: Found, given: Sequence[Type], spread: bool, at: str) -> Type:
    """What the function that was *found* gives for arguments of the types *given*, the last
    of them a list of several where it is *spread* (``f(xs...)``)."""
    member = found.member
    assert member is not None
    gives = names.index.signature(member).ret
    if not any(found.fixed.get(p) is None for p in member.params):
        return substitute(gives, found.fixed)
    return substitute(gives, _Inference(names, found, at).fixed_by(given, spread))


class _Inference:
    """Works out the type parameters of one call."""

    def __init__(self, names: Names, found: Found, at: str) -> None:
        assert found.member is not None
        self.names = names
        self.member = found.member
        self.at = at
        self.own = frozenset(p for p in self.member.params if found.fixed.get(p) is None)
        self.fixed: dict[Any, Type] = dict(found.fixed)

    def fixed_by(self, given: Sequence[Type], spread: bool) -> dict[Any, Type]:
        pairs = self._pairs(given, spread)
        constants = [(p, t) for p, t in pairs if t is not None and t[0] == "l"]
        for wanted, t in pairs:
            if t is not None and t[0] != "l":
                self._match(wanted, t)
        unknown = [p for p, t in pairs if t is None and mentions(p, self.member.id)]
        if not unknown:  # else that argument may say more than a constant does
            for wanted, t in constants:
                self._match(wanted, settled(t))
        for parameter in self.own:
            held = self.fixed.get(parameter)
            for bound in self.names.index.bounds(parameter) if held is not None else ():
                # ``S ~[]E`` says what ``E`` is once ``S`` is known.
                self._match(bound, self.names.underlying(held, self.at))
        for parameter in self.own:
            self.fixed.setdefault(parameter, None)
        return self.fixed

    def _pairs(self, given: Sequence[Type], spread: bool) -> list[tuple[Type, Type]]:
        """Each parameter type beside that of its argument."""
        wanted = self.names.index.signature(self.member).params
        if len(given) == 1 and len(wanted) > 1 and given[0] is not None and given[0][0] == "t":
            given = given[0][1]  # ``f(g())`` with several results
        if spread and wanted:
            wanted = (*wanted[:-1], ("a", wanted[-1]))
        elif wanted and self.member.decl.params[-1].mode == REST:
            more = len(given) - len(wanted)
            wanted = (*wanted, *wanted[-1:] * more)
        return list(zip(wanted, given, strict=False))

    def _match(self, wanted: Type, t: Type) -> None:
        if wanted is None or t is None:
            return
        if wanted[0] == "v":
            if wanted in self.own and self.fixed.get(wanted) is None:
                self.fixed[wanted] = t
            return
        if wanted[0] != t[0] or (wanted[0] == "x" and wanted[1] != t[1]):
            t = self.names.underlying(t, self.at)
            if t is None or wanted[0] != t[0]:
                return
        for a, b in zip(*(map(_parts, (wanted, t))), strict=False) if _alike(wanted, t) else ():
            self._match(a, b)


def _alike(a: Any, b: Any) -> bool:
    return a[0] not in ("x", "c") or a[1] == b[1]


def _parts(t: Any) -> tuple[Type, ...]:
    """The types that *t* is made of, in order."""
    if t[0] == "a":
        return (t[1],)
    if t[0] == "f":
        return (*(t[1] or ()), t[2])
    if t[0] == "t":
        return t[1]  # type: ignore[no-any-return]
    return t[2] if t[0] in ("x", "c") else ()
