# Scarp alpha.1 CLI routing candidates

Four tasks and 14 isolated invocations cover default-entry precedence, targets
after `--`, redirected stdin and input files (including CRLF quota boundaries),
and distinctions between usage errors, manifest errors and source diagnostics.
Fixtures are original. Repository documentation is pinned by commit and blob.
Individual records still require license review and release evidence review.

```sh
python research/exec_corpus.py check
python research/exec_corpus.py validate --archive ./scarp-linux-x86_64.tar.gz --report ./exec-evidence.json
```

The Linux x86-64 replay checks the exact release checksum and binary version
before executing. Every invocation runs in a fresh temporary fixture directory.
The report records case IDs, observed output (with the temporary path
replaced), and a verdict, without mutating dataset eligibility. Use a separate
`--local-binary` run for offline development. The local comparison expects the
new manifest-specific diagnostic for an explicit directory without a manifest;
the published alpha.1 evidence expects E0038. This makes the intentional
diagnostic migration visible without relabeling either artifact.
