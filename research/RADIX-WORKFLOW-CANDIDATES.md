# Exact radix workflows for Scarp v0.0.8-alpha.1

Four original tasks test runtime BigInt conversion across radices 2 through 36:

- Rebase a large signed value, canonicalizing uppercase and redundant zeros.
- Pad the target magnitude without truncating or padding before a minus sign.
- Assign a signed radix token to a normalized nonnegative residue bucket.
- Join a signed high chunk to a fixed-width unsigned low chunk, respecting leading zeros.

Each task has six cases, including signed zero, non-power-of-two bases, values
beyond u128, and a modulus at the machine-integer endpoint. Independent
Python integer division and modulus generate exact expected text. The bucket
routine is ordinary integer arithmetic, not a security or hashing guarantee.

```sh
python research/radix_workflow_corpus.py check
python research/radix_workflow_corpus.py validate \
  --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz \
  --report ./radix-workflow-evidence.json
python research/radix_workflow_corpus.py replay --report ./radix-workflow-evidence.json
```

Local release verification does not imply Docker or native backend results,
a licensing decision, or dataset promotion.
