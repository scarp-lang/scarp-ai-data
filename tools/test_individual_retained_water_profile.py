"""Contract, independent geometry, and receipt checks for the water candidate."""
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
import tempfile
import unittest

from check_retained_water_profile import (
    DATA,
    MAX,
    MIN,
    MUTANTS,
    PIN,
    audit,
    depths_by_level,
    harness,
    optimum,
    sample_domain,
    stdout,
)


class RetainedWaterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.rows, cls.seen = audit()

    def test_validate_records(self):
        self.assertEqual(len(self.rows), len(self.seen))
        self.assertEqual(len(self.rows), 28)
        self.assertTrue(all(isinstance(h, str) for case in self.data["cases"]
                            for h in case["arguments"]["heights"]))

    def test_1d_volume_witness_and_count_are_distinct(self):
        self.assertEqual(optimum((9, 0, 5, 0, 9, 5, 9)), (26, 1, 4))

    def test_big_total_widens_before_accumulation(self):
        self.assertEqual(optimum((MAX, 0, 0, MAX)), (2 * MAX, 1, 2))
        self.assertEqual(optimum((MAX,) + (0,) * 62 + (MAX,)), (62 * MAX, 1, 62))

    def test_later_traversal_still_uses_earlier_witness(self):
        self.assertEqual(optimum((8, 3, 8, 3, 8, 3, 8)), (15, 1, 3))
        self.assertEqual(optimum((5, 2, 4, 1, 4)), (5, 3, 2))

    def test_open_ends_are_never_wet(self):
        for row in ((0,), (MAX,), (0, MAX), (MAX, 0), (0, 9, 1, 0)):
            with self.subTest(row=row):
                self.assertEqual(optimum(row), (0, -1, 0))

    def test_empty_and_flat(self):
        self.assertEqual(optimum(()), (0, -1, 0))
        self.assertEqual(optimum((MAX,) * 64), (0, -1, 0))

    def test_negative_and_length_precedence(self):
        self.assertEqual(optimum((MIN,)), "negative")
        self.assertEqual(optimum((0,) * 63 + (-1,)), "negative")
        self.assertEqual(optimum((-1,) + (0,) * 64), "length")
        self.assertEqual(optimum((0,) * 64 + (MIN,)), "length")

    def test_horizontal_levels_against_all_columns_formula(self):
        # This uses direct per-column slices; it does not integrate levels.
        for n in range(7):
            for row in product((0, 1, 4), repeat=n):
                expected = [min(max(row[:i + 1]), max(row[i:])) - height
                            for i, height in enumerate(row)]
                self.assertEqual(depths_by_level(row), expected, row)

    def test_translation_and_integer_scaling_preserve_witness(self):
        for n in range(6):
            for row in product((0, 2, 5), repeat=n):
                total, start, wet = optimum(row)
                self.assertEqual(optimum(tuple(7 + x for x in row)), (total, start, wet))
                self.assertEqual(optimum(tuple(11 * x for x in row)), (11 * total, start, wet))

    def test_reverse_translates_last_to_first_deepest(self):
        for row in product((0, 1, 4), repeat=6):
            total, first, wet = optimum(row)
            if first == -1:
                self.assertEqual(optimum(row[::-1]), (0, -1, 0))
            else:
                depths = depths_by_level(row)
                last = max(i for i, d in enumerate(depths) if d == max(depths))
                self.assertEqual(optimum(row[::-1]), (total, len(row) - 1 - last, wet))

    def test_systematic_replay_domain_is_deterministic_and_unique(self):
        rows = sample_domain()
        self.assertEqual(rows, sample_domain())
        self.assertEqual(len(rows), len(set(rows)))
        self.assertTrue(any(len(row) == 65 and MIN in row for row in rows))
        self.assertTrue(any(len(row) == 64 and isinstance(v := optimum(row), tuple)
                            and v[0] > MAX for row in rows))

    def test_harness_proves_inputs_unchanged_and_renders_minimum(self):
        self.assertIn('bind original = [list: <integer>];', harness(()))
        self.assertIn('assert(original == [list: (-9223372036854775807 - 1)]);', harness((MIN,)))
        self.assertEqual(stdout((62 * MAX, 1, 62)), f"ok {62 * MAX} 1 62\n")

    def test_mutation_anchors_and_labels_are_unique(self):
        for label, fixture, before, after in MUTANTS:
            with self.subTest(label=label):
                self.assertIn(fixture, self.rows)
                self.assertEqual(self.data["reference"].count(before), 1)
                self.assertNotEqual(before, after)
        self.assertEqual(len({name for name, *_ in MUTANTS}), len(MUTANTS))

    def audit_invalid(self, override, reason):
        invalid = deepcopy(self.data)
        override(invalid)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mutated.json"
            path.write_text(json.dumps(invalid), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, reason):
                audit(path)

    def test_wrong_compiler_pin_is_rejected(self):
        self.assertEqual(self.data["compiler"], PIN)
        self.audit_invalid(lambda d: d["compiler"].update(commit="0" * 40), "compiler pin")

    def test_promoted_license_is_rejected(self):
        self.audit_invalid(lambda d: d.update(license_status="verified"), "pending review")

    def test_verified_metadata_without_review_is_rejected(self):
        self.audit_invalid(lambda d: d.update(validation={"status": "verified"}), "pending review")

    def test_duplicate_input_is_rejected(self):
        def duplicate(d):
            record = deepcopy(d["cases"][0])
            record["id"] = "same_empty_case"
            d["cases"].append(record)
        self.audit_invalid(duplicate, "unique reproducible harness")

    def test_corrupt_harness_is_rejected(self):
        self.audit_invalid(lambda d: d["cases"][0].update(harness="print(0);"), "unique reproducible harness")

    def test_corrupt_expected_output_is_rejected(self):
        self.audit_invalid(lambda d: d["cases"][0]["expected"].update(stdout="ok 0 0 0\n"), "oracle agreement")

    def test_noncanonical_integer_is_rejected(self):
        self.audit_invalid(lambda d: d["cases"][1]["arguments"].update(heights=["00"]), "noncanonical integer")

    def test_replay_file_is_inside_pinned_candidate_directory(self):
        self.assertEqual(DATA.parent.name, PIN["version"])


if __name__ == "__main__":
    unittest.main()
