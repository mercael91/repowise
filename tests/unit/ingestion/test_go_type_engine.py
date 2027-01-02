"""Go calls answered from types. ``answers.json`` beside the fixture is what go/types says
of every call in it; a case below marks the calls it asks about as ``«n»name``."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import pytest

from repowise.core.ingestion.call_resolver import CallResolver
from repowise.core.ingestion.graph import GraphBuilder
from repowise.core.ingestion.models import FileInfo
from repowise.core.ingestion.parser import ASTParser

_FIXTURE = Path(__file__).parents[2] / "fixtures" / "go_types"
_MARK = re.compile("«(\\w+)»")
#: The method of an interface without a name is no symbol.
_SILENT = {("a/a.go:108", "Zap a/a.go:107")}
_MOD = "module example.com/m\n\ngo 1.24\n"


def _build(root: Path, files: dict[str, bytes]) -> GraphBuilder:
    builder = GraphBuilder(root)
    for path, plain in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(plain)
        if not path.endswith(".go"):
            continue
        info = FileInfo(
            path=path,
            abs_path=str(root / path),
            language="go",
            size_bytes=len(plain),
            git_hash="",
            last_modified=datetime.now(),
            is_test=path.endswith("_test.go"),
            is_config=False,
            is_api_contract=False,
            is_entry_point=False,
        )
        builder.add_file(ASTParser().parse_file(info, plain))
    builder.build()
    return builder


def _ask(root: Path, files: dict[str, str]) -> dict[str, str]:
    """What each mark runs, as ``file:Type.method``; ``?`` where nobody can say."""
    parsed = _build(root, {p: _MARK.sub("", t).encode() for p, t in files.items()})._parsed_files
    resolver = CallResolver(parsed, {path: set() for path in parsed}, repo_path=str(root))
    found: dict[str, str] = {}
    for path, text in files.items():
        for mark in _MARK.finditer(text):
            at = len(_MARK.sub("", text[: mark.start()]).encode())
            answer = resolver._engine_for(path).answers(path)[at]
            names = (s.replace(".go::", ":").replace("::", ".") for s in answer.symbols)
            found[mark[1]] = " ".join(sorted(names)) or ("?" if answer.unknown else "outside")
    return found


@pytest.fixture
def ask(tmp_path: Path):
    return lambda text, files=None: _ask(
        tmp_path, {"go.mod": _MOD, "m.go": f"package m\n{text}", **(files or {})}
    )


def test_a_module_as_go_types_reads_it(tmp_path: Path) -> None:
    files = {
        path.relative_to(_FIXTURE).as_posix(): path.read_bytes()
        for path in sorted(_FIXTURE.rglob("*"))
        if path.name == "go.mod" or path.suffix == ".go"
    }
    parsed = _build(tmp_path, files)._parsed_files
    starts = {s.id: f"{p}:{s.start_line}" for p, f in parsed.items() for s in f.symbols}
    resolver = CallResolver(parsed, {path: set() for path in parsed}, repo_path=str(tmp_path))
    got: dict[str, list[str]] = defaultdict(list)
    for path in parsed:
        for at, answer in sorted(resolver._engine_for(path).answers(path).items()):
            line = files[path].count(b"\n", 0, at) + 1
            name = re.match(rb"\w+", files[path][at:])
            # go/types read the build for Linux.
            linux = sorted(starts[s] for s in answer.symbols if "_windows.go" not in s)
            hits = " ".join(linux) or "-"
            got[f"{path}:{line}"].append(f"{name[0].decode() if name else ''} {hits}")
    want = json.loads((_FIXTURE / "answers.json").read_text(encoding="utf-8"))
    assert {
        (line, answer)
        for line, answers in want.items()
        for answer in answers
        if answer not in got[line]
    } == _SILENT


_THING = "type T struct{}\n\nfunc (t *T) Run() *T { return t }\n"


def test_a_value_nobody_can_type_stays_open(ask) -> None:
    assert ask(
        f"""
