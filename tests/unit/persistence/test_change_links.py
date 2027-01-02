"""The rows a change plan works on, read from the store."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import update

from repowise.core.analysis.change_plan import TextHit, change_plan
from repowise.core.persistence.crud.change_links import get_change_links
from repowise.core.persistence.models import GraphEdge, GraphNode
from tests.unit.persistence.helpers import insert_repo

HOME = "app/auth.py"


async def _graph(session, symbols: list[str], edges: list[tuple]) -> str:
    repo = await insert_repo(session)
    session.add(GraphNode(repository_id=repo.id, node_id=HOME, file_path=HOME))
    for symbol in symbols:
        session.add(
            GraphNode(
                repository_id=repo.id, node_id=symbol, node_type="symbol",
                file_path=symbol.partition("::")[0], name=symbol.rpartition("::")[2].partition("#")[0],
                kind="method" if symbol.count("::") > 1 else "class",
            )
        )
    for source, target, edge_type, names, lines in edges:
        session.add(
            GraphEdge(
                repository_id=repo.id, source_node_id=source, target_node_id=target,
                edge_type=edge_type, imported_names_json=json.dumps(names),
                call_lines_json=json.dumps(lines),
            )
        )
    await session.flush()
    return repo.id


async def test_it_follows_re_exports_and_counts_the_same_name(async_session) -> None:
    repo_id = await _graph(
        async_session,
        [f"{HOME}::Login", "other.py::Login"],
        [
            ("app/__init__.py", HOME, "imports", ["Login"], []),
            ("pkg/__init__.py", "app/__init__.py", "imports", ["Login"], []),
            ("user.py", "pkg/__init__.py", "imports", ["Login"], []),
            ("user.py::f", f"{HOME}::Login", "calls", [], [4, 9]),
            (HOME, f"{HOME}::Login", "defines", [], []),
            ("far.py", "elsewhere.py", "imports", ["Login"], []),
        ],
    )
    stored = await get_change_links(async_session, repo_id, f"{HOME}::Login")
    assert stored.same_name == 1

    plan = change_plan(
        f"{HOME}::Login", "move", stored, to="app/login.py", keeps_old_name=False
    )
    assert [(f.path, f.state, f.lines) for f in plan.files] == [
        ("app/__init__.py", "changes", ()),
        ("pkg/__init__.py", "keeps_working", ()),
        ("user.py", "keeps_working", (4, 9)),
    ]


async def test_it_follows_a_method_to_its_family_and_their_callers(async_session) -> None:
    method, base, sibling = f"{HOME}::Login::run", "b.py::Base::run", "s.py::Two::run"
    repo_id = await _graph(
        async_session,
        [f"{HOME}::Login", method, base, sibling],
        [
            (base, method, "dispatches_to", [], []),
            (base, sibling, "dispatches_to", [], []),
            ("main.py::go", sibling, "calls", [], [2]),
        ],
    )
    stored = await get_change_links(async_session, repo_id, method)
    plan = change_plan(method, "rename", stored, to="start", whole_family=True)
    assert [f.path for f in plan.in_state("changes")] == ["b.py", "main.py", "s.py"]


@pytest.mark.parametrize("stored_names", ["null", "{not json", '"Login"', ""])
async def test_unreadable_imported_names_make_a_look_and_no_error(
    async_session, stored_names
) -> None:
    target = f"{HOME}::Login"
    repo_id = await _graph(async_session, [target], [("user.py", HOME, "imports", [], [])])
    await async_session.execute(
        update(GraphEdge).values(imported_names_json=stored_names, call_lines_json="null")
    )
    plan = change_plan(target, "remove", await get_change_links(async_session, repo_id, target))
    assert [(f.path, f.state) for f in plan.files] == [("user.py", "look")]


async def test_an_overload_shares_its_name_with_another_class(async_session) -> None:
    repo_id = await _graph(
        async_session, [f"{HOME}::Api", f"{HOME}::Api::fetch#1(String)", "z.py::Other::fetch"], []
    )
    target = f"{HOME}::Api::fetch"
    stored = await get_change_links(async_session, repo_id, target)
    assert stored.same_name == 1
    plan = change_plan(target, "remove", stored, text_hits={"u.py": TextHit("code")})
    assert plan.files == ()
    assert not plan.complete


async def test_a_split_by_an_unknown_part_still_reads_the_users(async_session) -> None:
    repo_id = await _graph(
        async_session, [f"{HOME}::Login"], [("user.py", HOME, "imports", ["Login"], [])]
    )
    stored = await get_change_links(async_session, repo_id, HOME, parts=("Missing",))
    plan = change_plan(HOME, "split", stored, to="b.py", parts=("Missing",), keeps_old_name=False)
    assert [(f.path, f.state) for f in plan.files] == [("user.py", "look")]


async def test_an_unknown_file_gives_a_plan_that_says_so(async_session) -> None:
    repo_id = await _graph(async_session, [], [])
    stored = await get_change_links(async_session, repo_id, "gone.py")
    assert change_plan("gone.py", "remove", stored).status == "not_found"
