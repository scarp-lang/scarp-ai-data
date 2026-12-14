# Module and symbol navigation on Scarp alpha.1

These are three original compiler-tooling qualification fixtures, not training
records that should be sent to distribution as-is. Produce JSON with
`scarp inspect symbols --json <entry>` and
`scarp inspect references --json <entry>`. Resolve numeric wire IDs to their
declaration locations before comparing results; the numeric IDs themselves
are not the exercise's semantic answer.

- **Shadowed binding and shared export:** Find which declaration each read and
  write of `amount` resolves to. Both calls to `step` resolve to one exported
  definition but the two namespace tokens refer to distinct aliases. The
  helper's parameter is not the same declaration as the public function's
  parameter, even though both are spelled `x`.
- **Same basename, distinct modules:** Resolve `compute` invoked through
  different import aliases, in two files both named `math.srp`. Do not key
  the graph by basenames or by function names.
- **Imported record builder:** Identify the imported function call and the
  referenced value, and distinguish the record constructor reference from
  the parameter reads in the builder. The release's report does not list
  record field names or type annotations as reference rows in this fixture.

## Authored expectations

Each JSON file gives annotated source lines and maps human module labels to
source paths. The validator removes annotations before compiling.

- `[[d:kind:label:owner:flag|token]]` marks the declaration named by that
  token. Use `public` or `mutable` flags where applicable; for an
  `import_alias`, supply its target module path instead of a flag.
- `[[r:kind:target|token]]` marks a reference to the declaration labeled
  `target`. Two marks that share a target still represent separate edges.

The annotations specify complete declaration/edge sets for the analyzed
release, not examples copied from a report. UTF-8 byte ranges and Unicode
scalar columns are computed separately. Replay repeats the three fixtures
after prepending a multibyte comment and relocating the project directory.
This covers Unicode within one source line and shifts of later lines.

```sh
python3 tools/check_navigation_graphs.py --compiler-archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz
python3 -m unittest discover -s tools -p 'test_navigation_graphs.py'
```

Runtime proof is the checksum-pinned official Linux archive and executable.
Syntax references: pinned release
[modules](https://github.com/scarp-lang/scarp/blob/1fb543716cdac3ecf99d271a071c3129cfc6ab86/docs/modules.md)
and
[record types](https://github.com/scarp-lang/scarp/blob/1fb543716cdac3ecf99d271a071c3129cfc6ab86/docs/development/source-records.md).
These fixtures do not claim editor/LSP parity, Windows/macOS behavior,
license review, or promotion.
