# Composing deterministic Top-K selection

These five development candidates (30 cases) demonstrate ranking inside a
visible window, the original-index tie breaker, the top-two margin, and
positive-score eligibility. Their inputs and expected outputs are generated
independently of Scarp's bounded heap implementation. Pinned compiler docs
and tests provide provenance, not labels to copy into training.
The library keeps signed zero in selected scores; numerical ties are equal.

```sh
python research/topk_composition_corpus.py check
python research/topk_composition_corpus.py validate \
  --archive /path/to/official-alpha1-linux.tar.gz --report /tmp/topk-report.json
```

The latter command checks the pinned release's archive digest and build
identity before running the cases directly. It is not a Docker run or
authorization to promote the candidates. The generated records stay pending
licensing review and validation status promotion.
