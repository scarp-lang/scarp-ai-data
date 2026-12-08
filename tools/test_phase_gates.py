"""Tests of phase-oracle precedence and exact cross-module evidence."""

import copy
import json
import subprocess
import unittest

import check_phase_gates as phase
from check_inventory_and_tail import expected_location


class PhaseOracleTests(unittest.TestCase):
    def test_static_validation_ignores_runtime_budget_and_arithmetic(self):
        probe = phase.Probe("dormant", "ratio", True, 0, max_prints=0)
        self.assertEqual(phase.expected(probe, "verify"), (b"", b""))
        self.assertEqual(phase.expected(probe, "check"), phase.PRINT_BUDGET[0])

    def test_verify_still_checks_unused_imported_function(self):
        probe = phase.Probe("static", "fixed", False, max_prints=0)
        for mode in phase.MODES:
            self.assertEqual(phase.expected(probe, mode), phase.BAD_RETURN)

    def test_preconditions_and_print_preflight_have_distinct_precedence(self):
        deny = phase.Probe("deny", "ratio", False, 0)
        allow = phase.Probe("allow", "ratio", True, 0)
        cap = phase.Probe("cap", "ratio", False, 0, max_prints=2)
        self.assertEqual(phase.expected(deny, "check"), phase.CONTRACT)
        self.assertEqual(phase.expected(allow, "exec"), phase.DIVISION)
        self.assertEqual(phase.expected(cap, "exec").code, "E0018")
        self.assertEqual(phase.expected(cap, "exec").marker, "print(stage.ratio(false, 0));")

    def test_check_never_uses_supplied_stdin_even_when_malformed(self):
        probe = phase.Probe("invalid", "selected_input", True, stdin=b"\xff\n")
        self.assertEqual(phase.expected(probe, "verify"), (b"", b""))
        self.assertEqual(phase.expected(probe, "check"), phase.NO_READER)
        self.assertEqual(phase.expected(probe, "exec"), phase.BAD_INPUT)

    def test_disabled_read_selects_fallback_for_all_stdin(self):
        probe = phase.Probe("invalid", "selected_input", False, stdin=b"\xff\n")
        self.assertEqual(phase.expected(probe, "check"), (b"", b""))
        self.assertEqual(phase.expected(probe, "exec"), (b"ahead\nnot selected\n", b"aside\n"))

    def test_reader_removes_only_first_crlf_terminator(self):
        first = phase.Probe("crlf", "selected_input", True, stdin=b"\x00x\r\nrest\n")
        bare = phase.Probe("bare", "selected_input", True, stdin=b"what\r")
        self.assertEqual(phase.expected(first, "exec"), (b"ahead\n\x00x\n", b"aside\n"))
        self.assertEqual(phase.expected(bare, "exec"), (b"ahead\nwhat\r\n", b"aside\n"))

    def test_matrix_is_distinct_and_checks_all_execution_branches(self):
        matrix = tuple(phase.matrix())
        names = {probe.name for probe in matrix}
        self.assertEqual(len(matrix), len(names))
        self.assertEqual(len(matrix), 130)
        result_codes = {getattr(phase.expected(probe, mode), "code", None)
                        for probe in matrix for mode in phase.MODES}
        self.assertEqual(result_codes, {None, "E0026", "E0008", "E0018", "E0063", "E0054", "E0056"})


class ModeEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.probe = phase.Probe("checked-division", "ratio", True, 0)
        self.sources = {
            "entry.srp": self.probe.source(),
            "stages.srp": "// पहिले 🌱\n" + (phase.FAMILY / "stages.srp").read_text(encoding="utf-8"),
        }
        module = self.sources["stages.srp"]
        self.diag = {
            "code": "E0008", "severity": "error", "position_base": 1,
            "span_encoding": "utf-8-bytes", "column_encoding": "unicode-scalar",
            "primary": {
                "path": "stages.srp",
                **expected_location(module, "/", module.index("return 24")),
            },
            "related": [{"location": {
                "path": "entry.srp",
                **expected_location(self.sources["entry.srp"], self.probe.call()),
            }}],
        }

    def validate(self, mode, diag, stdout=b""):
        result = subprocess.CompletedProcess([], 1, stdout, json.dumps(diag).encode())
        phase.check_probe(self.probe, mode, result, self.sources)

    def test_actual_diagnostic_evidence_is_allowed_in_check_and_exec(self):
        self.validate("check", self.diag)
        self.validate("exec", self.diag)
        with self.assertRaisesRegex(ValueError, "actual"):
            self.validate("verify", self.diag)

    def test_refuses_an_execution_prefix_even_with_correct_error(self):
        with self.assertRaisesRegex(ValueError, "non-atomic"):
            self.validate("exec", self.diag, stdout=b"ahead\n")

    def test_rejects_missing_related_and_wrong_utf8_offsets(self):
        wrong = copy.deepcopy(self.diag)
        wrong["related"].clear()
        with self.assertRaisesRegex(ValueError, "lost related caller"):
            self.validate("check", wrong)
        wrong = copy.deepcopy(self.diag)
        wrong["primary"]["span"][0] -= 3
        with self.assertRaisesRegex(ValueError, "wrong location"):
            self.validate("exec", wrong)
