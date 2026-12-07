# Tensor axis probability candidates (0.0.8-alpha.1)

These three candidate tasks compare derivatives of softmax with derivatives
of log-softmax, normalize across distinct axes, and distribute upstream
log-partition weights only within each channel. Cases test large offsets,
ties, sharp winners producing underflowed probabilities, constant inputs,
and signed upstream cancellation. An independent Decimal oracle computes
both Jacobian products from exact input floats after shifting logits.

```sh
python research/axis_probability_corpus.py check
python research/axis_probability_corpus.py validate --archive "$SCARP_ALPHA1_ARCHIVE" --report axis-probability-evidence.json
python research/axis_probability_corpus.py replay --report axis-probability-evidence.json
```

Live validation verifies the official Linux alpha.1 archive. Offline replay
does not execute Scarp. These candidates remain pending licensing and
promotion; no Windows, Docker, or native backend result is implied.
