# Stable ordinal-preference bijections (Scarp alpha.1)

There are three left and three right participants, each with complete,
strict preferences over the other side. This differs from finding a
maximum-cardinality unranked bipartite matching: every candidate here
fills every position, and stability depends on who prefers whom.

A row is a code 0–5 for the lexicographically ordered permutations of
participants 0–2. Three row codes are packed in base 6, least significant
row first, so each side's profile is 0–215. Output matchings encode right
partners of left participants 0, 1 and 2 as a three-digit base-3 value
(most significant partner first). The six valid codes are 5, 7, 11, 15,
19, and 21.

- **Left-optimal** runs deferred acceptance with left proposers.
- **Right-optimal** runs it with right proposers, then inverts the result to
  the same left-to-right convention.
- **Audit** returns a nine-bit blocking-pair mask. Bit (3i+j) is set
  exactly when left participant (i) and right participant (j) both
  strictly prefer that pair to their assigned partners.
- **Count** counts the six candidate bijections whose blocking-pair masks
  are zero.

Invalid profile encodings and non-bijection audit arguments return
`None`. A proposer can try each candidate at most once; when a receiver
switches partners they improve their held partner. A complete strict
profile therefore finishes within nine proposals without exhausting a
rejected unmatched row.

The independent oracle enumerates every bijection, intersects each side's
sets of strictly preferred edges to detect instability, then selects the
verified side-optimal stable result by its rank vector. Explicit cases
include one, two and three stable bijections, differing side-optima,
asymmetric blocking masks, and invalid proposals.

Curated training candidates only, pending review and licensing. Reproduce
with the exact native alpha.1 release:

```sh
python3 -m unittest discover -s tools -p 'test_stable_preferences_candidates.py'
python3 tools/check_stable_preferences_candidates.py \
  --archive <official-alpha.1-linux-tar.gz> --report <new-report.json>
```
