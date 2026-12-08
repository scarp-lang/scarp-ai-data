# Captured values and selected output release

Queue original and intermediate immutable arrays, then replace the mutable
binding through an imported helper. The recorded output must keep the exact
array passed to it rather than reading the final binding. The workload writes
UTF-8 and raw stderr beside stdout, with two opportunities to flush either
stream. Some cases fail after both flush sites and some finish normally.

The pinned Linux alpha.1 executable's `exec` releases only the specified
stream at an explicit flush even without `--interactive`. Legacy `run`
requires the flag to publish that same prefix before a later error.
`check` evaluates without program output. A later division failure must leave
unflushed program output suppressed, with the JSON diagnostic following any
previously published stderr. The harness tests both distinct pipes and several
successful transcript orderings with stderr redirected into stdout.

Run `python3 tools/check_flush_snapshots.py --compiler-archive PATH` with the
checksum-pinned official Linux x86-64 alpha.1 archive. The program does not
read stdin or use a terminal. The matrix doesn't assert behavior on other
platforms or releases, and its candidates are not promoted.
