"""Offline contract checks for exact wiggle length and witness count."""

import copy
import json
from pathlib import Path
import tempfile
import unittest

import check_wiggle_summary as wiggle


class WiggleSummaryTests(unittest.TestCase):
    def test_curated_inventory(self):
        _, explicit, seen = wiggle.validate()
        self.assertEqual(len(explicit), 21)
        self.assertEqual(set(explicit.values()), seen)

    def test_empty_and_singleton_semantics(self):
        self.assertEqual(wiggle.oracle(()), "ok 0 1\n")
        self.assertEqual(wiggle.oracle((2,)), "ok 1 1\n")
        self.assertEqual(wiggle.oracle((2,) * 4), "ok 1 4\n")

    def test_index_witnesses_counted_separately(self):
        self.assertEqual(wiggle.oracle((0, 0, 1, 1, 0, 0)), "ok 3 8\n")
        self.assertEqual(wiggle.oracle((0, 1, 2, 3, 4)), "ok 2 10\n")
        self.assertEqual(wiggle.oracle((4, 3, 2, 1, 0)), "ok 2 10\n")

    def test_reversal_and_reflection(self):
        for sequence in wiggle.domains():
            answer = wiggle.oracle(sequence)
            self.assertEqual(answer, wiggle.oracle(sequence[::-1]), sequence)
            self.assertEqual(answer, wiggle.oracle(tuple(-x for x in sequence)), sequence)

    def test_bigint_witness_count(self):
        _, explicit, _ = wiggle.validate()
        self.assertEqual("ok 42 109418989131512359209\n", wiggle.oracle(explicit["bigint_ways"]))
        self.assertEqual(len(explicit["at_limit_bigint"]), 128)
        self.assertEqual("ok 43 218837978263024718418\n", wiggle.oracle(explicit["at_limit_bigint"]))
        self.assertEqual("error input_limit\n", wiggle.oracle(explicit["above_limit"]))

    def test_full_signed_comparison(self):
        lo, hi = wiggle.I64_MIN, wiggle.I64_MAX
        self.assertEqual("ok 4 1\n", wiggle.oracle((hi, lo, hi, lo)))
        self.assertIn("(-9223372036854775807 - 1)", wiggle.harness((lo, hi)))

    def test_mutant_targets(self):
        record, explicit, _ = wiggle.validate()
        for name, case, before, after in wiggle.MUTANTS:
            with self.subTest(name=name):
                self.assertIn(case, explicit)
                self.assertEqual(1, record["reference"].count(before))
                self.assertNotEqual(before, after)

    def test_validation_rejects_corruptions(self):
        original, _, _ = wiggle.validate()
        changes = {
            "approved": lambda c: c.update(validation={"status": "verified"}),
            "license": lambda c: c.update(license_status="approved"),
            "pin": lambda c: c["compiler"].update(commit="0" * 40),
            "duplicate_id": lambda c: c["cases"][1].update(id=c["cases"][0]["id"]),
            "overflow": lambda c: c["cases"][1]["arguments"]["values"].__setitem__(0, "9223372036854775808"),
            "status_boolean": lambda c: c["cases"][0]["expected"].update(exit_code=False),
            "wrong_output": lambda c: c["cases"][0]["expected"].update(stdout="ok 0 0\n"),
            "wrong_harness": lambda c: c["cases"][0].update(harness="print(1);"),
            "run_bool": lambda c: c["cases"][-1]["arguments"]["alternating_runs"]["lengths"].__setitem__(0, True),
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "corrupt.json")
            for key, change in changes.items():
                with self.subTest(key=key):
                    record = copy.deepcopy(original)
                    change(record)
                    path.write_text(json.dumps(record), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        wiggle.validate(path)

    def test_expansion_checks_packed_boundaries(self):
        with self.assertRaises(ValueError):
            wiggle.expand_arguments({"alternating_runs": {"first": "5", "second": "5", "lengths": [2]}})
        with self.assertRaises(ValueError):
            wiggle.expand_arguments({"alternating_runs": {"first": "0", "second": "1", "lengths": [128, 2]}})
        self.assertEqual((0, 0, 1), wiggle.expand_arguments({
            "alternating_runs": {"first": "0", "second": "1", "lengths": [2, 1]},
        }))

    def test_compiler_hash_checked_before_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "not-scarp.exe")
            path.write_bytes(b"not the approved compiler")
            with self.assertRaisesRegex(ValueError, "compiler SHA-256 mismatch"):
                wiggle.verify_binary(path)
