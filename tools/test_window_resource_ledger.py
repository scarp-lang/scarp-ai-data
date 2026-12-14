"""Host-side checks on the independent window ledger and diagnostic matcher."""
import json
from pathlib import Path
from subprocess import CompletedProcess
import unittest

from check_window_resource_ledger import (
    SOURCE, Case, Operation, cases, check_outcome, location, predict, render,
)

REFERENCE = SOURCE.read_text(encoding="utf-8")
PATH = Path("/fixture.srp")


class OracleTests(unittest.TestCase):
    def test_empty_window_of_nonempty_vector_is_valid_at_end(self):
        operation = Operation("finite", 4, 0)
        outcome = predict(Case("edge", (operation,), 64))
        self.assertIsNone(outcome.code)
        self.assertIn("[-5.0, 1.0, 9.0, -3.0]", outcome.stdout)

    def test_cross_type_quota_precedes_second_conversion(self):
        operations = (Operation("finite", 2, 1), Operation("signed", 0, 1))
        outcome = predict(Case("joint", operations, 103))
        self.assertEqual((outcome.code, outcome.call_index, outcome.site),
                         ("E0036", 1, "ints_to_vector(selected)"))
        self.assertIsNone(predict(Case("fits", operations, 104)).code)

    def test_window_geometry_precedes_materialization_but_not_admission(self):
        operations = (Operation("finite", 4, 1),)
        self.assertEqual(predict(Case("fits-literal", operations, 32)).code, "E0033")
        self.assertEqual(predict(Case("no-literal", operations, 31)).code, "E0036")

    def test_negative_integer_count_points_to_argument(self):
        result = predict(Case("negative", (Operation("signed", 1, -1),), 24))
        self.assertEqual((result.code, result.site), ("E0032", "count"))

    def test_matrix_has_no_duplicate_identifiers_and_both_orderings(self):
        handwritten, matrix = cases()
        all_cases = (*handwritten, *matrix)
        self.assertEqual(len({case.name for case in all_cases}), len(all_cases))
        orders = {tuple(operation.bank for operation in case.operations) for case in matrix}
        self.assertIn(("finite", "signed"), orders)
        self.assertIn(("signed", "finite"), orders)
        self.assertTrue(any(predict(case).code is None for case in matrix))

    def test_repeated_calls_have_distinct_ranges_and_utf8_absolute_offsets(self):
        op = Operation("finite", 1, 2)
        src, spans = render(Case("repeat", (op, op), 80), REFERENCE)
        self.assertNotEqual(spans[0], spans[1])
        for start, width in spans:
            self.assertEqual(src[start:start + width], op.call())
            self.assertGreater(location(src, PATH, start, width)["span"][0], start)


class MatcherTests(unittest.TestCase):
    def setUp(self):
        op = Operation("finite", 1, 2)
        self.case = Case("repeat", (op, op), 80)
        self.src, self.spans = render(self.case, REFERENCE)
        self.outcome = predict(self.case)
        site = self.outcome.site
        self.diagnostic = {
            "schema_version": 1, "code": "E0036",
            "message": "cumulative vector allocation limit of 80 bytes exceeded",
            "primary": location(self.src, PATH, self.src.index(site), len(site)),
            "related": [{
                "message": "called funcra stitch_visible here",
                "location": location(self.src, PATH, *self.spans[1]),
            }],
        }

    def observe(self, *, stdout=b"", code=1):
        process = CompletedProcess([], code, stdout, json.dumps(self.diagnostic).encode())
        check_outcome(process, self.src, PATH, self.spans, self.case, self.outcome)

    def test_full_structured_fault_is_accepted(self):
        self.observe()

    def test_incorrect_call_site_is_rejected(self):
        self.diagnostic["related"][0]["location"] = location(self.src, PATH, *self.spans[0])
        with self.assertRaisesRegex(AssertionError, "call-site context"):
            self.observe()

    def test_published_stdout_on_fault_is_rejected(self):
        with self.assertRaisesRegex(AssertionError, "atomic stdout"):
            self.observe(stdout=b"should not publish\n")

    def test_byte_offset_tamper_is_rejected(self):
        self.diagnostic["primary"]["span"][0] += 1
        with self.assertRaisesRegex(AssertionError, "diagnostic primary"):
            self.observe()

    def test_reported_cap_is_checked_separately_from_identifier(self):
        self.diagnostic["message"] = self.diagnostic["message"].replace("80", "81")
        with self.assertRaisesRegex(AssertionError, "wrong cap"):
            self.observe()


if __name__ == "__main__":
    unittest.main()
