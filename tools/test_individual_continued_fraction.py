"""Check reducedness and canonical Euclidean reconstruction against dataset oracle."""
from math import gcd
import unittest

from check_individual_batch import DATA_DIR, expected_output
from individual_properties import MIN, MAX, cases, domains
from individual_quality import render_harness
from individual_record import read_record


SLUG = "exact-continued-fraction"


def arguments(coefficients):
    return {"coefficients": list(map(str, coefficients))}


def output(coefficients):
    return expected_output(SLUG, arguments(coefficients))


def reconstruct(numerator, denominator):
    # Floor Euclidean algorithm uniquely extracts the original canonical
    # coefficients; Python divmod handles a negative initial integer part.
    coefficients = []
    while denominator:
        whole, remainder = divmod(numerator, denominator)
        coefficients.append(whole)
        numerator, denominator = denominator, remainder
    return coefficients


class ContinuedFractionTests(unittest.TestCase):
    def test_empty_singleton_and_negative_first(self):
        self.assertEqual(output([]), "error empty\n")
        self.assertEqual(output([0]), "ok 0 1\n")
        self.assertEqual(output([1]), "ok 1 1\n")
        self.assertEqual(output([MIN]), f"ok {MIN} 1\n")
        self.assertEqual(output([-3, 2, 5]), "ok -28 11\n")
        self.assertEqual(output([4, 2, 6, 7]), "ok 415 93\n")

    def test_interior_one_distinguished_from_trailing_one(self):
        self.assertEqual(output([2, 1, 2]), "ok 8 3\n")
        self.assertEqual(output([2, 2, 1]), "error noncanonical\n")
        self.assertEqual(output([2, 3]), "ok 7 3\n")
        for coefficients in ([1, 0, 2], [1, -1, 2], [1, 0], [1, MIN, 2]):
            self.assertEqual(output(coefficients), "error noncanonical\n")

    def test_every_qualified_valid_output_is_reduced_and_roundtrips(self):
        for args in domains(SLUG):
            coefficients = list(map(int, args["coefficients"]))
            result = output(coefficients)
            if not coefficients:
                self.assertEqual(result, "error empty\n")
            elif any(c <= 0 for c in coefficients[1:]) or (len(coefficients) > 1 and coefficients[-1] == 1):
                self.assertEqual(result, "error noncanonical\n")
            else:
                tag, p, q = result.split()
                self.assertEqual(tag, "ok")
                numerator, denominator = int(p), int(q)
                self.assertGreater(denominator, 0)
                self.assertEqual(gcd(numerator, denominator), 1)
                self.assertEqual(reconstruct(numerator, denominator), coefficients)

    def test_consecutive_convergents_have_unit_cross_determinant(self):
        for values in ((0, 4, 2, 6, 7), (MIN, 1, 1, 3, 2), (MAX,) * 16):
            old = None
            for length in range(1, len(values)+1):
                prefix = values[:length]
                if length > 1 and prefix[-1] == 1:
                    # Replace [..., b, 1] with [..., b+1] for the same
                    # rational while retaining the canonical-input contract.
                    prefix = (*prefix[:-2], prefix[-2] + 1)
                _, numerator, denominator = output(prefix).split()
                p, q = int(numerator), int(denominator)
                if old is not None:
                    self.assertEqual(abs(p * old[1] - q * old[0]), 1)
                old = p, q

    def test_harness_preserves_coefficients_and_rejects_bad_encodings(self):
        for bad in (None, [True], [1], ["-0"], ["0"] * 17, [str(MIN-1)], [str(MAX+1)]):
            with self.subTest(coefficients=bad), self.assertRaises(ValueError):
                render_harness(SLUG, {"coefficients": bad})
        src = render_harness(SLUG, arguments([MIN, 1, MAX]))
        literal = f"[list: {MIN}, 1, {MAX}]"
        self.assertIn(f"bind original = {literal};", src)
        self.assertIn(f"assert(original == {literal});", src)
        self.assertIn("exact_continued_fraction(original)", src)
        self.assertIn('print("ok", pair[0], pair[1]);', src)

    def test_wide_convergents_remain_in_generated_suite(self):
        path = DATA_DIR / (SLUG + ".json")
        entries = cases(SLUG, read_record(path), expected_output)
        wide = [case for case in entries if len(case["arguments"]["coefficients"]) == 16]
        self.assertEqual(len(wide), 13)
        self.assertTrue(any(int(case["stdout"].split()[2]).bit_length() > 900
                            for case in wide))
