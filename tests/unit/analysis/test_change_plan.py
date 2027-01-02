"""Who is affected by a change to one symbol or file, from stored graph rows."""

from __future__ import annotations

import json
from itertools import pairwise
from pathlib import Path

import pytest

from repowise.core.analysis.change_plan import ChangePlan, TextHit, change_plan
from repowise.core.analysis.change_ties import (
    MAX_FAMILY,
    MAX_RE_EXPORTS,
    StoredLink,
    StoredLinks,
    StoredSymbol,
)

CASES = json.loads((Path(__file__).parent / "golden/change_plan_cases.json").read_text("utf-8"))
HOME = "app/auth.py"
TARGET = f"{HOME}::Login"


def imports(source: str, *names: str, into: str = HOME) -> StoredLink:
    return StoredLink(source, into, "imports", names)


def calls(source: str, target: str = TARGET, *lines: int, origin: str | None = None) -> StoredLink:
    return StoredLink(source, target, "calls", (), lines, origin)


def stored(*links: StoredLink, same_name: int = 0) -> StoredLinks:
    symbols = (
        StoredSymbol(TARGET, "Login", "class"),
        StoredSymbol(f"{TARGET}::__init__", "__init__", "method"),
        StoredSymbol(f"{TARGET}::check", "check", "method"),
        StoredSymbol(f"{HOME}::other", "other", "function"),
    )
    return StoredLinks(symbols, links, same_name=same_name)


def states(plan: ChangePlan) -> dict[str, str]:
    return {f.path: f.state for f in plan.files}


MOVE = {"to": "app/login.py", "keeps_old_name": False}
SPLIT = {**MOVE, "parts": ("Login",)}
C, K, L = "changes", "keeps_working", "look"


@pytest.mark.parametrize(
    ("links", "why", "by_kind"),
    [
        ([imports("u.py", "Login")], "imports_it_directly", (C, C, C, C)),
        ([calls("u.py::f")], "names_it", (C, C, C, C)),
        ([StoredLink("u.py::Sub", TARGET, "extends")], "names_it", (C, C, C, C)),
        ([calls("u.py::f", f"{TARGET}::__init__")], "names_it", (C, C, C, C)),
        ([imports("p/__init__.py", "Login")], "passes_it_on", (C, C, C, C)),
        ([imports("p/__init__.py", "*")], "passes_everything_on", (C, C, K, K)),
        ([calls("u.py::f", f"{TARGET}::check")], "member_only", (K, K, C, K)),
        ([imports("u.py", "*")], "imports_everything", (L, L, L, L)),
        ([imports("u.py")], "import_names_unknown", (L, L, L, L)),
        ([calls("u.py::f", origin="global_unique")], "guessed_call", (L, L, L, L)),
        ([StoredLink("doc.md", HOME, "documents")], "doc_link", (L, L, L, L)),
    ],
)
def test_what_a_tie_means_for_each_kind(links, why, by_kind) -> None:
    for (kind, given), state in zip(
        (("move", MOVE), ("split", SPLIT), ("remove", {}), ("rename", {"to": "SignIn"})), by_kind,
        strict=True,
    ):
        target = HOME if kind == "split" else TARGET
        (file,) = change_plan(target, kind, stored(*links), **given).files
        assert (file.why, file.state) == (why, state), kind


def test_each_question_says_which_answer_it_waits_for() -> None:
    def asks(target: str, kind: str, rows: StoredLinks, **given) -> tuple:
        plan = change_plan(target, kind, rows, **given)
        assert len(plan.asks) == len(plan.questions)
        return plan.asks

    rows = stored(imports("u.py", "Login"))
    assert asks(HOME, "split", rows) == ("parts", "destination", "old_name")
    assert asks(HOME, "split", rows, **{**SPLIT, "parts": ("Login", "gone")}) == ("parts",)
    assert asks("app/a.cs", "move", StoredLinks(), to="b.cs") == ("old_name",)
    method = f"{TARGET}::check"
    family = stored(StoredLink("b.py::Base::check", method, "dispatches_to"))
    assert asks(method, "remove", family) == ("family",)
    assert asks(method, "remove", family, whole_family=True) == ()


def test_a_file_that_imports_something_else_is_counted_and_not_listed() -> None:
    plan = change_plan(TARGET, "remove", stored(imports("u.py", "other")))
    assert plan.files == ()
    assert plan.counts["same_file_only"] == 1


