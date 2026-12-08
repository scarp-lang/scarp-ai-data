# Exact Gregorian calendar candidates

This family uses arithmetic on dates in years 1–9999 of the proleptic
Gregorian calendar. It does not read a clock, apply a local time zone, or
represent historical calendar reforms. The date ordinal is one-based.

Four tasks cover ordinal calculation, inversion by a binary search over year
boundaries, overflow-safe signed date shifts, and ISO week-year calculation.
The independent verifier uses Python's standard calendar date operations,
rather than reproducing the reference arithmetic. Explicit cases separate
the 1900 and 2000 century rules, year crossings, valid final days, extreme
signed day offsets, and week years that disagree with calendar years.

Run `python3 tools/check_gregorian_candidates.py --archive PATH --report REPORT.json`
against the checksum-pinned published Linux x86-64 Scarp 0.0.8-alpha.1.
Verification is direct execution and does not imply hosted CI, Docker
qualification, licensing approval, or dataset promotion.
