"""What the parser stores for the type engine from a Go file."""

from __future__ import annotations

from datetime import datetime

import pytest

from repowise.core.ingestion.models import FileInfo, ParsedFile
from repowise.core.ingestion.parser import ASTParser
from repowise.core.ingestion.type_engine.facts import (
    REST,
    UNREAD,
    Body,
    Member,
    TypeDecl,
    digest,
    unpack_bodies,
    unpack_header,
)


def _parse(text: str) -> ParsedFile:
    info = FileInfo(
        path="a/a.go",
        abs_path="a/a.go",
        language="go",
        size_bytes=len(text),
        git_hash="",
        last_modified=datetime.now(),
        is_test=False,
        is_config=False,
        is_api_contract=False,
        is_entry_point=False,
    )
    return ASTParser().parse_file(info, text.encode())


def _types(text: str) -> dict[tuple[str, str], TypeDecl]:
    flow = _parse("package a\n" + text).flow
    assert flow is not None
    return {(t.name, t.kind): t for t in unpack_header(flow).types}


def _package(text: str) -> dict[str, Member]:
    return {m.name: m for m in _types(text)["", "package"].members}


def _bodies(text: str) -> tuple[Body, ...]:
    flow = _parse("package a\n" + text).flow
    assert flow is not None
    return unpack_bodies(flow)


def _n(name: str, *args: object, package: str | None = None) -> tuple:
    return ("n", name, args, _n(package) if package else None)


FORMS = """package a

import (
	"fmt"
	sub "ex.com/a/sub"
)

var first, second = fmt.Sprint(one()), func() int { return two() }

func (s *Shop) Run(ctx sub.Ctx, in chan *Shop) (out *Shop, err error) {
	s.load().next()
	if v, ok := s.by[key()]; ok {
		v.print()
	} else if w := s.last(); w != nil {
		w.print()
	}
	for i := start(); i < end(); i = step(i) {
	}
	for _, k := range s.kids() {
		k.print()
	}
	for running() {
	}
	switch tag := s.tag(); tag.kind() {
	case one():
		tag.show()
	default:
		other()
	}
	switch t := s.any().(type) {
	case *Shop:
		t.print()
	case nil:
		none()
	}
	select {
	case m := <-in:
		m.print()
	case in <- s.copy():
		sent()
	}
	go func(x int) { inner(x) }(1)
	defer s.close()
again:
	s.items[index()](1)
	cast[int](4).show()
	(*Shop)(nil).print()
	list := []*Shop{{f: made()}, build(s.kid)}
	table := map[string]func(){"a": s.close, key(): helper}
	list[0].print()
	var z = 1 + two() + (three() << 4)
	use(s.close, -four(), !five(), list[low():high()], more()...)
	out, err = s.pair()
	return s.last(), fmt.Errorf("x")
}
"""


def test_every_call_the_parser_records_has_a_site() -> None:
    parsed = _parse(FORMS)
    assert parsed.flow is not None
    sites = {start for body in unpack_bodies(parsed.flow) for start, _ in body.sites}
    assert len(parsed.calls) > 30
    assert [c.target_name for c in parsed.calls if c.start_byte not in sites] == []


def test_declarations_carry_their_symbols() -> None:
    parsed = _parse(
        "package a\n"
        "type (\n S struct{ x int }\n I interface{ Get() int }\n F func()\n A = S\n)\n"
        "const (\n One = iota\n Two\n)\n"
        "var v, w int\n"
        "func f() {}\n"
        "func (s *S) m() {}\n"
    )
    assert parsed.flow is not None
    held = [d for t in unpack_header(parsed.flow).types for d in (t, *t.members)]
    assert {d.symbol_id for d in held} - {None} == {s.id for s in parsed.symbols}


def test_a_package_holds_what_stands_outside_its_types() -> None:
    package = _types(
        "func f(a, b int, rest ...string) (n int, err error) { return }\nvar v T = g()\nconst c = 1"
    )["", "package"]
    f, v, c = package.members
    assert [(p.name, p.type, p.mode) for p in f.params] == [
        ("a", _n("int"), None),
        ("b", _n("int"), None),
        ("rest", _n("string"), REST),
    ]
    assert f.ret == ("tup", (_n("int"), _n("error")), ())
    assert (v.ret, v.value) == (_n("T"), None)
    assert (c.ret, c.value) == (None, ("lit", _n("int")))


