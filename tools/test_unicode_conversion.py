"""Check independent Unicode contracts and the structured diagnostic verifier."""
import json
from pathlib import Path
from subprocess import CompletedProcess
import unittest

from check_unicode_conversion import (
    DIAGNOSTIC_TEXT, SOURCE, Parse, Rewrite, authored_cases, diagnostic_site,
    literal, matrix_cases, predict, render, verify_result,
)
from check_window_resource_ledger import location

REFERENCE = SOURCE.read_text(encoding="utf-8")
PATH = Path("/unicode.srp")


class UnicodeReferenceTests(unittest.TestCase):
    def test_all_authored_reference_pairs(self):
        for case, outcome in authored_cases():
            with self.subTest(case=case):
                self.assertEqual(predict(case), outcome)

    def test_unicode_white_space_does_not_include_bom_zero_width_or_c0_separator(self):
        for spacer in ("\ufeff", "\u200b", "\x1c"):
            with self.subTest(spacer=spacer):
                source = "\u3000" + spacer + "3" + spacer + "\u2007"
                self.assertEqual(predict(Parse(source, True)), ("", "invalid"))

    def test_exact_unicode_spelling_and_overlap(self):
        self.assertEqual(predict(Rewrite("é é éé", "éé", "X")), ("é é X", None))
        self.assertEqual(predict(Rewrite("aaaaa", "aa", "aaaa")), ("aaaaaaaaa", None))

    def test_integers_are_grammar_checked_before_range(self):
        self.assertEqual(predict(Parse("9223372036854775808", False)), ("", "range"))
        self.assertEqual(predict(Parse("9223372036854775808 ", False)), ("", "invalid"))
        self.assertEqual(predict(Parse("9223372036854775808 ", True)), ("", "range"))

    def test_scoped_literal_preserves_controls_and_exact_scalars(self):
        self.assertEqual(literal('वन\0\n\t"\\'), r'"वन\u{0}\n\t\"\\"')

    def test_generated_matrix_covers_all_fault_classes(self):
        matrix = tuple(matrix_cases())
        self.assertEqual(len(matrix), len(set(matrix)))
        self.assertEqual({predict(case)[1] for case in matrix},
                         {None, "empty", "invalid", "range"})


class UnicodeObservationTests(unittest.TestCase):
    def setUp(self):
        self.case = Parse("\u200b01", True)
        self.src, self.call_start = render(self.case, REFERENCE)
        self.fault = "invalid"
        start, width = diagnostic_site(self.case, self.src, self.fault)
        self.diag = {
            "schema_version": 1, "code": "E0044", "message": DIAGNOSTIC_TEXT[self.fault],
            "primary": location(self.src, PATH, start, width),
            "related": [{
                "message": "called funcra decimal_field here",
                "location": location(self.src, PATH, self.call_start, len(self.case.call())),
            }],
        }

    def check(self, stdout=b"", extra_stderr=b""):
        proc = CompletedProcess([], 1, stdout, json.dumps(self.diag).encode() + extra_stderr)
        verify_result(self.case, self.src, PATH, self.call_start, proc, ("", self.fault))

    def test_full_range_and_related_location_are_accepted(self):
        self.check()

    def test_lost_primary_scalar_location_is_rejected(self):
        self.diag["primary"]["end"]["column"] -= 1
        with self.assertRaisesRegex(AssertionError, "blame location"):
            self.check()

    def test_preexisting_stdout_is_never_committed_on_failure(self):
        with self.assertRaisesRegex(AssertionError, "atomic result"):
            self.check(stdout=b"queued\n")

    def test_preexisting_stderr_is_not_mixed_into_the_diagnostic(self):
        with self.assertRaises(ValueError):
            self.check(extra_stderr=b"prior\n")

    def test_wrong_range_classification_does_not_pass(self):
        self.diag["message"] = DIAGNOSTIC_TEXT["range"]
        with self.assertRaisesRegex(AssertionError, "classification drifted"):
            self.check()


if __name__ == "__main__":
    unittest.main()
