# Composed source-tensor candidates for Scarp v0.0.8-alpha.1

Four tasks test exact finite inputs through the published source-language
tensor and differentiation built-ins:

| Task | Cases | Behavior |
|---|---:|---|
| Batched matmul | 6 | A shared right batch broadcasts without mixing the left batches; an empty inner axis yields shaped zeros |
| Axis-reduction adjoint | 5 | Reduction and gradient expansion depend on which axis is selected |
| Broadcast-bias transpose VJP | 5 | Reverse the transpose and accumulate a shared bias gradient across rows |
| Concatenation adjoint | 5 | Split gradients at the original column boundary, including a zero-width input |

The Python oracle uses small exact integers, independent dot products,
transposed tuples, index partitions, and exact directional derivatives.
The fixtures compare entire tensors, including shapes and row-major order.
They do not define floating-point tolerance for other inputs, test Rust-only
tensor solver APIs, or make allocation, native or performance claims.

```sh
python research/tensor_composition_corpus.py check
python research/tensor_composition_corpus.py validate \
  --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz \
  --report ./tensor-composition-evidence.json
```

Local published-compiler verification is not a Docker run, license approval,
or promotion to a release dataset.
