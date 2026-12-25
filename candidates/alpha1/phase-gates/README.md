# Static validation, evaluation and replay

Compare the same authored input under three modes of the official alpha.1 Linux
compiler. `verify` loads the entire module graph and checks types, even an unused
private helper. It does not evaluate the runtime path. `check` evaluates selected
operations and enforces the shared runtime limits without replaying program
output or reading stdin. `exec` can consume redirected bytes and replays both
program streams only after normal completion.

The candidates demonstrate precondition-before-body, output-call allowance
before the output operand's evaluation, static checks preceding runtime limits,
dynamic fixed-array indexing, and the difference between selecting and skipping
an input call. Negative cases validate one JSON error, the exact diagnostic code,
byte and character coordinates, and related call or declaration positions.
They also verify that a previously queued stderr message never leaks on failure.

Run `python3 tools/check_phase_gates.py --compiler-archive PATH` from the
repository root. The verifier executes the checksum-pinned official release
binary directly. This is not a Docker test, promoted dataset or claim about
other versions or platforms.
