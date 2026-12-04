package lib

// Limit is the most items.
const Limit = 3

// Store holds items.
type Store struct {
	Name string
}

// Get returns one item.
func (s *Store) Get(key string) string { return key }

// Open makes a store.
func Open() *Store { return &Store{} }
