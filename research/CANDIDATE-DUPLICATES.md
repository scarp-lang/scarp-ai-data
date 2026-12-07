# Audit exact duplicates in alpha.1 research candidates

`corpus_gate.py` checks for overlap between training and evaluation.
`candidate_duplicates.py` checks a different problem: multiple rows or
case IDs that ask the pinned alpha.1 single-file runner to execute or verify
the same exact program. It audits ten existing candidate corpora by default
and accepts explicit, canonical JSONL additions.

```sh
python research/candidate_duplicates.py
python research/candidate_duplicates.py \
  --candidate ./research/datasets/v008-variant-routing.jsonl
```

Every match reports stable case locators, invocation hashes, and expectation
hashes. Identical invocation bytes do not become different just because
a case changes its ID, title, or explanatory arguments. Reports classify
identical expectations, conflicting expectations, or diagnostics that agree
on the code but specify different levels of detail. Any exact duplicate
group exits nonzero so a maintainer can decide whether to consolidate it
or keep a deliberately repeated case outside the audited inventory.
Changing the command from `exec` to `verify` changes the invocation.

Program bytes are compared exactly, including whitespace and literal
contents. A separate advisory pairs CRLF/LF variants without failing the
audit: a line ending inside a literal can be meaningful, and diagnostic
coordinates use source bytes. This audit does not prove two different
programs have different behavior or detect renamed-equivalent implementations.

The audit accepts at most 1,024 cases, 256 KiB per corpus, and 4 MiB of
canonical input across all corpora. There can be up to 16 explicit additions;
the aggregate cap still applies regardless of the number of input files.

The report contains no program source. This read-only check does not execute
Scarp, audit native or multi-file scenarios, edit inputs, or approve licensing
or publication. To investigate a reported group, find the listed corpus,
record, and case IDs and compare their checked-in source and intended coverage.
