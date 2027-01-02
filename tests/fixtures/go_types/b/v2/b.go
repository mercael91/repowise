package bee

type Level int

const (
	Low Level = iota
	High
)

func (l Level) String() string { return "" }
func (l Level) Next() Level    { return l + 1 }

type Base struct{ Inner }
type Inner struct{ Name string }

func (i *Inner) Hello() *Inner { return i }
func (b Base) Own() Level      { return Low }

type Runner interface{ Run() (*Inner, error) }
type Both interface {
	Runner
	Stop() Level
}
type Hook func(l Level) *Inner

func (h Hook) Fire() *Inner { return h(Low) }

type List []*Inner

func (l List) First() *Inner { return l[0] }

type Old = Base

var Default = New()
var Table = map[string]Base{"x": {}}
var Fn = New
var Err error

func New() *Base                { return &Base{} }
func Pair() (l Level, i *Inner) { l = High; i = Default.Hello(); return }
func Many(xs ...Base) []Base    { xs[0].Own(); return xs }
