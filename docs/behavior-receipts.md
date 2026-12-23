# Scarp behavior receipts: review workflow

This track adds original, small standalone Scarp programs, their exact local
expectations, and reproducing tools. It is not a stable training release,
authoritative reference manual, or nonpublic holdout. It is separate from
the existing `datasets/individual` task format and from distribution tooling.

The archive-level SHA-256, executable-level SHA-256/length, annotated release
tag object, and peeled source commit are pinned independently in
[`pack.json`](../datasets/behavior/0.0.8-alpha.6/pack.json). The selected
interpreter is the official Windows x64 build of Scarp **v0.0.8-alpha.6**.
This pin does not change the older compiler configuration for existing tools.

## Run the review

Use Python 3.12 or later. No Python packages, model weights, shell plugins,
or downloaded dataset are required. The lint step runs anywhere with Python:

```text
python -B tools/check_behavior_pack.py lint
python -B -m unittest discover -s tools -p test_behavior_pack.py -v
python -B tools/check_behavior_pack.py overlap
```

To verify the actual interpretation of these files, obtain and authenticate
the specified compiler archive using the linked official release. Extract it
locally and supply the real executable, not an environment-dependent alias
or script. The replay tool checks its exact length, the SHA-256 of those actual
executable bytes, and the reported version before trusting its output.

Create a separate scratch directory. Keep the workspace and the scratch
directory on the intended local drive. For example:

```powershell
python -B tools/check_behavior_pack.py replay `
  --compiler 'E:/local-tools/scarp-0.0.8-alpha.6/scarp.exe' `
  --scratch 'E:/scarp-behavior-review' `
  --out 'E:/scarp-behavior-review/behavior-full.json'
```

Use absolute existing paths for the compiler and scratch. The destination
file must be new and outside the repository. It is never overwritten.
An explicitly chosen subset can be checked with `--only CASE`; a subset
receipt cannot be used to project the complete pack.

Model output, generated prose, and inferred language semantics are not
compiler receipts. If an example disagrees with the declared expectation,
the correct action is to inspect the exact static or runtime result and
revise the assertion with an explanation, not to relabel the case as passed.

## What a case observes

Each case directory has one `case.json` plus one `source.srp`. The metadata
names its family, manual review role, unique intent, targeted misconception,
and exact fixture digests. One case has one primary observation.

| Observation | Example | What is checked | What it does not establish |
| --- | --- | --- | --- |
| `static-pass` | A correctly typed statement with a print in its source | Empty stdout, empty stderr, successful verifier exit | That the print or any runtime path was executed |
| `static-diagnostic` | An undeclared name or unsupported token | Exit failure, structured severity/code, exact source position and selected message fragments | That all compilers emit the same error text |
| `execute` | A persistent update with retained old snapshot | Process exit zero, empty stderr, exact UTF-8 stdout, optional exact stdin | Every input, time complexity, native code quality, or another platform |

Example signals worth keeping separate:

- A numeric zero and an absent map key can share a fallback value. Check
  membership if the question is about presence.
- A statically accepted program can still fail when it runs. Verify does
  not emit ordinary program output, even if a print statement is visible.
- A diagnostic line ending or a UTF-8 byte span is not a JavaScript code-unit
  offset. A multibyte scalar must not be cut in the middle.
- A case that deliberately supplies no bytes and one with no input fixture
  are different propositions. Preserve intentional whitespace exactly.
- Case names, error codes, test source and expected output are separate
  fields because a diagnostic-like printed phrase is not a diagnostic.

## Successful source can have standard error

A process stream is not an exit classification. In this pack a valid program
may write a deliberate notice to standard error with `eprint` while still
exiting zero. Such a record declares the operation `execute-streams`.

- A present, empty `expected.stdout` means success requires exactly zero
  standard-output bytes. It is not the same as leaving a fixture undeclared.
- An `expected.stderr` file pins the independent standard-error stream.
  It must be present and nonempty for this operation.
- The runner compares both streams independently, not a timestamped or
  concatenated transcript. It never asserts how a terminal interleaves them.
- The diagnostic-specific operation still requires an unsuccessful static
  verification and a recognized structured diagnostic, not merely stderr.

Both expected digests are in the private review receipt and distinguish the
fixtures. Neither expected stream, its hash, nor a diagnostic answer is
part of the answer-omitting prompt projection. The task instead asks the
reader to predict each stream separately from the pinned source and optional
input. A future reviewer can verify that a formatting fix did not quietly
redirect the stream or modify the asserted bytes.

A normal exact-execution case expects empty standard error. Do not drop
unexpected standard error to turn a candidate into a passing one. Preserve
the original observed mismatch, then decide whether it is a source bug,
incorrect expectation, or a purposely changed review operation.

## Family separation and scope

Cases sharing concepts, a deliberately paired misconception, or a close
reference idea are assigned to a single named family. Counterparts must be
reciprocal and cannot cross family or descriptive split. The pack separates
`development` from `public-regression` to make review scope explicit.

The review runner checks exact source duplicates and simple formatting
copies. Its optional overlap report folds literal text and identifiers into
short source-shape windows. Treat the result as a human review shortlist only:
different algorithms can have similar token shapes, and equivalent solutions
can evade syntactic similarity checks. A zero flagged count does not
establish no derivative overlap or no prior model exposure.

The repository is public. Someone who can see it can read the expectations.
Calling a public-regression row “test” or omitting its expected result from a
projection does not make it a blinded or membership-private benchmark.

## Read receipts and preview prompts

Local receipt JSON records the pack and case digests, bounded command
arguments, observed exit, byte counts and hashes, and stripped diagnostic
coordinates. Paths are relative fixture names. Raw output streams,
absolute temporary paths, and case messages are not included in the receipt.

A complete exact receipt enables a **local** answer-omitting prompt projection.
It never certifies that the corpus is licensed for distribution or suitable
for training. The output index explicitly retains those denials. The
projection's request is still based on a public program and published fixture
input; the answer is omitted only from the projection itself.

```powershell
python -B tools/check_behavior_pack.py project-review `
  --receipt 'E:/scarp-behavior-review/behavior-full.json' `
  --split public-regression `
  --destination 'E:/scarp-behavior-review/behavior-review-regression'
```

