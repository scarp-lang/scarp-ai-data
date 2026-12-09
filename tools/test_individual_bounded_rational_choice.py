"""Independent checks for the bounded rational choice teaching task."""

import unittest
from fractions import Fraction

from check_bounded_rational_choice import domains, oracle, validate


class BoundedRationalChoiceTests(unittest.TestCase):
    def test_curated_declarations_are_distinct_and_complete(self):
        record, explicit, seen = validate()
        self.assertEqual(len(record["cases"]), 24)
        self.assertEqual(len(explicit), len(seen))
        self.assertEqual(record["validation"], {"status": "pending"})
        self.assertEqual(record["license_status"], "pending_review")

    def test_small_domains_against_direct_fraction_enumeration(self):
        for a, b, c, d, cap in domains():
            lower, upper = Fraction(a, b), Fraction(c, d)
            if lower > upper:
                expected = "error reversed_interval\n"
            else:
                # This finite domain has endpoints in [-3, 3], cap <= 5.
                ordered = (
                    (p, q)
                    for q in range(1, cap + 1)
                    for p in range(-15, 16)
                    if lower <= Fraction(p, q) <= upper
                )
                result = next(ordered, None)
                expected = "none\n" if result is None else f"some {result[0]} {result[1]}\n"
            self.assertEqual(oracle(a, b, c, d, cap), expected, (a, b, c, d, cap))

    def test_validation_priority_and_signed_limits(self):
        least, greatest = -(2**63), 2**63 - 1
        self.assertEqual(oracle(3, 0, -1, 1, 0), "error denominator_cap\n")
        self.assertEqual(oracle(3, 0, -1, 1, 1), "error endpoint_denominator\n")
        self.assertEqual(oracle(3, 1, -1, 1, 1), "error reversed_interval\n")
        self.assertEqual(oracle(least, 1, least, 1, 1), f"some {least} 1\n")
        self.assertEqual(oracle(greatest, 1, greatest, 1, 64), f"some {greatest} 1\n")


if __name__ == "__main__":
    unittest.main()
