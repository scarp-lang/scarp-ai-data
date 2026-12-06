# Lexical compatibility candidates for v0.0.8-alpha.1

Four diagnostic repair tasks cover BOM placement, a closing brace hidden in
a line comment, an invalid escape before a comment-like string, and a
block-comment rewrite for older compilers. Negative cases check exact UTF-8
byte spans and Unicode-scalar columns through the static JSON verifier.
Positive cases check stdin-free execution and exact output.

```text
python research/lexical_compatibility_corpus.py check
python research/lexical_compatibility_corpus.py validate --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz --report lexical-compatibility-evidence.json
```

Published alpha.1 rejects the block-comment case. A newer development
compiler accepting the same source is a compatibility boundary, not a
baseline failure. These stay as candidates, separate from release validation
and licensing approval.
