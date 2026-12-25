# Read selected frames from a strict UTF-8 stdin stream

Implement `receipt` in an imported Scarp module. Read an optional command
line, defaulting to `stop` only at EOF. Report the command. On `stop` or an
empty command, return without reading more bytes as text.

- `single` consumes one optional payload, defaulting to `default` at EOF.
- `pair` consumes a mandatory fallback payload and then an optional primary
  payload. Use the first as fallback only at EOF. The fallback expression is
  eager, so invalid UTF-8 on that line wins over a valid second line.
- `probe` consumes a mandatory status line, then a mandatory payload only
  if the status is `go`. The short-circuit expression must not consume any
  status line in another mode. Unknown commands report `ignored`.

For a selected payload, print both its Unicode scalar and UTF-8 byte lengths,
then show the original text between brackets. Preserve NULs, bare CR, and
combined or decomposed characters. Remove CR only as part of CRLF. An empty
present line is not EOF. Do not convert malformed data to replacement text or
apply a fallback to an encoding error. Bytes after required reads must not
affect the result when their lines are never decoded. On failure neither
provisional stdout nor stderr should escape. Check the imported read site
and the caller's related location in the JSON diagnostic.

```sh
python3 tools/check_framed_stdin.py --compiler-archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz
python3 -m unittest discover -s tools -p 'test_framed_stdin.py'
```

The oracle qualifies raw redirected stdin in the pinned Linux release,
not an interactive console or prescribed kernel read boundaries. See the
pinned Scarp [input documentation](https://github.com/scarp-lang/scarp/blob/1fb543716cdac3ecf99d271a071c3129cfc6ab86/docs/program-input.md).
This original exercise is a candidate, not a promoted dataset entry.
