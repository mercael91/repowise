package dots

type Dot struct{}

func (Dot) Poke()  {}
func MakeDot() Dot { return Dot{} }
