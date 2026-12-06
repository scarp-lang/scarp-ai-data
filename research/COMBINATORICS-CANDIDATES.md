# Composite exact combinatorics, Scarp v0.0.8-alpha.1

These five original tasks ask for counts of domino tilings, selections with a
marked item, arrangements of repeated symbols, committees with labeled
officers, and multisets with repeatable types. They exercise exact BigInt
results and distinct mathematical objects rather than another set of examples
asking for the binomial coefficient itself.

From the repository root:

```text
python research/combinatorics_corpus.py check
python research/combinatorics_corpus.py validate --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz --report combinatorics-evidence.json
```

The offline check compares the corpus byte for byte with the generator.
Native validation executes only these bundled cases using the checksum-pinned
Linux x86-64 release. The evidence report is a new file and is never
overwritten. Exact expected results are computed in Python and checked
against the Scarp solutions. A mismatch, invalid compiler output, or
infrastructure failure does not count as a pass.

Research candidates are separate from the promoted corpus. A checked report
does not authenticate a previous run, grant licensing approval, establish
Windows behavior, or advance a candidate to a new validation status.
