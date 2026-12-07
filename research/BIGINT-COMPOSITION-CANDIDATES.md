# BigInt composition candidates for Scarp v0.0.8-alpha.1

These five original tasks distinguish exact BigInt arithmetic from signed
i64 arithmetic and from parsing decimal text. The tests cross the asymmetric
i64 cube boundary: `(-2097152)^3` fits an integer, but `2097152^3` does not.
Inputs also include the i64 endpoints, signed and padded text, full
base-10-limb carry, coefficient signs, and polynomial cancellation.

| Task | Cases |
|---|---:|
| Widen an i64 before cubing | 7 |
| Cube an exact signed decimal integer string | 7 |
| Subtract neighboring cubes after widening | 7 |
| Evaluate a mixed-width cubic with Horner's method | 7 |
| BigInt typing and overflow repair | 7 |

The last group includes four repaired programs and three static E0015
diagnostic checks. A fourth broken program narrows the product by performing
machine-integer multiplication before conversion. It passes static
verification but fails at runtime with E0007; the corpus runs its repaired
version. The oracle computes signed cubes with Python integers, uses the
finite-difference identity `3*n*(n+1) + 1` for adjacent cubes, and evaluates
each monomial separately for the Horner task.

```sh
python research/bigint_composition_corpus.py check
python research/bigint_composition_corpus.py validate \
  --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz \
  --report ./bigint-composition-evidence.json
```

This validates against the checksum-pinned published Linux alpha.1 compiler,
not development or Docker execution. Candidate validation and licensing
status stay pending; passing local checks does not promote the dataset.
