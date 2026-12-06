# Modular Fibonacci candidates for published Scarp alpha.1

The four tasks and 24 cases cover a short recurrence, first ordered-pair
reset, huge indices via bounded small moduli, and signed Cassini residues.
The matrix and signed integer oracles run independently of the Scarp sources.
All solutions use alpha.1 constructs, not the later development builtin.
The period task bounds the search by the number of ordered residue pairs:
the update is invertible because `(a,b) → (b,a+b)` has the inverse
`(c,d) → (d-c,c)` modulo m. Seeing a single zero is insufficient.

```sh
python research/modular_fibonacci_corpus.py check
python research/modular_fibonacci_corpus.py validate --archive ./scarp-linux-x86_64.tar.gz --report ./modular-fibonacci-evidence.json
```

The release CLI artifact is checksum-pinned. A successful Linux run is
not approval to promote the candidates, assert license eligibility, or
claim Docker or Windows parity.
