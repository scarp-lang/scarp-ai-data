"""Test exact polynomial fixtures through identities unrelated to Horner's recurrence."""
from math import comb
import unittest

from check_individual_batch import DATA_DIR, expected_output
from individual_properties import MIN, MAX, cases, domains
from individual_quality import render_harness
from individual_record import read_record


SLUG = "exact-polynomial-value-derivative"


def arguments(coefficients, x):
    return {"coefficients": list(map(str, coefficients)), "x": str(x)}


def evaluate(coefficients, x):
    return tuple(map(int, expected_output(SLUG, arguments(coefficients, x)).split()))


class ExactPolynomialTests(unittest.TestCase):
    def test_neutral_and_roots_are_exact(self):
        self.assertEqual(evaluate([], MIN), (0, 0))
        self.assertEqual(evaluate([MIN], MAX), (MIN, 0))
        self.assertEqual(evaluate([-6, 5, 1], 1), (0, 7))
        self.assertEqual(evaluate([1, -2, 1], 1), (0, 0))
        self.assertEqual(evaluate([1, 2, 1], -1), (0, 0))
        self.assertEqual(evaluate([17, -9, 6], 0), (17, -9))

    def test_sparse_wide_odd_and_even_powers(self):
        for degree in (10, 11):
            for x in (MIN, MAX):
                coeffs = [0] * degree + [MAX]
                expected = (MAX * x**degree, degree * MAX * x**(degree-1))
                self.assertEqual(evaluate(coeffs, x), expected)
                self.assertGreater(abs(expected[0]), 2**650)
                # P(-x) and P'(-x) have opposite exponent parity.
                reflection = (-expected[0], expected[1]) if degree % 2 else (expected[0], -expected[1])
                self.assertEqual(evaluate(coeffs, -x), reflection)

    def test_expand_shifted_basis_recovers_value_and_linear_term(self):
        # Expand each monomial in powers of y at x+y using the binomial
        # theorem. Sparse cancellation and alternating signs are exact.
        for args in domains(SLUG):
            coefficients = list(map(int, args["coefficients"]))
            x = int(args["x"])
            shifted = [sum(c * comb(k, j) * x**(k - j)
                           for k, c in enumerate(coefficients) if j <= k)
                       for j in range(len(coefficients))]
            constant, linear, *_ = [*shifted, 0, 0]
            self.assertEqual((constant, linear), evaluate(coefficients, x))
            self.assertEqual(sum(shifted), evaluate(coefficients, x + 1)[0])
            self.assertEqual(sum(c * (-1)**j for j, c in enumerate(shifted)),
                             evaluate(coefficients, x - 1)[0])

    def test_trailing_zeros_and_coefficient_reflection(self):
        for x in (MIN, -2, 0, 3, MAX):
            coefficients = [MIN, 0, 11, MAX]
            value, derivative = evaluate(coefficients, x)
            self.assertEqual(evaluate(coefficients + [0] * 8, x), (value, derivative))
            reflected = [a * (-1)**power for power, a in enumerate(coefficients)]
            self.assertEqual(evaluate(reflected, -x), (value, -derivative))

    def test_harness_validates_coefficient_and_input_encodings(self):
        for coefficients, x in (([0], "1"), ([False], "0"), (["-0"], "0"),
                                (["0"] * 13, "0"), (["01"], "0"), (["0"], True),
                                (["0"], "+1"), (["0"], str(MAX + 1)),
                                ([str(MIN-1)], "0"), ("0", "0")):
            with self.subTest(coefficients=coefficients, x=x), self.assertRaises(ValueError):
                render_harness(SLUG, {"coefficients": coefficients, "x": x})
        source = render_harness(SLUG, arguments((MIN, 0, MAX), MIN))
        self.assertIn(f"bind original = [list: {MIN}, 0, {MAX}];", source)
        self.assertIn(f"exact_polynomial_at(original, {MIN});", source)
        self.assertIn(f"assert(original == [list: {MIN}, 0, {MAX}]);", source)
        self.assertIn("print(evaluation[0], evaluation[1]);", source)

    def test_generated_wide_cases_remain_separate_and_exact(self):
        entry = DATA_DIR / (SLUG + ".json")
        data = read_record(entry)
        planned = cases(SLUG, data, expected_output)
        wide = [case for case in planned if len(case["arguments"]["coefficients"]) == 12]
        self.assertEqual(len(wide), 5)
        for case in wide:
            value, derivative = map(int, case["stdout"].split())
            self.assertGreater(abs(value), 2**700)
            self.assertGreater(abs(derivative), 2**650)
