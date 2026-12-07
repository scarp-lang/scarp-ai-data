# Unicode scalar and numeric-text workflows for Scarp v0.0.8-alpha.1

Four new tasks distinguish representations:

| Task | Cases | What is checked |
|---|---:|---|
| UTF-8 offset table | 6 | Byte offsets, scalar indices, and code points, not grapheme clusters |
| White_Space trim | 7 | Unicode whitespace versus BOM, zero-width space, and U+001F |
| Optional decimal counter | 6 | Empty text gets a default; signed zero remains an actual value |
| Binary64 text canonicalization | 6 | Signed underflow to zero, explicit exponents, and adjacent halfway rounding cases |

The independent Python oracle walks individual UTF-8 scalar encodings and
uses an explicit Unicode White_Space set. A few finite numeric conversions
are checked with exact known binary64 results. This does not establish
arbitrary float formatting, general grapheme segmentation, or locale parsing.

```sh
python research/scalar_workflow_corpus.py check
python research/scalar_workflow_corpus.py validate \
  --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz \
  --report ./scalar-workflow-evidence.json
```

Local Linux validation and offline replay do not approve a license, promote
records, or prove native backend or container execution.
