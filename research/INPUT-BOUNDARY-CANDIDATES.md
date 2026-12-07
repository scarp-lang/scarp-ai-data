# Runtime input boundaries for Scarp v0.0.8-alpha.1

Four tasks exercise the published redirected and explicit interactive CLI:

| Task | Cases |
|---|---:|
| Detect real blank lines and separate EOF from a final unterminated line | 6 |
| Verify read-line fallbacks apply only at EOF | 6 |
| Check raw UTF-8/CRLF bytes, cumulative quota and selected EOF read counts | 7 |
| Preserve flushed prompts while discarding buffered output on invalid typed input or EOF | 8 |

The independent line oracle strips LF or one CR immediately before LF and
counts payload scalars and UTF-8 bytes separately. Interactive fixtures assert
exact stdout and structured diagnostic codes for Boolean, integer, decimal
and BigInt input. They use CLI subprocess pipes, not a real terminal. Invalid
UTF-8 byte sequences and host-reader fragmentation are outside this corpus.

```sh
python research/input_boundary_corpus.py check
python research/input_boundary_corpus.py validate \
  --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz \
  --report ./input-boundary-evidence.json
python research/input_boundary_corpus.py replay --report ./input-boundary-evidence.json
```

This reuses the local budget-corpus evidence schema and reviewed CLI fixture
runner. Offline replay does not execute Scarp. Local validation does not
approve a license, promote candidates or substitute for Docker or native QA.
