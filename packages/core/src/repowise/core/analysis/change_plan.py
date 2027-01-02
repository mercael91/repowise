"""Who is affected by a change to one symbol or file: the one owner of that answer.

:func:`change_plan` reads stored graph rows (:class:`~.change_ties.StoredLinks`) and, when
the caller has the live files, what a text search found. It reads no disk, no git and no
session, so a page, a command and a server without a checkout give the same answer.

:mod:`.change_ties` says how each file is tied to the target; ``_STATES`` says what a file
tied that way has to do for each kind of change.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import asdict, dataclass, replace
from functools import cached_property
from pathlib import PurePosixPath
from typing import Any, Literal

from repowise.core.ingestion.languages.registry import REGISTRY
from repowise.core.ingestion.models import TS_JS_LANGUAGES
from repowise.core.ingestion.symbol_identity import file_of_symbol

from .change_ties import (
    MAX_FAMILY,
    MAX_RE_EXPORTS,
    Scope,
    StoredLinks,
    Tie,
    Ties,
    scope_of,
    ties_of,
)

ChangeKind = Literal["move", "rename", "remove", "split", "merge"]
#: ``changes``: has to be edited with it. ``look``: may have to, a person or agent reads it.
State = Literal["changes", "keeps_working", "look"]
Why = Tie | Literal["text_in_code", "text", "path_in_text"]
#: ``not_supported``: the kind has no measured rule, so its files carry no state.
Status = Literal["ok", "not_found", "not_supported"]
#: ``probably``: the rule for this kind or language is not proven, so say so.
Confidence = Literal["plain", "probably"]
#: The answer of :func:`change_plan` a question waits for: *parts*, *to*, *keeps_old_name*
#: and *whole_family*.
Ask = Literal["parts", "destination", "old_name", "family"]
#: How a live file writes the target. ``path`` is the path of its file, not its name.
TextKind = Literal["code", "string", "config", "path"]

#: Languages the rules were scored on with real past changes, each with what its graph is
#: known to miss. Where that is not empty, no list of its users is ever complete.
_MEASURED: dict[str, str] = {
    **dict.fromkeys(("python", "java", "go", *TS_JS_LANGUAGES), ""),
    "csharp": "The index misses uses in attributes and markup files.",
}
#: A shorter name is a common word, so a text hit says nothing about this symbol.
_MIN_TEXT_NAME = 5
_TEXT_SOURCES = ("strings", "mocks", "config", "docs that name the symbol")


@dataclass(frozen=True)
class TextHit:
    """How one live file writes the target's name or path, a comment or prose left out."""

    kind: TextKind
    lines: tuple[int, ...] = ()


@dataclass(frozen=True)
class AffectedFile:
    """One file tied to the target. ``lines`` are its calls, known for some ties only."""

    path: str
    state: State
    why: Why
    lines: tuple[int, ...] = ()
    is_test: bool = False


@dataclass(frozen=True)
class CopyUsers:
    """One copy of a merge and the files that use it. ``found`` is false for a copy the
    index does not hold, whose users are unknown."""

    symbol: str
    users: tuple[str, ...]
    found: bool = True


@dataclass(frozen=True)
class ChangePlan:
    """The answer. Nothing in it is a promise that no other file is affected: while
    ``complete`` is false every count is "at least"."""

    target: str
    kind: ChangeKind
    to: str | None = None
    parts: tuple[str, ...] = ()
    keeps_old_name: bool | None = None
    whole_family: bool | None = None
    status: Status = "ok"
    confidence: Confidence = "plain"
    complete: bool = False
    not_searched: tuple[str, ...] = ()
    conditions: tuple[str, ...] = ()
    #: Open points only a person can settle.
    questions: tuple[str, ...] = ()
    #: What each of ``questions`` asks for, in their order.
    asks: tuple[Ask, ...] = ()
    files: tuple[AffectedFile, ...] = ()
    #: Files that import the target's file for something else. Counted, never listed.
    same_file_only: int = 0
    copies: tuple[CopyUsers, ...] = ()

    def in_state(self, state: State) -> tuple[AffectedFile, ...]:
        return tuple(f for f in self.files if f.state == state)

    @property
    def counts(self) -> dict[str, int]:
        return {
            "changes": len(self.in_state("changes")),
            "keeps_working": len(self.in_state("keeps_working")),
            "look": len(self.in_state("look")),
            "same_file_only": self.same_file_only,
        }

    def to_dict(self) -> dict[str, Any]:
        """The plan as JSON-ready data, with its counts."""
        out = asdict(self)
        del out["same_file_only"]
        return {**out, "counts": self.counts}


