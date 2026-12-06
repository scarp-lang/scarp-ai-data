# Linux x86-64 interpreter/native parity, alpha.1

Six research tasks cover scalar branches, counted loops, direct calls,
short-circuit evaluation, immutable fixed-array snapshots, and the native
process-status boundary. They compare three distinct things: exact printed
interpreter integer, quiet successful native emission, and the resulting
native process status. Values outside 0–125 map to status 126, not a printed
integer and not a successful status 0.

From the AI Data repository root:

```text
python research/native_parity_corpus.py check
python research/native_parity_corpus.py validate --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz --report native-parity-evidence.json
```

Live validation executes only the exact bundled arithmetic fixtures and uses
the checksum-pinned published archive. It does not accept arbitrary submitted
source or execute a supplied native image. Every generated executable is
isolated in its own temporary directory and checked for supported format
before execution. This does not verify UEFI, Windows, or runtime traps.
The research fixtures remain candidates and are not automatically promoted.

To check saved validation output without a Scarp install:

```text
python research/native_parity_corpus.py replay --report native-parity-evidence.json
```

Replay checks the pinned archive and corpus identities, exact case inventory,
and all three recorded phases, then recomputes the outcomes. A passing replay
does not execute anything or establish the report's authenticity, the native
image's contents, or approval for the corpus. Use live validation for fresh
execution evidence.
