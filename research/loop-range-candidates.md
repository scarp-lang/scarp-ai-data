# Scoped loop and range candidates for Scarp v0.0.8-alpha.1

| Task | Cases | Independent Python expectations |
| --- | ---: | --- |
| Filter a grid with outer repeat and inner while | 9 | Restricted index sets and a coordinate sum |
| Consume a low-bit prefix until a set-bit goal | 10 | Set positions in binary text and exact division by a power of two |
| Compare a captured repeat count with a live while guard | 8 | Arithmetic-series sum and ceiling division |
| Repair an immutable repeat index and a misplaced continue | 6 | Three precise diagnostic codes, three repaired stdout strings |

The tasks cover empty ranges, exclusive stopping boundaries, wide
legacy integers, changing loop bounds, and nearest-loop transfers. The while
fixtures advance before a possible continue. The diagnostic pairs show that
zero iterations do not bypass static checking. The references are original,
and the release commit and Git blob IDs cite the language rules they exercise.

From the repository root:

~~~sh
python research/loop_range_corpus.py check
python research/loop_range_corpus.py validate --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz --report loop-range-evidence.json
python research/loop_range_corpus.py replay --report loop-range-evidence.json
~~~

Live verification uses the checksum-pinned Linux x86-64 release. Replay
checks recorded output without running the executable. Neither result
implies native parity, container isolation, licensing approval, or promotion.
