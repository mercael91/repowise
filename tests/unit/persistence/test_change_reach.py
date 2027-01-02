"""One planned change with all its facts, read from the store."""

from __future__ import annotations

import json
from itertools import pairwise

import pytest

from repowise.core.analysis.change_reach import MAX_RUN_FIRST, load_planned_change
from repowise.core.analysis.change_ties import names_used
from repowise.core.persistence.crud import bulk_upsert_decisions, list_decisions
from repowise.core.persistence.crud.authority import accept_decision
from repowise.core.persistence.crud.change_links import get_change_links
from repowise.core.persistence.models import GraphEdge, GraphNode
from tests.unit.persistence.helpers import insert_repo
from tests.unit.persistence.test_decision_authority import _dict

HOME = "app/auth.py"
LOGIN = f"{HOME}::Login"
#: Reaches the file, without touching ``Login``.
FAR = "tests/test_far.py"
NEAR = "tests/test_near.py"


@pytest.fixture
async def repo_id(async_session) -> str:
    repo = await insert_repo(async_session)
    files = (HOME, "app/__init__.py", "page.py", "star.py", FAR, NEAR, "tests/conftest.py")
    nodes = [
        GraphNode(node_id=path, file_path=path, node_type="file", is_test=path.startswith("tests/"))
        for path in (*files, "external:jwt")
    ]
    nodes += [
        GraphNode(
            node_id=symbol, file_path=symbol.partition("::")[0], node_type="symbol",
            name=symbol.rpartition("::")[2], kind=kind, start_line=line, public_api=exported,
        )
        for symbol, kind, line, exported in (
            (LOGIN, "class", 12, ""),
            (f"{LOGIN}::__init__", "method", 13, ""),
            (f"{LOGIN}::check", "method", 20, ""),
            (f"{HOME}::logout", "function", 40, "app/__init__.py"),
            (f"{HOME}::_hash", "function", 50, ""),
            ("other.py::Login", "class", 1, ""),
            (f"{FAR}::test_it", "function", 1, None),
            (f"{NEAR}::test_it", "function", 1, None),
            ("tests/conftest.py::client", "function", 1, None),
        )
    ]
    edges = [
        ("app/__init__.py", HOME, "imports", ["Login", "logout"]),
        ("page.py", "app/__init__.py", "imports", ["Login"]),
        ("star.py", HOME, "imports", ["*"]),
        ("star.py::f", f"{LOGIN}::check", "calls", []),
        (f"{FAR}::test_it", f"{HOME}::logout", "calls", []),
        (f"{NEAR}::test_it", f"{LOGIN}::__init__", "calls", []),
        (f"{NEAR}::test_it", LOGIN, "calls", []),
        ("tests/conftest.py::client", LOGIN, "calls", []),
        ("page.py", "external:jwt", "imports", ["encode"]),
        *((node.file_path, node.node_id, "defines", []) for node in nodes if node.kind),
    ]
    async_session.add_all(nodes)
    async_session.add_all(
        GraphEdge(
            source_node_id=source, target_node_id=target, edge_type=edge_type,
            imported_names_json=json.dumps(names),
        )
        for source, target, edge_type, names in edges
    )
    for row in async_session.new:
        row.repository_id = repo.id
    await async_session.flush()
    return repo.id


async def test_the_answer_holds_what_a_page_shows(async_session, repo_id) -> None:
    titles = ("Sessions expire", "Never reviewed")
    await bulk_upsert_decisions(
        async_session, repo_id,
        [_dict(title, affected_files=[HOME], evidence_file=HOME) for title in titles],
    )
    accepted = next(d for d in await list_decisions(async_session, repo_id) if d.title == titles[0])
    await accept_decision(async_session, accepted, accepter="tester")

    change = await load_planned_change(async_session, repo_id, LOGIN, "move", to="app/login.py")
    answer = json.loads(json.dumps(change.to_dict()))

    # It names the question it answers.
    assert (answer["target"], answer["kind"], answer["to"]) == (LOGIN, "move", "app/login.py")
    assert answer["asks"] == ["old_name"]
    assert {f["path"]: f["is_test"] for f in answer["files"]} == {
        "app/__init__.py": False, "page.py": False, "star.py": False,
        NEAR: True, "tests/conftest.py": True,
    }
    assert answer["same_name"] == 1
    assert answer["indexed_at"]
    assert answer["names_used"] == [{"name": "Login", "files": 4}, {"name": "logout", "files": 2}]
    assert answer["decisions"] == [{"id": accepted.id, "title": titles[0]}]
    # The test that reaches the class itself, and no fixture file.
    assert answer["run_first"] == [NEAR]
    # Another one reaches the file.
    assert (answer["tests_state"], answer["tests_total"]) == ("reached", 2)


