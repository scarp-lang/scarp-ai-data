# Spatial kernel and adjoint candidates for Scarp v0.0.8-alpha.1

The four tasks include 20 alpha.1 source cases:

- Batched 1D cross-correlation with independent stride, dilation, and
  asymmetric padding. Kernel taps stay in the written order.
- Source and kernel gradients from reverse convolution, cross-checked
  against transposed convolution for the original source size.
- Average pooling with explicit zero padding and a fixed full-window
  denominator, including windows with no real input coordinates.
- Max pooling with row-major first ties and overlapping signed gradients.

The independent oracle enumerates only valid source indices and sums
their exact integer or dyadic contributions. Tests check the dot-product
adjoint identity and compare every returned shape and value exactly.
This tests only the published source surface. It does not add a backend
or make claims about arbitrary floating-point conditioning.

```sh
python research/spatial_adjoint_corpus.py check
python research/spatial_adjoint_corpus.py validate \
  --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz \
  --report ./spatial-adjoint-evidence.json
python research/spatial_adjoint_corpus.py replay --report ./spatial-adjoint-evidence.json
```

This reuses the tensor-composition fixture formatter. Local and offline
verification do not exercise Docker or native compilation, approve
licensing, or promote these candidates.
