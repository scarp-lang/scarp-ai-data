import json
from pathlib import Path
import shutil
import tempfile
import unittest

from check_forward_poset_candidates import (
    DIRECTORY, EDGE_ORDER, VERTICES, boundary, candidates, edges, has_path, oracle, orders, records, reduction
)
from scarp_research_manifest import REVISION_PREFIX, valid_reference


class GraphOracleTests(unittest.TestCase):
    def test_every_graph_accepts_forward_vertex_order(self):
        for graph in range(1024):
            valid = orders(graph)
            self.assertEqual(valid[0], 12345)
            self.assertEqual(oracle("count", (graph,)), (len(valid),))
            self.assertEqual(oracle("unrank", (graph, len(valid) - 1)), (valid[-1],))
            self.assertIsNone(oracle("unrank", (graph, len(valid))))

    def test_reduction_closure_characterization_over_every_graph(self):
        for graph in range(1024):
            direct, reachable = reduction(graph)
            self.assertEqual(direct & graph, direct, graph)
            self.assertEqual(reachable | graph, reachable, graph)
            self.assertEqual(reduction(direct), (direct, reachable), graph)
            self.assertEqual(reduction(reachable), (direct, reachable), graph)
            self.assertEqual(orders(graph), orders(direct), graph)
            self.assertEqual(orders(graph), orders(reachable), graph)

    def test_transitively_closed_graph_contains_all_two_step_paths(self):
        for graph in range(1024):
            _, reachable = reduction(graph)
            reachable_pairs = edges(reachable)
            for start, pivot in reachable_pairs:
                for origin, stop in reachable_pairs:
                    if pivot == origin:
                        self.assertIn((start, stop), reachable_pairs)

    def test_each_reduction_edge_is_essential(self):
        for graph in range(1024):
            minimal, _ = reduction(graph)
            actual = edges(minimal)
            for edge in actual:
                self.assertFalse(has_path(actual - {edge}, *edge))

    def test_ideals_are_exact_prefix_sets_of_linear_extensions(self):
        for graph in range(1024):
            prefixes = {0}
            for code in orders(graph):
                bits = 0
                for digit in str(code):
                    bits |= 1 << (int(digit) - 1)
                    prefixes.add(bits)
            actual = {bits for bits in range(32) if boundary(graph, bits)[0]}
            self.assertEqual(actual, prefixes, graph)

    def test_maximal_vertices_and_frontier_equal_single_bit_ideal_edits(self):
        for graph in range(1024):
            ideals = {bits: boundary(graph, bits)[1:] for bits in range(32)
                      if boundary(graph, bits)[0]}
            for subset, (maximal, frontier) in ideals.items():
                removed = added = 0
                for v in VERTICES:
                    bit = 1 << v
                    if subset & bit and (subset ^ bit) in ideals:
                        removed |= bit
                    if not subset & bit and (subset | bit) in ideals:
                        added |= bit
                self.assertEqual((maximal, frontier), (removed, added), (graph, subset))

    def test_nonideal_witness_contains_only_excluded_immediate_predecessors(self):
        for graph in range(1024):
            for mask in (6, 13, 21, 30):
                valid, witness, frontier = boundary(graph, mask)
                if valid:
                    continue
                self.assertNotEqual(witness, 0)
                self.assertEqual(frontier, 0)
                for vertex in VERTICES:
                    bit = 1 << vertex
                    if witness & bit:
                        self.assertFalse(mask & bit)
                        self.assertTrue(any(i == vertex and mask & (1 << j) for i, j in edges(graph)))

    def test_target_major_edge_order_and_masks(self):
        self.assertEqual(EDGE_ORDER, ((0,1), (0,2), (1,2), (0,3), (1,3), (2,3),
                                      (0,4), (1,4), (2,4), (3,4)))
        for index, edge in enumerate(EDGE_ORDER):
            self.assertEqual(edges(1 << index), {edge})
        self.assertEqual(edges(1023), set(EDGE_ORDER))

    def test_generated_inventory_covers_every_mask_without_duplicate_rows(self):
        for name in ("count", "unrank", "reduction", "boundary"):
            rows = candidates(name)
            self.assertEqual(len(set(rows)), len(rows))
            self.assertTrue(set(range(1024)) <= {row[0] for row in rows})

    def test_order_rank_handles_empty_input_domain_separately(self):
        self.assertEqual(oracle("unrank", (0, 119)), (54321,))
        self.assertIsNone(oracle("unrank", (0, 120)))
        self.assertIsNone(oracle("count", (1024,)))


class InventoryValidationTests(unittest.TestCase):
    def setUp(self):
        staging = tempfile.TemporaryDirectory()
        self.addCleanup(staging.cleanup)
        self.root = Path(staging.name) / "research"
        shutil.copytree(DIRECTORY, self.root)
        self.path = self.root / "manifest.json"

    def edit(self, change):
        data = json.loads(self.path.read_text())
        change(data)
        self.path.write_text(json.dumps(data))

    def test_exact_manifest_inventory(self):
        tasks, sources, hashes = records(self.root)
        self.assertEqual(set(tasks), set(sources))
        self.assertEqual(len(hashes), 6)
        self.assertTrue(all(len(task["cases"]) == 8 for task in tasks.values()))

    def test_bad_case_rows_fail_before_unpacking(self):
        self.edit(lambda m: m["tasks"]["count"]["cases"].__setitem__(0, ["bad"]))
        with self.assertRaisesRegex(ValueError, "invalid case row"):
            records(self.root)

    def test_non_string_case_identifiers_are_rejected(self):
        self.edit(lambda m: m["tasks"]["count"]["cases"][0].__setitem__(0, 1))
        with self.assertRaisesRegex(ValueError, "bad case label"):
            records(self.root)

    def test_witness_case_removed(self):
        self.edit(lambda m: m["tasks"]["count"]["cases"].pop(0))
        with self.assertRaisesRegex(ValueError, "mutant witness missing"):
            records(self.root)

    def test_refs_reject_path_traversal_and_empty_components(self):
        for raw in (None, False, 100, REVISION_PREFIX, REVISION_PREFIX + "/foo",
                    REVISION_PREFIX + "docs/../README.md", REVISION_PREFIX + "./README.md",
                    REVISION_PREFIX + "README.md#others"):
            self.assertFalse(valid_reference(raw))
        self.assertTrue(valid_reference(REVISION_PREFIX + "docs/fixed-arrays.md"))

    def test_signed_arguments_reject_boolean_and_overflow(self):
        with self.assertRaisesRegex(ValueError, "malformed signed poset"):
            oracle("count", [False])
        with self.assertRaisesRegex(ValueError, "malformed signed poset"):
            oracle("unrank", [0, 1 << 63])


if __name__ == "__main__":
    unittest.main()
