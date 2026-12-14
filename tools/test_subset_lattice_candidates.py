"""Independent identities and source/evidence safeguards for subset workflows."""
from itertools import product
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import check_subset_lattice_candidates as lattice


def delta(mask, value=1):
    return tuple(value if i == mask else 0 for i in range(8))


class LatticeLaws(unittest.TestCase):
    def test_mobius_undoes_zeta_on_all_three_value_signal_assignments(self):
        for signal in product((-1, 0, 1), repeat=8):
            self.assertEqual(lattice.transform(lattice.transform(signal), inverse=True), signal)
            self.assertEqual(lattice.transform(lattice.transform(signal, inverse=True)), signal)

    def test_union_product_diagonalizes_under_the_subset_transform(self):
        signals = [delta(i, -2) for i in range(8)] + [
            (1, -2, 3, -4, 5, -6, 7, -8), (1_000_000,) * 8,
        ]
        for left, right in product(signals, repeat=2):
            convolution = lattice.convolve(left, right, False)
            expected = tuple(a * b for a, b in zip(lattice.transform(left), lattice.transform(right)))
            self.assertEqual(lattice.transform(convolution), expected)

    def test_overlap_changes_exactly_the_basis_products_sharing_a_feature(self):
        for a, b in product(range(8), repeat=2):
            left, right = delta(a, 2), delta(b, -3)
            union = lattice.convolve(left, right, False)
            self.assertEqual(union, delta(a | b, -6))
            self.assertEqual(lattice.convolve(left, right, True), (0,) * 8 if a & b else union)

    def test_both_convolutions_are_associative_and_have_the_empty_subset_identity(self):
        signals = [(0,) * 8, tuple(range(8)), (1, -2, 3, -4, 5, -6, 7, -8),
                   *[delta(i, -1) for i in range(8)]]
        for disjoint in (False, True):
            for a in signals:
                self.assertEqual(lattice.convolve(a, delta(0), disjoint), a)
                self.assertEqual(lattice.convolve(delta(0), a, disjoint), a)
            for a, b, c in product(signals, repeat=3):
                left = lattice.convolve(lattice.convolve(a, b, disjoint), c, disjoint)
                right = lattice.convolve(a, lattice.convolve(b, c, disjoint), disjoint)
                self.assertEqual(left, right)

    def test_dense_signed_boundary_has_large_exact_but_distinct_results(self):
        left, right = (1_000_000,) * 8, (-1_000_000,) * 8
        disjoint = lattice.expected_plain("disjoint", (left, right))
        union = lattice.expected_plain("union", (left, right))
        self.assertEqual(disjoint.split()[-1], "-8000000000000")
        self.assertEqual(union.split()[-1], "-27000000000000")
        self.assertEqual(lattice.expected_plain("mobius", ((8_000_001,) * 8,)), "none")

    def test_schedules_have_no_repeated_args_and_signed_endpoints(self):
        for name in lattice.ARITY:
            generated = lattice.cases(name)
            self.assertEqual(len(set(generated)), len(generated))
            seen = {value for args in generated for arr in args for value in arr}
            self.assertIn(lattice.I64_MIN, seen)
            self.assertIn(lattice.I64_MAX, seen)


class EvidenceGates(unittest.TestCase):
    def test_array_shape_and_type_validation_prevents_interpolation(self):
        for arguments in ([[0] * 7], [[False] * 8], [[0] * 7 + ["0); print(4);"]], [[1 << 63] * 8]):
            with self.assertRaisesRegex(ValueError, "unsafe array arguments"):
                lattice.harness("zeta", arguments, 0)

    def test_expected_original_aliases_are_visible_on_success_and_rejection(self):
        sample = tuple(range(8))
        witness = lattice.expected_with_aliases("union", (sample, delta(0)))
        self.assertTrue(witness.endswith("input 0 1 2 3 4 5 6 7 input 1 0 0 0 0 0 0 0"))
        bad = lattice.expected_with_aliases("zeta", (delta(0, lattice.I64_MIN),))
        self.assertEqual(bad, f"none input {lattice.I64_MIN} 0 0 0 0 0 0 0")
        rendered = lattice.harness("union", (sample, delta(0)), 7)
        self.assertIn('case None { print("scarp-lattice-7 none", "input", input_7_0[0]', rendered)
        self.assertIn('case Some(v) { print("scarp-lattice-7 some", v[0]', rendered)
        self.assertEqual(rendered.count("input_7_1[7]"), 2)

    def test_manifest_cannot_promote_candidates_or_replace_the_authoritative_value(self):
        with tempfile.TemporaryDirectory() as root:
            copied = Path(root) / "family"
            shutil.copytree(lattice.FAMILY, copied)
            path = copied / "manifest.json"
            clean = json.loads(path.read_bytes())
            tampered = json.loads(path.read_bytes())
            tampered["tasks"]["union"]["cases"][2][2] = "some 0 0 0 0 0 0 0 0"
            path.write_text(json.dumps(tampered), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "fixture drift"):
                lattice.records(copied)
            clean["validation"]["status"] = "validated"
            path.write_text(json.dumps(clean), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "review gate"):
                lattice.records(copied)

    def test_all_wrong_alternatives_reference_unique_sites_and_explicit_cases(self):
        tasks, sources, _ = lattice.records()
        self.assertEqual(set(tasks), set(lattice.MUTANTS))
        for name, mutations in lattice.MUTANTS.items():
            self.assertEqual(len({slug for slug, _, _, _ in mutations}), 2)
            fixtures = {label for label, _, _ in tasks[name]["cases"]}
            for _, case_id, old, new in mutations:
                self.assertIn(case_id, fixtures)
                self.assertEqual(sources[name].count(old), 1)
                self.assertNotEqual(old, new)


if __name__ == "__main__":
    unittest.main()
