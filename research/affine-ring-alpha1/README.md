# Affine dynamics over the twelve-residue ring

Four standalone Scarp research candidates operate on `x -> a*x+b mod 12`:
binary composition power, Floyd orbit entry/length, extended-Euclidean inverse,
and a congruence fiber with explicit empty versus invalid results. A nonunit map
may have both transient tails and empty fibers, unlike permutations. The power
candidate accepts the full nonnegative signed integer range without linear
iteration.

The Python oracle treats each transformation as an independently enumerated
finite function. For giant exponents it uses a remembered orbit and reduces an
index modulo its cycle. For inverse and fiber it searches table values rather
than using Bézout coefficients. Every coefficient pair is checked; orbit and
fiber additionally exhaust every input residue. Two executable wrong variants
per candidate must return a different result for their named explicit case.

From the repository root, supply the official Linux x86-64 prerelease archive:

```sh
python3 -m unittest discover -s tools -p 'test_affine_ring_candidates.py'
python3 tools/check_affine_ring_candidates.py --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz --report /tmp/affine-report.json
```

The replay validates the archive digest, embedded build identity, binary version,
and exact stdout, then records hashes for the verified sources and case batches.
This is candidate research evidence only: license and dataset review are still
pending; nothing is promoted, released, or published.
