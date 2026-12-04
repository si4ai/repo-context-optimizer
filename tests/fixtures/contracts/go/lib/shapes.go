package lib

// Shape has an area.
type Shape interface {
	Area() int
}

// Point is a point.
type Point struct {
	X, Y int
}

// ID names an item.
type ID = string
