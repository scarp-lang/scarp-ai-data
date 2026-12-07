# Exact balance streams (0.0.8-alpha.1)

Two original tasks model ordered signed amounts without monetary or binary
floating-point rounding. The first gives minimum opening reserve,
earliest low, ending balance and tie count. The second identifies maximum
peak-to-later-trough drawdown with deterministic tie ordering. References
use one pass and a fixed number of accumulators. The independent oracles
construct prefix sums or enumerate every interval, and fixtures include
wide signed cancellation, ties with the opening state and empty streams.

```sh
python research/exact_balance_stream_corpus.py check
python research/exact_balance_stream_corpus.py validate --archive "$SCARP_ALPHA1_ARCHIVE" --report balance-stream-evidence.json
python research/exact_balance_stream_corpus.py replay --report balance-stream-evidence.json
```

These authoring candidates remain pending licensing and promotion. Linux
release validation and offline replay do not imply Docker or native tests.
