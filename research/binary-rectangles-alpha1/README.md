# Exact 4×4 binary rectangles

Each input is a row-major 16-bit occupancy mask. Four pending candidates
distinguish all filled cell rectangles, the largest filled rectangle and its
canonical witness, four-corner rectangles whose interiors may be empty, and
inclusion-maximal filled rectangles. Single-cell rectangles count as filled;
four-corner rectangles require different rows and columns. A witness packs
(top, left, bottom, right) in base four; among maximum-area witnesses choose
the smallest key. Empty boards have count zero and no largest rectangle.

The Scarp sources use intersected row bands and horizontal runs. The independent
Python oracle constructs rectangular coordinate sets, compares strict
containment, and checks corner completion directly rather than using the
row-pair popcount. Generated checks exhaust each two-row subgrid and its
transpose, and sample other occupancy classes. Explicit tests distinguish
separated runs, highest rows, ties, corners, and expansion in both directions.

Run `python3 tools/check_binary_rectangles_candidates.py --archive <official
Scarp 0.0.8-alpha.1 Linux x86_64 archive> --report <new.json>` from the repository
root. The verifier checks the pinned archive, source and output checksums,
and that each wrong candidate executes successfully but disagrees. This is
qualification evidence, not corpus distribution or license promotion.
