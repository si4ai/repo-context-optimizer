package show

import (
	"fmt"

	"example.com/fx/calc"
)

func Sum(a, b int) string { return fmt.Sprintf("<%d>", calc.Add(a, b)) }
