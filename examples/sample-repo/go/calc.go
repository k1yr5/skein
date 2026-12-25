package ledger

import "fmt"

// Entry is one line item on a ledger.
type Entry struct {
	Label     string
	Quantity  int
	UnitCents int
}

// Total prices this entry in cents.
func (e Entry) Total() int {
	return e.Quantity * e.UnitCents
}

// Subtotal sums every entry in the ledger.
func Subtotal(entries []Entry) int {
	total := 0
	for _, entry := range entries {
		total += entry.Total()
	}
	return total
}

// Describe returns a short human-readable count.
func Describe(entries []Entry) string {
	return fmt.Sprintf("%d entries", len(entries))
}
