"""Deliberately fabricated output exercises offline probe validation."""

import copy
import json
import unittest

from individual_runtime import ARGS, PROBES, check_outcome, run_probes, verify_probes


def stand_in(probe):
    if not probe.code:
        return {"exit_code": 0, "stdout": probe.stdout, "stderr": ""}
    diagnostic = {"schema_version": 1, "severity": "error", "code": probe.code,
                  "span_encoding": "utf-8-bytes", "column_encoding": "unicode-scalar",
                  "position_base": 1, "primary": {"path": "any-workspace.srp", **probe.diagnostic_span()}}
    return {"exit_code": 1, "stdout": "", "stderr": json.dumps(diagnostic) + "\n"}


class RuntimeProbeTests(unittest.TestCase):
    def setUp(self):
        self.by_source = {probe.source: probe for probe in PROBES}

    def reports(self):
        return run_probes(lambda args, source: stand_in(self.by_source[source]))

    def test_runtime_manifest_uses_fixed_non_interactive_options(self):
        def execute(args, source):
            self.assertEqual(args, ARGS)
            self.assertIn("--diagnostic-format=json", args)
            self.assertNotIn("--interactive", args)
            return stand_in(self.by_source[source])
        self.assertEqual(verify_probes(run_probes(execute)), 8)
        self.assertEqual(sum(not probe.code for probe in PROBES), 4)
        self.assertEqual(sum(bool(probe.code) for probe in PROBES), 4)

    def test_success_control_must_prove_original_output(self):
        rows = self.reports()
        rows[0]["actual"]["stdout"] = ""
        with self.assertRaisesRegex(ValueError, "uncommitted stdout"):
            verify_probes(rows)

    def test_failure_rejects_stdout_leak_and_cli_usage_error(self):
        failure = PROBES[1]
        for changed in ({"stdout": "🌍buffer\n"}, {"exit_code": 2}, {"exit_code": True}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                check_outcome(failure, {**stand_in(failure), **changed})

    def test_diagnostic_checks_scalars_bytes_and_json_type(self):
        failure = PROBES[1]
        observed = stand_in(failure)
        valid = json.loads(observed["stderr"])
        self.assertEqual(valid["primary"]["start"]["line"], 2)
        self.assertNotEqual(valid["primary"]["span"][0], failure.source.index("/"))
        for edit in (lambda d: d.update(severity="warning"), lambda d: d.update(code="E0007"),
                     lambda d: d.update(schema_version=True),
                     lambda d: d["primary"]["span"].__setitem__(0, d["primary"]["span"][0] - 1),
                     lambda d: d["primary"]["end"].update(column=0)):
            broken = copy.deepcopy(valid)
            edit(broken)
            with self.assertRaises(ValueError):
                check_outcome(failure, {**observed, "stderr": json.dumps(broken)})

    def test_duplicate_or_extra_diagnostics_fail(self):
        failure = PROBES[1]
        observed = stand_in(failure)
        for stderr in (observed["stderr"] * 2, '{"code":"E0008",' + observed["stderr"][1:]):
            with self.assertRaisesRegex(ValueError, "invalid diagnostic JSON"):
                check_outcome(failure, {**observed, "stderr": stderr})

    def test_reordered_or_stale_report_is_not_reusable(self):
        rows = self.reports()
        with self.assertRaisesRegex(ValueError, "coverage"):
            verify_probes(rows[:-1])
        with self.assertRaisesRegex(ValueError, "source or probe identity"):
            verify_probes(rows[::-1])
        rows[1]["source_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "source or probe identity"):
            verify_probes(rows)