Repeat into a different unused destination for the development partition.
The command preserves both review roles and excludes original answers,
diagnostic expectations, private paths, explanation labels, and individual
receipt digests from prompt records.

To compare two exact complete receipts from separately pinned local source
snapshots:

```powershell
python -B tools/check_behavior_pack.py --pack 'E:/new-pack' compare-receipts `
  --before-pack 'E:/old-pack' `
  --before 'E:/scarp-behavior-review/behavior-before.json' `
  --after 'E:/scarp-behavior-review/behavior-after.json'
```

The report identifies newly added and removed case IDs, edits to input,
edits to declared expectation, and changes of family or descriptive
partition. A change in a fixture or group is not automatically a compiler
regression. Neither a hash nor a comparison report is a signature from an
independent reviewer.

## Receipt boundary, provenance and publication

The interpreter is launched directly, with a bounded stdout/stderr capture,
a timeout, no ambient credential environment, and only files created from the
declared review case in its disposable subdirectory. This is not a full OS
sandbox and is not an invitation to replay untrusted outside code. Explicitly
review new source, avoid importing user files, and keep public proof claims
within the actual result.

The cases are first-party original work staged for review. No external code,
private code, or another repository's examples are imported. Data-license
review remains pending. The repository software license and public visibility
do not independently establish terms for a combined trained/distributed
dataset. This track does not publish to Hugging Face, start model training,
declare a benchmark independent, or change the current historical dataset.

## Repeat a review without silently changing the fixtures

Before comparing runs, keep the old pack and its receipt together in separate
local directories. Checking out a new branch over the old directory does
not preserve the old source. The receipt stores digests, not the programs
and input needed to reconstruct a snapshot.

1. Lint the current pack first. Correct the manifest or case directories
   rather than editing a saved receipt.
2. Replay against the pinned Windows compiler. A new compiler version needs
   a separately identified pack and should not inherit an old exact receipt.
3. Keep failed receipts for diagnosis. The projection deliberately requires
   a complete passing receipt; rerunning only a failed subset is useful for
   debugging but cannot produce the complete review bundle.
4. Regenerate into a new directory. Compare against the prior receipt only
   with both original snapshots available.
5. Verify the resulting review bundle whenever it is handed to another
   local reviewer. This detects edited manifests as well as edited prompts.

Run verification from the same checkout and pass the same descriptive
partition you used to generate that directory:

    python -B tools/check_behavior_pack.py verify-projection --receipt 'E:/scarp-behavior-review/behavior-full.json' --split public-regression --directory 'E:/scarp-behavior-review/behavior-review-regression'

Expect an exact_local_match status. The verifier rebuilds the expected two
files from the pinned pack and complete receipt, then compares their exact
bytes. Editing the prompt and recomputing its hash inside the bundle does
not make the changed bundle valid. A directory with extra files is refused
rather than interpreting a second file as part of the reviewed delivery.

### Triage a stream or diagnostic mismatch

A byte-count change with similar human-visible output can come from an
added newline, leading or trailing spaces, or a change in the output
channel. Compare the two streams independently before updating an output
fixture. Several input cases intentionally preserve outer spaces; editor
settings must not rewrite their saved input.

For a structured diagnostic mismatch, compare the selected code first and
then the related span. UTF-8 byte offsets and Unicode scalar positions are
different when multibyte characters precede that span. A correct-looking
message does not establish that a highlight points to the right character.

A projection verification is evidence about the local generated files only.
It does not qualify a model, make the public fixtures blind, or authorize
publishing the projected files.
