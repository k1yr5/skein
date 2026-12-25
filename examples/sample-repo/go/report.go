package ledger

import "fmt"

// BuildReport renders the ledger subtotal across package files.
func BuildReport(entries []Entry) string {
	subtotal := Subtotal(entries)
	desc := Describe(entries)
	return fmt.Sprintf("%s: %s", desc, FormatCents(subtotal))
}

// FormatCents turns integer cents into a dollar amount.
func FormatCents(cents int) string {
	return fmt.Sprintf("$%d.%02d", cents/100, cents%100)
}
