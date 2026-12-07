# Fixed-width numeric policy candidates for Scarp v0.0.8-alpha.1

The five source tasks separate mathematical values from stored bit patterns:

| Task | Cases |
|---|---:|
| i8 wrapping, saturation, and overflow-reporting addition | 7 |
| u16 subtraction and multiplication at both endpoints | 7 |
| i8 logical versus arithmetic shifts, rotations, and bit population | 7 |
| Decimal-text-to-u128 conversion and high-bit operations | 6 |
| Broken and repaired uses of width-qualified operands | 6 |

The independent oracle uses Python integers, explicit arithmetic bounds and
modular storage. Unit tests independently check the byte/signed interpretation
for all i8 additions and shifts. Source fixtures cover overflow flags and
signed endpoints, not machine-level overflow, implicit coercions, or host
wraparound. The u128 examples parse through BigInt before using width-specific
operations; they do not claim native 128-bit support.

```sh
python research/fixed_storage_corpus.py check
python research/fixed_storage_corpus.py validate \
  --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz \
  --report ./fixed-storage-evidence.json
```

Published Linux compiler validation does not represent native/Docker testing,
licensing approval, or candidate promotion.
