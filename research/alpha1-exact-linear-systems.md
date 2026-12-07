# Exact linear-system candidates (0.0.8-alpha.1)

Three original tasks classify rank and consistency, solve uniquely
determined rational systems with a canonical common denominator, and
identify integral points without rounding. Inputs cover zero rows, wide
nearly singular systems, coefficients exceeding 64 bits, opposite
determinant signs, and negative fractional coordinates. The expected
results use rational Gaussian elimination rather than the determinant
method used by the Scarp references. Unit tests independently check exact
residuals and minimal positive denominators.

```sh
python research/exact_linear_system_corpus.py check
python research/exact_linear_system_corpus.py validate --archive "$SCARP_ALPHA1_ARCHIVE" --report exact-linear-system-evidence.json
python research/exact_linear_system_corpus.py replay --report exact-linear-system-evidence.json
```

Only release-pinned Linux and offline replay are demonstrated. These
candidate rows remain pending licensing approval and promotion.
