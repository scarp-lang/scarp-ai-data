"""Check the independent return-state/call-budget model and observation parser."""
import json
from pathlib import Path
from subprocess import CompletedProcess
import unittest

from check_propagation_audit import (
    PLANS, ROOT, Case, Failure, compare, make_cases, oracle, render,
    state_route, static_rejections,
)
from check_window_resource_ledger import location

PATH = Path("/fixture.srp")


class StateMachineTests(unittest.TestCase):
    def test_handwritten_pairs_do_not_use_the_generated_oracle(self):
        authored, _ = make_cases()
        for case, independent in authored:
            self.assertEqual(oracle(case), independent)

    def test_second_slot_is_skipped_on_first_result_failure(self):
        first_failed = Case("result", 1, False, True, 0, 4)
        first_trace = oracle(first_failed)
        self.assertIsInstance(first_trace, str)
        self.assertNotIn("pricing", first_trace)
        second_failed = Case("result", 1, True, False, 0, 4)
        self.assertEqual(oracle(second_failed).focus, "present(settle(1, true, false, 0))")

    def test_absent_return_still_consumes_the_postcondition_call(self):
        limit_at_entry = oracle(Case("option", "वन", False, True, 2, 2))
        self.assertEqual((limit_at_entry.code, limit_at_entry.focus),
                         ("E0027", PLANS["option"].predicate))
        ran_postcondition = oracle(Case("option", "वन", False, True, 2, 3))
        self.assertTrue(ran_postcondition.focus.startswith("ensures "))
        self.assertEqual(ran_postcondition.code, "E0026")

    def test_rejected_postcondition_cannot_be_replaced_by_presenter_call_error(self):
        case = Case("result", 3, True, True, 1, 4)
        diagnosis = oracle(case)
        self.assertEqual(diagnosis.code, "E0026")
        self.assertIn("contract failed", diagnosis.message)
        self.assertEqual(diagnosis.enclosing, case.invocation())

    def test_success_payload_counts_unicode_scalars_not_utf8_bytes(self):
        case = Case("option", "é🌾", True, True, 0, 5)
        self.assertTrue(oracle(case).endswith("selected é🌾 3\n"))

    def test_matrix_reaches_every_return_route_and_uses_all_budget_stops(self):
        authored, matrix = make_cases()
        complete = tuple(case for case, _ in authored) + matrix
        self.assertEqual(len(complete), len(set(complete)))
        for family in PLANS:
            cases = tuple(case for case in complete if case.family == family)
            actual = {state_route(case) for case in cases}
            self.assertEqual(actual, {"ready", "missing-first", "missing-second"})
            codes = {outcome.code if isinstance(outcome, Failure) else "pass"
                     for outcome in map(oracle, cases)}
            self.assertEqual(codes, {"E0026", "E0027", "pass"})

    def test_static_templates_cover_type_mismatch_and_illegal_binding_modes(self):
        four = static_rejections()
        self.assertEqual(len(four), 4)
        self.assertTrue(all(source.count("?") == 1 for source, _, _ in four))
        self.assertEqual(sum(owner is not None for _, _, owner in four), 2)


class ObservationTests(unittest.TestCase):
    def setUp(self):
        self.case = Case("option", "वन🌾", True, False, 2, 4)
        plan = PLANS[self.case.family]
        reference = (ROOT / plan.source).read_text(encoding="utf-8")
        self.source = render(self.case, reference)
        self.fault = oracle(self.case)
        focus = self.source.index(self.fault.focus)
        call = self.source.index(self.fault.enclosing)
        self.diag = {
            "schema_version": 1, "message": self.fault.message, "code": self.fault.code,
            "primary": location(self.source, PATH, focus, len(self.fault.focus)),
            "related": [{
                "message": "called funcra select here",
                "location": location(self.source, PATH, call, len(self.fault.enclosing)),
            }],
        }

    def observe(self, *, stdout=b"", suffix=b""):
        native = CompletedProcess([], 1, stdout, json.dumps(self.diag).encode() + suffix)
        compare(self.case, self.source, PATH, native, self.fault)

    def test_explicit_guard_fault_and_complete_callsite_are_accepted(self):
        self.observe()

    def test_slice_of_caller_with_wrong_unicode_end_column_is_rejected(self):
        self.diag["related"][0]["location"]["end"]["column"] += 1
        with self.assertRaisesRegex(AssertionError, "exact source evidence"):
            self.observe()

    def test_error_path_must_not_publish_any_trace(self):
        with self.assertRaisesRegex(AssertionError, "discard previous"):
            self.observe(stdout=b"open\n")

    def test_no_buffered_stderr_mixed_with_final_diagnostic(self):
        with self.assertRaises(ValueError):
            self.observe(suffix=b"temporarily queued\n")

    def test_call_limit_identifier_cannot_mask_a_failed_contract(self):
        self.diag["code"] = "E0027"
        with self.assertRaisesRegex(AssertionError, "exact source evidence"):
            self.observe()


if __name__ == "__main__":
    unittest.main()
