# Module JSON inventory candidates for Scarp v0.0.8-alpha.1

Four original tasks exercise the published module inspection entry point:

| Task | Cases | Behavior |
|---|---:|---|
| Canonical aliases | 3 | Alias edges and original spellings stay separate; canonical dependency IDs deduplicate |
| Signature schema | 4 | Private scalar, tuple, and array signatures select the matching schema and preserve exact field types and spans |
| No runtime execution | 4 | Inspection can load a divide-by-zero expression, a nonterminating loop, and a print statement without running them; explicit dash filenames work |
| Static failures | 3 | Privacy, bad imported typing, and missing modules fail without publishing partial JSON |

The reference inventory derives half-open UTF-8 byte spans directly from each
source fixture. Live validation compares the full structured JSON after
relativizing the known source paths; it does not discard unknown fields
or unexpected imports. Diagnostic cases compare the code, source owner,
and absence of a partial inventory.

```sh
python research/module_inventory_corpus.py check
python research/module_inventory_corpus.py validate \
  --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz \
  --report ./module-inventory-evidence.json
python research/module_inventory_corpus.py replay --report ./module-inventory-evidence.json
```

The live checks invoke the published Linux `modules --json` CLI. Offline
replay verifies the saved observations against the candidate definitions;
it does not execute Scarp or independently attest that the recorded program
ran. The candidates remain pending review and local validation is not a
licensing decision or a dataset release.
