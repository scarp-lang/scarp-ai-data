# Research compiler evidence

The Dataset checks workflow runs a Linux research evidence job after the
structural matrix. The existing isolated Docker runner validates two separate
corpora, each using its checksum-pinned published compiler:

- `release.json`: release-specific executable tasks and diagnostic repairs
  using Scarp v0.0.8-alpha.1.
- `contrastive.json`: public evaluation candidate pairs using Scarp
  v0.0.7-alpha.5.

The workflow uploads attempted evidence even if a case disagrees with its
oracle. If a compiler or container could not start, there may be only a partial
artifact, without a complete manifest. The checks still fail if any case fails
or any required report is missing.

To replay an artifact, check out the full commit tested by the approved CI run.
For a pull request this is normally GitHub's tested merge commit, not the PR
head. Unpack the artifact into a separate directory and use its full approved
SHA (not a value blindly copied from the artifact):

```sh
python research/evidence_bundle.py verify ./downloaded-evidence --expected-head <40-character-commit>
```

Replay needs Python and Git, but not Docker or a network connection. It requires
clean tracked files, independently rechecks the canonical corpora, recomputes
case and record outcomes from both reports, verifies each report's bytes
against the manifest, and exits nonzero if either suite failed.

To regenerate evidence locally with Docker and network access, use a fresh
output directory:

```sh
python research/release_corpus.py validate --repo . --report reports/research/release.json
python research/contrastive.py validate --repo . --report reports/research/contrastive.json
python research/evidence_bundle.py seal reports/research --expected-head "$(git rev-parse HEAD)"
```

Consistent evidence binds results to corpus and report bytes, not to a proven
identity of the machine that produced them. Obtain the artifact through a
trusted workflow before treating it as execution evidence. A passing bundle
does not approve the license, publish records or promote a compiler release.

## Replay single-file candidate reports

The standalone combinatorics, lexical compatibility, lifetime control, modular
Fibonacci, population variance, quadratic symbols, raw text migration,
signed division, and exact text matching tools also support offline replay.
Use the same tool that generated the report, for example:

```sh
python research/combinatorics_corpus.py replay --report ./combinatorics-evidence.json
```

No compiler archive is needed for replay. The tool checks the canonical corpus
and pinned archive identity against the saved report, verifies the exact
ordered list of cases and expectations, and recalculates results from the
recorded stdout, stderr, exit status, or infrastructure error. Diagnostic
cases also check canonical locations when the task expects them. The reported
SHA-256 identifies the evidence bytes read by the replay.

A consistent report containing a failed case still exits nonzero. Replay
does not run Scarp, modify the report, independently establish who ran the
compiler, or validate a release dataset. These reports use the standalone local
runner; they are separate from the isolated Docker evidence bundle above.
