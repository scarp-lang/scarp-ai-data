# Five-label partial-order candidates

The graph is encoded by ten bits. For target vertex j (labels 0 through 4),
its j potential predecessor edges occupy the bits starting at j*(j−1)/2.
All edges go forward, so even adversarial valid masks form a DAG; they do
not have to be transitively closed.

* Count all linear extensions by counting completions of emitted subsets.
* Unrank a linear extension lexicographically by skipping completion blocks.
* Obtain both reachability and the smallest equivalent forward-edge mask.
* Determine order-ideal membership and its one-step insertion/removal boundary.

The Python oracle enumerates full vertex permutations and uses explicit
graph traversal with one edge removed at a time. Tests tie valid subsets
to actual permutation prefixes and tie boundary masks to single-vertex
mutations of an ideal. The native replay exercises every graph and bounded
rank/subset selections, and requires eight executable wrong variants to
disagree with named explicit fixtures.

```sh
python3 -m unittest discover -s tools -p 'test_forward_poset_candidates.py'
python3 tools/check_forward_poset_candidates.py --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz --report /tmp/poset-report.json
```

This evidence is for review only, not promotion or a release claim.
