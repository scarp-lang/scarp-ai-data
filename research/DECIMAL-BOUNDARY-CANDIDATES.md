# Exact decimal boundary candidates for Scarp v0.0.8-alpha.1

This release-specific set adds six original tasks and 44 executable cases:

| Task | Cases | Distinction tested |
|---|---:|---|
| Canonical display | 7 | Signed zero, redundant padding, 28-digit coefficient, 18-place scale |
| Cross-scale order | 7 | Numerically equal alternate spellings; distinct values a binary float can collapse |
| All rounding modes | 8 | Signed ties, a value just below a tie, carries, fixed padding |
| Single final round | 7 | Surcharge on the net amount after rebate; no intermediate rounding |
| Terminating division | 7 | Factor cancellation, fractional divisors, and the minimum positive quantum |
| Guarded integer conversion | 8 | Inclusive i64 endpoints, adjacent out-of-range values, and nonzero fractions |

The Python standard-library oracle holds exact rational values as integers
over an integer denominator. It compares twice the remainder to the
denominator to distinguish exact halves from nearby values. The test suite
also compares these outcomes against a separate Decimal quantization
implementation. Answers do not depend on executing Scarp when generating
the corpus. The references use only the exact decimal surface published at
`1fb543716cdac3ecf99d271a071c3129cfc6ab86`.

Run the offline gate and the Linux x86-64 release replay:

```sh
python research/decimal_boundary_corpus.py check
python research/decimal_boundary_corpus.py validate \
  --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz \
  --report ./decimal-boundary-evidence.json
```

The archive must match the checked-in release pin. To regenerate, run
`python research/decimal_boundary_corpus.py generate --input ./new-decimal-boundaries.jsonl`.
Output paths must not already exist.

These records are experimental training candidates. A passing local release
replay is not a Docker run, live CI, license approval, or promotion into a
release dataset.
