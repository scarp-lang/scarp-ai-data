"""Offline invariants and evidence safeguards for preorder tape candidates."""
from itertools import product
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import check_preorder_tree_candidates as tree


def numbers(line):
    return tuple(map(int, line.split()[1:]))


class ParsedTreeLaws(unittest.TestCase):
    def test_shape_inventory_has_five_ordered_trees(self):
        valid, invalid = tree.shape_inventory()
        self.assertEqual((len(valid), len(invalid)), (5, 30))
        for tape in valid:
            parsed = tree.parse_tree(tape)
            self.assertEqual(len(tree.preorder(parsed)), 3)
        for tape in invalid:
            with self.assertRaises(tree.MalformedTree):
                tree.parse_tree(tape)

    def test_mirror_twice_recovers_every_shape_and_repeated_or_distinct_labels(self):
        for tape, in tree.cases("mirror"):
            first = tree.expected_plain("mirror", [tape])
            if first == "none":
                continue
            twin = numbers(first)
            self.assertEqual(numbers(tree.expected_plain("mirror", [twin])), tape)
            self.assertEqual(tree.expected_plain("stats", [tape]), tree.expected_plain("stats", [twin]))

    def test_extent_is_a_self_contained_subtree_and_excludes_sibling_tokens(self):
        for tape, ordinal in tree.cases("extent"):
            observed = tree.expected_plain("extent", (tape, ordinal))
            if observed == "none":
                continue
            start, count = numbers(observed)
            self.assertIn(count, (3, 5, 7))
            self.assertLessEqual(start + count, 7)
            subtree = tree.parse_tree(tape[start:start + count])
            self.assertEqual(subtree.label, tape[start])
            self.assertEqual(len(tree.preorder(subtree)), (count - 1) // 2)
            with self.assertRaises(tree.MalformedTree):
                tree.parse_tree(tape[start:start + count - 1])

    def test_ancestor_is_symmetric_idempotent_and_by_position_not_label(self):
        valid, _ = tree.shape_inventory()
        for mask, labels in product(valid, ((1, 2, 3), (3, 1, 2), (2, 2, 2))):
            tape = tree.labelled(mask, labels)
            for a, b in product(range(3), repeat=2):
                got = numbers(tree.expected_plain("ancestor", [tape, a, b]))[0]
                exchanged = numbers(tree.expected_plain("ancestor", [tape, b, a]))[0]
                self.assertEqual(got, exchanged)
                self.assertLessEqual(got, min(a, b))
                if a == b:
                    self.assertEqual(got, a)

    def test_subtree_intervals_are_nested_or_disjoint(self):
        valid, _ = tree.shape_inventory()
        for tape in valid:
            parsed = tree.parse_tree(tape)
            intervals = [(node.start, node.stop) for node in tree.preorder(parsed)]
            for a, b in product(intervals, repeat=2):
                inside = a[0] <= b[0] and b[1] <= a[1]
                outside = b[0] <= a[0] and a[1] <= b[1]
                separate = b[0] >= a[1] or a[0] >= b[1]
                self.assertTrue(inside or outside or separate)

    def test_generated_inventory_has_signed_limits_and_no_duplicates(self):
        for name in tree.ARITY:
            generated = tree.cases(name)
            self.assertEqual(len(set(generated)), len(generated))
            all_values = {value for tape, *rest in generated for value in [*tape, *rest]}
            self.assertIn(tree.I64_MIN, all_values)
            self.assertIn(tree.I64_MAX, all_values)


class EvidenceGates(unittest.TestCase):
    def test_source_interpolation_accepts_only_i64_boundaries_and_fixed_shapes(self):
        for args in ([[1] * 6], [[False] * 7], [[1] * 6 + ["0); print(1);"]], [[1 << 63] * 7]):
            with self.assertRaisesRegex(ValueError, "unsafe input tape"):
                tree.harness("mirror", args, 0)
        with self.assertRaisesRegex(ValueError, "unsafe input tape"):
            tree.harness("ancestor", [[1] * 7, True, 0], 0)

    def test_alias_bound_result_survives_tape_mirrors_and_rejection(self):
        sample = [1, 2, 0, 0, 3, 0, 0]
        self.assertEqual(tree.expected_alias("mirror", [sample]),
                         "some 1 3 0 0 2 0 0 input 1 2 0 0 3 0 0")
        invalid = [0, 1, 2, 3, 0, 0, 0]
        self.assertEqual(tree.expected_alias("mirror", [invalid]), "none input 0 1 2 3 0 0 0")
        self.assertEqual(tree.harness("mirror", [sample], 3).count("input_3[6]"), 2)

    def test_manifest_cannot_promote_an_unverified_fixture(self):
        with tempfile.TemporaryDirectory() as folder:
            copied = Path(folder) / "family"
            shutil.copytree(tree.FAMILY, copied)
            file = copied / "manifest.json"
            original = json.loads(file.read_bytes())
            changed = json.loads(file.read_bytes())
            changed["tasks"]["mirror"]["cases"][0][2] = "some 1 2 0 0 3 0 0"
            file.write_text(json.dumps(changed), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "fixture drift"):
                tree.records(copied)
            original["license_status"] = "approved"
            file.write_text(json.dumps(original), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "review gate"):
                tree.records(copied)

    def test_mutants_have_one_edit_site_and_an_explicit_normal_witness(self):
        tasks, sources, _ = tree.records()
        for name, rows in tree.MUTANTS.items():
            labels = {case_id for case_id, _, _ in tasks[name]["cases"]}
            self.assertEqual(len({slug for slug, _, _, _ in rows}), 2)
            for _, label, before, after in rows:
                self.assertEqual(sources[name].count(before), 1)
                self.assertNotEqual(before, after)
                self.assertIn(label, labels)


if __name__ == "__main__":
    unittest.main()
