# Extended Hamming code evidence

These four bounded research candidates use the extended Hamming (8,4)
code: encode a nibble; decode an octet under the single-error-correction,
double-error-detection guarantee; report uniqueness under an erasure mask;
and minimize bitwise mismatch costs under a supplied trust mask.

Bit positions are zero-based. The systematic data bits occupy positions
2, 4, 5, and 6, with the least significant payload bit first.
Ordinary parity bits are 0, 1, and 3; bit 7 enforces even overall parity.
A hard decoder may miscorrect words corrupted at three or more positions;
it does not authenticate data or identify the actual original payload
when the channel guarantee does not hold. The weighted decoder preserves
the number of minimizers instead of silently treating a tie as unique.

The oracle enumerates all octets satisfying a fixed parity-check matrix,
checks exact codeword distances independently, and verifies all hard inputs.
The native erasure trials cover every octet under every mask with up to two
unknown bits, and representative larger masks. Independent properties check
all correctable three-erasure patterns on clean codewords.

```sh
python3 -m unittest discover -s tools -p 'test_ecc_candidates.py'
python3 tools/check_ecc_candidates.py --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz --report /tmp/ecc-report.json
```

This is research evidence, not a dataset publication or license review.
