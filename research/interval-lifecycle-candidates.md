# Exact interval lifecycle candidates for Scarp v0.0.8-alpha.1

Three practical workflows represent a time slot as a half-open
`tuple<integer, integer>` inside an immutable typed list. None subtracts
one endpoint from another, so comparisons work even when the full
distance between two endpoints would overflow the legacy integer type.

| Task | Cases | Independently evaluated by |
| --- | ---: | --- |
| Normalize sorted intervals, skipping empties and merging shared endpoints | 10 | Endpoint event counts |
| Intersect canonical streams with independently moving cursors | 9 | Cartesian pair intersections |
| Subtract a mask and keep the original list snapshot | 10 | Endpoint partitions and coverage classification |

Empty sets, equality at boundaries, adjacent spans, containment, split
results and both signed 64-bit endpoints appear in the executable fixtures.
The partition and sweep oracles are checked separately against explicit
set membership on small integer domains. The Scarp programs assume
sorted input; they are not sorting or validating untrusted interval input.

~~~sh
python research/interval_lifecycle_corpus.py check
python research/interval_lifecycle_corpus.py validate --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz --report interval-evidence.json
python research/interval_lifecycle_corpus.py replay --report interval-evidence.json
~~~

Validation uses the verified official Linux interpreter archive. Offline
replay checks output already recorded, not the compiler or its trust.
No native/Docker parity, promotion, or licensing approval is claimed.
