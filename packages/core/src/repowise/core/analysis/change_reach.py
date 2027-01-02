"""One planned change from the store: who it affects, and what to know before it starts.

:func:`load_planned_change` reads the rows; :class:`PlannedChange` puts them in the shape a
page shows and the text an agent starts from. Which files are affected is
:mod:`.change_plan`'s to say, and the tests, decisions and commands come from the functions
every other answer about a file reads them from.
"""

from __future__ import annotations

import asyncio
from collections.abc import Collection
from dataclasses import dataclass, replace
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from repowise.core.ids import SYMBOL_SEP
from repowise.core.ingestion.symbol_identity import file_of_symbol
from repowise.core.persistence.crud.authority import governing_decisions_by_file
from repowise.core.persistence.crud.change_links import get_change_links
from repowise.core.persistence.crud.repository import index_synced_at
from repowise.core.persistence.models import Repository

from .change_plan import ChangeKind, ChangePlan, change_plan
from .change_prompt import PromptFacts, render_prompt
from .change_ties import StoredLinks, exported_names, names_used, scope_of
from .decisions.policy_store import layer_mode
from .pr_blast import run_commands
from .test_reach import (
    ReachState,
    any_tests_reaching,
    cached_hub_files,
    cached_test_files,
    cached_test_masks,
    tests_reaching_by_tier,
)
from .test_selection import is_runnable_test

#: The closest tests only: these are to run first, not all there are.
MAX_RUN_FIRST = 10


@dataclass(frozen=True)
class TargetFacts:
    """What is known about the target whatever the change is."""

    line: int | None = None
    indexed_at: str | None = None
    #: Symbols of other files with the target's name.
    same_name: int = 0
    #: Names of its file that other files use, with how many do, most used first.
    names_used: tuple[tuple[str, int], ...] = ()
    #: Names of its file that its package hands to code outside.
    exported: tuple[str, ...] = ()
    run_first: tuple[str, ...] = ()
    #: Whether a test reaches the target's file, so that an empty ``run_first`` is not read
    #: as "untested" where the index can not tell. None for a target it does not hold.
    tests_state: ReachState | None = None
    #: The tests that can be run and reach the file; ``run_first`` holds the closest.
    tests_total: int = 0
    #: ``(id, title)`` of the decisions in force for its file.
    decisions: tuple[tuple[str, str], ...] = ()
    #: Tests that put a double in the place of its file.
    replaced_in_tests: tuple[str, ...] = ()
    test_commands: tuple[str, ...] = ()


@dataclass(frozen=True)
class PlannedChange:
    plan: ChangePlan
    facts: TargetFacts
    #: Where the same code also stands.
    copies: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """The answer as JSON-ready data. It repeats the target and every answer it was
        asked with, so a reader can tell which question it belongs to."""
        facts = self.facts
        return {
            **self.plan.to_dict(),
            "indexed_at": facts.indexed_at,
            "same_name": facts.same_name,
            "names_used": [{"name": name, "files": files} for name, files in facts.names_used],
            "run_first": list(facts.run_first),
            "tests_state": facts.tests_state,
            "tests_total": facts.tests_total,
            "decisions": [{"id": id_, "title": title} for id_, title in facts.decisions],
        }

    def prompt(self) -> str:
        facts, plan = self.facts, self.plan
        leaves_its_place = plan.kind in ("move", "split") or SYMBOL_SEP not in plan.target
        return render_prompt(
            plan,
            PromptFacts(
                line=facts.line,
                names_used_outside=facts.exported,
                # A merge lists its copies with their users already.
                copies=() if plan.kind == "merge" else self.copies,
                replaced_in_tests=facts.replaced_in_tests if leaves_its_place else (),
                decisions=tuple(title for _, title in facts.decisions),
                tests_state=facts.tests_state,
                test_commands=facts.test_commands,
                more_tests=facts.tests_total - len(facts.run_first),
            ),
        )


