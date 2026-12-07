# Released log-space numerical candidates for Scarp v0.0.8-alpha.1

Four tasks exercise 24 alpha.1 source cases:

- A log partition, categorical loss, log probability, and full log distribution
  retain class uncertainty even for equal scores near the finite extremes.
- Representable common offsets leave categorical loss and normalized scores unchanged.
- Softmax pullbacks distinguish constant upstream values from cancellation and
  small non-dominant gradients.
- Softplus forward and backward distinguish finite activation tails, signed
  upstream gradients, and mathematically underflowed zeros.

The oracle computes independent Decimal reductions at high precision from
the exact binary64 inputs. Harnesses check the numeric results from typed
candidate functions, not just source syntax. Nonzero outputs use a relative
tolerance of 2e-13 (minimum absolute floor 1e-310); mathematically zero
expectations are exact equality. A separate absolute tolerance of 2e-16 is
permitted for near-zero leading log probabilities and dominant softmax
pullback values. For example, alpha.1 returns 0.0 instead of approximately
-5.52e-42 for the leading log probability in the 98/-16/3 fixture. The
non-dominant cells still use relative checks. This is a pinned behavioral
limit, not a claim of correctly rounded transcendentals.

```sh
python research/logit_numerics_corpus.py check
python research/logit_numerics_corpus.py validate \
  --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz \
  --report ./logit-numerics-evidence.json
```

Local Linux release validation and offline replay do not approve any license,
promote records, exercise a container, or verify native backend support.