def test_the_package_says_which_builds_its_file_is_in() -> None:
    flow = _parse("// A comment\n\n//go:build linux && !cgo\n\npackage a_test\n").flow
    assert flow is not None
    assert unpack_header(flow).types[0].mods == ("a_test", "//go:build linux && !cgo")


def test_methods_stand_apart_from_their_type_by_its_number_of_parameters() -> None:
    types = _types(
        "type Box[T any, U fmt.Stringer] struct { *Base[T]; item U }\n"
        "func (b *Box[K, _]) Get(k K) *Box[K, int] { return nil }\n"
    )
    box, methods = types["Box", "struct"], types["Box", "part"]
    assert box.tparams == methods.tparams == ("$0", "$1")
    assert [tuple(b)[:2] for b in box.bounds] == [
        ("$0", _n("any")),
        ("$1", _n("Stringer", package="fmt")),
    ]
    assert [(m.name, m.ret, m.mods) for m in box.members] == [
        ("Base", _n("Base", _n("$0")), ("embedded",)),
        ("item", _n("$1"), ()),
    ]
    (get,) = methods.members
    assert (get.params[0].type, get.ret) == (_n("$0"), _n("Box", _n("$0"), _n("int")))


def test_a_function_names_its_own_type_parameters_by_place() -> None:
    made = _package("func Map[T, R any](xs []T, f func(T) R) map[string]chan R { return nil }")["Map"]
    assert made.tparams == ("$f0", "$f1")
    assert [p.type for p in made.params] == [
        ("arr", _n("$f0")),
        ("fn", (_n("$f0"),), _n("$f1")),
    ]
    assert made.ret == ("map", _n("string"), ("chan", _n("$f1")))


def test_a_type_says_what_it_is_made_of() -> None:
    types = _types(
        "type D []*T\ntype S = pkg.T\ntype I interface{ Other; Num | int; Run() T }\n"
        "type P struct{ anon struct{ a, b T }; deep struct{ T }; any interface{}; one interface{ F() } }"
    )
    assert types["D", "defined"].target == ("arr", _n("T"))
    assert types["S", "same"].target == _n("T", package="pkg")
    assert types["I", "interface"].bases == (_n("Other"),)
    assert [m.name for m in types["I", "interface"].members] == ["Run"]
    assert {m.name: m.ret for m in types["P", "struct"].members} == {
        "anon": ("struct", (("a", _n("T")), ("b", _n("T")))),
        "deep": UNREAD,
        "any": _n("any"),
        "one": ("iface",),
    }


def test_a_type_of_a_body_has_a_name_of_its_own() -> None:
    text = (
        "func f() { type T struct{ t *T }; T{}.t.run() }\n"
        "func g() { T{}.run(); { type T int }; var T Shop; T.run() }"
    )
    assert ("f/T#0", "struct") in _types(text)
    assert _types(text)["f/T#0", "struct"].members[0].ret == _n("f/T#0")
    first, second = _bodies(text)
    assert first.root[3][1][0][1][0][1][1][1] == ("made", _n("f/T#0"), ("seq", ()))
    called = [statement[1][0][1] for statement in second.root[3][1] if statement[0] == "seq"]
    # Outside its block the package's ``T`` is meant, and behind ``var T`` the variable.
    assert called[0] == ("sel", ("made", _n("T"), ("seq", ())), "run")
    assert called[-1] == ("sel", ("id", "T"), "run")


def test_an_embedded_type_of_a_body_is_a_field_of_its_written_name() -> None:
    types = _types("func f() { type T struct{}; type S struct{ T; *a.B; C[T] }; run() }")
    assert [(m.name, m.ret) for m in types["f/S#1", "struct"].members] == [
        ("T", _n("f/T#0")),
        ("B", _n("B", package="a")),
        ("C", _n("C", _n("f/T#0"))),
    ]


