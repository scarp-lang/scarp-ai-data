# Exact four-party apportionment

The four Scarp research tasks compute Hamilton's largest remainders,
D'Hondt divisors, Sainte-Laguë odd divisors, and an independent certificate
for the two divisor methods. They use only integer arithmetic and explicit
stable tie-breaking. Definitions are bounded to four claims in 0–1,000 and
0–24 seats, with a positive total.

Hamilton uses exact common-denominator remainders. The divisor methods
compare exact rational priorities by cross multiplication. The certificate
does not replay each award: for a proposed result it checks the boundary
between already awarded and still available priorities. When priorities tie,
party index is part of the certificate, not an optional presentation choice.

The Python oracle independently sorts complete lists of rational priorities
using standard-library fractions, rather than following the seat-by-seat
Scarp procedure. The native evidence includes small exhaustive claim
families, boundary inputs and intentionally incorrect allocations. One
fixture shows that Hamilton can take a seat away when the house grows, a
real distinction from these divisor methods.

```sh
python3 -m unittest discover -s tools -p 'test_apportionment_candidates.py'
python3 tools/check_apportionment_candidates.py --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz --report /tmp/apportionment-report.json
```

No dataset promotion or license approval is implied by the execution evidence.
