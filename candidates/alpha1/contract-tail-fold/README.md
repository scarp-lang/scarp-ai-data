# Tail folds with contracts and defaults

Track two independent limits in an effect-free tail fold: one physical
call frame and a logical call allowance. Every logical call still checks needs
conditions. In `advance`, supplying an explicit prefix only affects that
specific call, so a tail call that omits it computes a fresh default. In
`verify_limit`, a later accumulator may cross the precondition boundary;
the first visible diagnostic follows actual execution order.

The validator checks direct execution at a depth allowance of exactly one,
including a 2,500-transfer case. It distinguishes exhausted logical calls
from a violated contract and checks the bounded diagnostic trace, source byte
offsets and displayed scalar coordinates, along with atomic program output.
The independent oracle computes logical states without calling Scarp or keeping
recursive frames. A mutant that forwards the caller's prefix demonstrates why
defaults must be evaluated anew.

Run `python3 tools/check_inventory_and_tail.py --compiler-archive PATH`
from the repository root using the pinned official Linux x86-64 alpha.1
archive. The qualification does not measure the native stack or claim any
other compiler build has identical metering.