def test_users_behind_a_chain_of_re_exports_keep_working_when_it_moves() -> None:
    links = [
        imports("a/__init__.py", "Login"),
        imports("b/__init__.py", "Login", into="a/__init__.py"),
        imports("a/__init__.py", "Login", into="b/__init__.py"),  # back again: a loop
        imports("user.py", "Login", into="b/__init__.py"),
        calls("user.py::f", TARGET, 7),
        imports("else.py", "Logout", into="b/__init__.py"),
    ]
    moved = change_plan(TARGET, "move", stored(*links), **MOVE)
    assert states(moved) == {"a/__init__.py": C, "b/__init__.py": K, "user.py": K}
    assert moved.in_state(K)[1].lines == (7,)
    assert set(states(change_plan(TARGET, "remove", stored(*links))).values()) == {C}


def test_an_import_without_known_names_is_never_dropped() -> None:
    behind = stored(imports("p/__init__.py", "Login"), imports("user.py", into="p/__init__.py"))
    assert states(change_plan(TARGET, "remove", behind)) == {"p/__init__.py": C, "user.py": L}
    through = stored(imports("p/__init__.py"), imports("user.py", "Login", into="p/__init__.py"))
    assert states(change_plan(TARGET, "remove", through)) == {"p/__init__.py": L, "user.py": C}


def test_a_file_that_goes_away_changes_an_importer_whatever_it_names() -> None:
    by_path = stored(imports("user.py"))
    assert states(change_plan(HOME, "remove", by_path)) == {"user.py": C}
    assert states(change_plan(TARGET, "remove", by_path)) == {"user.py": L}


def test_a_chain_of_re_exports_has_an_end_and_says_so() -> None:
    chain = [HOME, *(f"p{n}/__init__.py" for n in range(MAX_RE_EXPORTS + 5))]
    links = [
        imports(source, "Login", into=into) for into, source in pairwise(chain)
    ]
    short = change_plan(TARGET, "remove", stored(*links[:MAX_RE_EXPORTS]), text_hits={})
    assert (len(short.files), short.complete, short.conditions) == (MAX_RE_EXPORTS, True, ())
    long = change_plan(TARGET, "remove", stored(*links), text_hits={})
    assert len(long.files) == MAX_RE_EXPORTS + 1, "the next one is a user of the last followed"
    assert not long.complete
    assert "longer chain" in long.conditions[0]


def test_a_contract_with_very_many_methods_is_cut_and_says_so() -> None:
    method = "a/Api.java::Api::run"
    links = StoredLinks(
        (StoredSymbol("a/Api.java::Api", "Api", "interface"), StoredSymbol(method, "run", "method")),
        tuple(
            StoredLink(method, f"b/I{n}.java::I{n}::run", "dispatches_to")
            for n in range(MAX_FAMILY + 300)
        ),
    )
    plan = change_plan(method, "remove", links, whole_family=True)
    assert len(plan.files) == MAX_FAMILY
    assert "the rest is not listed" in plan.conditions[0]


@pytest.mark.parametrize(
    ("owner", "constructor", "state"),
    [
        ("A.swift::Widget", "init", C),
        ("A.ts::Widget", "constructor", C),
        ("A.java::Widget", "Widget#1(String)", C),
        ("A.cs::Widget`1", "Widget", C),
        ("a.hpp::Widget", "Widget", C),
        ("a.php::Widget", "__construct", C),
        ("a.rb::Widget", "initialize", C),
        ("a.py::Widget", "__init__", C),
        ("a.py::Widget", "init", K),
        ("a.py::Widget", "Widget", K),
    ],
)
def test_a_constructor_call_writes_the_class_name(owner, constructor, state) -> None:
    made = f"{owner}::{constructor}"
    links = StoredLinks(
        (StoredSymbol(owner, "Widget", "class"), StoredSymbol(made, constructor, "method")),
        (calls("user.x::f", made),),
    )
    plan = change_plan(owner, "rename", links, to="Gadget")
    assert states(plan) == {"user.x": state}


def test_the_old_name_staying_leaves_every_user_as_it_is() -> None:
    links = stored(imports("u.py", "Login"), StoredLink("doc.md", HOME, "documents"))
    plan = change_plan(TARGET, "move", links, to="app/login.py", keeps_old_name=True)
    assert states(plan) == {"u.py": K, "doc.md": L}
    assert plan.questions == ()


