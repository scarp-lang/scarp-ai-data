import copy
import itertools
import json
from pathlib import Path
import tempfile
import unittest

import check_palindrome_span as check


class PalindromeOracleTests(unittest.TestCase):
    def test_earliest_tie_for_both_parities(self):
        self.assertEqual(check.oracle((3, 1, 3, 8, 4, 5, 4)), "ok 0 3\n")
        self.assertEqual(check.oracle((2, 5, 5, 4, 1, 1)), "ok 1 2\n")

    def test_contiguity_not_subsequence(self):
        self.assertEqual(check.oracle((1, 2, 9, 1, 8, 2, 7, 1)), "ok 0 1\n")

    def test_length_boundary_and_empty(self):
        self.assertEqual(check.oracle(()), "ok 0 0\n")
        self.assertEqual(check.oracle((2,) * 64), "ok 0 64\n")
        self.assertEqual(check.oracle((2,) * 65), "error length\n")

    def test_injective_relabeling_preserves_entire_answer(self):
        for values in itertools.product((-1, 0, 1), repeat=5):
            relabel = {-1: 2**63 - 1, 0: -77, 1: -(2**63)}
            self.assertEqual(check.oracle(values), check.oracle(tuple(relabel[v] for v in values)))

    def test_reversal_maps_latest_to_earliest(self):
        for values in itertools.product((0, 1), repeat=7):
            _, first, size = check.oracle(values).split()
            _, reversed_first, reversed_size = check.oracle(values[::-1]).split()
            n = int(size)
            self.assertEqual(size, reversed_size)
            matches = [i for i in range(len(values) - n + 1)
                       if values[i:i+n] == values[i:i+n][::-1]]
            self.assertEqual(int(first), min(matches))
            self.assertEqual(int(reversed_first), len(values) - n - max(matches))

    def test_generated_coverage_has_no_duplicates(self):
        omitted = [(), (0,), tuple(range(30))]
        rows = list(check.systematic(omitted))
        self.assertEqual(len(set(rows)), len(rows))
        self.assertFalse(set(omitted) & set(rows))
        self.assertTrue({(-1, 1, 0, -1, 1, 0), (0,)*6, (1,)*6} <= set(rows))
        self.assertTrue(any(len(row) == 65 for row in rows))


class PalindromeRecordTests(unittest.TestCase):
    def setUp(self):
        self.record = json.loads(check.RECORD.read_text(encoding="utf-8"))

    def rejects(self, field, replacement, message):
        record = copy.deepcopy(self.record)
        record[field] = replacement
        with self.assertRaisesRegex(ValueError, message):
            check.validate(record)

    def test_canonical_record_and_mutation_targets(self):
        self.assertEqual(len(check.validate(self.record)), 24)
        mutants = list(check.mutants(self.record["reference"]))
        self.assertEqual(len({code for _, code in mutants}), 8)
        self.assertNotIn(self.record["reference"], [code for _, code in mutants])

    def test_pins_and_both_review_gates(self):
        self.rejects("compiler", {**check.PIN, "version": "0.0.8-alpha.1"}, "compiler pin")
        self.rejects("license_status", "cleared", "license gate")
        self.rejects("validation", {"status": "verified"}, "validation gate")

    def test_noncanonical_input_and_tampered_expected_output(self):
        record = copy.deepcopy(self.record)
        record["cases"][1]["arguments"]["xs"] = ["-0"]
        with self.assertRaisesRegex(ValueError, "outside signed 64-bit range"):
            check.validate(record)
        record = copy.deepcopy(self.record)
        record["cases"][1]["expected"]["stdout"] = "ok 1 1\n"
        with self.assertRaisesRegex(ValueError, "oracle mismatch"):
            check.validate(record)

    def test_changed_harness_does_not_pass_structural_gate(self):
        self.record["cases"][1]["harness"] = 'print("ok", 0, 1);\n'
        with self.assertRaisesRegex(ValueError, "harness mismatch"):
            check.validate(self.record)

    def test_wrong_archive_is_rejected_before_unpack(self):
        with tempfile.TemporaryDirectory() as folder:
            temp = Path(folder)
            archive = temp / "bad.tar.gz"
            archive.write_bytes(b"not the official release")
            with self.assertRaisesRegex(ValueError, "archive SHA-256 mismatch"):
                check.pinned_binary(archive, temp)
            self.assertFalse((temp / "scarp").exists())


if __name__ == "__main__":
    unittest.main()
