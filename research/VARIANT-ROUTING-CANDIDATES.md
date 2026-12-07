# Tagged-variant routing candidates for Scarp v0.0.8-alpha.1

Four original tasks distinguish tag dispatch, exhaustive and wildcard matches,
and nested record, tuple, and fixed-array payload patterns:

- Stock movement: 8 cases for receipt, shipment and payload-free audit.
- Probe measurement: 7 cases, including measured zero versus no reading,
  ignored middle samples, and signed offsets.
- Incident routing: 7 cases checking explicit tag dispatch even when two
  tags hold identical payloads, and a final wildcard for other tags.
- Match repair: 8 cases pairing broken programs with working fixes. The
  verifier distinguishes coverage errors (E0076) from a payload pattern
  incorrectly attached to a payload-free variant case (E0075).

The reference programs use `new Type::Case()` for a payload-free constructor
on the published alpha.1 binary. Matching the same tag uses `case Case`
without parentheses. The independent Python oracle uses plain tags and
ordinary destructuring and does not require the compiler to generate cases.

```sh
python research/variant_routing_corpus.py check
python research/variant_routing_corpus.py validate \
  --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz \
  --report ./variant-routing-evidence.json
```

Local validation uses the checksum-pinned Linux release. It is not Docker
validation, approval to publish the dataset, or a licensing decision.
