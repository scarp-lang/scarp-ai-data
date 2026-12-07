# Optimizer checkpoint candidates (0.0.8-alpha.1)

Two original candidate tasks fork a single immutable checkpoint into two
continuations. The Scarp cases verify both branch results and the unchanged
input snapshot, examining weights, both moment tensors, completed steps,
and original configuration. They cover signed gradient history, no new
gradient, no learning rate, and switching from Adam to AdamW without
amending the stored moment history. The reference oracle recomputes
weighted history sums in Decimal, rather than using a floating-point
moment recurrence.

```sh
python research/optimizer_checkpoint_corpus.py check
python research/optimizer_checkpoint_corpus.py validate --archive "$SCARP_ALPHA1_ARCHIVE" --report optimizer-evidence.json
python research/optimizer_checkpoint_corpus.py replay --report optimizer-evidence.json
```

These are release-pinned research candidates, not approved dataset or
licensing claims. Offline replay does not run Scarp; no Docker, native,
or Windows run is implied.
