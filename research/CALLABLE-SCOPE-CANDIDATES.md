# Named-call and scope candidates for Scarp v0.0.8-alpha.1

Four original tasks cover independent source-level behaviors:

| Task | Cases | Distinction |
|---|---:|---|
| Named call order | 7 | Effectful argument expressions run once, in source order; then values bind by name |
| Dependent defaults | 7 | A default sees the values of earlier arguments, including overrides; explicit zero is not omission |
| Fresh local frames | 7 | A callee's mutated parameter shadow does not change the caller's state |
| Scope and signature repairs | 8 | Broken and fixed pairs cover inaccessible bindings, forward default references, duplicate named arguments, and a missing return |

The corpus includes 25 exact-output cases and four checks of structured
diagnostic codes. Python generates outcomes without running Scarp: a left-to-right
trace models argument expression effects, while a closed-form sum checks fresh
frame behavior independently of the reference program's loop.

```sh
python research/callable_scope_corpus.py check
python research/callable_scope_corpus.py validate \
  --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz \
  --report ./callable-scope-evidence.json
```

This covers only published source-level named calls. It does not make claims
about host dynamic callable slots, nested functions, closures, or unpublished
syntax. The compiler replay is local Linux validation, not Docker or license
approval, and the candidates remain pending review.
