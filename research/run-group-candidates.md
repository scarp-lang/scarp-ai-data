# Stable consecutive measurement groups

This alpha.1 candidate aggregates ordered readings by consecutive label,
not by global key. Each output identifies its label, all events in its run,
how many measurements were supplied and their signed sum. Duplicate
measurements count separately; an observed zero counts as measured; and
a missing event's placeholder cannot influence the sum. Empty labels,
Unicode composition differences, opposite signed integer endpoints and
reappearing labels have distinct executable cases.

The independent oracle groups with Python's groupby, tested against
transitions and prefix differences. The reference uses Scarp typed lists
and tuple fields and assumes every intermediate signed sum is representable.

~~~sh
python research/run_group_corpus.py check
python research/run_group_corpus.py validate --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz --report run-group-evidence.json
python research/run_group_corpus.py replay --report run-group-evidence.json
~~~

The archive is pinned to the official Linux interpreter. Local execution
and evidence replay do not approve licensing, promotion or native parity.
