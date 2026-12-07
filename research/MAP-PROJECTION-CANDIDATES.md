# Map projection candidates for Scarp v0.0.8-alpha.1

Four original tasks check linked key/value order and observable lookup behavior:

| Task | Cases | What it checks |
|---|---:|---|
| UTF-8 key/value order | 7 | Empty, case-sensitive, prefix, and composed/decomposed keys |
| Boolean key/value order | 6 | False-before-true, missing entries, and zero-valued entries |
| Captured projection snapshots | 7 | Signed numeric order and original key/value snapshots after update and removal |
| Eager and lazy fallbacks | 7 | Call-position evaluation on a hit; control-flow fallback only on a miss |

Python oracles sort pairs together and model presence separately from the value.
For non-ASCII keys they compare UTF-8 bytes directly without normalizing them.
Projected lists are checked by exact output including key/value alignment;
the fallback task checks the exact order and count of trace lines.

```sh
python research/map_projection_corpus.py check
python research/map_projection_corpus.py validate \
  --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz \
  --report ./map-projection-evidence.json
```

Validation uses the checksum-pinned published Linux release. It does not
exercise Docker, approve a license, or move the records out of candidate status.
