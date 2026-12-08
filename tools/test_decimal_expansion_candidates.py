import unittest

from check_decimal_expansion_candidates import candidates, expected, load, remainder_cycle

def values(name, args):
    tag, *parts = expected(name, args).split()
    assert tag == "some"
    return tuple(map(int, parts))

class DecimalExpansionTests(unittest.TestCase):
    def test_review_manifest_references_and_distinct_fixtures(self):
        tasks, _, hashes = load()
        self.assertEqual(set(tasks), {"prefix", "digit", "cycle", "round"})
        self.assertEqual(len(hashes), 6)
        for name in tasks:
            rows = candidates(name)
            self.assertEqual(len(rows), len(set(rows)))

    def test_exact_prefix_reconstructs_every_scaled_magnitude(self):
        for n, d, precision in candidates("prefix"):
            if not -512 <= n <= 512 or not 1 <= d <= 64 or not 0 <= precision <= 8:
                continue
            q, r = values("prefix", (n, d, precision))
            self.assertEqual(abs(q) * d + r, abs(n) * 10 ** precision)
            self.assertTrue(0 <= r < d)

    def test_rounding_error_and_even_ties_on_valid_domain(self):
        for n, d, precision in candidates("round"):
            if not -512 <= n <= 512 or not 1 <= d <= 64 or not 0 <= precision <= 8:
                continue
            rounded, = values("round", (n, d, precision))
            error = 2 * abs(rounded * d - n * 10 ** precision)
            self.assertLessEqual(error, d)
            if error == d:
                self.assertEqual(rounded % 2, 0)
            self.assertEqual(values("round", (-n, d, precision)), (-rounded,))

    def test_digit_is_difference_of_successive_prefixes(self):
        for n, d, precision in candidates("digit"):
            if not -512 <= n <= 512 or not 1 <= d <= 64 or not 1 <= precision <= 8:
                continue
            current, _ = values("prefix", (n, d, precision))
            previous, _ = values("prefix", (n, d, precision - 1))
            self.assertEqual(values("digit", (n, d, precision)),
                             (abs(current) - 10 * abs(previous),))

    def test_cycle_is_minimal_and_ignores_integer_part(self):
        for d in range(1, 65):
            for residue in range(d):
                start, period = remainder_cycle(residue, d)
                self.assertEqual(remainder_cycle(residue + 7 * d, d), (start, period))
                self.assertEqual(remainder_cycle(-residue, d), (start, period))
                states = [(residue * pow(10, i, d)) % d for i in range(start + period + 1)]
                self.assertEqual(len(states[:-1]), len(set(states[:-1])))
                self.assertEqual(states[-1], states[start] if period else 0)

    def test_strict_invalid_fraction_and_precision(self):
        for name in ("prefix", "digit", "round"):
            self.assertEqual(expected(name, (-513, 1, 1)), "none")
            self.assertEqual(expected(name, (512, 0, 1)), "none")
            self.assertEqual(expected(name, (0, 1, 9)), "none")
        self.assertEqual(expected("digit", (0, 1, 0)), "none")
