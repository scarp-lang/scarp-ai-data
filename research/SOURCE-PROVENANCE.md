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

## Audit all reviewed alpha.1 research candidates

`source_provenance.py` covers the three original cited corpora. The separate
alpha.1 inventory audit also checks the reviewed combinatorics, CLI routing,
lexical, lifetime, modular Fibonacci, module-boundary and runtime, native parity,
variance, quadratic, raw-text, signed-division, and text-matching candidate
files, alongside the original alpha.1 collection corpus. It needs only the
alpha.1 tag, not the baseline tag.

```sh
git init scarp-alpha1-source
git -C scarp-alpha1-source fetch --depth 1 https://github.com/scarp-lang/scarp.git refs/tags/v0.0.8-alpha.1:refs/tags/v0.0.8-alpha.1
python research/alpha1_provenance.py ./scarp-alpha1-source --report ./alpha1-provenance.json
```

The audit invokes each checked-in corpus reader and binds the canonical
bytes to explicit per-record source citations. It rejects missing inventory,
record ID reuse across corpora, mutable URL forms, and non-regular compiler
tree entries. For every unique cited blob it also recomputes the Git object
SHA-1 from the stored payload and Git blob header. This is a content identity
check, not a trust signature or an evaluation of each citation's relevance.

Optionally pass `--archive` with the official Linux x86-64 alpha.1 archive to
check artifact metadata and checksum too. The audit does not execute Scarp,
approve licensing, or promote any records. The scope is explicitly listed
in the tool so new research files are not silently treated as reviewed.
