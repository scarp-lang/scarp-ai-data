# Numeric properties for alpha.1 references

The five numeric release-corpus tasks already have independently calculated,
checked-in examples. This audit adds deterministic **test inputs**, not
training records. Its seed is derived from domain-separated SHA-256 values,
and each of the five families has 24 cases beyond its checked-in programs.

| Family | Additional checks |
| --- | --- |
| Euclidean phase | Minimum signed inputs, maximal positive periods and bound/reconstruction invariants |
| Rational ordering | Equal ratios at different scales and adjacent near-equal fractions a float cannot distinguish |
| Binomial coefficients | Exact large coefficients, symmetry-oriented cases and Pascal identities |
| Nibble replacement | Every offset, including the sign nibble, plus required bit clearing |
| Tensor row Gram matrix | Exact binary-fraction inputs, dependent rows, symmetry and a nonnegative determinant |

Compute deterministic inventory without Python dependencies, network or compiler:

```sh
python research/numeric_property_audit.py
```

Run compiled checks on a Linux x86-64 host with the published Scarp
v0.0.8-alpha.1 archive:

```sh
python research/numeric_property_audit.py --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz
```

The command checks the archive SHA-256, extracts only the regular compiler
binary into a temporary directory, and checks its version before execution.
This native mode is for the reviewed repository code only, not submitted
solutions; it does not provide a Docker isolation claim. Runtime findings are
separate from dataset and licensing reviews.

Each family also has one deliberately flawed implementation. It is only
considered rejected when a case runs successfully with no stderr but disagrees
with the independent oracle. A mutant that merely fails to compile does not
demonstrate that a generated case distinguishes it. Implementation changes
that invalidate a reviewed mutation site require reviewing that mutation.
