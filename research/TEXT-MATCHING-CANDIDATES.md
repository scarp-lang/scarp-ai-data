# Exact substring candidates, v0.0.8-alpha.1

Four tasks and 24 release cases test Unicode scalar indices, reverse overlap,
non-overlapping count and replacement, empty needles, and literal prefix
and suffix predicates. A scalar-window oracle derives expected behavior
without invoking the compiler. Cases distinguish Unicode representation from
visual equivalence and preserve explicit control and line-ending bytes.

```sh
python research/text_matching_corpus.py check
python research/text_matching_corpus.py validate --archive ./scarp-linux-x86_64.tar.gz --report ./text-matching-evidence.json
```

Both the published Linux binary and the local experimental matcher can pass
these examples. Matching observables do not imply identical work-budget
thresholds, Docker acceptance, license approval, or dataset promotion.
