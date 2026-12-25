"""Finite graph laws and evidence guards for the bipartite matching candidates."""
from itertools import combinations, product
import json
from math import prod
from pathlib import Path
import shutil
import tempfile
import unittest

import check_bipartite_matching_candidates as matching


def integer(line):
    return int(line.split()[-1])


def mask_of(vertices):
    return sum(1 << vertex for vertex in vertices)


class MatchingLaws(unittest.TestCase):
    def test_hall_deficiency_equals_the_shortfall_for_every_small_graph(self):
        for graph in range(512):
            maximum = integer(matching.expected("size", [graph]))
            witness = matching.hall_witness(graph)
            if witness is None:
                self.assertEqual(maximum, 3)
                self.assertGreater(integer(matching.expected("perfect", [graph])), 0)
            else:
                left, right, deficit = witness
                self.assertEqual(deficit, 3 - maximum)
                self.assertEqual(left.bit_count() - right.bit_count(), deficit)
                edges = matching.neighbors(graph)
                chosen = [edges[i] for i in range(3) if left & (1 << i)]
                self.assertEqual(mask_of(set().union(*chosen)), right)
                self.assertEqual(integer(matching.expected("perfect", [graph])), 0)

    def test_permanent_matches_independent_column_subset_inclusion_exclusion(self):
        for graph in range(512):
            edges = matching.neighbors(graph)
            value = 0
            for count in range(4):
                for columns in combinations(range(3), count):
                    value += ((-1) ** (3 - count)) * prod(len(set(columns) & neighbors)
                                                         for neighbors in edges)
            self.assertEqual(integer(matching.expected("perfect", [graph])), value)

    def test_canonical_assignment_is_feasible_optimal_and_earliest(self):
        for graph in range(512):
            line = matching.expected("canonical", [graph])
            answer = tuple(map(int, line.split()[1:]))
            edges = matching.neighbors(graph)
            appointed = {left: right for left, right in enumerate(answer) if right != 3}
            self.assertEqual(len(appointed), len(set(appointed.values())))
            self.assertTrue(all(right in edges[left] for left, right in appointed.items()))
            optimum = integer(matching.expected("size", [graph]))
            self.assertEqual(len(appointed), optimum)
            self.assertTrue(all(answer <= item for size, item in matching.all_assignments(graph)
                                if size == optimum))
        self.assertEqual(matching.expected("canonical", [267]), "some 1 0 2")

    def test_transposition_preserves_matching_size_and_count(self):
        for graph in range(512):
            transpose = sum(1 << (3 * right + left)
                            for left, right in product(range(3), repeat=2)
                            if graph & (1 << (3 * left + right)))
            for name in ("size", "perfect"):
                self.assertEqual(matching.expected(name, [graph]), matching.expected(name, [transpose]))

    def test_adding_a_single_edge_cannot_reduce_size_or_perfect_count(self):
        for graph in range(512):
            size = integer(matching.expected("size", [graph]))
            count = integer(matching.expected("perfect", [graph]))
            for bit in range(9):
                larger = graph | (1 << bit)
                self.assertLessEqual(size, integer(matching.expected("size", [larger])))
                self.assertLessEqual(count, integer(matching.expected("perfect", [larger])))

    def test_positive_witness_ties_use_smallest_numeric_row_mask(self):
        self.assertEqual(matching.hall_witness(11), (4, 0, 1))
        self.assertEqual(matching.hall_witness(73), (7, 1, 2))
        self.assertIsNone(matching.hall_witness(511))
        for name in matching.NAMES:
            schedule = matching.candidates(name)
            self.assertEqual(len(schedule), len(set(schedule)))
            self.assertIn((matching.I64_MIN,), schedule)
            self.assertIn((matching.I64_MAX,), schedule)


class EvidenceGates(unittest.TestCase):
    def test_untrusted_non_integer_not_interpolated_as_source(self):
        for array in ([True], ["0); print(4);"], [1.0], [1 << 63], [0, 1]):
            with self.assertRaisesRegex(ValueError, "unsafe argument"):
                matching.harness("hall", array, 0)
        self.assertEqual(matching.expected("hall", [matching.I64_MAX]), "error invalid")
        self.assertEqual(matching.expected("perfect", [matching.I64_MIN]), "none")

    def test_reference_cannot_promote_candidate_or_trust_the_declared_result(self):
        with tempfile.TemporaryDirectory() as root:
            copied = Path(root) / "family"
            shutil.copytree(matching.FAMILY, copied)
            file = copied / "manifest.json"
            initial = json.loads(file.read_bytes())
            changed = json.loads(file.read_bytes())
            changed["tasks"]["hall"]["cases"][3][2] = "witness 7 3 1"
            file.write_text(json.dumps(changed), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "fixture drift"):
                matching.records(copied)
            initial["validation"]["status"] = "validated"
            file.write_text(json.dumps(initial), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "review gate"):
                matching.records(copied)

    def test_all_mutants_cover_precise_edit_sites_and_executable_case_labels(self):
        tasks, sources, _ = matching.records()
        self.assertEqual(set(tasks), set(matching.MUTANTS))
        for task, mutations in matching.MUTANTS.items():
            self.assertEqual(len({slug for slug, _, _, _ in mutations}), 2)
            labels = {label for label, _, _ in tasks[task]["cases"]}
            for _, label, old, new in mutations:
                self.assertIn(label, labels)
                self.assertEqual(sources[task].count(old), 1)
                self.assertNotEqual(old, new)


if __name__ == "__main__":
    unittest.main()
