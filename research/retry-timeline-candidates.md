# Exact retry timeline and resource boundaries

This bounded source task computes virtual retry times from a preloaded
outcome sequence. It performs no network requests, sleeping, or system I/O.
The first attempt is immediate, the deadline is inclusive, and attempts
end on success, permanent failure, depleted input or a configured limit.

The Scarp version checks remaining deadline and remaining delay headroom
before adding or doubling, including at signed integer maximum. The oracle
uses arbitrary-precision geometric sums. Sixteen exact-output cases
separate zero-delay attempts, deadline versus limit priority, capped gaps,
terminal decisions and sign-boundary arithmetic.

~~~sh
python research/retry_timeline_corpus.py check
python research/retry_timeline_corpus.py validate --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz --report retry-evidence.json
python research/retry_timeline_corpus.py replay --report retry-evidence.json
~~~

The checksum-pinned official Linux compiler is used for live validation.
Neither live validation nor replay implies deployment, native or Docker
parity, licensing approval, or candidate promotion.
