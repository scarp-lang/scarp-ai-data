# Published alpha.1 module runtime diagnostic candidates

These tasks distinguish a primary location in the defining module from
related callsite owners ordered from inner to outer. The cases check
division and contracts through imports, paired with successful runs to
confirm that output is committed only when appropriate. They do not depend
on the diagnostic messages containing absolute file paths.

```text
python research/module_runtime_corpus.py check
python research/module_runtime_corpus.py validate --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz --report module-runtime-evidence.json
python research/module_runtime_corpus.py replay --report module-runtime-evidence.json
```

The validator invokes execution with JSON errors for runtime failures. The
older module corpus continues to use static verification for expected
compile errors. Replay recomputes outcomes from normalized observations
and does not execute the compiler or prove report authenticity. These
remain candidates, not licensing or release approval.
