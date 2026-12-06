# Scarp population variance candidates

Four alpha.1-pinned tasks (20 cases) cover row reduction, strided VJPs,
reverse-mode primal and gradient cells, and portable fixed-offset precentering.
Cases compare numeric values with a stated relative tolerance rather than
depending on a shortest-decimal formatter. The independent Python oracle
uses exact rational pairwise differences; all fixture numbers are interpreted
as their stored binary floating-point values.

```sh
python research/population_variance_corpus.py check
python research/population_variance_corpus.py validate --archive ./scarp-linux-x86_64.tar.gz --report ./variance-evidence.json
```

The portable workaround subtracts a fixed offset before building the tensor;
it is not an assertion that published alpha.1 performs shifted centering
internally. The Linux CLI report does not authorize licensing, record
promotion, platform parity, or training use. No published records are edited.
