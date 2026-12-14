# Fixed-array lookup evaluation (review only)

This authored fixture separates direct indexing from the checked fallback
helper and covers empty arrays, signed extremes, nested UTF-8 values, type
errors, eager argument evaluation and effect ordering. Diagnostic expectations
use v0.0.8-alpha.4 JSON codes rather than locale-sensitive prose. It is
an evaluation candidate, not a training split or a published dataset.

Verify the Linux x86-64 archive against the digest in the fixture and the
[official release](https://github.com/scarp-lang/scarp/releases/tag/v0.0.8-alpha.4).
Extract the executable from that verified archive, then run:

```sh
python3 tools/check_array_lookup_eval.py /path/to/scarp --report /tmp/scarp-array-eval.json
```

The replay checks version, exact stdout, diagnostic code and process status
with isolated temporary inputs, a five-second case timeout and a Scarp work
limit. The receipt records the binary and dataset digests; a matching version
string alone is not a substitute for checking the downloaded archive.
