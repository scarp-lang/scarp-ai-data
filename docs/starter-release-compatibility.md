# Replay the historical starter corpus on alpha.2

The ten historical starter records still declare **Scarp 0.0.8-alpha.1**.
This optional check asks one narrower question: do those exact records
produce the same expected behavior with the official Linux x64
0.0.8-alpha.2 compiler? It does not repin the records, change their
review status, or add records to a distribution or model workflow.

The [separate compatibility manifest](../config/starter-compatibility.json)
pins the dataset source revision, the ten record hashes, their 112 case
counts, and both official archives and executables. The historical
[repository compiler pin](../config/compiler.json), regular dataset
workflow, and distribution scope are unchanged.

## Run on Linux x64

Download the official Linux x64 archives listed in the manifest. No
installer or new Python dependency is needed. The check uses only the
supplied archives and does not download or publish anything.

```sh
python3 tools/check_starter_release_compatibility.py \
  --alpha1-archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz \
  --alpha2-archive /path/to/scarp-0.0.8-alpha.2-x86_64-unknown-linux-gnu.tar.gz \
  > /path/to/starter-compatibility.json
```

Each archive's SHA-256, packaged executable SHA-256, build commit, target,
and actual version must match. Both artifacts and every listed record
are checked before running either compiler. Every fixture runs a static
`verify` followed by an `exec` with a 100,000-step limit and a
10-second timeout per CLI invocation. An execution result matches only
when its exit code, stdout, and stderr all equal the stored expectations.
Static verification must also succeed with no output.

Exit code `0` means every case matched on both releases; `1` means the
JSON contains a mismatch; `2` means a required artifact, input, or
environment check blocked the replay. The JSON identifies both compiler
builds, the record inventory, the generated source hashes and result
digests. A plain run does not write to the corpus. The replay uses local
processes on explicitly checksum-pinned historical inputs, not the
repository's separate Docker-based validation workflow.

A passing report covers only these 112 curated cases, not every
historical candidate, generated property case, platform, or language
feature. It is compatibility evidence only. Data licensing, formal
validation, and publication still require their normal reviews.
