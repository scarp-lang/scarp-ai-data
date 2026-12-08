# Canonical four-symbol prefix code candidates

These original tasks teach stable Huffman-length selection, complete Kraft
validation, width-preserving encoding, and strict decoding using finite
source-level arrays. The supported alphabet is exactly four symbols and
every message has four symbols. A word stores both its explicit bit width
and a nonnegative integer payload, so leading zeroes are meaningful.

The deterministic tie rule uses the least leaf symbol in each component
when weights tie. This is independent of canonical code assignment,
which sorts by code length and then symbol. The Python oracle uses a
hierarchical priority queue, separate prefix search, and literal strings of
bits; it also checks minimum weighted cost by enumeration of all four-leaf
depth assignments. Neither format is presented as a real wire standard.

Run `python3 tools/check_prefix_code_candidates.py --archive PATH --report REPORT.json`
with the pinned official Linux x86-64 release archive. Repeat to a new path
to compare exact reports. Direct execution is not Docker or hosted CI,
distribution approval, or research candidate promotion.
