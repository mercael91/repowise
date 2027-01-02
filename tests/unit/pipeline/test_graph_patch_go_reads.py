"""An update to a Go repo gives the graph a full build gives when the edited type is one the
caller never spells: only the types its calls pass through lead to it."""

from __future__ import annotations

import pytest

from tests.unit._graph_parity import PatchedRepo, parse_in_process

_HOLDER = "type Holder struct{}\n"
_BASE = {
    "go.mod": "module example.com/x\n\ngo 1.22\n",
    "kinds.go": (
        "package x\n\ntype Foo struct{}\n\nfunc (f *Foo) Run() {}\n\n"
        "type Bar struct{}\n\nfunc (b *Bar) Run() {}\n"
    ),
    **{f"pad{i}.go": f"package x\n\nfunc pad{i}() {{}}\n" for i in range(8)},
}

#: The declaration that changes from Foo to Bar, what leads to it, and the calls.
_CASES = {
    "named slice from a function": (
        "type Row []*Foo",
        f"{_HOLDER}\nfunc rows() Row {{ return nil }}",
        "\trows()[0].Run()",
    ),
    "named map, ranged": (
        "type Row map[string]*Foo",
        f"{_HOLDER}\nfunc rows() Row {{ return nil }}",
        "\tfor _, v := range rows() {\n\t\tv.Run()\n\t}",
    ),
    "function type": (
        "type Maker func() *Foo",
        "type Holder struct{ Make Maker }",
        "\th.Make().Run()",
    ),
    "function type given by a function": (
        "type Maker func() *Foo",
        f"{_HOLDER}\nfunc maker() Maker {{ return nil }}",
        "\tmaker()().Run()",
    ),
    "alias of a pointer": (
        "type Row = Foo",
        f"{_HOLDER}\nfunc rows() *Row {{ return nil }}",
        "\trows().Run()",
    ),
    "generic argument": (
        "type Box struct{ List[*Foo] }",
        f"{_HOLDER}\ntype List[T any] struct{{ item T }}\n\n"
        "func (l List[T]) First() T { return l.item }\n\nfunc box() Box { return Box{} }",
        "\tbox().First().Run()",
    ),
    "embedded in a result": (
        "type Box struct{ Foo }",
        f"{_HOLDER}\nfunc box() Box {{ return Box{{}} }}",
        "\tbox().Run()",
    ),
    "variable typed by a variable": (
        "var first = &Foo{}",
        f"{_HOLDER}\nvar second = first",
        "\tsecond.Run()",
    ),
    "variable by a chain": (
        "func make1() *Foo { return nil }",
        f"{_HOLDER}\nvar second = make1()",
        "\tsecond.Run()",
    ),
    "named channel": (
        "type Row chan *Foo",
        f"{_HOLDER}\nfunc rows() Row {{ return nil }}",
        "\tv := <-rows()\n\tv.Run()",
    ),
    "iterator type": (
        "type Row func(yield func(*Foo) bool)",
        f"{_HOLDER}\nfunc rows() Row {{ return nil }}",
        "\tfor v := range rows() {\n\t\tv.Run()\n\t}",
    ),
    "interface method result": (
        "type Src interface{ Next() *Foo }",
        "type Holder struct{ S Src }",
        "\th.S.Next().Run()",
    ),
}


def _run_of_use(repo: PatchedRepo) -> list[str]:
    return [v for u, v in repo.full[1] if u == "use.go::Use" and v.endswith("::Run")]