def test_a_constant_hides_a_type_also_where_it_repeats_a_value() -> None:
    (body,) = _bodies("func f() { type T int; { const ( A = iota; T ); use(T) } }")
    (block,) = body.root[3][1]
    assert block[1][-1][1][0][3] == (("id", "T"),)


def test_a_variable_may_have_the_name_of_a_constant_of_the_language() -> None:
    (body,) = _bodies("func f(iota T) { iota.run(); use(true) }")
    first, second = (statement[1][0] for statement in body.root[3][1])
    assert first[1] == ("sel", ("id", "iota"), "run")
    assert second[3] == (("lit", _n("bool")),)


def test_a_case_of_nil_names_no_type() -> None:
    (body,) = _bodies("func f(v any) { switch x := v.(type) { case nil: use(x); case T: use(x) } }")
    (switch,) = body.root[3][1][0][1]
    assert [types for types, _ in switch[3]] == [(None,), (_n("T"),)]


def test_a_blank_parameter_of_a_receiver_still_counts() -> None:
    (run,) = _types("func (p P[_, _0]) run() _0 { panic(0) }")["P", "part"].members
    assert run.ret == _n("$1")


def test_a_variable_without_a_type_keeps_the_shape_of_its_value() -> None:
    package = _package("var one, two = pair()\nvar t = []struct{ n int }{{n: deep()}}")
    call = ("call", ("id", "pair"), (), (), None)
    assert package["one"].value == ("part", call, 0, 2)
    assert package["two"].value == ("part", call, 1, 2)
    assert package["t"].value == ("made", ("arr", ("struct", (("n", _n("int")),))), None)


def test_a_constant_without_a_value_repeats_the_one_before() -> None:
    package = _package("const (\n A Level = iota\n B\n C = 2.5\n D\n)")
    assert [(m.ret, m.value) for m in package.values()] == [
        (_n("Level"), None),
        (_n("Level"), None),
        (None, ("lit", _n("float64"))),
        (None, ("lit", _n("float64"))),
    ]


def test_a_body_says_which_locals_may_hold_another_function() -> None:
    (body,) = _bodies(
        "func f(a, b T) { g := a.run; h := a.run; k := a.run; g(); h(); k(); g = b.run; take(&h) }"
    )
    assert body.root[:3] == ("body", (), ("g", "h"))


@pytest.mark.parametrize("again", ["(g) = b.run", "((g)) = b.run", "g, x := b.run, 1", "take(&(g))"])
def test_a_local_is_assigned_again_however_that_is_written(again: str) -> None:
    (body,) = _bodies(f"func f(a, b T) {{ g := a.run; h := func() {{ g() }}; {again}; h() }}")
    assert body.root[2] == ("g",)


def test_a_variable_of_an_inner_block_is_another_one() -> None:
    (body,) = _bodies("func f(a, b T) { g := a.run; { g, x := b.run, 1; g(); use(x) }; g() }")
    assert body.root[2] == ()


def test_a_body_that_calls_nothing_is_not_kept() -> None:
    assert _bodies("func f(a int) int { b := a + 1; return b }") == ()


def test_moving_a_body_changes_its_sites_alone() -> None:
    before, after = _parse(FORMS).flow, _parse(FORMS.replace("\nimport", "\n\n// moved\nimport")).flow
    assert before is not None and after is not None
    old, new = unpack_bodies(before), unpack_bodies(after)
    assert [digest(b.root) for b in old] == [digest(b.root) for b in new]
    assert old[-1].sites != new[-1].sites


def test_long_and_deep_code_keeps_its_facts() -> None:
    chain = " + ".join(f'part("{n}")' for n in range(3000))
    nested = "f(" * 900 + ")" * 900
    long, _deep, last = _bodies(
        f"var s = {chain}\nfunc deep() {{ {nested} }}\nfunc last() {{ done() }}"
    )
    assert len(long.sites) == 3000
    assert len(last.sites) == 1


@pytest.mark.parametrize(
    "text",
    ["func (", "type T struct { a", "func () f() {}", "var x = ", "import (", "func f() { x. }"],
)
def test_broken_code_keeps_its_facts(text: str) -> None:
    assert _parse("package a\n" + text).flow is not None
