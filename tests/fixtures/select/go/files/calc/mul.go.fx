package calc

func Mul(a, b int) int {
	out := 0
	for i := 0; i < b; i++ {
		out = Add(out, a)
	}
	return out
}
