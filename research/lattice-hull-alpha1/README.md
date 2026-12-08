# Convex lattice geometry on a 3×3 grid

Four source-backed Scarp candidates find strict convex hull vertices, count
exact area and lattice points, classify half-grid queries, and compute the
squared diameter with deterministic endpoint tie-breaking. A nine-bit mask
selects input integer grid points; bit 3*x+y represents the point (x,y).

The Scarp implementation uses sorted monotone chains. The independent Python
oracle instead enumerates supporting oriented point pairs and uses triangle
containment for exact interior queries. It counts boundary and interior lattice
points directly, providing a check distinct from the Scarp Pick-identity
calculation. Diameter is independently computed from every original input pair.

The native replay exhausts all 512 masks and all 25 half-grid locations.
Each candidate has two executable counterexamples to plausible bugs. Tests
also verify rotational invariance, hull-preserving reduction to strict vertices,
and containment monotonicity when adding input points.

```sh
python3 -m unittest discover -s tools -p 'test_lattice_hull_candidates.py'
python3 tools/check_lattice_hull_candidates.py --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz --report /tmp/lattice-hull-report.json
```

License and dataset review remain pending. This is research evidence only.