@pytest.mark.parametrize(
    ("kind", "target", "given", "asks"),
    [
        ("move", TARGET, {}, 2),
        ("move", TARGET, {"to": "app/login.py"}, 1),
        ("move", TARGET, {"keeps_old_name": False}, 1),
        ("split", HOME, MOVE, 1),
        ("split", HOME, {"parts": ("Login",)}, 2),
    ],
)
def test_nothing_is_said_to_change_while_a_question_is_open(kind, target, given, asks) -> None:
    plan = change_plan(target, kind, stored(imports("u.py", "Login")), **given)
    assert len(plan.questions) == asks
    assert states(plan) == {"u.py": L}
    assert not plan.complete


@pytest.mark.parametrize(
    ("home", "to", "state"),
    [
        ("pkg/auth/a.go", "pkg/auth/b.go", K),
        ("pkg/auth/a.go", "pkg/login/b.go", C),
        ("pkg/auth/a.go", "pkg/login/", C),
        ("pkg/auth/a.go", "pkg/auth/", K),
        ("src/auth/A.java", "src/auth/B.java", K),
        ("src/auth/a.py", "src/auth/b.py", C),
    ],
)
def test_a_move_inside_a_folder_needs_no_edit_where_a_folder_is_a_package(home, to, state) -> None:
    links = StoredLinks((StoredSymbol(f"{home}::Run", "Run", "function"),), (
        calls("x/user.go::f", f"{home}::Run"),
    ))  # fmt: skip
    plan = change_plan(f"{home}::Run", "move", links, to=to, keeps_old_name=False)
    assert states(plan) == {"x/user.go": state}


def test_a_member_that_moves_to_another_type_changes_its_callers() -> None:
    def moved(home: str, to: str) -> dict[str, str]:
        symbols = (
            StoredSymbol(f"{home}::A", "A", "class"), StoredSymbol(f"{home}::A::run", "run", "method"),
        )  # fmt: skip
        links = StoredLinks(symbols, (calls("pkg/U.java::U::f", f"{home}::A::run"),))
        plan = change_plan(f"{home}::A::run", "move", links, to=to, keeps_old_name=False)
        return states(plan)

    assert moved("pkg/A.java", "pkg/B.java") == {"pkg/U.java": C}
    assert moved("pkg/a.go", "pkg/b.go") == {"pkg/U.java": K}, "a Go method keeps its type"


def test_a_part_the_index_does_not_know_is_a_question() -> None:
    links = stored(imports("u.py", "Login"), imports("p/__init__.py", "Login"))
    for parts in (("Login", "Missing"), ("Missing",)):
        plan = change_plan(HOME, "split", links, **{**SPLIT, "parts": parts})
        assert set(states(plan).values()) == {L}
        assert len(plan.questions) == 1
        assert "Missing" in plan.questions[0]


def test_a_method_asks_whether_its_whole_family_changes() -> None:
    method, base, sibling = "a/Impl.java::Impl::run", "a/Api.java::Api::run", "a/Two.java::Two::run"
    links = StoredLinks(
        (StoredSymbol("a/Impl.java::Impl", "Impl", "class"), StoredSymbol(method, "run", "method")),
        (
            StoredLink(base, method, "dispatches_to"),
            StoredLink(base, sibling, "dispatches_to"),
            calls("a/Main.java::Main::go", base),
            calls("a/Direct.java::Direct::go", method),
        ),
    )
    family = {"a/Api.java": L, "a/Two.java": L, "a/Main.java": L, "a/Direct.java": C}
    asked = change_plan(method, "rename", links, to="start")
    assert states(asked) == family
    assert len(asked.questions) == 1

    whole = change_plan(method, "rename", links, to="start", whole_family=True)
    assert set(states(whole).values()) == {C}
    assert whole.questions == ()
    alone = change_plan(method, "rename", links, to="start", whole_family=False)
    assert states(alone) == {**family, "a/Main.java": K}


