package a

import (
	"errors"
	"fmt"
	"slices"
	"sync"
	"sync/atomic"

	"example.com/types/b/v2"
	. "example.com/types/dots"
	g "example.com/types/gen"
)

type thing struct {
	*bee.Base
	lvl  bee.Level
	run  bee.Runner
	cb   func(int) *thing
	kids []*thing
	by   map[string]map[int]*thing
	ch   chan *thing
	at   atomic.Pointer[thing]
	anon struct{ deep *thing }
	mu   sync.Mutex
}

func (t *thing) self() *thing         { return t }
func (t *thing) two() (*thing, error) { return t, nil }
func (t thing) Hello() string         { return t.Base.Hello().Hello().Name }
func helper() *thing                  { return &thing{} }

type other struct{ thing }
type amb1 struct{}
type amb2 struct{}

func (amb1) X()    {}
func (amb2) X()    {}
func (amb2) Only() {}

type amb struct {
	amb1
	amb2
}
type byLvl []thing

func (b byLvl) Len() int { return len(b) }

var pkg = helper().self()
var x1, x2 = helper().two()
var lazily = sync.OnceValue(helper)
var table = []struct {
	n string
	f func() *thing
}{{"a", helper}, {n: "b", f: func() *thing { return helper().self() }}}

func (t *thing) body(helper bee.Level, in <-chan bee.Base) (res *bee.Inner, err error) {
	helper.String()
	helper.Next().Next().String()
	t.self().Hello()
	t.Own().Next()
	t.Base.Inner.Hello()
	t.lvl.String()
	res.Hello()
	t.run.Run()
	if in, err := t.run.Run(); err != nil {
		in.Hello()
		err.Error()
	} else if k, ok := t.by["a"][1]; ok {
		k.self()
	}
	for i, k := range t.kids {
		k.self()
		_ = i
		t.kids[i].cb(1).self()
	}
	for _, m := range t.by {
		for k := range m {
			m[k].self()
		}
	}
	for b := range in {
		b.Own()
	}
	(<-t.ch).self()
	v, ok := <-t.ch
	_ = ok
	v.self()
	select {
	case w := <-t.ch:
		w.self()
	case t.ch <- pkg.self():
	}
	t.anon.deep.self()
	t.at.Load().self()
	t.mu.Lock()
	t.cb(2).self()
	self := t.self
	self().self()
	go func(t bee.Level) { t.Next(); self().Hello() }(bee.High)
	defer t.self().self()
	switch y := any(t).(type) {
	case *thing:
		y.self()
	case bee.Level, *bee.Inner:
		_ = y
	case interface{ Zap() }:
		y.Zap()
	case bee.Both:
		y.Run()
		y.Stop().Next()
	}
	switch l := t.Own(); l.Next() {
	case bee.High.Next():
		l.String()
	}
	any(t).(*thing).self()
	if z, ok := any(t).(bee.Runner); ok {
		z.Run()
	}
	a, err := t.two()
	a.self()
	_, a = bee.New(), a.self()
	bee.New().Own()
	bee.Level(3).Next()
	(*thing)(nil).self()
	bee.High.String()
	bee.Default.Hello()
	bee.Table["x"].Own()
	bee.Fn().Own()
	bee.Hook(nil).Fire().Hello()
	bee.List{}.First().Hello()
	bee.Old{}.Own()
	lv, in2 := bee.Pair()
	lv.Next()
	in2.Hello()
	bee.Many(bee.Base{}, bee.Base{})[0].Own()
	(*thing).self(t).self()
	thing.Hello(*t)
	x1.self()
	x2.Error()
	lazily().self()
	table[0].f().self()
	MakeDot().Poke()
	Dot{}.Poke()
	plat().self()
	other{}.Hello()
	amb{}.Only()
	o := &other{}
	o.self()
	o.Own()
	_ = len(byLvl{t.self().thingv()}.tail())
	type loc struct{ t *thing }
	type thing struct{ q *bee.Inner }
	loc{}.t.self()
	(&thing{}).q.Hello()
	return nil, errors.New(fmt.Sprint(t.self()))
}
func (t *thing) thingv() thing { return *t }
func (b byLvl) tail() byLvl    { return b[1:] }

func generics(ts []*thing) {
	s := g.NewSet[string, *thing]()
	s.Get("a").self()
	for k, v := range s.All() {
		_ = k
		v.self()
	}
	s.Vals()[0].self()
	g.Map(ts, func(t *thing) bee.Level { return t.Own() })[0].Next()
	g.Map(ts, (*thing).self)[0].self()
	g.First(ts).self()
	last := g.First(byLvl{})
	last.self()
	g.Show(bee.High)
	(*g.Ptr(ts[0])).self()
	g.Ptr(bee.High).Next()
	g.Sum(bee.High, 3).Next()
	w := g.Wrap[*thing]{}
	w.Get("x").self()
	var al g.Alias[*thing]
	al.Get(1).self()
	slices.Clone(ts)[0].self()
	for _, t := range slices.Backward(ts) {
		t.self()
	}
	slices.SortFunc(ts, func(a, b *thing) int { a.self(); return 0 })
	if e, ok := errors.AsType[*myErr](bee.Err); ok {
		e.Code()
	}
	(2 * bee.High).Next()
	var f func(...bee.Level) bee.Base
	f().Own()
	outer := func() func() *thing { return func() *thing { return ts[0] } }
	outer()().self()
	for range 3 {
		ts := bee.New()
		ts.Own()
	}
	ts[0].self()
lbl:
	for i := 0; i < 3; i++ {
		x := bee.Low
		x.Next()
		continue lbl
	}
}

type myErr struct{}

func (*myErr) Error() string { return "" }
func (*myErr) Code() int     { return 1 }
