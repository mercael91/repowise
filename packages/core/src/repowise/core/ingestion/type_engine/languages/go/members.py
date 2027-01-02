"""The fields and methods of a Go type, those of what it embeds too."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from typing import Any

from ...index import Fragment, Index, MemberInfo, TypeInfo
from ...types import Type, substitute
from .known import UNNAMED, may_hold_repo_type
from .names import MAX_DEPTH, UNKNOWN, Found, Names, place_in


class _Level:
    """The types embedded at one depth, and what they say of a name."""

    def __init__(self) -> None:
        self.hits: list[Found] = []
        self.deeper: list[Type] = []
        #: Whether nobody knows all that one of them has.
        self.blind = False
        #: Those of another module.
        self.outside: list[Type] = []
        #: The interfaces read for another one.
        self.within: set[Any] = set()


class Members:
    def __init__(self, names: Names) -> None:
        self.names = names
        self.index: Index = names.index

    def find(self, t: Type, name: str, at: str) -> Found:
        """What *name* is on a *t* for code of the file *at*: of several the least deep one,
        and none where two are equally deep."""
        key = ("gomember", at, t, name)
        return self.index.answer_in(at, key, lambda: self._find(t, name, at), UNKNOWN)

    def _find(self, t: Type, name: str, at: str) -> Found:
        types: list[Type] = [t]
        seen: set[Any] = set()
        for _ in range(MAX_DEPTH):
            level = _Level()
            # One that stands twice at this depth is read twice, as its members are then
            # as ambiguous as those of two types.
            ways = {one: times for one, times in Counter(types).items() if one not in seen}
            for one, times in ways.items():
                for _ in range(min(times, 2)):
                    self._read(one, name, at, level)
            seen.update(ways)
            if level.hits:
                # The code compiles, so what nobody read beside it has no such name.
                return _only(level.hits)
            if level.blind:
                return UNKNOWN
            if level.outside:
                # What another module embeds here may hide what is further in.
                return UNKNOWN if level.deeper else _of_other_module(level.outside, name)
            if not level.deeper:
                return UNKNOWN
            types = level.deeper
        return UNKNOWN

    def _read(self, t: Type, name: str, at: str, level: _Level) -> None:
        match t[0] if t is not None else None:
            case "v":
                bounds = self.index.bounds(t)  # type: ignore[arg-type]
                level.deeper += bounds
                level.blind = level.blind or not bounds
            case "t":
                if name in t[2]:  # type: ignore[index]
                    level.hits.append(Found("value", t[1][t[2].index(name)]))  # type: ignore[index]
            case "x":
                level.blind = level.blind or t == UNNAMED
                level.outside += [t] if _has_methods(t) else []
            case "c":
                self._read_named(t, name, at, level)
            case "a" | "f":
                pass
            case _:
                level.blind = True

    def _read_named(self, t: Type, name: str, at: str, level: _Level) -> None:
        info, fragment = self._declared(t, at)
        if info is None or fragment is None:
            level.blind = True
        elif held := (
            self.names.members(self.index.own(info, name), at)
            or self.names.on_alias(info, name, at)
        ):
            self._hit(held, info, t, at, level)
        elif fragment.decl.kind == "struct":
            level.deeper += self._embedded(info, fragment, t)
        elif fragment.decl.kind == "interface":
            self._read_bases(info, fragment, t, name, at, level)
        else:
            self._read_made(self.names.underlying(t, at), name, at, level)

    def _read_bases(
        self, info: TypeInfo, fragment: Fragment, t: Type, name: str, at: str, level: _Level
    ) -> None:
        """The interfaces in an interface add to its methods, at the same depth."""
        fixed = self.index.bindings(info, t)  # type: ignore[arg-type]
        for written in fragment.decl.bases:
            base = substitute(self.index.resolve(written, place_in(info, fragment)), fixed)
            if base not in level.within:
                level.within.add(base)
                self._read(base, name, at, level)

    def _read_made(self, t: Type, name: str, at: str, level: _Level) -> None:
        """*name* on a type that is defined as a *t*: it has the fields of that, and the
        methods only where that is an interface."""
        if t is None or t[0] != "c":
            if t is None or t[0] == "t":
                self._read(t, name, at, level)
            return
        info, fragment = self._declared(t, at)
        if info is None or fragment is None:
            level.blind = True
        elif fragment.decl.kind == "interface":
            self._read_named(t, name, at, level)
        elif held := [
            m for m in self.names.members(self.index.own(info, name), at) if m.decl.kind == "field"
        ]:
            self._hit(held, info, t, at, level)
        else:
            level.deeper += self._embedded(info, fragment, t)

    def _declared(self, t: Type, at: str) -> tuple[TypeInfo | None, Fragment | None]:
        info = self.index.info(t)
        return info, self.names.declaration(info, at) if info is not None else None

    def _hit(
        self, held: Sequence[MemberInfo], info: TypeInfo, t: Any, at: str, level: _Level
    ) -> None:
        member = self.names.member(held, at)
        fixed = self.index.bindings(info, t)
        if member is None:
            level.blind = True
        elif member.decl.kind == "field":
            written = self.index.resolve(member.decl.ret, member.place)
            level.hits.append(Found("value", substitute(written, fixed), member))
        else:
            level.hits.append(Found("func", member=member, fixed=fixed))

    def _embedded(self, info: TypeInfo, fragment: Fragment, t: Type) -> list[Type]:
        self.index.names(info)
        place = place_in(info, fragment)
        fixed = self.index.bindings(info, t)  # type: ignore[arg-type]
        found = []
        for member in fragment.decl.members:
            if "embedded" in member.mods:
                self.index.own(info, member.name)  # an update asks who rests on it
                found.append(substitute(self.index.resolve(member.ret, place), fixed))
        return found


def _of_other_module(types: list[Type], name: str) -> Found:
    """*name* on a value of one of *types*."""
    if len(types) == 1 and types[0] is not None and "." in types[0][1]:
        return Found("method", types[0], name=f"{types[0][1]}.{name}")
    return UNKNOWN if any(map(may_hold_repo_type, types)) else Found("outside")


def _only(hits: list[Found]) -> Found:
    """The one thing that all of *hits* are. An interface may embed a method twice."""
    first, *others = hits
    owner = first.member.owner if first.member is not None else None
    if others and (owner is None or owner.kind != "interface"):
        return UNKNOWN
    return first if all(other.member is first.member for other in others) else UNKNOWN


def _has_methods(t: Any) -> bool:
    return "." in t[1] or t[1] in ("?", "error")
