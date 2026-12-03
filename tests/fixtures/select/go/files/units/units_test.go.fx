package units

import "testing"

func TestKm(t *testing.T) {
	if Km(3000) != 3 {
		t.Fatal("km")
	}
}
