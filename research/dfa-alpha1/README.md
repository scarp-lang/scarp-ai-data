# Binary DFA workflow candidates for Scarp v0.0.8-alpha.1

A descriptor from zero to 63 packs the four 2-state transition entries into
its least-significant bits. Transition (state, symbol) uses bit
`2 * state + symbol`; acceptance of a state uses bit `4 + state`.
Words are pairs (width, bits), read most-significant bit first; width is
explicit so that "01" is different from "1". Width zero requires value zero.

These three separate candidates cover resuming from a state, counting accepted
nonempty prefixes, and finding the lexicographically first shortest witness
that separates two initial-state languages. The last task explores a four-node
product graph. Any shortest distinguishing path never revisits a product
state: removing the intervening cycle would keep the endpoint accepting in
one machine but not the other. So a reference-independent oracle can search
all words of length zero through three to decide the problem outright.

Use `python3 tools/check_dfa_candidates.py --archive PATH --report REPORT.json`
with the checksum-pinned Linux x86-64 release archive. Then repeat with a new
report path and compare the deterministic outputs. No generated cases are
shipped as training rows, and successful local execution does not imply
Docker/hosted CI, licensing approval, or promotion.