_MOVE: dict[Tie, State] = {
    "passes_it_on": "changes",
    "imports_it_directly": "changes",
    "names_it": "changes",
    "passes_everything_on": "changes",
    "through_a_re_export": "keeps_working",
    "everything_through_a_re_export": "keeps_working",
    "member_only": "keeps_working",
    "same_contract": "keeps_working",
    "calls_same_contract": "keeps_working",
    "guessed_call": "look",
    "imports_everything": "look",
    "import_names_unknown": "look",
    "doc_link": "look",
}
_REMOVE: dict[Tie, State] = {
    **_MOVE,
    # ``export *`` names nothing, so nothing in it is edited.
    "passes_everything_on": "keeps_working",
    "through_a_re_export": "changes",
    "everything_through_a_re_export": "look",
    "member_only": "changes",
    "same_contract": "changes",
    "calls_same_contract": "changes",
}
#: What a file has to do, by kind of change and by how it is tied to the target.
_STATES: dict[ChangeKind, dict[Tie, State]] = {
    "move": _MOVE,
    "split": _MOVE,
    "remove": _REMOVE,
    "rename": {**_REMOVE, "member_only": "keeps_working"},
}
#: One method of a contract changes alone: the others may have to follow, their callers not.
_ONE_OF_FAMILY: dict[Tie, State] = {
    "same_contract": "look",
    "calls_same_contract": "keeps_working",
}

_TEXT_WHY: dict[TextKind, Why] = {
    "code": "text_in_code",
    "string": "text",
    "config": "text",
    "path": "path_in_text",
}


def change_plan(
    target: str,
    kind: ChangeKind,
    stored: StoredLinks,
    *,
    to: str | None = None,
    parts: Collection[str] = (),
    keeps_old_name: bool | None = None,
    whole_family: bool | None = None,
    copies: Mapping[str, StoredLinks] | None = None,
    text_hits: Mapping[str, TextHit] | None = None,
) -> ChangePlan:
    """Which files change, keep working or need a look when *target* changes.

    *target* is a file path or a symbol id. *to* is the new place, for a rename the new
    name. *parts* are the names that leave in a split. *whole_family* says whether a method
    changes together with the methods it overrides and that override it. *copies* are the
    other copies of a merge with their own stored links. *text_hits* are live files by
    path; without them the plan says what was not searched.

    What a person has not settled yet comes back as ``questions``. Until a move or split has
    its answers no file is said to change, those that would are a ``look``.
    """
    asked = ChangePlan(target, kind, to, tuple(parts), keeps_old_name, whole_family)
    scope = scope_of(target, stored.symbols, parts=parts if kind == "split" else ())
    if kind == "merge":
        return replace(
            asked,
            status="not_supported",
            not_searched=_TEXT_SOURCES,
            copies=_copy_users({target: stored, **(copies or {})}),
        )
    if scope is None or not stored.file_indexed:
        return replace(asked, status="not_found")
    case = _Case(asked, scope, ties_of(scope, stored))
    files = _tied_files(case)
    unique = _name_is_unique(scope, stored)
    if text_hits is not None:
        files = _with_text(files, text_hits, case, unique=unique)
    return replace(
        asked,
        confidence="plain" if case.proven else "probably",
        complete=text_hits is not None and _nothing_left_out(case, unique=unique),
        not_searched=_TEXT_SOURCES if text_hits is None else (),
        conditions=_conditions(case),
        questions=tuple(text for _, text in case.open_points),
        asks=tuple(ask for ask, _ in case.open_points),
        files=tuple(
            replace(files[path], is_test=path in stored.tests) for path in sorted(files)
        ),
        same_file_only=len(case.ties.other),
    )