@pytest.mark.parametrize(("declared", "link", "calls"), _CASES.values(), ids=list(_CASES))
def test_an_edit_behind_the_calls_moves_them(
    declared: str, link: str, calls: str, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parse_in_process(monkeypatch)
    files = {
        **_BASE,
        "decl.go": f"package x\n\n{declared}\n",
        "link.go": f"package x\n\n{link}\n",
        "use.go": f"package x\n\nfunc Use(h *Holder) {{\n{calls}\n}}\n",
    }
    repo = PatchedRepo(tmp_path, files)
    assert _run_of_use(repo) == ["kinds.go::Foo::Run"]
    _plan, wrong, _moved = repo.update(
        {**files, "decl.go": files["decl.go"].replace("Foo", "Bar")}
    )
    assert wrong == []
    assert _run_of_use(repo) == ["kinds.go::Bar::Run"]


def test_a_file_that_makes_a_package_gives_its_calls_an_answer(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parse_in_process(monkeypatch)
    files = {
        **_BASE,
        "use.go": (
            'package x\n\nimport "example.com/x/sub"\n\nfunc Use() {\n\tsub.Make().Run()\n}\n'
        ),
    }
    repo = PatchedRepo(tmp_path, files)
    assert _run_of_use(repo) == []
    made = "package sub\n\ntype S struct{}\n\nfunc (S) Run() {}\n\nfunc Make() S { return S{} }\n"
    _plan, wrong, _moved = repo.update({**files, "sub/s.go": made})
    assert wrong == []
    assert _run_of_use(repo) == ["sub/s.go::S::Run"]


def test_a_file_that_joins_the_build_is_found(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    parse_in_process(monkeypatch)
    made = "package x\n\ntype S struct{}\n\nfunc (S) Run() {}\n\nfunc Make() S { return S{} }\n"
    files = {
        **_BASE,
        "make.go": f"//go:build ignore\n\n{made}",
        "use.go": "package x\n\nfunc Use() {\n\tMake().Run()\n}\n",
    }
    repo = PatchedRepo(tmp_path, files)
    assert _run_of_use(repo) == []
    _plan, wrong, _moved = repo.update({**files, "make.go": made})
    assert wrong == []
    assert _run_of_use(repo) == ["make.go::S::Run"]


def test_an_edit_to_one_systems_version_moves_its_calls_alone(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parse_in_process(monkeypatch)
    made = "package x\n\nfunc Make() *{} {{ return nil }}\n"
    files = {
        **_BASE,
        "make_linux.go": made.format("Foo"),
        "make_windows.go": made.format("Foo"),
        "use.go": "package x\n\nfunc Use() {\n\tMake().Run()\n}\n",
    }
    repo = PatchedRepo(tmp_path, files)
    assert _run_of_use(repo) == ["kinds.go::Foo::Run"]
    _plan, wrong, _moved = repo.update({**files, "make_windows.go": made.format("Bar")})
    assert wrong == []
    assert sorted(_run_of_use(repo)) == ["kinds.go::Bar::Run", "kinds.go::Foo::Run"]


def test_a_method_added_under_another_name_of_the_type_is_found(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parse_in_process(monkeypatch)
    files = {
        **_BASE,
        "s.go": "package x\n\ntype S struct{ Foo }\n\ntype A = S\n",
        "a.go": "package x\n",
        "use.go": "package x\n\nfunc Use(s S) {\n\ts.Run()\n}\n",
    }
    repo = PatchedRepo(tmp_path, files)
    assert _run_of_use(repo) == ["kinds.go::Foo::Run"]
    _plan, wrong, _moved = repo.update({**files, "a.go": "package x\n\nfunc (A) Run() {}\n"})
    assert wrong == []
    assert _run_of_use(repo) == ["a.go::A::Run"]


def test_a_type_that_turns_into_another_name_is_found(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parse_in_process(monkeypatch)
    files = {
        **_BASE,
        "s.go": "package x\n\ntype S struct{ Foo }\n",
        "a.go": "package x\n\ntype A S\n",
        "run.go": "package x\n\nfunc (A) Run() {}\n",
        "use.go": "package x\n\nfunc Use(s S) {\n\ts.Run()\n}\n",
    }
    repo = PatchedRepo(tmp_path, files)
    assert _run_of_use(repo) == ["kinds.go::Foo::Run"]
    _plan, wrong, _moved = repo.update({**files, "a.go": "package x\n\ntype A = S\n"})
    assert wrong == []
    assert _run_of_use(repo) == ["run.go::A::Run"]
