# Score proposed Scarp solutions

`score_submissions.py` checks a proposed function against the checked-in,
version-pinned release cases for that task. It never substitutes the repository's
reference solution or trusts expected output supplied by a submitter.

Provide a UTF-8 JSONL file with one object per task, with exactly two keys:
`task_id` identifies a release corpus coding task and `source` contains the
Scarp function (or definitions needed by it). Diagnostic repair entries are not
scored by this command.

```json
{"task_id":"scarp-v008-euclidean-phase","source":"pure funcra phase(index: integer, period: integer) -> integer { bind r = index % period; if r < 0 { return r + period; } return r; }\n"}
```

Run with Python, Docker, and access to the pinned official Linux release:

```sh
python research/score_submissions.py answers.jsonl --report candidate-score.json
```

Add `--require-all` to require every scoreable task. Otherwise unsubmitted tasks
are explicitly listed in the report and are not counted as passing. Invalid
input fails before the compiler starts. Files and individual programs have
bounded sizes. Execution uses the existing read-only, no-network, resource-
limited Docker container with a fixed compiler version and bounded Scarp steps.

Each case compares exit code, stdout and stderr with the independent expected
result. A container timeout or execution infrastructure failure is reported
separately from a wrong solution, and either makes the command exit nonzero.
The command writes a new report only; it never overwrites an existing report
or changes a dataset. The report contains exact corpus, submission and assembled
source digests, plus the observable outcomes.

Cases are visible, so passing them does not establish general correctness or
an independent model benchmark. Reports are not licensing, release, or dataset
promotion approvals.