@dataclass(frozen=True)
class _Case:
    """One change with everything known about it before a file gets its state."""

    asked: ChangePlan
    scope: Scope
    ties: Ties

    @property
    def relocates(self) -> bool:
        return self.asked.kind in ("move", "split")

    @cached_property
    def language(self) -> str:
        return REGISTRY.from_extension(PurePosixPath(self.scope.home).suffix.lower())

    @property
    def proven(self) -> bool:
        """Whether the rule of this kind was measured and passed in this language."""
        whole = self.asked.kind != "split" or not self.scope.symbol
        return self.asked.kind != "rename" and whole and self.language in _MEASURED

    @cached_property
    def users_unaffected(self) -> bool:
        """Whether code goes on reaching the target the way it does now."""
        return bool(self.asked.keeps_old_name) or (self.relocates and self._stays_in_folder())

    def _stays_in_folder(self) -> bool:
        spec = REGISTRY.get(self.language)
        if not self.asked.to or spec is None or not spec.same_folder_needs_no_import:
            return False
        # A member is reached through its type, which is another one in another file.
        if self.scope.is_member and not spec.methods_outside_type:
            return False
        home = PurePosixPath(self.scope.home)
        to = PurePosixPath(file_of_symbol(self.asked.to))
        return (to.parent if to.suffix == home.suffix else to) == home.parent

    @cached_property
    def open_points(self) -> tuple[tuple[Ask, str], ...]:
        """What a person has not settled: the answer it waits for, and the question."""
        asked, file = self.asked, PurePosixPath(self.scope.home).name
        out: list[tuple[Ask, str]] = []
        if asked.kind == "split" and not asked.parts:
            out.append(("parts", "Which parts leave?"))
        if self.unknown_parts:
            names = ", ".join(self.unknown_parts)
            text = f"Not in {file} as the index knows it: {names}. Which parts are meant?"
            out.append(("parts", text))
        if self.relocates and not asked.to:
            text = "Where does it go?" if asked.kind == "move" else "Where do they go?"
            out.append(("destination", text))
        if self.relocates and asked.keeps_old_name is None and not self.users_unaffected:
            text = (
                "Does the namespace stay the same?"
                if self.language == "csharp"
                else f"Does the old name stay usable from {file}?"
            )
            out.append(("old_name", text))
        if self.family_is_open:
            others = len(self.ties.family)
            text = (
                f"The whole family, or only this one? {others} other"
                f" method{'s' if others > 1 else ''} of the same contract"
                f" {'have' if others > 1 else 'has'} this name."
            )
            out.append(("family", text))
        return tuple(out)

    @cached_property
    def unknown_parts(self) -> tuple[str, ...]:
        parts = self.asked.parts if self.asked.kind == "split" else ()
        return tuple(part for part in parts if part not in self.scope.names)

    @cached_property
    def family_is_open(self) -> bool:
        return (
            self.asked.kind in ("rename", "remove")
            and bool(self.ties.family)
            and self.asked.whole_family is None
            and not self.users_unaffected
        )

    def state(self, tie: Tie) -> State:
        if self.users_unaffected:
            return "look" if tie == "doc_link" else "keeps_working"
        states = _STATES[self.asked.kind]
        if self.asked.whole_family is False:
            states = {**states, **_ONE_OF_FAMILY}
        state = states[tie]
        if tie in _ONE_OF_FAMILY and self.family_is_open:
            return "look"
        # "Changes" and "keeps working" both rest on which names leave and for where.
        if self.relocates and self.open_points and state == "changes":
            return "look"
        if self.asked.kind == "split" and len(self.unknown_parts) == len(self.asked.parts):
            return "look"
        return state


def _tied_files(case: _Case) -> dict[str, AffectedFile]:
    return {
        path: AffectedFile(path, case.state(tie), tie, case.ties.lines.get(path, ()))
        for path, tie in case.ties.by_file.items()
    }


def _with_text(
    files: dict[str, AffectedFile], hits: Mapping[str, TextHit], case: _Case, *, unique: bool
) -> dict[str, AffectedFile]:
    """*files* with what the live text adds. A hit on a name others share proves nothing."""
    out = dict(files)
    if case.users_unaffected:
        return out
    for path, hit in hits.items():
        if path in (case.scope.home, case.asked.to) or not (unique or hit.kind == "path"):
            continue
        before = out.get(path)
        if before is not None and before.state == "changes":
            continue
        # Code that writes a name defined once uses it; a move may still leave it working.
        if hit.kind == "code" and not case.relocates:
            out[path] = AffectedFile(path, "changes", "text_in_code", hit.lines)
        elif before is None or before.state == "keeps_working":
            out[path] = AffectedFile(path, "look", _TEXT_WHY[hit.kind], hit.lines)
    return out


def _nothing_left_out(case: _Case, *, unique: bool) -> bool:
    """Whether stored rows and a text search together reach every user."""
    return (
        case.proven
        and not case.open_points
        and not _MEASURED[case.language]
        and not (case.ties.family_cut or case.ties.re_exports_cut)
        and (case.scope.whole_file or unique)
    )


def _name_is_unique(scope: Scope, stored: StoredLinks) -> bool:
    """Whether a text hit can only mean the target: one symbol has the name, no common word."""
    inside = scope.ids | scope.members
    return (
        bool(scope.symbol)
        and not stored.same_name
        and all(len(name) >= _MIN_TEXT_NAME for name in scope.names)
        and not any(s.name in scope.names and s.id not in inside for s in stored.symbols)
    )


def _conditions(case: _Case) -> tuple[str, ...]:
    asked, out = case.asked, []
    if asked.keeps_old_name is None and not case.users_unaffected and asked.kind != "remove":
        file = PurePosixPath(case.scope.home).name
        out.append(f"If the old name stays usable from {file}, no user has to change.")
    if gap := _MEASURED.get(case.language):
        out.append(gap)
    if case.ties.re_exports_cut:
        out.append(
            f"Re-exports are followed {MAX_RE_EXPORTS} files deep; users behind a longer chain"
            " are not listed."
        )
    if case.ties.family_cut:
        out.append(f"More than {MAX_FAMILY} methods share this contract; the rest is not listed.")
    return tuple(out)


def _copy_users(copies: Mapping[str, StoredLinks]) -> tuple[CopyUsers, ...]:
    out = []
    for symbol, stored in copies.items():
        scope = scope_of(symbol, stored.symbols)
        users = ties_of(scope, stored).by_file if scope else {}
        paths = tuple(sorted(path for path, tie in users.items() if tie != "doc_link"))
        out.append(CopyUsers(symbol, paths, found=scope is not None and stored.file_indexed))
    return tuple(out)
