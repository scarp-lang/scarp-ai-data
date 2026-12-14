# Record assembly order and isolated selectors

A board has three independently permutable field initializers. Effectful initializers log their execution so the fixture can distinguish written evaluation order from canonical declaration order. The verifier checks the exact trace and the displayed record for all field permutations.

A caller's original board, a snapshot selected through nested tuple and array patterns, and mutable shadow bindings encounter both local edits and complete replacement. Each stays independent. A division failure aborts output even if earlier field initializers logged data. Duplicate bindings and nonexistent fields are rejected in a dead block by verify and retain exact diagnostic positions.

Run python tools/check_record_order.py --compiler-archive <pinned-linux-archive>. Verified against the actual 0.0.8-alpha.1 Linux x86-64 archive; this is a standalone candidate, not promoted data or a platform claim.
