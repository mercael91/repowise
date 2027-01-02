"""A refactoring kind that is no longer suggested.

One entry in ``RETIRED_KINDS`` takes a kind out of every list and count, leaves
its stored rows as they are, and makes an old id say so without an edit to apply.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from repowise.core.analysis.health import refactoring_summary
from repowise.core.analysis.health.refactoring.serving import parse_query
from repowise.core.persistence import crud
from repowise.core.persistence.crud.analysis.fix_first import clear_fix_first_cache
from repowise.core.persistence.models import (
    RefactoringOpportunity,
    RefactoringPayoff,
    RefactoringSuggestion,
)
from repowise.server.services.attention import _refactoring_items
from repowise.server.services.refactoring_health import RefactoringHealthService
from tests.unit.server.test_refactoring_opportunities import (
    _finalize,
    _finding,
    _mcp,
    _plan,
    _repo,
)

_KIND = "move_method"


def _move(path: str, symbol: str) -> dict:
    return _plan(
        path,
        symbol,
        refactoring_type=_KIND,
        plan={"method": symbol, "from_class": "A", "to_class": "B", "to_file": "pkg/b.py"},
        evidence={"foreign_calls": 3, "own_calls": 0},
        source_biomarker="",
    )


_KEPT = [_plan("pkg/kept.py", "kept"), _plan("pkg/mixed.py", "part")]
_LEAVING = [_move("pkg/gone.py", "A.gone"), _move("pkg/mixed.py", "A.moved")]


@pytest.fixture
def retire(monkeypatch):
    def _retire() -> None:
        monkeypatch.setattr(refactoring_summary, "RETIRED_KINDS", frozenset({_KIND}))
        # A process holds one set for its life; the queue it cached was built without it.
        clear_fix_first_cache()

    return _retire


async def _seed(client, app, plans: list[dict] = _KEPT + _LEAVING) -> str:
    repo_id = await _repo(client)
    async with app.state.session_factory() as session:
        await crud.save_health_findings(
            session,
            repo_id,
            [_finding("pkg/kept.py", function_name="kept"), _finding("pkg/mixed.py")],
        )
        await crud.save_refactoring_suggestions(session, repo_id, plans)
        await _finalize(session, repo_id)
        await session.commit()
    return repo_id


async def _rows(app, model, kind_column: str) -> dict[str, dict]:
    """The stored rows of the kind that leaves, every column."""
    async with app.state.session_factory() as session:
        found = (
            await session.scalars(select(model).where(getattr(model, kind_column) == _KIND))
        ).all()
        return {
            row.id: {c.name: getattr(row, c.name) for c in model.__table__.columns}
            for row in found
        }


async def _leaving_rows(app) -> tuple[dict, dict]:
    return (
        await _rows(app, RefactoringSuggestion, "refactoring_type"),
        await _rows(app, RefactoringOpportunity, "lead_refactoring_type"),
    )


async def test_no_list_or_count_reads_a_retired_kind(client, app, retire):
    repo_id = await _seed(client, app)
    base = f"/api/repos/{repo_id}/refactoring"
    before = (await client.get(f"{base}/summary")).json()["summary"]
    assert before["plans_total"] == 4
    retire()

    targets = (await client.get(f"{base}/targets")).json()
    assert {p["refactoring_type"] for p in targets["plans"]} == {"extract_method"}
    assert targets["summary"]["by_type"] == [{"type": "extract_method", "count": 2}]
    asked = (await client.get(f"{base}/targets", params={"refactoring_type": _KIND})).json()
    assert asked["plans"] == []

    page = (
        await client.get(f"{base}/opportunities", params={"scope": "all", "step_preview": 20})
    ).json()
    assert {i["file_path"] for i in page["items"]} == {"pkg/kept.py", "pkg/mixed.py"}
    steps = [s for i in page["items"] for s in i["steps"]]
    assert {s["refactoring_type"] for s in steps} == {"extract_method"}
    assert page["facets"]["lead_type"] == {"extract_method": 2}
    assert page["counts"]["inventory"] == 2

    # Counted on read: the summary stored before the kind left still says 4.
    summary = (await client.get(f"{base}/summary")).json()["summary"]
    assert summary["plans_total"] == 2
    assert summary["unattached_plans_total"] == 0
    assert summary["by_lead_type"] == {"extract_method": 2}

    async with app.state.session_factory() as session:
        items, total, _ = await _refactoring_items(session, repo_id)
    assert total == 2
    assert {i["subtype"] for i in items} == {"extract_method"}


async def test_a_retired_filter_finds_nothing_and_a_misspelled_one_is_ignored(
    client, app, retire
):
    repo_id = await _seed(client, app)
    url = f"/api/repos/{repo_id}/refactoring/opportunities"

    async def ask(kind: str) -> dict:
        params = {"scope": "all", "refactoring_type": kind}
        return (await client.get(url, params=params)).json()

    misspelled = await ask("move_metod")
    assert misspelled["total"] == 3
    assert misspelled["ignored_arguments"] == {"refactoring_type": "move_metod"}
    retire()
    gone = await ask(_KIND)
    assert gone["total"] == 0
    assert "ignored_arguments" not in gone
    assert (await ask("move_metod"))["total"] == 2
    assert (await ask(f"{_KIND},extract_method"))["total"] == 2


def test_a_kind_is_known_once_its_detector_is_gone(monkeypatch):
    monkeypatch.setattr(refactoring_summary, "RETIRED_KINDS", frozenset({"left_long_ago"}))
    query, ignored = parse_query(lead_type="left_long_ago")
    assert query.lead_types == ("left_long_ago",)
    assert ignored == {}


async def test_an_old_plan_id_says_retired_and_hands_out_no_edit(client, app, retire):
    repo_id = await _seed(client, app)
    plans, _ = await _leaving_rows(app)
    for stored in plans.values():
        url = f"/api/repos/{repo_id}/refactoring/{stored['public_id']}"
        offered = (await client.get(url, params={"include": "recipe"})).json()
        assert offered["recipe"]["steps"]
        assert "retired" not in offered
    retire()
    note = refactoring_summary.RETIRED_NOTE
    for stored in plans.values():
        url = f"/api/repos/{repo_id}/refactoring/{stored['public_id']}"
        detail = (await client.get(url, params={"include": "recipe"})).json()
        assert (detail["status"], detail["retired"], detail["note"]) == ("retired", True, note)
        assert detail["file_path"] == stored["file_path"]
        assert detail["plan"] == {}
        assert "recipe" not in detail
        assert (await client.get(f"{url}/prompt")).json()["text"].strip() == note
        answer = await client.patch(f"{url}/status", json={"status": "resolved"})
        assert (answer.status_code, answer.json()["detail"]) == (409, note)
    unknown = await client.patch(
        f"/api/repos/{repo_id}/refactoring/refac4_none/status", json={"status": "resolved"}
    )
    assert unknown.status_code == 404
    assert (await _leaving_rows(app))[0] == plans


async def test_an_old_opportunity_id_says_retired_and_hands_out_no_edit(client, app, retire):
    repo_id = await _seed(client, app)
    _, rows = await _leaving_rows(app)
    (stored,) = rows.values()
    url = f"/api/repos/{repo_id}/refactoring/opportunities/{stored['opportunity_id']}"
    assert (await client.get(url)).json()["steps"]
    retire()
    note = refactoring_summary.RETIRED_NOTE
    detail = (await client.get(url)).json()
    assert (detail["status"], detail["retired"], detail["note"]) == ("retired", True, note)
    assert detail["steps"] == detail["next_actions"] == []
    assert "plans" not in detail
    assert (await client.get(f"{url}/prompt")).json()["text"].strip() == note
    answer = await client.patch(f"{url}/status", json={"status": "resolved"})
    assert (answer.status_code, answer.json()["detail"]) == (409, note)
    assert (await _leaving_rows(app))[1] == rows


async def test_a_kept_opportunity_drops_its_retired_step(client, app, retire):
    repo_id = await _seed(client, app)
    base = f"/api/repos/{repo_id}/refactoring/opportunities"
    page = (await client.get(base, params={"file_path": "pkg/mixed.py"})).json()
    url = f"{base}/{page['items'][0]['opportunity_id']}"
    assert (await client.get(url)).json()["steps_total"] == 2
    plans, _ = await _leaving_rows(app)
    retire()
    detail = (await client.get(url)).json()
    assert [s["refactoring_type"] for s in detail["steps"]] == ["extract_method"]
    assert [p["refactoring_type"] for p in detail["plans"]] == ["extract_method"]
    assert "A.moved" not in (await client.get(f"{url}/prompt")).json()["text"]
    # A decision reaches the step that is still offered, and only that one.
    answer = await client.patch(f"{url}/status", json={"status": "false_positive"})
    assert answer.json()["status"] == "false_positive"
    assert answer.json()["steps_updated"] == 1
    assert (await _leaving_rows(app))[0] == plans


async def test_every_count_of_a_kept_opportunity_matches_its_detail(client, app, retire):
    """Before any update: the row still stores two steps and the summary four plans."""
    repo_id = await _seed(client, app)
    base = f"/api/repos/{repo_id}/refactoring"

    async def read() -> dict:
        page = (await client.get(f"{base}/opportunities", params={"scope": "all"})).json()
        rows = {i["opportunity_id"]: i for i in page["items"]}
        details = [(await client.get(f"{base}/opportunities/{i}")).json() for i in rows]
        async with app.state.session_factory() as session:
            service = RefactoringHealthService(session, repo_id, "repo")
            plans, offset = [], 0
            while True:
                query, _ = parse_query(scope="all", limit=1, offset=offset)
                one = await service.plan_page(query)
                if not one.items:
                    break
                plans += one.items
                offset = one.next_offset
        answer = (await client.get(f"{base}/summary")).json()
        lead = answer["directive"]
        for detail in details:
            row = rows[detail["opportunity_id"]]
            judged = sum(
                s["applicability"]["classification"] != "mechanical" for s in detail["steps"]
            )
            counts = (len(detail["steps"]), len(detail["steps"]) - judged, judged)
            assert (
                detail["steps_total"],
                detail["mechanical_steps"],
                detail["judgment_steps"],
            ) == counts
            assert (
                row["step_count"], row["mechanical_steps"], row["judgment_steps"]
            ) == counts
            if lead["opportunity_id"] == detail["opportunity_id"]:
                assert lead["steps"] == answer["summary"]["lead"]["step_count"] == counts[0]
        steps = [s["plan_id"] for d in details for s in d["steps"]]
        assert sorted(p["plan_id"] for p in plans) == sorted(steps)
        assert one.total == offset == len(steps) == answer["summary"]["steps_total"]
        assert answer["summary"]["judgment_steps_total"] == sum(
            d["judgment_steps"] for d in details
        )
        return {"steps": len(steps), "plans": answer["summary"]["plans_total"]}

    assert await read() == {"steps": 4, "plans": 4}
    retire()
    assert await read() == {"steps": 2, "plans": 2}


async def test_a_kept_step_waits_for_no_retired_one(client, app, retire):
    repo_id = await _seed(client, app)
    base = f"/api/repos/{repo_id}/refactoring/opportunities"
    page = (await client.get(base, params={"file_path": "pkg/mixed.py"})).json()
    url = f"{base}/{page['items'][0]['opportunity_id']}"
    before = (await client.get(url)).json()
    assert before["steps"][1]["relocated_by"] == before["steps"][0]["plan_id"]
    assert "Locate it again" in (await client.get(f"{url}/prompt")).json()["text"]
    retire()
    after = (await client.get(url)).json()
    assert [s["relocated_by"] for s in after["steps"]] == [None]
    assert "ordering_note" not in after
    assert "Locate it again" not in (await client.get(f"{url}/prompt")).json()["text"]


@pytest.mark.parametrize("order", ["abcd", "dcba", "cbda"])
def test_a_step_still_waits_for_the_offered_move_before_a_retired_one(monkeypatch, order):
    steps = [
        {"plan_id": "a", "refactoring_type": "split_file", "relocated_by": None},
        {"plan_id": "b", "refactoring_type": _KIND, "relocated_by": "a"},
        {"plan_id": "c", "refactoring_type": _KIND, "relocated_by": "b"},
        {"plan_id": "d", "refactoring_type": "extract_method", "relocated_by": "c"},
    ]
    monkeypatch.setattr(refactoring_summary, "RETIRED_KINDS", frozenset({_KIND}))
    steps.sort(key=lambda step: order.index(step["plan_id"]))
    kept = refactoring_summary.offered_details({"details": {"steps": steps}})["steps"]
    assert {s["plan_id"]: s["relocated_by"] for s in kept} == {"a": None, "d": "a"}


@pytest.mark.parametrize("holds_one", [True, False])
async def test_the_summary_is_recounted_once_and_only_where_a_retired_kind_is_stored(
    client, app, retire, monkeypatch, holds_one
):
    from repowise.core.persistence.crud.analysis import refactoring_opportunities as store

    repo_id = await _seed(client, app, _KEPT + (_LEAVING if holds_one else []))
    calls: list[str] = []
    recount = store._offered_inventory

    async def counted(session, repository_id):
        calls.append(repository_id)
        return await recount(session, repository_id)

    monkeypatch.setattr(store, "_offered_inventory", counted)
    retire()
    answer = (await client.get(f"/api/repos/{repo_id}/refactoring/summary")).json()
    assert answer["summary"]["plans_total"] == 2
    assert calls == [repo_id] * holds_one


@pytest.mark.parametrize("still_detected", [False, True])
async def test_an_index_run_leaves_retired_rows_as_they_are(
    client, app, retire, still_detected
):
    repo_id = await _seed(client, app)
    before = await _leaving_rows(app)
    assert all(row["rank_json"] for row in before[0].values())
    retire()
    async with app.state.session_factory() as session:
        detected = _KEPT + _LEAVING if still_detected else _KEPT
        await crud.save_refactoring_suggestions(session, repo_id, detected)
        await crud.upsert_refactoring_suggestions(
            session, repo_id, [], file_paths=["pkg/gone.py"], refactoring_type=_KIND
        )
        await _finalize(session, repo_id)
        await session.commit()
    assert await _leaving_rows(app) == before

    summary = (await client.get(f"/api/repos/{repo_id}/refactoring/summary")).json()["summary"]
    assert (summary["plans_total"], summary["steps_total"]) == (2, 2)
    assert summary["by_status"]["open"] == 2
    assert "retired_kinds" not in summary


async def test_applied_work_counts_no_retired_kind(client, app, retire):
    repo_id = await _seed(client, app)
    async with app.state.session_factory() as session:
        for row in (await session.scalars(select(RefactoringSuggestion))).all():
            session.add(
                RefactoringPayoff(
                    suggestion_id=row.id,
                    repository_id=repo_id,
                    outcome="applied",
                    resolved_at=datetime.now(UTC),
                )
            )
        await session.commit()
        assert len(await crud.get_applied_refactorings(session, repo_id, since=None)) == 4
        retire()
        applied = await crud.get_applied_refactorings(session, repo_id, since=None)
    assert {row.refactoring_type for row, _payoff in applied} == {"extract_method"}
    assert len(applied) == 2


async def test_the_agent_tools_give_the_same_answer(client, app, retire):
    from repowise.server.mcp_server.tool_findings import set_finding_status

    await _seed(client, app)
    plans, opportunities = await _leaving_rows(app)
    plan_id = next(iter(plans.values()))["public_id"]
    (opportunity,) = opportunities.values()
    get_health = await _mcp(app)
    retire()
    note = refactoring_summary.RETIRED_NOTE

    by_plan = await get_health(plan_id=plan_id)
    assert (by_plan["plan"]["status"], by_plan["plan"]["note"]) == ("retired", note)
    assert by_plan["plan"]["plan"] == {}
    assert "next_action" not in by_plan
    by_opportunity = await get_health(opportunity_id=opportunity["opportunity_id"])
    assert by_opportunity["note"] == note
    assert by_opportunity["steps"] == []
    assert (await set_finding_status(plan_id, "resolved"))["error"] == note
    assert json.dumps(await _leaving_rows(app), default=str) == json.dumps(
        (plans, opportunities), default=str
    )
