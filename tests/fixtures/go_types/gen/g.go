package gen

type Num interface{ ~int | ~float64 }
type Stringer interface{ String() string }
type Set[K comparable, V any] struct {
	m    map[K]V
	next *Set[K, V]
}

func NewSet[K comparable, V any]() *Set[K, V] { return &Set[K, V]{m: map[K]V{}} }
func (s *Set[A, B]) Get(k A) B                { return s.next.Get(k) }
func (s *Set[A, B]) All() func(func(A, B) bool) {
	return func(y func(A, B) bool) { y(*new(A), s.Get(*new(A))) }
}
func (s *Set[_, B]) Vals() []B { return nil }
func Map[T, R any](xs []T, f func(T) R) []R {
	var out []R
	for _, x := range xs {
		out = append(out, f(x))
	}
	return out
}
func First[S ~[]E, E any](s S) E  { return s[0] }
func Show[T Stringer](t T) string { return t.String() }
func Ptr[T any](t T) *T           { return &t }
func Sum[T Num](a, b T) T         { return max(a, b) }

type Wrap[T any] struct{ Set[string, T] }
type Alias[T any] = Set[int, T]
