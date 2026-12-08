"""Independent invariants and strict observation tests for record order."""
from itertools import permutations
from pathlib import Path
from subprocess import CompletedProcess
import unittest

from check_record_order import (
    DECLARATION_FIELDS, FIELD_SOURCE, SOURCE, SOURCE_FIELDS, Case,
    arranged, check_diagnostic, check_runtime, oracle, render,
)
from check_window_resource_ledger import location

REFERENCE = SOURCE.read_text(encoding="utf-8")
PATH = Path("/board.srp")


class RecordOrderTests(unittest.TestCase):
    def test_all_constructor_permutations_preserve_declaration(self):
        for order in permutations(DECLARATION_FIELDS):
            source = arranged(REFERENCE, order)
            before, body = source.split("return new Board {", 1)
            self.assertIn("title: string,\n    extent:", before)
            offsets = [body.index(FIELD_SOURCE[field]) for field in order]
            self.assertEqual(offsets, sorted(offsets))

    def test_declaration_order_controls_only_canonical_record(self):
        initial = oracle(Case(SOURCE_FIELDS, 3, False))[0]
        reverse = oracle(Case(SOURCE_FIELDS[::-1], 3, False))[0]
        self.assertTrue(initial.startswith("queued\nh0 2\nh1 3\nx 4\ny 5\n"))
        self.assertTrue(reverse.startswith("queued\nx 4\ny 5\nh0 2\nh1 3\n"))
        self.assertEqual(initial.splitlines()[5:], reverse.splitlines()[5:])

    def test_updated_board_does_not_oracle_alias_nested_snapshot(self):
        output, code = oracle(Case(SOURCE_FIELDS, -1, False))
        self.assertIsNone(code)
        self.assertIn('inner 0 12\nsnapshot -2 1\n', output)
        self.assertIn('updated new Board {title: "new"', output)
        self.assertNotIn('snapshot 100 400', output)

    def test_late_arithmetic_failure_aborts_even_first_initializer_observations(self):
        for order in permutations(DECLARATION_FIELDS):
            self.assertEqual(oracle(Case(order, 19, True)), ("", "E0008"))

    def test_related_spans_use_byte_offsets_after_multibyte_fields(self):
        case = Case(("extent", "title", "history"), 42, True)
        text = render(REFERENCE, case)
        call = case.call()
        loc = location(text, PATH, text.rindex(call), len(call))
        self.assertEqual(loc["start"]["column"], 9)
        self.assertGreater(loc["span"][0], text.rindex(call))


class StrictObservationTests(unittest.TestCase):
    def test_different_trace_rejected_even_when_final_record_matches(self):
        case = Case(SOURCE_FIELDS, 9, False)
        correct = oracle(case)[0]
        wrong = correct.replace("h0 8\nh1 9\n", "h1 9\nh0 8\n")
        proc = CompletedProcess([], 0, wrong.encode(), b"pending\n")
        with self.assertRaisesRegex(AssertionError, "order|construction"):
            check_runtime(case, PATH, render(REFERENCE, case), proc)

    def test_full_message_is_compared_not_only_the_diagnostic_code(self):
        fields = {
            "schema_version": 1, "code": "E0008", "message": "division fault",
            "primary": {}, "related": [],
        }
        with self.assertRaisesRegex(AssertionError, "diagnostic drifted"):
            check_diagnostic(fields, "E0008", "division by zero", {}, [])

    def test_output_from_an_earlier_initializer_cannot_leak_on_fault(self):
        case = Case(SOURCE_FIELDS, 5, True)
        proc = CompletedProcess([], 1, b"h0 4\n", b"{}")
        with self.assertRaisesRegex(AssertionError, "partial publication"):
            check_runtime(case, PATH, render(REFERENCE, case), proc)


if __name__ == "__main__":
    unittest.main()