import (
	"reflect"
	"github.com/other/lru"
)
{_THING}
func m(v any, c *lru.Cache[string, *T], f any) {{
	v.(interface{{ Run() *T }}).«a»Run()
	got, _ := c.Get("x")
	got.«b»Run()
	reflect.ValueOf(f).Interface().(interface{{ Run() }}).«c»Run()
	nowhere.«d»Run()
	c.«e»Get("x")
}}
"""
    ) == {"a": "?", "b": "?", "c": "?", "d": "?", "e": "outside"}


def test_a_name_two_files_of_one_build_declare_is_nobody_s(ask) -> None:
    twice = "package m\n\ntype D struct{}\n\nfunc (D) Go() {}\n\nfunc twice() {}\n"
    assert ask(
        "func m(d D) {\n\td.«a»Go()\n\t«b»twice()\n}\n",
        files={"one.go": twice, "two.go": twice},
    ) == {"a": "?", "b": "?"}


def test_a_file_reaches_the_variant_it_is_built_with(ask) -> None:
    variant = "package m\n\ntype D struct{}\n\nfunc (d D) Go() D { return d }\n"
    caller = "package m\n\nfunc use_X(d D) {\n\td.«X»Go().«X2»Go()\n}\n"
    found = ask(
        "",
        files={
            "d_linux.go": variant,
            "d_windows.go": variant,
            "use_linux.go": caller.replace("X", "l"),
            "use_windows.go": caller.replace("X", "w"),
        },
    )
    assert found == {
        "l": "d_linux:D.Go",
        "l2": "d_linux:D.Go",
        "w": "d_windows:D.Go",
        "w2": "d_windows:D.Go",
    }


def test_a_local_that_holds_a_function_calls_it_unless_it_changes(ask) -> None:
    assert ask(
        f"""{_THING}
func plain() {{}}
func other() {{}}
func m(t *T) {{
	run := t.Run
	«a»run().«b»Run()
	f := plain
	«c»f()
	g := plain
	g = other
	«d»g()
}}
"""
    ) == {"a": "m:T.Run", "b": "m:T.Run", "c": "m:plain", "d": "outside"}


def test_the_innermost_declaration_of_a_name_counts(ask) -> None:
    assert ask(
        f"""{_THING}
type U struct{{}}

func (U) Run() {{}}
func run() {{}}
func m(t *T) {{
	if t := (U{{}}); true {{
		t.«a»Run()
	}}
	t.«b»Run()
	type T = U
	var v T
	v.«c»Run()
	run := func() {{}}
	«d»run()
}}
"""
    ) == {"a": "m:U.Run", "b": "m:T.Run", "c": "m:U.Run", "d": "outside"}


def test_an_outside_test_package_is_another_package(ask) -> None:
    assert ask(
        "func help() {}\n\nfunc Open() {}\n",
        files={
            "in_test.go": "package m\n\nfunc a() {\n\t«a»help()\n}\n",
            "out_test.go": (
                'package m_test\n\nimport "example.com/m"\n\n'
                "func b() {\n\t«b»help()\n\tm.«c»Open()\n}\n"
            ),
        },
    ) == {"a": "m:help", "b": "?", "c": "m:Open"}


def test_a_method_embedded_on_two_ways_is_nobody_s_but_an_interface_s(ask) -> None:
    assert ask(
        f"""{_THING}
type L struct{{ T }}
type R struct{{ T }}
type Both struct{{ L; R }}
type Closer interface{{ Close() }}
type RC interface{{ Closer }}
type WC interface{{ Closer }}
type RWC interface{{ RC; WC }}
func m(b Both, c RWC) {{
	b.«a»Run()
	c.«b»Close()
}}
"""
    ) == {"a": "?", "b": "m:Closer.Close"}


def test_a_method_call_is_recorded_whatever_it_is_called_on(tmp_path: Path) -> None:
    """Also where the value has no name, or the method the name of a built-in function."""
    source = (
        "package m\n\ntype T struct{}\n\nfunc (t *T) Run() {}\n\nfunc (t T) Get() {}\n\n"
        "func (t *T) delete() {}\n\nfunc asserted(v any) { v.(*T).Run() }\n\n"
        "func bracketed() { (&T{}).Run() }\n\nfunc written() { T{}.Get() }\n\n"
        "func named(t *T, m map[int]int) { t.delete(); delete(m, 1) }\n"
    )
    graph = _build(tmp_path, {"go.mod": _MOD.encode(), "m.go": source.encode()}).graph()
    calls = {(u, v) for u, v, d in graph.edges(data=True) if d["edge_type"] == "calls"}
    assert calls == {
        ("m.go::asserted", "m.go::T::Run"),
        ("m.go::bracketed", "m.go::T::Run"),
        ("m.go::written", "m.go::T::Get"),
        ("m.go::named", "m.go::T::delete"),
    }


def test_the_methods_of_an_interface_within_one_are_not_deeper(ask) -> None:
    source = f"""{_THING}