async def test_a_whole_file_is_answered_with_every_test_that_reaches_it(
    async_session, repo_id
) -> None:
    change = await load_planned_change(async_session, repo_id, HOME, "move", to="lib/auth.py")
    assert sorted(change.facts.run_first) == [FAR, NEAR]


async def test_the_prompt_is_filled_from_the_same_facts(async_session, repo_id) -> None:
    change = await load_planned_change(
        async_session, repo_id, LOGIN, "move", to="app/login.py", copies=(LOGIN, "old/auth.py"),
        commands=True,
    )
    text = change.prompt()
    assert text.startswith(f"Move `Login` ({HOME}:12) to app/login.py.")
    assert "code outside relies on (1):\n  logout\n" in text
    assert "also stands in (1):\n  old/auth.py\n" in text
    assert f"Run at least, before and after: pytest {NEAR}\n1 more test file reaches it.\n" in text


@pytest.mark.parametrize("target", ["gone.py", f"{HOME}::gone", "external:jwt"])
async def test_what_nobody_here_can_change_is_not_found(async_session, repo_id, target) -> None:
    answer = (await load_planned_change(async_session, repo_id, target, "remove")).to_dict()
    assert (answer["status"], answer["files"], answer["run_first"]) == ("not_found", (), [])
    assert answer["tests_state"] is None
    assert answer["indexed_at"]


async def test_a_split_into_parts_still_counts_every_name_of_the_file(
    async_session, repo_id
) -> None:
    asked = {"to": "app/login.py", "parts": ("Login",)}
    change = await load_planned_change(async_session, repo_id, HOME, "split", **asked)
    assert change.facts.names_used == (("Login", 4), ("logout", 2))


async def test_no_test_and_cannot_tell_are_two_answers(async_session, repo_id) -> None:
    chain = [FAR, *(f"lib{i}/step.py" for i in range(6))]
    for path in (*chain[1:], "lonely.py"):
        async_session.add(GraphNode(repository_id=repo_id, node_id=path, file_path=path))
    for source, target in pairwise(chain):
        async_session.add(
            GraphEdge(
                repository_id=repo_id, source_node_id=source, target_node_id=target,
                edge_type="imports",
            )
        )
    await async_session.flush()
    said = {}
    for path in (chain[-1], "lonely.py"):
        change = await load_planned_change(async_session, repo_id, path, "remove")
        assert change.facts.run_first == ()
        said[path] = change.to_dict()["tests_state"]
    assert said == {chain[-1]: "cannot_tell", "lonely.py": "unreached"}


async def test_the_tests_left_out_are_counted(async_session, repo_id) -> None:
    for i in range(MAX_RUN_FIRST):
        path = f"tests/test_more{i}.py"
        async_session.add(
            GraphNode(repository_id=repo_id, node_id=path, file_path=path, is_test=True)
        )
        async_session.add(
            GraphEdge(
                repository_id=repo_id, source_node_id=path, target_node_id=f"{HOME}::logout",
                edge_type="calls",
            )
        )
    await async_session.flush()
    change = await load_planned_change(
        async_session, repo_id, HOME, "move", to="lib/auth.py", commands=True
    )
    assert len(change.facts.run_first) == MAX_RUN_FIRST
    assert f"{change.facts.tests_total - MAX_RUN_FIRST} more test file" in change.prompt()


async def test_a_merge_lists_the_users_of_each_copy(async_session, repo_id) -> None:
    change = await load_planned_change(
        async_session, repo_id, LOGIN, "merge", copies=("other.py::Login", "gone.py")
    )
    assert [(c.symbol, c.found) for c in change.plan.copies] == [
        (LOGIN, True), ("other.py::Login", True), ("gone.py", False),
    ]


async def test_a_name_is_used_by_the_files_its_change_ties_to_it(async_session, repo_id) -> None:
    """The count beside a name and the files listed once it is opened must agree."""
    used = names_used(await get_change_links(async_session, repo_id, HOME), HOME)
    for name, files in used.items():
        change = await load_planned_change(async_session, repo_id, f"{HOME}::{name}", "remove")
        by_name = {
            f.path for f in change.plan.files if f.why not in ("member_only", "imports_everything")
        }
        assert files == by_name, name
