# Exact three-by-three bipartite matching candidates

Three left and three right vertices are numbered 0 through 2. Bit
`3 * left + right` of a nine-bit nonnegative graph mask represents one edge.
Assignments must follow existing edges without reusing a right vertex.
The canonical tuple orders left vertices and uses code 3 for unmatched,
after all valid right indices when comparing matching tuples.

The reference uses immutable integer arrays for suffix dynamic programming,
reconstructs the lexicographically first maximum matching, counts perfect
matchings, and reports a maximum Hall deficiency witness with deterministic
ties. The independent verifier enumerates partial assignments and computes
reachable neighbor sets using Boolean matrices instead of reusing the
reference recurrence. A perfect matching has no positive witness.

Run `python3 tools/check_bipartite_matching_candidates.py --archive PATH --report REPORT.json`
with the checksum-pinned official Linux x86-64 Scarp release. These pending
research records are not licensed/promoted production datasets; direct
local verification does not assert Docker or hosted CI.
