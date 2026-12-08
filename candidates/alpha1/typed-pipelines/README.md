# Typed pipeline candidates for Scarp 0.0.8-alpha.1

Three original source-code tasks, intended as training candidates. The Scarp
files here are reference solutions; the fixed examples and executable oracles
are in `tools/check_typed_pipelines.py`. The task prompts below can be supplied
without the reference solutions. The matrix checks and source mutants are
qualification fixtures, not extra training records or a private benchmark.

## Select a quote without treating invalid as absent

Implement `quote` in a module. Accept an optional manual price, an optional
catalog price, and an inclusive lower and upper bound. Reject inverted bounds
with a precondition, even if both prices are absent. Otherwise select the
manual price when present, falling back to the catalog only if the manual
price is absent. If the selected price is outside the range, return an error
naming its origin. If neither price is supplied, succeed with an absent value.
Use `result<option<integer>, string>` so a failed price and an absent price
cannot be confused. Zero is a possible price, not a sentinel.

## Issue a ticket while keeping the first failing stage

Implement `issue` with one imported module for identity validation. The
identity function returns a nominal `Badge` record with the valid integer ID
and unmodified label. First reject nonpositive IDs, then reject empty labels,
then reject a copy count outside 0 through 4 inclusive. Preserve the first
error using `?` across the imported function and the local count check.
On success, concatenate the requested number of copies separated by `|`.
A requested count of zero succeeds with an empty string. Keep Unicode,
embedded separators, and newlines in the label verbatim.

## Return the chosen source alongside its generic payload

Implement generic `choose<T>`. Accept a fresh value, a cached value, both of
type `option<T>`, and a boolean cache policy. Prefer any present fresh value.
Otherwise use a cached value only when permitted and present. Return a tuple
containing its origin (`"fresh"`, `"cached"` or `"missing"`) and the selected
`option<T>`. The result payload remains the original type across the module
boundary. Exercise integer, string and boolean instantiations. Distinguish
an empty string, zero, and false from absence.

## Replay the candidates

From the repository root, run:

```sh
python3 tools/check_typed_pipelines.py --compiler-archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz
python3 -m unittest discover -s tools
```

This command verifies the release archive and its executable separately and
uses local Linux x86-64 execution. The exact compiler source pin is
`1fb543716cdac3ecf99d271a071c3129cfc6ab86`. The source references copied neither
examples nor tests. See the release's
[functions](https://github.com/scarp-lang/scarp/blob/1fb543716cdac3ecf99d271a071c3129cfc6ab86/docs/functions.md),
[generic functions](https://github.com/scarp-lang/scarp/blob/1fb543716cdac3ecf99d271a071c3129cfc6ab86/docs/generic-functions.md),
[records](https://github.com/scarp-lang/scarp/blob/1fb543716cdac3ecf99d271a071c3129cfc6ab86/docs/development/source-records.md),
and [variants](https://github.com/scarp-lang/scarp/blob/1fb543716cdac3ecf99d271a071c3129cfc6ab86/docs/development/source-variants.md).
Qualification does not imply Docker, hosted CI, a distribution change,
license review, or promotion to the individual dataset inventory.
