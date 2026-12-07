# Scientific directional comparison for Scarp v0.0.8-alpha.1

Four tasks cover 23 exact source CLI cases:

- Paired coefficients: show why positive cosine similarity does not imply
  positive centered correlation.
- Paired visible windows: use independent offsets without treating backing
  values as part of a measurement.
- Extreme scales: include opposite maximal values, adjacent large floats,
  and subnormal values without using overflowing or underflowing raw norms.
- Trend threshold: classify rising, opposed, or unaligned using centered
  Pearson, not raw dot products or angle.

Expected values come from Decimal products and centered differences using
the original binary64 inputs. The harness checks numerical results with a
2e-12 absolute tolerance and textual classification exactly. It does not
claim exact real arithmetic, significance testing, or behavior of
unsupported constant and zero-norm inputs.

```sh
python research/scientific_correlation_corpus.py check
python research/scientific_correlation_corpus.py validate \
  --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz \
  --report ./scientific-correlation-evidence.json
```

Published Linux executable validation is not Docker/native verification,
license approval, or dataset promotion.
