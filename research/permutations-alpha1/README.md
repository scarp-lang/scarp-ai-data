# Four-symbol permutation training candidates (Scarp v0.0.8-alpha.1)

Five original research candidates teach ordered function composition, lexicographic
unranking, direct successor, inverse substitution, and cycle counting. The four-symbol
domain makes complete behavioral checks and small counterexamples possible.
These are not promoted datasets or private evaluation examples. The source
uses a four-element fixed array, not a variable-length permutation interface.

Run `python3 tools/check_permutation_candidates.py --archive PATH --report REPORT.json`
from the repository root using the exact published Linux x86-64 release archive
named in the manifest. The verifier checks the archive hash and build identity,
does not fetch anything, and runs only the checked-in source and bounded
generated harnesses directly against the release executable. It cross-checks
human-authored fixtures with Python's sorted permutation enumeration and
functional-graph connectivity, then runs generated cases and behavioral
mutation checks. No Docker, hosted CI, network isolation, licensing eligibility,
or approval for distribution is implied by that report.
