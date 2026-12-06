# Multi-file module behavior in Scarp alpha.1

These candidate tasks cover behavior a single source file cannot verify.
Each case declares a root entry file, an explicit module source tree, and
an independently specified CLI outcome. The seven task families cover:

- Exported functions using private constants and helpers, with defaults
  and keyword arguments resolved by the callee.
- Nested imports resolved relative to each importer and module namespaces
  using the same declaration names.
- Canonically shared imports through direct aliases and diamond dependencies.
- Private member visibility and a repair using a public wrapper.
- Static checks of uncalled private functions in imported source files.
- Unused import cycles and a repair that removes the back edge.
- Missing module files versus unresolved public members.

Run the structural check from the dataset repository, without network or compiler:

```sh
python research/module_corpus.py check
```

To run the exact pinned published compiler on Linux x86-64:

```sh
python research/module_corpus.py validate \
  --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz \
  --report module-corpus-evidence.json
```

The runner checks the archive SHA-256 and compiler version, stages a fresh
temporary tree for each fixture, and writes a new evidence report. Diagnostic
matching checks the expected source owner relative to the fixture root, not
the host staging path. The command only runs reviewed repository cases, not
submissions, and does not claim container isolation.

This is a separate candidate corpus from the single-file release set and its
scorer. The results validate these source graphs, not all possible module
behavior, dataset licensing, or publication readiness.

## Replay a saved report offline

From the repository root, use:

```text
python research/module_corpus.py replay --report PATH_TO_EXISTING_REPORT.json
```

Replay does not run a compiler or require the archive. It checks the saved
archive identity and compiler pin against the reviewed constants, matches each
case and source-graph digest to the canonical corpus, recomputes verdicts from
the saved observations and checks the totals. A consistent report containing
failed cases or infrastructure errors still exits nonzero. A report that
contradicts the corpus, swaps cases, or contains inconsistent verdicts is
rejected.

The printed SHA-256 identifies the exact input report. Replay checks internal
consistency, not who executed the original run or whether a saved normalized
diagnostic reflects authentic compiler output. It does not approve licensing,
change record status, or claim a new compiler run.
