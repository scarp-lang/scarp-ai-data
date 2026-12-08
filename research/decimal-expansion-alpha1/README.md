# Rational decimal expansion on Scarp alpha.1

These exact candidates operate on numerators between −512 and 512,
positive denominators through 64, and at most eight decimal places.
Prefix truncation returns a signed scaled value and a nonnegative remainder
magnitude, digit extraction is one-based after the decimal point, and rounding
uses nearest-even on the signed exact rational. The cycle candidate reports
the number of nonrepeating fractional places and the repeating period (zero
for a terminating decimal), using the reduced denominator.

The verifier uses exact host fractions and a direct repeated-remainder trace.
No float arithmetic, release-dependent numeric approximation, or corpus
promotion is involved.
