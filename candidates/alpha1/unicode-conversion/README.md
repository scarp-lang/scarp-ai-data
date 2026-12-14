# Unicode labels and strict decimal fields

This qualification covers exact Unicode label transformation and explicit ASCII decimal conversion in the official 0.0.8-alpha.1 Linux x86-64 compiler. It is a standalone candidate, not promoted data.

- Trim only Unicode White_Space, retaining BOM, zero-width space, and all non-whitespace interior scalars.
- Replace exact non-overlapping substrings once, without normalization or reprocessing replacements. Empty patterns are rejected even for empty labels.
- Parse only an optional ASCII sign and nonempty ASCII digit sequence, with exact signed 64-bit bounds. Explicit trimming, grammar failure, and range failure remain distinct.
- Structured faults identify the selected argument expression and lexical caller using UTF-8 byte offsets and scalar columns. A late fault leaves buffered program streams uncommitted.

The Python validator coverage includes combining marks, mixed Unicode widths, escaped source control scalars, signed zero in integer text, and out-of-range values. It uses an independent whitespace table, separator split/join, arbitrary-precision integer bounds, named hand cases, and executable behavior mutants.

Run python tools/check_unicode_conversion.py --compiler-archive <pinned-linux-archive>. No generated cases or host-specific outcomes are tracked.
