# Bounded weighted edit alignments (Scarp alpha.1)

This research family deals with distinct edit scripts, not merely
distinct transformed words. Inputs are two ordered ternary words of length
at most three. Codes are contiguous across lengths: 0 is empty, 1–3 are
length one, 4–12 length two, and 13–39 length three, with lexicographic
ordering within a length. Profile is 0–3:

| Profile | Delete | Insert | Substitute |
| --- | ---: | ---: | ---: |
| 0 | 1 | 1 | 1 |
| 1 | 2 | 1 | 3 |
| 2 | 1 | 2 | 1 |
| 3 | 0 | 1 | 3 |

A diagonal that matches symbols always costs zero. Every script eventually
consumes both words and progresses on at least one axis at each step, so
zero-cost deletion cannot make the script inventory infinite. A script may
prefer separate deletion and insertion to substitution.

- **Distance** returns minimal weighted cost.
- **Count** counts every distinct minimum-cost script, including the single
  empty script when both inputs are empty.
- **Unrank** indexes those scripts lexicographically, using diagonal before
  delete before insert. It encodes the selected operation word in base 4
  with digits 1, 2 and 3 respectively. The returned numeric encodings need
  not be in numeric order; they are codes for sequences of different lengths.
- **Sensitivity** gives the added optimal cost if mismatch diagonals are
  forbidden, while still allowing matches and gap operations.

Invalid word codes, profiles, and out-of-range ranks return `None`.
Implementations fill suffix DP cells in reverse coordinate order. The
independent verifier enumerates all edit scripts without considering
weights, replays them against the words, and selects the minimum by scoring
complete scripts. It then verifies the release output and distinguishes
executable incorrect variants.

Candidates await independent review and licensing clearance. To replay:

```sh
python3 -m unittest discover -s tools -p 'test_edit_alignment_candidates.py'
python3 tools/check_edit_alignment_candidates.py \
  --archive <official-alpha.1-linux-tar.gz> --report <new-report.json>
```
