# Check the provenance of compiler citations

The curated and research corpora cite specific Scarp compiler files. A URL
or a well-formed SHA alone does not prove that a citation resolves. This
audit checks the real published tag commits, confirms every path is a regular
file in its pinned Git tree, and compares explicitly claimed blob IDs. It also
checks that the resolved blobs are present locally. Curated URL-only citations
are recorded with observed, not claimed, blob IDs. Generated seed records
with no source citations are outside this audit.

Fetch both published compiler tags once:

```sh
git init scarp-source
git -C scarp-source fetch --depth 1 https://github.com/scarp-lang/scarp.git refs/tags/v0.0.7-alpha.5:refs/tags/v0.0.7-alpha.5 refs/tags/v0.0.8-alpha.1:refs/tags/v0.0.8-alpha.1
```

Then run offline from the data repository:

```sh
python research/source_provenance.py ./scarp-source > provenance.json
```

If you already have both official Linux x86-64 release archives, pass them
with `--baseline-archive` and `--target-archive`. This also checks the
checksum-pinned bytes and verifies that the embedded build and release metadata
match the corresponding Git tag, target and version. It does not unpack the
archives or execute their binaries.

The JSON output binds the reviewed dataset bytes to the verified reference
locations. A successful audit proves neither that a citation is semantically
relevant nor that the source is licensed for every downstream use. It does
not validate corpus behavior or promote its records.
