"""Exercises for candidate metadata, exact window arithmetic, and replay guards."""
from collections import Counter
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from check_arithmetic_run_summary import (
    MAX, MIN, MUTANTS, audit, harness, optimum, sample_domain, verify_artifacts,
)


class ArithmeticRunTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.labels, cls.seen = audit()

    def reject_change(self, mutate, message):
        data = deepcopy(self.data)
        mutate(data)
        with TemporaryDirectory() as work:
            path = Path(work) / "record.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, message):
                audit(path)

    def test_empty(self):
        self.assertEqual(optimum(()), (0, 0, 1))
        self.assertIn("[list: <integer>]", harness(()))

    def test_singleton(self):
        self.assertEqual(optimum((MIN,)), (1, 0, 1))
        self.assertIn("(-9223372036854775807 - 1)", harness((MIN,)))

    def test_constant(self):
        self.assertEqual(optimum((100,) * 5), (5, 0, 1))

    def test_every_pair_is_arithmetic(self):
        self.assertEqual(optimum((MIN, MAX)), (2, 0, 1))
        self.assertEqual(optimum((MIN, MAX) * 32), (2, 0, 63))

    def test_signed_widening(self):
        self.assertEqual(optimum((MIN, 0, MIN)), (2, 0, 2))
        self.assertEqual(optimum((MIN, -1, MAX - 1)), (3, 0, 1))

    def test_overlapping_ties(self):
        self.assertEqual(optimum((0, 1, 2, 4, 6, 9, 12)), (3, 0, 3))

    def test_late_best_clears_old_ties(self):
        self.assertEqual(optimum((0, 8, 1, 2, 3)), (3, 2, 1))

    def test_contiguity_matters(self):
        self.assertEqual(optimum((0, 100, 1, 500, 2, 7, 3)), (2, 0, 6))

    def test_length_boundary(self):
        self.assertEqual(optimum((10,) * 64), (64, 0, 1))
        self.assertEqual(optimum((10,) * 65), "length")

    def test_reflection_of_winning_set(self):
        row = (2, 1, 0, 2, 4, -50)
        length, _, count = optimum(row)
        self.assertEqual((length, count), (3, 2))
        self.assertEqual(optimum(row[::-1]), (3, 1, 2))

    def test_enumerated_edge_labels_agree_with_collinearity(self):
        # Group all possible nonempty windows by width, using edge equality
        # instead of the verifier's endpoint cross products.
        for n in range(1, 7):
            for row in product((-2, 0, 3), repeat=n):
                starts = {}
                for left in range(n):
                    for right in range(left + 1, n + 1):
                        labels = Counter(b - a for a, b in zip(row[left:right], row[left + 1:right]))
                        if len(labels) <= 1:
                            starts.setdefault(right - left, []).append(left)
                width = max(starts)
                self.assertEqual(optimum(row), (width, min(starts[width]), len(starts[width])), row)

    def test_generator_unique_and_exercises_extrema(self):
        domain = list(sample_domain())
        self.assertEqual(len(domain), len(set(domain)))
        self.assertIn((MIN, MAX, MIN, MAX), domain)
        self.assertEqual({n: sum(len(r) == n for r in domain) for n in (63, 64, 65)}, {63: 18, 64: 18, 65: 18})

    def test_curated_cases_distinct_and_cover_mutation_witnesses(self):
        self.assertEqual(len(self.labels), 30)
        self.assertEqual(set(self.labels.values()), self.seen)
        for name, label, original, _ in MUTANTS:
            with self.subTest(mutant=name):
                self.assertIn(label, self.labels)
                self.assertEqual(self.data["reference"].count(original), 1)

    def test_official_pin_required(self):
        self.reject_change(lambda data: data["compiler"].update(commit="0" * 40), "compiler pin")

    def test_pending_licensing_required(self):
        self.reject_change(lambda data: data.update(license_status="approved"), "pending review")
        self.reject_change(lambda data: data["validation"].update(status="verified"), "pending review")

    def test_expected_output_checked(self):
        self.reject_change(lambda data: data["cases"][0]["expected"].update(stdout="ok 0 0 0\n"), "oracle agreement")
        self.reject_change(lambda data: data["cases"][0]["expected"].update(exit_code=False), "oracle agreement")

    def test_canonical_numeric_strings_required(self):
        self.reject_change(lambda data: data["cases"][1]["arguments"].update(values=["-0"]), "signed 64-bit")
        self.reject_change(lambda data: data["cases"][1]["arguments"].update(values=[str(MAX + 1)]), "signed 64-bit")
        self.reject_change(lambda data: data["cases"][1]["arguments"].update(values=[7]), "noncanonical integer")

    def test_bad_harness_rejected(self):
        self.reject_change(lambda data: data["cases"][0].update(harness=""), "reproducible harness")

    def test_duplicate_case_labels_and_inputs_rejected_separately(self):
        self.reject_change(lambda data: data["cases"][1].update(id="empty"), "case identity")

        def duplicate_input(data):
            label = data["cases"][1]["id"]
            data["cases"][1] = deepcopy(data["cases"][0])
            data["cases"][1]["id"] = label

        self.reject_change(duplicate_input, "reproducible harness")

    def test_untrusted_archive_rejected_without_running_binary(self):
        with TemporaryDirectory() as work:
            archive = Path(work) / "bad.tgz"
            archive.write_bytes(b"unexpected archive")
            with self.assertRaisesRegex(ValueError, "archive digest"):
                verify_artifacts(Path(work) / "nonexistent", archive)


if __name__ == "__main__":
    unittest.main()
