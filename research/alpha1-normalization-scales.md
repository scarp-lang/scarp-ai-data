# Tensor normalization scale and adjoint candidates (0.0.8-alpha.1)

Four original tasks distinguish L2-normalized direction from RMS energy
along either tensor axis and compare their adjoints for signed upstreams.
A high-precision decimal oracle handles binary64 inputs directly rather
than squaring source floats. Cases cover subnormal input directions,
maximum finite magnitude, different scales across axes, and cancellation
of radial gradients through normalization. Relative and ULP-based
bounds require nonzero tiny energy outputs where representable.

```sh
python research/normalization_scale_corpus.py check
python research/normalization_scale_corpus.py validate --archive "$SCARP_ALPHA1_ARCHIVE" --report normalization-scale-evidence.json
python research/normalization_scale_corpus.py replay --report normalization-scale-evidence.json
```

These licensing-pending candidates were checked with the Linux release and
offline evidence only. No native, Docker, or Windows claim is implied.