type K interface{{ Run() *T }}
type J interface{{ K }}
type I interface{{ J }}
type DI I
type B struct{{ T }}
type S struct {{ I; B }}
type DS struct {{ DI; B }}
func m(s S, d DS) {{
	s.«a»Run()
	d.«b»Run()
}}
"""
    assert ask(source) == {"a": "m:K.Run", "b": "m:K.Run"}


def test_a_local_that_holds_one_generic_function_and_then_another(ask) -> None:
    assert ask(
        """
func one[A any](a A) {}
func other[A any](a A) {}
func pair[A, B any](a A, b B) {}
func pair2[A, B any](a A, b B) {}
func m() {
	f := one[int]
	f = other[int]
	«a»f(1)
	g := pair[int, string]
	g = pair2[int, string]
	«b»g(1, "")
	h := one[int]
	«c»h(1)
}
"""
    ) == {"a": "outside", "b": "outside", "c": "m:one"}


def test_a_list_handed_over_whole_says_what_it_holds(ask) -> None:
    assert ask(
        f"""{_THING}
type S []*T

func (S) Run() {{}}
func first[A any](xs ...A) A {{ return xs[0] }}
func m(s S) {{
	first(s...).«a»Run()
	first(s).«b»Run()
}}
"""
    ) == {"a": "m:T.Run", "b": "m:S.Run"}


def test_a_generic_type_of_another_module_holds_a_type_of_the_repo(ask) -> None:
    assert ask(
        f"""
