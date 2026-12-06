# Version-pinned raw text migration candidates

The four tasks and 15 cases cover Windows-style strings (not filesystem
access), exact CRLF/lone CR/LF preservation, the first hash of a fenced
raw literal on published alpha.1, and Unicode/control byte preservation.
Three negative cases assert the exact JSON byte span and Unicode-scalar
positions. The portable repairs don't need the fenced syntax.

```sh
python research/raw_text_migration_corpus.py check
python research/raw_text_migration_corpus.py validate --archive ./scarp-linux-x86_64.tar.gz --report ./raw-text-evidence.json
```

The published Linux compiler's first-hash rejection is a version boundary.
A separately identified local compiler can accept that same case and reproduce
the output of the portable escaped form. This is not a claim about release
promotion, licensing, native Windows, or Docker validation.
