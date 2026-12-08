# Null-marked symbolic tree tapes

A seven-token tape encodes exactly three binary tree nodes in preorder.
A positive token from 1 to 3 is a node label. A zero marks one null child.
A valid tape completely consumes one tree with no surplus or missing tokens;
labels need not be unique.

The candidates report height, leaf count and label sum; locate a subtree's
exact token extent; mirror a tree; and find lowest common ancestor by
non-null preorder ordinal. Ordinals identify nodes, not values. The Scarp
programs validate slot counts before indexing and operate on immutable fixed
arrays. The independent oracle parses an object tree recursively, traverses
that tree, and checks original input aliases after both success and rejection.

Run `python3 tools/check_preorder_tree_candidates.py --archive PATH --report REPORT.json`
against the pinned official Linux x86-64 Scarp 0.0.8-alpha.1. This validates
a bounded teaching encoding, not Scarp's syntax parser or a real interchange
standard. Results do not imply hosted CI, Docker, licensing or promotion.
