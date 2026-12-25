# Half-open interval sweeps for Scarp v0.0.8-alpha.1

Four standalone candidate programs apply different queries to the same
bounded input. Each reads the first `count` entries of two four-element
integer arrays: starts and ends. Values beyond `count` are ignored even
if reversed. An active slot with `start > end` is invalid. Empty slots
with `start == end` contribute no events. All coordinates can use the
entire signed 64-bit range.

| Candidate | Valid result payload | Key edge |
|---|---|---|
| `peak` | Peak load, earliest coordinate; `(0, 0)` for zero load | Simultaneous changes, earliest tie |
| `overload` | Earliest overload coordinate, actual load; `(0, 0)` if none | Equality with capacity is allowed |
| `coverage` | Union length, length covered by at least two intervals | Skip idle gaps and check signed overflow |
| `pairs` | Number of positive intersections, lexicographically first original index pair | Touching endpoints do not overlap |

Both weighted queries unpack four base-eight slots from one validated
12-bit integer, least-significant slot first. For example, `36` encodes
weights 4 and 4 in slots 0 and 1. Weighted loads cannot exceed 28. When
`count` is smaller than four, unused weights have no effect; the packed
descriptor must still be canonical. `overload` additionally requires a
nonnegative capacity. Invalid inputs produce `None`, distinct from a
valid empty result. The standalone `coverage` candidate returns `None`
when an exact measured length is larger than the signed maximum.

Ends precede starts at equal coordinates for pair counting. Load and
coverage process all equal-coordinate changes together, never treating
an intermediate order at a timestamp as a span of time. For example,
`[0, 2)` and `[2, 4)` require one resource, cover four units without
repeated coverage, and produce no overlapping pair. The candidates
share only the per-family helpers in `common.srp`.

The Python oracle does not implement a sorted event sweep. It samples
weighted membership at start coordinates, computes coverage directly
by inclusion–exclusion of exact interval intersections, and checks
each index pair independently. The fixture inventory includes signed
extrema, untouched padding, competing tie witnesses, actual executable
mutations, and two distinct arithmetic overflow paths. Neither native
verification nor this README promotes candidates into a distribution.

From the repository root, replay directly with the pinned official Linux
x86-64 release archive:

```sh
python tools/check_interval_sweep_candidates.py \
  --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz \
  --report /tmp/interval-sweep-native.json
python -m unittest discover -s tools -p 'test_interval_sweep_candidates.py' -v
```
