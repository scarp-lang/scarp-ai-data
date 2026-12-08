# Propagation routes and postconditions

Two standalone candidates qualify explicit immutable propagation in Scarp 0.0.8-alpha.1 on Linux x86-64. Settlement carries a typed failure record through different Result success types; selection carries absence through string, integer, and tuple Option payloads. Each effect trace makes selected and skipped calls observable.

The independent oracle models which calls are admitted, not their output observed from Scarp. Both an explicit successful return and propagation of Err/None must pass the enclosing postcondition. A failing postcondition prevents presentation and discards buffered streams. With a tighter call limit, the failure moves to the exact unadmitted call, including the call inside the postcondition. The verifier checks the related lexical caller and exact UTF-8 spans and scalar columns.

Static negative fixtures preserve incompatible Result error types, Option-to-Result rejection, the prohibition of top-level propagation, and immutable-only propagation bindings. Executable behavioral mutants separately change a visited route or invert part of the return contract.

Run python tools/check_propagation_audit.py --compiler-archive <pinned-linux-archive>. Generated cases aren't tracked. These standalone candidates are not promoted and this check is neither hosted CI nor a portability claim.
