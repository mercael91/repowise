"""Go on the type engine: what the shared index and engine ask of the language."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from ...facts import Header, TRef
from ...frontend import LIBRARY, Place
from ...index import Ancestors, Index, MemberInfo, TypeInfo
from ...reads import ReadLog
from ...types import Type
from .builds import Builds, GoEngine
from .known import ANY, NOTHING
from .members import Members
from .names import Names
from .reading import GoReader
from .repo import Repo


class Go:
    root: Type = ANY
    void: Type = NOTHING

    def __init__(self, repo: Repo) -> None:
        self._repo = repo
        self._asked: Members | None = None

    def _members(self, index: Index) -> Members:
        if self._asked is None or self._asked.index is not index:

            def value_of(member: MemberInfo) -> Type:
                return GoReader(members.names, members, member).value(member.decl.value)

            members = self._asked = Members(
                Names(index, self._repo, Builds(index, self._repo), value_of)
            )
        return self._asked

    def builds(self, index: Index) -> Builds:
        return self._members(index).names.builds

    def reader(self, index: Index, member: MemberInfo) -> GoReader:
        members = self._members(index)
        return GoReader(members.names, members, member)

    def type_named(self, ref: tuple[Any, ...], at: Place, index: Index) -> Type:
        return self._members(index).names.type_named(ref, at)

    def type_of(self, ref: TRef, at: Place, index: Index) -> Type:
        return self._members(index).names.written(ref, at)

    def type_parameters(self, info: TypeInfo, _index: Index) -> tuple[Type, ...]:
        return info.all_params

    def parameter_type(self, _member: MemberInfo, _position: int, _index: Index) -> Type:
        return None

    def ancestors(self, _t: Type, _index: Index) -> Ancestors | None:
        return None

    def called(self, names: set[str]) -> Iterable[str]:
        return names

    def spelled(self, info: TypeInfo) -> str:
        return info.name


def go_engine(files: Mapping[str, bytes], repo: Repo) -> GoEngine:
    """The engine of the Go files of a repo, whose packages *repo* knows."""

    def home(path: str) -> str:
        return LIBRARY if path.startswith(LIBRARY) else repo.home(path)

    lang = Go(repo)
    return GoEngine(lang, Header(), files.items(), home, reads=ReadLog())  # type: ignore[arg-type]
