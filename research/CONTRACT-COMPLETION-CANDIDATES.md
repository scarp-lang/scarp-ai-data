# Contract completion candidates for Scarp v0.0.8-alpha.1

Four tasks exercise the runtime contract path, not just static acceptance:

| Task | Cases | What is checked |
|---|---:|---|
| Entry and completion order | 6 | Failed needs takes precedence; a violated needs or ensures discards buffered output |
| Original parameter bindings | 5 | Local shadowing does not change the value seen by a postcondition |
| Unit completion | 5 | A bare return and fallthrough both run ensures |
| Returned array snapshot | 6 | A captured immutable snapshot remains unchanged; the contract checks values rather than backing identity |

Failure cases check E0026, the exact needs/ensures diagnostic message, half-open
UTF-8 byte ranges and scalar columns at the clause and call site. They also
reject leaked buffered stdout or extra stderr text. One set carries multibyte
and combining text in a CRLF fixture.

```sh
python research/contract_completion_corpus.py check
python research/contract_completion_corpus.py validate \
  --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz \
  --report ./contract-evidence.json
python research/contract_completion_corpus.py replay --report ./contract-evidence.json
```

This reuses the local budget-corpus report header and the reviewed CLI fixture
runner. Replay checks the saved observations but cannot prove who ran them.
Candidates stay pending. This is not a native compiler, Docker, or license
verification.
