"""Offline declaration and oracle tests; live mutants are in the checker."""

import copy
from itertools import permutations
import json
from pathlib import Path
import tempfile
import unittest

import check_heavy_thirds as thirds


class HeavyThirdsTests(unittest.TestCase):
    def test_declared_inventory(self):
        _, explicit, seen = thirds.validate()
        self.assertEqual(len(explicit), 19)
        self.assertEqual(set(explicit.values()), seen)

    def test_oracle_against_direct_counts(self):
        for values in thirds.domains():
            # Compute membership directly rather than sharing Counter code.
            expected = [
                value for value in sorted(set(values))
                if sum(item == value for item in values) > len(values) // 3
            ]
            parsed = list(map(int, thirds.oracle(values).splitlines()))
            self.assertLessEqual(len(expected), 2)
            self.assertEqual(parsed, [len(expected), *expected], values)

    def test_permutation_invariance(self):
        for values in permutations((-3, 8, -3, 8, 0)):
            self.assertEqual("2\n-3\n8\n", thirds.oracle(values))

    def test_strict_threshold(self):
        self.assertEqual("1\n2\n", thirds.oracle((1, 2, 2)))
        self.assertEqual("0\n", thirds.oracle((1, 1, 2, 2, 3, 3)))

    def test_signed_extrema(self):
        hi, lo = thirds.I64_MAX, thirds.I64_MIN
        self.assertEqual(f"2\n{lo}\n{hi}\n", thirds.oracle((hi, lo, hi, lo, 0)))
        self.assertIn("(-9223372036854775807 - 1)", thirds.harness((lo,)))

    def test_mutant_targets(self):
        record, explicit, _ = thirds.validate()
        for name, case, target, replacement in thirds.MUTANTS:
            with self.subTest(name=name):
                self.assertIn(case, explicit)
                self.assertEqual(1, record["reference"].count(target))
                self.assertNotEqual(target, replacement)

    def test_decline_corruptions(self):
        record, _, _ = thirds.validate()
        mutations = {
            "approved": lambda c: c.update(validation={"status": "verified"}),
            "license": lambda c: c.update(license_status="approved"),
            "pin": lambda c: c["compiler"].update(commit="0" * 40),
            "duplicate_id": lambda c: c["cases"][1].update(id=c["cases"][0]["id"]),
            "wrong_number": lambda c: c["cases"][1]["arguments"]["values"].__setitem__(0, "-0"),
            "overflow": lambda c: c["cases"][1]["arguments"]["values"].__setitem__(0, "9223372036854775808"),
            "status_boolean": lambda c: c["cases"][0]["expected"].update(exit_code=False),
            "wrong_output": lambda c: c["cases"][0]["expected"].update(stdout="1\n0\n"),
            "wrong_harness": lambda c: c["cases"][0].update(harness="print(1);"),
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "corrupt.json")
            for key, mutate in mutations.items():
                with self.subTest(key=key):
                    changed = copy.deepcopy(record)
                    mutate(changed)
                    path.write_text(json.dumps(changed), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        thirds.validate(path)

    def test_compiler_hash_is_checked_before_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "not-scarp.exe")
            path.write_bytes(b"This is not the approved compiler.")
            with self.assertRaisesRegex(ValueError, "compiler SHA-256 mismatch"):
                thirds.verify_binary(path)
