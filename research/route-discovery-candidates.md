# Stable shortest-hop discovery for Scarp v0.0.8-alpha.1

One bounded directed-graph task uses fixed arrays for distances and
predecessors and a typed list as a FIFO queue. A vertex is marked when it
is enqueued, so self loops, cycles and parallel edges do not enqueue it
again. Vertices left at -1 are unreachable. Equal-length paths tie-break
by input edge order, not by numeric vertex identifier.

The 12 executable cases include directed-only edges, opposite edge
ordering on the same diamond, equal predecessors across layers, and
a shorter path that must beat earlier edges. The independent oracle
enumerates simple paths rather than simulating the Scarp queue; its
completeness and tie behavior are cross-checked on all three-vertex
directed graphs with self loops.

~~~sh
python research/route_discovery_corpus.py check
python research/route_discovery_corpus.py validate --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz --report routes-evidence.json
python research/route_discovery_corpus.py replay --report routes-evidence.json
~~~

Live validation uses the checksum-pinned official Linux interpreter.
It does not imply licensing, promotion or native/Docker validation.
