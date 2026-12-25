# Immutable ownership map candidates

Eight numbered cells model a small address-free arena. Zero means free and
tags one through three identify owners. This is an algorithm teaching model,
not Scarp's runtime allocator. It does not allocate native memory, use
pointers, or describe an external protocol.

The original research candidates cover aligned deterministic placement,
checked release, preflighted relocation with self-overlap, and linear
fragmentation statistics. Invalid arguments, valid no-fit requests, source
conflicts and destination conflicts remain distinct. Editing operations
publish a new immutable fixed array only after full preflight; the verifier
also prints and checks the original snapshot for successful and rejected
edits. Local execution keeps both licensing and promotion gates pending.

Run `python3 tools/check_space_map_candidates.py --archive PATH --report REPORT.json`
with the pinned Linux x86-64 Scarp v0.0.8-alpha.1 archive. The verifier uses
selected native property cases and explicitly discriminating, normally
executable wrong alternatives. This evidence is not a Docker/hosted CI
claim or a qualification of Scarp's memory manager.
