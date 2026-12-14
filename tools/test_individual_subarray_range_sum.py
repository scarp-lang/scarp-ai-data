"""Independent oracle and candidate format checks for exact range sums."""

import copy
import json
from pathlib import Path
import tempfile
import unittest

import check_subarray_range_sum as ranges


class SubarrayRangeSumTests(unittest.TestCase):
    def test_inventory(self):
        _, explicit, seen = ranges.validate()
        self.assertEqual(len(explicit), 19)
        self.assertEqual(set(explicit.values()), seen)

    def test_zero_inputs(self):
        for values in ((), (10,), (0, 0), (-5,) * 7):
            self.assertEqual(ranges.oracle(values), "ok 0\n")

    def test_arithmetic_progressions(self):
        # For n items at step d, group by span length and telescope.
        for n in range(12):
            for step in (-13, -1, 0, 1, 19):
                expected = abs(step) * (n - 1) * n * (n + 1) // 6
                values = tuple(10 + i * step for i in range(n))
                self.assertEqual(ranges.oracle(values), f"ok {expected}\n")

    def test_symmetry_and_translation(self):
        for values in ranges.domains():
            observed = ranges.oracle(values)
            self.assertEqual(observed, ranges.oracle(values[::-1]), values)
            self.assertEqual(observed, ranges.oracle(tuple(-x for x in values)), values)
            self.assertEqual(observed, ranges.oracle(tuple(x + 77 for x in values)), values)

    def test_wide_signed_extrema_and_limit(self):
        lo, hi = ranges.I64_MIN, ranges.I64_MAX
        values = (lo, hi) * 64
        self.assertEqual(ranges.oracle((lo, hi)), f"ok {hi - lo}\n")
        self.assertEqual(ranges.oracle(values), f"ok {(hi - lo) * 128 * 127 // 2}\n")
        self.assertEqual(ranges.oracle(values + (lo,)), "error input_limit\n")
        self.assertIn("(-9223372036854775807 - 1)", ranges.harness((lo, hi)))

    def test_mutation_targets(self):
        record, explicit, _ = ranges.validate()
        for name, case, before, after in ranges.MUTANTS:
            with self.subTest(name=name):
                self.assertIn(case, explicit)
                self.assertEqual(1, record["reference"].count(before))
                self.assertNotEqual(before, after)

    def test_invalid_descriptors(self):
        for bad in (
            {"alternating": {"first": "0", "second": "0", "count": 2}},
            {"alternating": {"first": "0", "second": "1", "count": True}},
            {"alternating": {"first": "0", "second": "1", "count": 130}},
            {"values": ["-0"]},
            {"values": ["9223372036854775808"]},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    ranges.unpack(bad)

    def test_declaration_corruptions_rejected(self):
        record, _, _ = ranges.validate()
        mutations = {
            "approved": lambda c: c.update(validation={"status": "verified"}),
            "license": lambda c: c.update(license_status="approved"),
            "pin": lambda c: c["compiler"].update(commit="0" * 40),
            "duplicate_id": lambda c: c["cases"][1].update(id=c["cases"][0]["id"]),
            "wrong_output": lambda c: c["cases"][0]["expected"].update(stdout="ok 1\n"),
            "wrong_status": lambda c: c["cases"][0]["expected"].update(exit_code=False),
            "wrong_harness": lambda c: c["cases"][0].update(harness="print(42);"),
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "corrupt.json")
            for name, mutate in mutations.items():
                with self.subTest(name=name):
                    changed = copy.deepcopy(record)
                    mutate(changed)
                    path.write_text(json.dumps(changed), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        ranges.validate(path)

    def test_asset_hash_checked_before_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "not-scarp.exe")
            path.write_bytes(b"not the pinned executable")
            with self.assertRaisesRegex(ValueError, "compiler SHA-256 mismatch"):
                ranges.verify_binary(path)
