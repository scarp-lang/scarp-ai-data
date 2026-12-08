# Exact three-by-three binary linear algebra on Scarp alpha.1

Store matrix rows in consecutive three-bit groups, and within each row store
column zero in the least significant bit. The four candidates cover canonical
reduced row echelon form and rank, the full kernel set, the number and smallest
encoding of witnesses for a linear system, and matrix inversion. Singularity
means absence for inversion, while a valid infeasible system explicitly returns
a zero count and no witness.

The verifier recovers the row-space basis from an exhaustive set of linear row
combinations, rather than copying the Scarp row swaps. Other independent checks
enumerate the induced map. The candidate family is not promoted.
