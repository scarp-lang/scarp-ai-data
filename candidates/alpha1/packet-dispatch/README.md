# Packet dispatch with named calls and nested patterns

Write an imported module that reconciles three packet forms. A measured
packet carries two integer samples and metadata (a text label and a flag).
For a positive flag, tally the sum; otherwise tally first minus second.
Offset the tally, multiply, and add delta. A supplied packet skips the
tally and offset but still scales and adds delta. A skipped packet returns
the label `"skipped"` and zero.

Take one required packet and one required offset. Default delta to offset
plus two, and multiplier to delta minus offset. Named arguments may arrive
in any order. Explicit arguments run once, in the caller's written order,
including arguments to the nested packet constructor; the final value
depends on the assigned parameters, not on their source order. Defaults
depend on already bound parameters and cannot read later ones. A zero
explicit multiplier is a value, not a request to use the default.

The reference implementation extracts the measured label and samples
through a variant arm containing nested record, fixed-array, and tuple
patterns. The static rejection fixtures distinguish call binding problems,
default scope/type errors, an incorrect array pattern shape, and duplicate
or unknown field/binding names. Rejections inside the imported module must
still be reported when the caller supplies only a skipped packet. Check the
primary and related byte spans, paths and Unicode scalar positions, not
just that the process returns failure.

```sh
python3 tools/check_packet_dispatch.py --compiler-archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz
python3 -m unittest discover -s tools -p 'test_packet_dispatch.py'
```

This is an original, unpromoted candidate. The qualification uses exact
fixed outputs and a Python argument/default oracle across permutations.
Syntax references are the official release's
[functions](https://github.com/scarp-lang/scarp/blob/1fb543716cdac3ecf99d271a071c3129cfc6ab86/docs/functions.md)
and
[variants](https://github.com/scarp-lang/scarp/blob/1fb543716cdac3ecf99d271a071c3129cfc6ab86/docs/development/source-variants.md).
Local Linux checks do not represent Docker, hosted CI, or license review.
