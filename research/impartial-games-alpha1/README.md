# Tiny impartial games on Scarp alpha.1

For three ordered heaps from zero through eight, these candidates count moves
that force an opposing loss and report the earliest such move ordered by heap
index, then by size remaining. Ordinary Nim ends in a loss for the player
unable to move; misère Nim instead awards victory to that player. The all-zero
position has no moves in either rule. The subtraction variant permits removing
one, three or four counters from exactly one heap per turn.

A separate candidate computes the nimber of a single subtraction heap using
a bounded base-four table. The verifier independently enumerates game trees
with cached win/loss or mex evaluation. Candidate validation and licensing
remain pending; this family is not promoted to the published corpus.