async def load_planned_change(
    session: AsyncSession,
    repository_id: str,
    target: str,
    kind: ChangeKind,
    *,
    to: str | None = None,
    parts: Collection[str] = (),
    keeps_old_name: bool | None = None,
    whole_family: bool | None = None,
    copies: Collection[str] = (),
    commands: bool = False,
) -> PlannedChange:
    """*target*, *kind* and the answers as in :func:`~.change_plan.change_plan`. *copies* are
    the other places that hold the same code, as file paths or symbol ids. *commands* adds the
    test commands a prompt ends with: the first call of a process reads the checkout's
    package files for them, which a page that shows no command need not wait for.

    Call it on a session that has read nothing yet: the first call for an index reads every
    test file, and only then can the connection go back to the pool meanwhile."""
    masks = await cached_test_masks(session, repository_id)
    stored = await get_change_links(
        session, repository_id, target, parts=parts if kind == "split" else ()
    )
    others = [copy for copy in dict.fromkeys(copies) if copy != target]
    plan = change_plan(
        target,
        kind,
        stored,
        to=to,
        parts=parts,
        keeps_old_name=keeps_old_name,
        whole_family=whole_family,
        copies={c: await get_change_links(session, repository_id, c) for c in others}
        if kind == "merge"
        else None,
    )
    narrowed = kind == "split" and bool(parts)
    facts = await _target_facts(session, repository_id, target, stored, narrowed=narrowed)
    double = (test for test, files in masks.items() if file_of_symbol(target) in files)
    facts = replace(facts, replaced_in_tests=tuple(sorted(double)))
    if commands:
        runs = await run_commands(session, repository_id, [*facts.run_first])
        facts = replace(facts, test_commands=tuple(runs))
    return PlannedChange(plan, facts, tuple(others))


async def _target_facts(
    session: AsyncSession,
    repository_id: str,
    target: str,
    stored: StoredLinks,
    *,
    narrowed: bool,
) -> TargetFacts:
    """*narrowed*: *stored* holds the rows of some parts of the target only."""
    repo = await session.get(Repository, repository_id)
    indexed = index_synced_at(repo)
    indexed_at = indexed.isoformat() if indexed else None
    scope = scope_of(target, stored.symbols)
    if scope is None or not stored.file_indexed:
        return TargetFacts(indexed_at=indexed_at)
    home = scope.home
    whole = scope.whole_file and not narrowed
    of_file = stored if whole else await get_change_links(session, repository_id, home)
    used = {name: len(files) for name, files in names_used(of_file, home).items()}
    state, run_first, total = await _tests(session, repository_id, target, scope.ids)
    return TargetFacts(
        line=min((s.line for s in stored.symbols if s.id in scope.ids and s.line), default=None)
        if scope.symbol
        else None,
        indexed_at=indexed_at,
        same_name=stored.same_name,
        names_used=tuple(sorted(used.items(), key=lambda row: (-row[1], row[0]))),
        exported=exported_names(stored),
        run_first=run_first,
        tests_state=state,
        tests_total=total,
        decisions=await _decisions(session, repository_id, home, repo),
    )


async def _tests(
    session: AsyncSession, repository_id: str, target: str, ids: Collection[str]
) -> tuple[ReachState, tuple[str, ...], int]:
    """What every page says about tests of the target's file, the closest of them, and how
    many there are. A helper or fixture file reaches it too, and there is nothing in it to
    run."""
    home = file_of_symbol(target)
    test_files = set(await cached_test_files(session, repository_id))
    if home in test_files and is_runnable_test(home):
        return "reached", (home,), 1
    row = (await any_tests_reaching(session, repository_id, [home])).get(home)
    if row is None:
        return "unreached", (), 0
    if row.reached is None:
        return row.state, (), 0
    of_file = row.reached.all_tests or tuple(row.reached.tests)
    # The shared answer says which tests count, this walk how close they come.
    symbol = target != home
    near = (
        await tests_reaching_by_tier(
            session,
            repository_id,
            [target],
            symbol_seeds={target: ids} if symbol else None,
            test_files=test_files,
            hubs=await cached_hub_files(session, repository_id),
            **({"import_depth": 0} if symbol else {}),
        )
    ).get(target)
    ordered = (near.all_tests or tuple(near.tests)) if near else ()
    counted = {test for test in of_file if is_runnable_test(test)}
    closest = tuple(t for t in ordered if t in counted) or tuple(t for t in of_file if t in counted)
    return row.state, closest[:MAX_RUN_FIRST], len(counted)


async def _decisions(
    session: AsyncSession, repository_id: str, home: str, repo: Repository | None
) -> tuple[tuple[str, str], ...]:
    if await asyncio.to_thread(layer_mode, repo.local_path if repo else None) == "off":
        return ()
    found = await governing_decisions_by_file(session, repository_id, {home})
    return tuple(found.get(home, ()))
