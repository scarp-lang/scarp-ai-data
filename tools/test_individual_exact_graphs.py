"""Check independent graph oracles against Prim and explicit walks."""
import itertools
import unittest

from check_individual_batch import DATA_DIR, expected_output
from individual_exact_graphs import (
    FOREST, HOP, MAXIMUM, MINIMUM, TASKS, domains, forest_args, hop_args,
)
from individual_properties import cases
from individual_quality import mutations, render_harness
from individual_record import read_record


def prim_forest(size, edges):
    total, components = 0, 0
    unvisited = set(range(size))
    while unvisited:
        component = {unvisited.pop()}
        components += 1
        while True:
            frontier = []
            for u, v, w in edges:
                if u in component and v in unvisited:
                    frontier.append((w, v))
                if v in component and u in unvisited:
                    frontier.append((w, u))
            if not frontier:
                break
            w, v = min(frontier)
            unvisited.remove(v)
            component.add(v)
            total += w
    return f"ok {total} {components}\n"


def explicit_walks(edges, origin, target, hops):
    reachable = [(origin, 0)]
    for _ in range(hops):
        reachable = [(v, cost + w) for node, cost in reachable
                     for u, v, w in edges if u == node]
    best = min((cost for node, cost in reachable if node == target), default=None)
    return "none\n" if best is None else f"some {best}\n"


class ExactGraphTests(unittest.TestCase):
    def test_forest_subset_oracle_agrees_with_prim_on_generated_topologies(self):
        for args in domains(FOREST):
            n = int(args["size"])
            edges = [tuple(map(int, row)) for row in args["edges"]]
            actual = expected_output(FOREST, args)
            if not 0 <= n <= 8:
                self.assertEqual(actual, "error size\n")
            elif any(min(u, v) < 0 or max(u, v) >= n for u, v, _ in edges):
                self.assertEqual(actual, "error endpoint\n")
            else:
                self.assertEqual(actual, prim_forest(n, edges), args)

    def test_forest_cost_is_invariant_under_edge_order_and_orientation(self):
        rows = ((0, 1, -2), (1, 0, 9), (1, 2, 7), (2, 2, MINIMUM), (0, 2, 3))
        for edges in itertools.permutations(rows):
            forward = forest_args(4, edges)
            flipped = forest_args(4, [(b, a, w) for a, b, w in edges])
            self.assertEqual(expected_output(FOREST, forward), "ok 1 2\n")
            self.assertEqual(expected_output(FOREST, flipped), "ok 1 2\n")

    def test_symbolic_extremes_do_not_enter_fixed_width_arithmetic(self):
        for weight in (MINIMUM, MAXIMUM):
            chain = [(i, i+1, weight) for i in range(7)]
            self.assertEqual(expected_output(FOREST, forest_args(8, chain)), f"ok {7 * weight} 1\n")
            loop = [(0, 0, weight)]
            self.assertEqual(expected_output(HOP, hop_args(1, loop, 0, 0, 6)), f"some {6 * weight}\n")

    def test_hop_min_plus_oracle_agrees_with_bounded_walk_enumeration(self):
        for args in domains(HOP):
            n, origin, target, hops = (int(args[key]) for key in ("size", "origin", "target", "hops"))
            edges = [tuple(map(int, row)) for row in args["edges"]]
            actual = expected_output(HOP, args)
            if not 1 <= n <= 8:
                self.assertEqual(actual, "error size\n")
            elif not (0 <= origin < n and 0 <= target < n):
                self.assertEqual(actual, "error vertex\n")
            elif not 0 <= hops <= 6:
                self.assertEqual(actual, "error hops\n")
            elif any(min(u, v) < 0 or max(u, v) >= n for u, v, _ in edges):
                self.assertEqual(actual, "error endpoint\n")
            else:
                self.assertEqual(actual, explicit_walks(edges, origin, target, hops), args)

    def test_exact_walk_excludes_cheaper_shorter_walk_and_accepts_revisits(self):
        graph = [(0, 2, -30), (0, 1, 5), (1, 2, 6), (1, 1, -4)]
        expected = ["none", "some -30", "some 11", "some 7", "some 3", "some -1"]
        for hops, result in enumerate(expected):
            self.assertEqual(expected_output(HOP, hop_args(3, graph, 0, 2, hops)), result + "\n")
        for hops in range(6):
            self.assertEqual(expected_output(HOP, hop_args(3, graph, 2, 0, hops)), "none\n")

    def test_error_order_and_zero_hop_still_validate_entire_graph(self):
        broken = [(0, 1, 0)]
        self.assertEqual(expected_output(HOP, hop_args(0, broken, -1, 0, -1)), "error size\n")
        self.assertEqual(expected_output(HOP, hop_args(1, broken, -1, 0, -1)), "error vertex\n")
        self.assertEqual(expected_output(HOP, hop_args(1, broken, 0, 0, -1)), "error hops\n")
        self.assertEqual(expected_output(HOP, hop_args(1, broken, 0, 0, 0)), "error endpoint\n")
        self.assertEqual(expected_output(HOP, hop_args(1, [], 0, 0, 0)), "some 0\n")

    def test_record_harnesses_and_mutants_validate_gate_boundaries(self):
        for slug, count in TASKS.items():
            data = read_record(DATA_DIR / (slug + ".json"))
            self.assertEqual(len(data["cases"]), count)
            self.assertGreater(len(cases(slug, data, expected_output)), 200)
            self.assertEqual(len(list(mutations(slug, data))), 3)
            for case in data["cases"]:
                harness = case["harness"]
                self.assertEqual(render_harness(slug, case["arguments"]), harness)
                self.assertIn("assert(original == [list:", harness)
        for edges in (None, [[1, 2]], [[1, 2, True]], [[1, 2, "-0"]], [[1, 1, 1]] * 13):
            with self.subTest(edges=edges), self.assertRaises(ValueError):
                render_harness(FOREST, {"size": "2", "edges": edges})


if __name__ == "__main__":
    unittest.main()
