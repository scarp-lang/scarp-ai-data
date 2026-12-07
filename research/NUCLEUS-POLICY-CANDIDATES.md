# Deterministic Top-P candidates for Scarp v0.0.8-alpha.1

Four original tasks test the published nucleus selection built-ins. Unlike
fixed-count Top-K, Top-P selects the smallest ranked prefix reaching a
requested cumulative probability.

| Task | Cases |
|---|---:|
| Smallest crossing prefix and adjacent binary64 thresholds | 8 |
| Exact full mass, stable ties and signed-zero preservation | 6 |
| Window-relative coordinates and unchanged backing | 6 |
| Temperature-softmax composition on uniform dyadic distributions | 6 |

Expected prefixes use Python exact rational arithmetic on the dyadic
probabilities and binary64 threshold. Ties use the original index.
The full-mass case retains every candidate including zeros, while
the next smaller binary64 threshold omits the zero-probability tail.
The expected output checks both returned indices and signed float values.

```sh
python research/nucleus_policy_corpus.py check
python research/nucleus_policy_corpus.py validate \
  --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz \
  --report ./nucleus-policy-evidence.json
```

This tests deterministic candidate selection, not sampling, arbitrary
numerical tolerance, or production model inference. Local released-compiler
validation does not approve a license or promote candidates.