def test_overloads_and_generic_types_belong_to_one_name() -> None:
    java, sharp = "A.java::Api::get", "I.cs::IFoo"
    overloads = StoredLinks(
        (
            StoredSymbol("A.java::Api", "Api", "class"),
            StoredSymbol(f"{java}#1(String)", "get", "method"),
            StoredSymbol(f"{java}#1(Date)", "get", "method"),
            StoredSymbol("A.java::Api::getAll", "getAll", "method"),
        ),
        (
            calls("x/U.java::U::f", f"{java}#1(String)"),
            calls("x/V.java::V::f", f"{java}#1(Date)"),
            calls("x/W.java::W::f", "A.java::Api::getAll"),
        ),
    )
    assert set(states(change_plan(java, "remove", overloads))) == {"x/U.java", "x/V.java"}

    generic = StoredLinks(
        (StoredSymbol(f"{sharp}`1", "IFoo", "interface"),),
        (StoredLink("B.cs::B", f"{sharp}`1", "implements"),),
    )
    plan = change_plan(sharp, "remove", generic)
    assert states(plan) == {"B.cs": C}
    assert not change_plan(sharp, "remove", generic, text_hits={}).complete, "always at least"


def test_a_target_the_index_does_not_hold_is_not_found() -> None:
    for target, links in (
        (f"{HOME}::Gone", stored()),
        ("gone.py", StoredLinks(file_indexed=False)),
    ):
        plan = change_plan(target, "remove", links)
        assert (plan.status, plan.files) == ("not_found", ())


def test_a_merge_lists_copies_and_users_without_a_state() -> None:
    copy = "b.py::Login"
    links = StoredLinks((StoredSymbol(copy, "Login", "class"),), (calls("y.py::f", copy),))
    plan = change_plan(TARGET, "merge", stored(imports("x.py", "Login")), copies={copy: links})
    assert plan.status == "not_supported"
    assert plan.files == ()
    assert [(c.symbol, c.users) for c in plan.copies] == [(TARGET, ("x.py",)), (copy, ("y.py",))]

    lost = change_plan("gone.py::Login", "merge", StoredLinks(file_indexed=False), copies={copy: links})
    assert lost.status == "not_supported"
    assert [(c.found, c.users) for c in lost.copies] == [(False, ()), (True, ("y.py",))]
    unknown = change_plan(TARGET, "merge", stored(), copies={"b.py::Gone": links}).copies
    assert [c.found for c in unknown] == [True, False], "no users is not the same as unknown"


def test_live_text_adds_files_only_for_a_name_defined_once() -> None:
    hits = {
        "run.py": TextHit("code", (3,)),
        "conf.yml": TextHit("config", (9,)),
        "ci.yml": TextHit("path"),
        HOME: TextHit("code"),
    }
    once = change_plan(TARGET, "remove", stored(), text_hits=hits)
    assert states(once) == {"run.py": C, "conf.yml": L, "ci.yml": L}
    assert once.complete
    assert once.not_searched == ()
    shared = change_plan(TARGET, "remove", stored(same_name=1), text_hits=hits)
    assert states(shared) == {"ci.yml": L}
    assert not shared.complete
    assert change_plan(TARGET, "remove", stored()).not_searched


def test_how_sure_a_plan_speaks() -> None:
    assert change_plan(TARGET, "remove", stored()).confidence == "plain"
    assert change_plan(TARGET, "rename", stored(), to="SignIn").confidence == "probably"
    rust = StoredLinks((StoredSymbol("a.rs::run", "run", "function"),))
    assert change_plan("a.rs::run", "remove", rust).confidence == "probably"


def test_the_plan_as_data_is_json_with_its_counts() -> None:
    data = change_plan(TARGET, "remove", stored(imports("u.py", "Login"))).to_dict()
    assert json.loads(json.dumps(data))["counts"] == {
        "changes": 1, "keeps_working": 0, "look": 0, "same_file_only": 0,
    }  # fmt: skip


@pytest.mark.parametrize("case", CASES, ids=[f"{c['kind']}-{i}" for i, c in enumerate(CASES)])
def test_real_past_changes(case: dict) -> None:
    """Every file that had to change is named, and no other is said to."""
    links = StoredLinks(
        tuple(StoredSymbol(*row) for row in case["symbols"]),
        tuple(StoredLink(s, t, kind, tuple(names), (), o) for s, t, kind, names, o in case["links"]),
    )
    plan = change_plan(
        case["target"], case["kind"], links,
        to=case["to"], parts=case["parts"], keeps_old_name=False,
    )  # fmt: skip
    said = {f.path for f in plan.in_state(C)} - {case["to"]}
    assert said <= {*case["must"], *case["may"]}
    assert set(case["must"]) <= said | {f.path for f in plan.in_state(L)}
