# Versioned inventory candidates

Implement snapshots of a named inventory. An edit at a given key either appends
a signed quantity to that key's trail or removes the key. Query an explicitly
selected prior version, not the latest version. Distinguish a missing key from a
present key whose total is zero. Preserve trail order and exact Unicode key
identity; do not normalize composed and decomposed keys together.

- `cell.srp`: public record type plus a pure persistent update.
- `write.srp` and `read.srp`: separate module paths reach one canonical type.
- `counterfeit.srp`: same fields and type spelling, different public nominal
  declaration. It must not satisfy the reader's typed argument.

For example, append 3, append −3, remove, then append −7 at the same key.
The second snapshot still holds a present zero with trail `[3, -3]`;
the third has no value, and the fourth has only `[-7]`. The independent
oracle queries only edits before the selected version and finds the latest
delete boundary. The tool exercises old versions out of order and two mutants
that respectively lose trails and silently retain removed values.

Run `python3 tools/check_inventory_and_tail.py --compiler-archive PATH`
from the repository root using the pinned official Linux x86-64 alpha.1
archive. These are candidates, not promoted or cross-platform-qualified data.
