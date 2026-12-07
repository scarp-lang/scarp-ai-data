# Runtime budget boundary candidates for Scarp v0.0.8-alpha.1

Five tasks cover separate execution budgets. Each case fixes both the
program and the exact CLI limit; a passing error case must have the expected
structured diagnostic code, exit status, and no buffered stdout.

| Task | Cases | Boundary |
|---|---:|---|
| Empty counted loop | 7 | One below and at the published lowering's 3 + 3n steps |
| Short-circuit calls | 6 | Skipped calls need zero allowance, selected calls consume it |
| Selected output | 5 | Empty writes count across stdout and stderr; unreachable writes do not |
| Snapshot capture | 7 | UTF-8 byte lengths and cumulative capture; failure rolls back output |
| Array payload | 5 | Retired payload does not refund the budget; aliases share backing |

The array cases compare known working 256- and 512-byte allowances on the
pinned Linux release. These are test bounds, not claims about the exact
storage-size minimum or resident-memory measurements. Interpreter work and
snapshot rules are pinned to this release, not portable version guarantees.

```sh
python research/budget_boundary_corpus.py check
python research/budget_boundary_corpus.py validate \
  --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz \
  --report ./budget-boundary-evidence.json
python research/budget_boundary_corpus.py replay --report ./budget-boundary-evidence.json
```

Replay recomputes the results from the canonical cases and saved observations
without executing the compiler. A saved report is not proof of its executor's
identity. The records remain pending; neither local validation nor replay is
Docker validation, licensing approval, or dataset promotion.
