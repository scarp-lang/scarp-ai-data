# Exact signed division research candidates

Five compound tasks use exact BigInts and the published Scarp alpha.1
truncation semantics: locate a signed block address, center a phase,
locate an offset grid point, round ties to even, and count blocks
intersecting a half-open integer interval. Negative, exact, near-boundary,
and large inputs distinguish rounding rules that agree only for
nonnegative inputs.

From the AI Data repository root:

```text
python research/signed_division_corpus.py check
python research/signed_division_corpus.py validate --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz --report signed-division-evidence.json
```

The source citations are pinned to the alpha.1 commit and blobs. Live
validation performs exact output checks against a checksum-pinned Linux
x86-64 compiler archive. A verified run is not license approval or
automatic promotion of the research candidates.
