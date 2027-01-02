"""Which files one build of a Go package holds.

``x_linux.go``, or a file under ``//go:build sqlite``, is in some builds only, and what it
declares may be declared otherwise, or not at all, in the others. So a body that meets such
a file is read once for each build that can hold the body, and runs all that those readings
find. A build in which a name is declared twice does not exist.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from functools import cached_property

from ....languages.go_build_constraints import Expr, compatible, held_together, satisfiable
from ...answers import Answers
from ...engine import TypeEngine
from ...evaluate import Answer
from ...facts import Body, SiteKey
from ...index import Index, MemberInfo
from ...reads import Key
from .repo import Repo

#: Readings of one body. Builds past it are left out where the others hold, and lack, each
#: file already.
_MAX_BUILDS = 48


class Build:
    """One way to choose among the files that are not in every build."""

    def __init__(self, held: Mapping[str, bool], index: Index) -> None:
        self.held = held
        #: What is true in this build and need not be in another.
        self.answers = Answers(index.log)
        #: Whether a name was met that it declares twice.
        self.twice = False


class Builds:
    def __init__(self, index: Index, repo: Repo) -> None:
        self.index = index
        self._repo = repo
        self._exprs: dict[str, Expr | None] = {}
        #: The build that is read now, None while any will do.
        self.now: Build | None = None

    @cached_property
    def _cgo(self) -> frozenset[str]:
        return self.index.importing("C")

    def expr(self, path: str) -> Expr | None:
        """When a build holds *path*, None where nobody can read it."""
        if path not in self._exprs:
            expr = self._repo.constraint(path)
            if path in self._cgo and expr is not None:
                expr = "cgo" if expr is True else ("&&", expr, "cgo")
            self._exprs[path] = expr
        return self._exprs[path]

    def holds(self, at: str, path: str) -> bool:
        """Whether the build that is read, one with the file *at*, has *path* too."""
        expr = self.expr(path)
        if expr is True:
            return True
        self.index.log.ask(("scope", path))
        if path == at:
            return True
        if self.now is not None and path in self.now.held:
            return self.now.held[path]
        around = self.expr(at)
        return expr is None or around is None or compatible(around, expr) is not False

    def clash(self, one: str, other: str) -> bool:
        """Whether a name that both declare, in the build that is read, is a mistake of whoever
        wrote it and no sign that there is no such build."""
        if self.expr(one) == self.expr(other):
            return True
        if self.now is not None:
            self.now.twice = True
        return self.now is not None

    def ways(self, at: str, paths: Collection[str]) -> list[dict[str, bool]]:
        """Which of *paths* are there, for each build that holds *at*."""
        alike: dict[Expr, list[str]] = {}
        for n, path in enumerate(sorted(paths)):
            expr = self.expr(path)
            # One that nobody can read may hold or not, like a tag.
            alike.setdefault(f"?{n}" if expr is None else expr, []).append(path)
        exprs = tuple(alike)
        around = self.expr(at)
        if around is None or satisfiable(around) is False:
            around = True  # a program of its own, run by hand
        rows = held_together((around, *exprs))
        ways = (
            _each_alone(around, exprs) if rows is None else _telling([r[1:] for r in rows if r[0]])
        )
        return [
            {path: there for expr, there in zip(exprs, way, strict=True) for path in alike[expr]}
            for way in ways
        ]


def _each_alone(around: Expr, exprs: tuple[Expr, ...]) -> list[tuple[bool, ...]]:
    """For constraints that name too much to try every build with *around*: each of *exprs*
    with all that fit it, and without the others."""
    ways = {tuple([expr == around for expr in exprs])}
    for one in exprs:
        if compatible(around, one) is not False:
            ways.add(tuple([e in (around, one) for e in exprs]))
            ways.add(tuple([e == around or compatible(one, e) is not False for e in exprs]))
    return sorted(ways)


def _telling(ways: list[tuple[bool, ...]]) -> list[tuple[bool, ...]]:
    """*ways*, or where they are many some that hold, and lack, each file that any does. The
    fewest files first: those declare no name twice."""
    seen: set[tuple[int, bool]] = set()
    kept = []
    for way in sorted(ways, key=sum):
        if len(kept) < _MAX_BUILDS or not seen.issuperset(enumerate(way)):
            kept.append(way)
            seen.update(enumerate(way))
    return kept


class GoEngine(TypeEngine):
    """Reads each body for every build that it can be in."""

    @property
    def _builds(self) -> Builds:
        return self.index.lang.builds(self.index)  # type: ignore[attr-defined, no-any-return]

    def _read_bodies(self, path: str, bodies: tuple[Body, ...]) -> dict[SiteKey, Answer]:
        firsts: list[tuple[MemberInfo, Body, dict[int, Answer], Key]] = []
        for n, member in enumerate(self._members[path]):
            body, key = bodies[member.decl.body or 0], ("body", path, n)
            firsts.append((member, body, self._logged(key, member, body), key))
        some = self._in_some_builds(path, [key for *_, key in firsts])
        made: dict[frozenset[tuple[str, bool]], Build] = {}
        read: list[tuple[Body, list[tuple[Build | None, dict[int, Answer]]]]] = []
        for member, body, answers, key in firsts:
            by_build: list[tuple[Build | None, dict[int, Answer]]] = [(None, answers)]
            if some and (files := self._in_some_builds(path, [key])):
                by_build = self._by_build(path, member, body, key, files, made)
            read.append((body, by_build))
            for asked in self.reads.reads.pop(key, ()):
                self.reads.ask(asked)
        found: dict[SiteKey, Answer] = {}
        for body, by_build in read:
            # Any body may have shown that a build is none, so all are read before.
            real = [one for build, one in by_build if build is None or not build.twice]
            real = real or [one for _, one in by_build]
            for site, (start, _line) in enumerate(body.sites):
                found[start] = _together([one[site] for one in real])
        return found

    def _logged(self, key: Key, member: MemberInfo, body: Body) -> dict[int, Answer]:
        self.reads.enter(key)
        try:
            return self._read_body(member, body)
        finally:
            self.reads.leave()

    def _in_some_builds(self, at: str, readers: Iterable[Key]) -> set[str]:
        """The files that what *readers* read rests on and that not every build holds."""
        expr = self._builds.expr
        asked = {key[1] for key in self.reads.leaves(*readers) if key[0] == "scope"}
        return {path for path in asked if path != at and expr(path) is not True}

    def _by_build(
        self,
        path: str,
        member: MemberInfo,
        body: Body,
        key: Key,
        files: set[str],
        made: dict[frozenset[tuple[str, bool]], Build],
    ) -> list[tuple[Build | None, dict[int, Answer]]]:
        """What the sites of *body* run in each build that tells *files* apart, or others that
        it meets there."""
        builds = self._builds
        while True:
            read: list[tuple[Build | None, dict[int, Answer]]] = []
            for way in builds.ways(path, files):
                build = made.setdefault(frozenset(way.items()), Build(way, self.index))
                builds.now = build
                try:
                    with self.index.apart(build.answers):
                        read.append((build, self._logged(key, member, body)))
                finally:
                    builds.now = None
            more = self._in_some_builds(path, [key]) - files
            if not more:
                return read
            files = files | more


def _together(answers: list[Answer]) -> Answer:
    """What a site runs that has each of *answers* in some build."""
    if len(answers) == 1:
        return answers[0]
    symbols = tuple(dict.fromkeys(symbol for one in answers for symbol in one.symbols))
    if symbols:
        return Answer(symbols)
    return next((one for one in answers if one.unknown is not None), answers[0])
