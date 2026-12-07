# Option and Result composition for Scarp v0.0.8-alpha.1

Four original candidate tasks test the published immutable-binding
question-mark syntax:

| Task | Cases | Behavior |
|---|---:|---|
| Combine two Options | 7 | Either missing input propagates; zero can be a present value |
| Process a Result pipeline | 7 | Stop at the first error and trace only stages actually run |
| Preserve a nominal error | 7 | Change the successful payload from integer to Boolean without changing the error's record fields |
| Repair propagation errors | 6 | Three broken and repaired pairs distinguish an invalid wrapper or error type |

The diagnostic cases compare the primary question mark and related function
name using UTF-8 byte spans and scalar columns. They include multibyte text
before the token, a CRLF source, a combining character, and Unicode messages.
The examples do not assume a question mark is legal in arbitrary expressions
or that early-return paths have any particular allocation cost.

```sh
python research/propagation_composition_corpus.py check
python research/propagation_composition_corpus.py validate \
  --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz \
  --report ./propagation-composition-evidence.json
```

Local Linux compiler verification does not imply Docker acceptance, licensing
approval, or dataset promotion.
