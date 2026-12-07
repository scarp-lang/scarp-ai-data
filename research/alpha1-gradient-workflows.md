# Source gradient workflow candidates (0.0.8-alpha.1)

Four original, unpublished tasks exercise source-selected scalar gradients,
ReLU/logistic composition, fixed tensor VJP upstreams, and affine-model
weight-and-bias SGD. The regression task uses exact rational expected values
computed from closed-form weight and intercept gradients; the scalar
activation oracle independently uses the tanh identity for the logistic
function. The VJP examples include a disconnected, first-selected input
and an upstream tensor computed before the reverse pass.

Use the official Linux alpha.1 archive:

```sh
python research/gradient_workflow_corpus.py check
python research/gradient_workflow_corpus.py validate --archive "$SCARP_ALPHA1_ARCHIVE" --report gradient-workflows-evidence.json
python research/gradient_workflow_corpus.py replay --report gradient-workflows-evidence.json
```

The archive's published SHA-256 is checked before any compiler execution.
Replay checks evidence without a compiler; it is not a new live run.
These candidate fixtures do not certify licensing, promotion, Docker,
or native backend behavior.
