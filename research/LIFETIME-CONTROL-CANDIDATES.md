# Lifetime control-flow reference tasks for v0.0.8-alpha.1

Five candidate tasks check observed behavior for a returned branch-owned
string, scoped immutable snapshots, an early loop edge, a postcondition
that reads retained parameters, and an owned text accumulator across tail
self-calls. The references test output and alias semantics, not allocation
timing or memory usage. They do not depend on unpublished optimizer patches.

From the AI Data repository root:

```text
python research/lifetime_control_corpus.py check
python research/lifetime_control_corpus.py validate --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz --report lifetime-control-evidence.json
```

Live validation uses the published checksum-pinned Linux x86-64 compiler.
The corpus is separate from the release corpus and remains pending license
and dataset review. Validated cases do not imply Windows results or claims
about internal retention plans.
