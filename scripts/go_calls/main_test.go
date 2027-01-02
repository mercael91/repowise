package main

import (
	"go/ast"
	"go/parser"
	"go/token"
	"go/types"
	"testing"

	"golang.org/x/tools/go/packages"
)

func compareSource(t *testing.T, source string) report {
	t.Helper()
	fset := token.NewFileSet()
	file, err := parser.ParseFile(fset, "sample.go", source, 0)
	if err != nil {
		t.Fatal(err)
	}
	info := &types.Info{Defs: map[*ast.Ident]types.Object{}, Uses: map[*ast.Ident]types.Object{}}
	if _, err := new(types.Config).Check("sample", fset, []*ast.File{file}, info); err != nil {
		t.Fatal(err)
	}
	return compare(&packages.Package{Fset: fset, Syntax: []*ast.File{file}, TypesInfo: info})
}

func TestPromotedCallAndIndirectExclusion(t *testing.T) {
	r := compareSource(t, `package sample
type A struct{}
func (a A) Do() {}
type B struct{ A }
func Run(b B) { b.Do(); f := b.Do; f() }
`)
	if len(r.Complete) != 1 || r.Complete[0].Line != 3 {
		t.Fatal(r.Complete)
	}
	if len(r.Edges) != 1 || r.Edges[0][0].Line != 5 || r.Edges[0][1].Line != 3 || r.Skipped != 1 {
		t.Fatal(r)
	}
}

func TestACallToAFunctionWithoutABodyCounts(t *testing.T) {
	r := compareSource(t, `package sample
func assembly()
func Run() { assembly() }
`)
	if len(r.Edges) != 1 || r.Edges[0][0].Line != 3 || r.Edges[0][1].Line != 2 || r.Skipped != 0 {
		t.Fatal(r)
	}
	if len(r.Complete) != 1 || r.Complete[0].Line != 3 {
		t.Fatal(r.Complete)
	}
}

func TestCgoIsKnownByItsGeneratedFiles(t *testing.T) {
	plain := packages.Package{GoFiles: []string{"a.go"}, CompiledGoFiles: []string{"a.go"}}
	native := packages.Package{
		GoFiles:         []string{"a.go", "native.go"},
		CompiledGoFiles: []string{"_cgo_gotypes.go", "a.go", "native.cgo1.go"},
	}
	if usesCgo(&plain) || !usesCgo(&native) {
		t.Fatal(usesCgo(&plain), usesCgo(&native))
	}
}
