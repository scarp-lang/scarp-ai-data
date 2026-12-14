# Exact monotone-grid dynamic programming candidates

A three-row, four-column grid numbers cells in row-major order. A 12-bit
nonnegative mask blocks a cell when its bit is set. Each route begins at
cell 0, ends at cell 11, and moves only down or right. The five-bit path
representation uses D=0 and R=1 in traversal order; numerically ascending
codes therefore give lexicographic order. Leading zeroes are part of the
fixed five steps, not missing moves.

These candidates count routes, count routes through a cell, select a
zero-based lexicographic route without listing all routes, and minimize the
exact total of signed visited-cell costs including both endpoints. Best-path
ties select the lexicographically first route. Candidate Scarp uses dynamic
programming over immutable fixed arrays; the independent verifier enumerates
the ten assignments of down-step positions instead, so it doesn't duplicate
the recurrence or the skip logic.

Run `python3 tools/check_grid_dp_candidates.py --archive PATH --report REPORT.json`
against the official checksum-pinned Linux x86-64 Scarp 0.0.8-alpha.1.
Repeating to a separate report path gives deterministic native evidence.
These are pending candidates, not hosted CI, Docker validation, licensing
approval, cross-platform certification, or distribution.
