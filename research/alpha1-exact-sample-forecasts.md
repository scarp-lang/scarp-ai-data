# Exact sample forecasts (0.0.8-alpha.1)

Two authored tasks forecast a cubic interpolant at signed integer indices
and audit whether a fifth measurement agrees with the minimal degree of
the first four measurements. The references use finite differences in
BigInt so that negative indices, wide readings, low-degree cancellation
and failed extrapolation checks remain exact. Independent oracles use a
constant-third-difference recurrence and Fraction Vandermonde elimination.

```sh
python research/exact_sample_forecast_corpus.py check
python research/exact_sample_forecast_corpus.py validate --archive "$SCARP_ALPHA1_ARCHIVE" --report sample-forecast-evidence.json
python research/exact_sample_forecast_corpus.py replay --report sample-forecast-evidence.json
```

Only the pinned Linux release and offline replay are demonstrated.
Candidate licensing and promotion are separate.
