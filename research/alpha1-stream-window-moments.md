# Exact rolling-window moments (0.0.8-alpha.1)

Two candidates find the first maximum-variance window and distinguish
strictly above-threshold windows from exact equalities. The Scarp
references maintain rolling sum and squared sum in BigInt. The independent
oracle runs each full window through exact Fraction population variance,
with a separate pairwise-squared-distance identity in tests. Fixtures
exercise zeros, ties, first/last positions, short signals and tiny
fluctuations on large integer baselines.

```sh
python research/stream_window_moments_corpus.py check
python research/stream_window_moments_corpus.py validate --archive "$SCARP_ALPHA1_ARCHIVE" --report stream-window-evidence.json
python research/stream_window_moments_corpus.py replay --report stream-window-evidence.json
```

The official Linux release and offline evidence establish these examples
only. Candidate licensing and promotion are pending.
