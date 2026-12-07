# Rooted module type boundaries for Scarp v0.0.8-alpha.1

Four tasks exercise sourced record and variant type identity:

- Two aliases of one canonical file denote the same record type. A distinct
  file does not, even if it contains exactly the same source.
- A wrapper binds its qualified types relative to its own directory. The same
  basename in the entry directory is not interchangeable; imports are not re-exports.
- Public signatures, nested arrays and variant payloads cannot expose private
  nominal types. Each repair keeps private state private.
- Qualified variants can carry exported record payloads; tags from separate
  modules cannot be used interchangeably.

The corpus includes 12 exact-output cases and seven static diagnostics with
the primary source owner. It uses the existing allowlisted, bounded file graph
runner and checks the exact graph digest when replaying saved outcomes.

```sh
python research/nominal_module_corpus.py check
python research/nominal_module_corpus.py validate \
  --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz \
  --report ./nominal-module-evidence.json
python research/nominal_module_corpus.py replay --report ./nominal-module-evidence.json
```

Local Linux release validation is not Docker execution, native backend
coverage, licensing approval, or dataset promotion.