import (
	"database/sql"
	"iter"
	"sync/atomic"
	"github.com/other/box"
)
{_THING}
type P struct{{ atomic.Pointer[T] }}
type Q struct{{ box.Box[*T] }}
func m(p *P, q Q, n sql.Null[*T], b box.Box[*T], all iter.Seq2[int, *T]) {{
	p.«z»Load().«a»Run()
	n.V.«b»Run()
	b.Item.«c»Run()
	q.Get().«d»Run()
	q.Item.«e»Run()
	for _, t := range all {{
		t.«f»Run()
	}}
}}
"""
    ) == {
        "z": "outside",
        "a": "m:T.Run",
        "b": "m:T.Run",
        "c": "?",
        "d": "?",
        "e": "?",
        "f": "m:T.Run",
    }


def test_a_file_no_build_holds_does_not_say_what_the_package_is(ask) -> None:
    tool = "//go:build ignore\n\npackage gen\n\nfunc Open() {}\n\nfunc a() {\n\t«a»Open()\n}\n"
    assert ask(
        'import "example.com/m/lib"\n\nfunc m() {\n\tlib.«b»Open()\n}\n',
        files={
            "lib/a_gen.go": tool,
            "lib/b_tool.go": tool.replace("package gen", "package lib").replace("«a»", "«c»"),
            "lib/lib.go": "package lib\n\nfunc Open() {}\n",
        },
    ) == {"a": "lib/a_gen:Open", "b": "lib/lib:Open", "c": "lib/b_tool:Open"}


_RUNS = "func (A) Run() {}\n\nfunc (B) Run() {}\n"
_AB = "type A struct{}\n\ntype B struct{}\n\n"


def test_a_value_has_the_type_it_gets_in_each_build(ask) -> None:
    """The type a value has on one system says nothing of its methods on another."""
    got = ask(
        "func use() { Make().«run»Run() }\n",
        {
            "x_linux.go": f"package m\n\n{_AB}func Make() A {{ return A{{}} }}\n\n{_RUNS}",
            "x_windows.go": f"package m\n\n{_AB}func Make() B {{ return B{{}} }}\n\n{_RUNS}",
        },
    )
    assert got == {"run": "x_linux:A.Run x_windows:B.Run"}


def test_a_method_one_system_declares_hides_none_of_another(ask) -> None:
    got = ask(
        "type B struct{}\n\nfunc (B) Run() {}\n\ntype S struct{ B }\n\n"
        "func use(s S) { s.«any»Run() }\n",
        {
            "x_linux.go": "package m\n\nfunc (S) Run() {}\n\nfunc on(s S) { s.«linux»Run() }\n",
            "use_windows.go": "package m\n\nfunc win(s S) { s.«windows»Run() }\n",
        },
    )
    assert got == {"any": "m:B.Run x_linux:S.Run", "linux": "x_linux:S.Run", "windows": "m:B.Run"}


def test_a_tag_that_would_declare_a_name_twice_is_not_set(ask) -> None:
    got = ask(
        "func any() { «any»F() }\n",
        {
            "a.go": "//go:build sqlite\n\npackage m\n\nfunc F() {}\n",
            "b.go": "//go:build pgx\n\npackage m\n\nfunc F() {}\n",
            "u.go": "//go:build sqlite\n\npackage m\n\nfunc use() { «sqlite»F() }\n",
        },
    )
    assert got == {"any": "a:F b:F", "sqlite": "a:F"}


def test_what_two_choices_make_together_is_followed(ask) -> None:
    got = ask(
        "func use() { Open().«run»Run() }\n",
        {
            "a.go": "//go:build sqlite\n\npackage m\n\ntype A struct{}\n\nfunc Open() A { return A{} }\n",
            "b.go": "//go:build !sqlite\n\npackage m\n\ntype B struct{}\n\nfunc Open() B { return B{} }\n",
            "a_linux.go": "//go:build sqlite\n\npackage m\n\nfunc (A) Run() {}\n",
            "b_linux.go": "//go:build !sqlite\n\npackage m\n\nfunc (B) Run() {}\n",
            "b_windows.go": "//go:build !sqlite\n\npackage m\n\nfunc (B) Run() {}\n",
        },
    )
    assert got == {"run": "a_linux:A.Run b_linux:B.Run b_windows:B.Run"}


def test_a_method_written_on_another_name_of_its_type(ask) -> None:
    got = ask(
        "type B struct{}\n\nfunc (B) Run() {}\n\ntype T struct{ B }\n\ntype A = *T\n\n"
        "func (a A) Run() { a.«self»Other() }\n\nfunc (*T) Other() {}\n\n"
        "func use(t *T, a A) { t.«t»Run(); a.«a»Run() }\n"
    )
    assert got == {"self": "m:T.Other", "t": "m:A.Run", "a": "m:A.Run"}


def test_two_modules_of_one_name_mean_themselves(ask) -> None:
    use = 'package u\n\nimport "example.com/x/p"\n\nfunc U() { p.«'
    declared = "package p\n\nfunc F() {}\n"
    got = ask(
        "",
        {
            "one/go.mod": "module example.com/x\n",
            "one/p/p.go": declared,
            "one/u/u.go": use + "one»F() }\n",
            "two/go.mod": "module example.com/x\n",
            "two/p/p.go": declared,
            "two/u/u.go": use + "two»F() }\n",
            "u/u.go": use + "neither»F() }\n",
        },
    )
    assert got == {"one": "one/p/p:F", "two": "two/p/p:F", "neither": "?"}


def test_constraints_with_too_many_tags_to_try_lose_no_version(ask) -> None:
    tags = " && ".join(f"t{n}" for n in range(12))
    got = ask(
        "func use() { «f»F() }\n",
        {
            "a.go": f"//go:build {tags}\n\npackage m\n\nfunc F() {{}}\n",
            "b.go": "//go:build other\n\npackage m\n\nfunc F() {}\n",
        },
    )
    assert got == {"f": "a:F b:F"}


def test_a_build_that_one_body_shows_to_be_none_is_none_for_all(ask) -> None:
    """Whether the body that shows it stands before or after the others."""
    use, other = "func use(s S) { s.R().«r»R() }\n", "func other() { F() }\n"
    types = "type B struct{}\n\nfunc (B) R() B { return B{} }\n\ntype T struct{ B }\n\ntype S struct{ B }\n\n"
    files = {
        "a.go": "//go:build a\n\npackage m\n\nfunc F() {}\n\nfunc (S) R() T { return T{} }\n",
        "b.go": "//go:build b\n\npackage m\n\nfunc F() {}\n\nfunc (T) R() B { return B{} }\n",
    }
    assert ask(types + use + other, files) == ask(types + other + use, files) == {"r": "m:B.R"}


def test_versions_under_many_tags_are_all_reached(ask) -> None:
    files = {
        f"v{n}.go": f"//go:build t{n}\n\npackage m\n\nfunc F() {{}}\n" for n in range(8)
    }
    got = ask("func use() { «f»F() }\n", files)
    assert got == {"f": " ".join(f"v{n}:F" for n in range(8))}


def test_a_file_that_repeats_what_every_build_has_is_in_none(ask) -> None:
    got = ask(
        "func use() { X(); «f»F() }\n",
        {
            "x.go": "package m\n\nfunc X() {}\n",
            "a.go": "//go:build a\n\npackage m\n\nfunc X() {}\n\nfunc F() {}\n",
            "b.go": "//go:build !a\n\npackage m\n\nfunc F() {}\n",
        },
    )
    assert got == {"f": "b:F"}
