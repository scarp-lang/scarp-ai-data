# Tensor transport candidates (0.0.8-alpha.1)

Three unpublished casesets verify forward tensor shape operations and their
weighted adjoints. A sparse integer model predicts both output coordinates
and the accumulated upstream at each original coordinate. The examples cover
constant padding with cyclic reordering, a transposed cumulative sample
axis, and reversed upsampling. Negative and canceling upstreams distinguish
the correct scatter from simply summing every output.

The pinned release supports explicit padding and roll backward operations.
Use those to compose the padded roll; nonzero padding inside a single
tensor VJP graph is not supported on this release.

```sh
python research/tensor_transport_corpus.py check
python research/tensor_transport_corpus.py validate --archive "$SCARP_ALPHA1_ARCHIVE" --report transport-evidence.json
python research/tensor_transport_corpus.py replay --report transport-evidence.json
```

This is pinned Linux release evidence and offline replay, not Windows,
Docker, native backend, or publication evidence.
