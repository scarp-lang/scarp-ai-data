# Bounded matrix-chain plans

A ten-bit integer encodes five dimensions, each a two-bit field plus one.
They describe four compatible matrices. No matrix elements or matrix
allocations are needed: multiplying an (a\times b) by a (b\times c)
matrix costs exactly (abc) scalar products. The five plan ordinals are
`(((AB)C)D)`, `((A(BC))D)`, `((AB)(CD))`, `(A((BC)D))`, `(A(B(CD)))`.
A split of 1, 2, or 3 means that many original matrices lie to the left
of the final multiplication. The split mask uses bits 0, 1, and 2; the
separate feasible-plan mask uses each plan's ordinal. Source programs
enumerate the five algebraically expanded costs. The independent verifier
recursively enumerates binary trees and applies dimension-aware join costs.
These are pending, release-tested research candidates, not promoted data.
