# Fixed ternary word structure on Scarp alpha.1

A nonnegative base-three integer and explicit length encode up to five symbols,
with the first symbol in the least-significant digit. Leading positions that
contain symbol zero are meaningful. Noncanonical encodings return `None`.

The candidates cover proper borders, overlapping pattern occurrences (including
every boundary for the empty pattern), shortest finite period without requiring
a divisibility condition, and earliest lexicographically minimal rotation
(returning its offset and the packed rotated word). They are review candidates,
not part of the published corpus. The independent verifier works with strings
and direct slicing rather than the Scarp packed-coordinate implementation.
