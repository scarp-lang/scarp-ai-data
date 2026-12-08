# Numerical windows and the cumulative resource ledger

This release-scoped candidate uses the official Scarp 0.0.8-alpha.1 x86-64 Linux compiler. Two playbooks distinguish immutable views from new numerical allocations: selecting a vector region and stitching it into a new allocation, and selecting an integer window before converting just the visible region to floats.

- A nested or empty view is not a new numerical buffer. An empty signed conversion allocates no elements.
- Each new finite or integer vector element consumes eight bytes from one cumulative max-vector-bytes budget. Ending a call or a block does not return the previously charged bytes.
- Initial literal admission takes precedence over the later call. The later call validates its view geometry before materializing its result.
- A failing command publishes no buffered stdout. The replay checks the diagnostic's exact UTF-8 byte span, scalar columns and matching lexical caller for duplicate source expressions.

Run the independent event ledger with python tools/check_window_resource_ledger.py --compiler-archive <pinned-linux-archive>. No generated cases are tracked, no physical memory or cross-platform guarantees are asserted, and this is not promoted corpus data.
