"""Independent controls for the canonical dependency order candidate."""

import heapq
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import check_canonical_dependency_order as topo


def indegree_oracle(n, src, dst):
    outgoing = [[] for _ in range(n)]
    incoming = [0] * n
    for a, b in zip(src, dst):
        outgoing[a].append(b)
        incoming[b] += 1
    ready = [vertex for vertex in range(n) if incoming[vertex] == 0]
    heapq.heapify(ready)
    order = []
    while ready:
        vertex = heapq.heappop(ready)
        order.append(vertex)
        for next_vertex in outgoing[vertex]:
            incoming[next_vertex] -= 1
            if incoming[next_vertex] == 0:
                heapq.heappush(ready, next_vertex)
    if len(order) != n:
        return "cycle\n"
    return f"some {n}\n" + "".join(f"{vertex}\n" for vertex in order)


class DependencyOrderTests(unittest.TestCase):
    def test_permutation_oracle_matches_independent_indegree_solver(self):
        rows = list(topo.domains())
        self.assertEqual(len(rows), 576)
        self.assertEqual(len(set(rows)), 576)
        for row in rows:
            self.assertEqual(topo.oracle(*row), indegree_oracle(*row), row)

    def test_empty_graph_is_success_not_cycle(self):
        self.assertEqual(topo.oracle(0, (), ()), "some 0\n")
        self.assertEqual(topo.oracle(1, (0,), (0,)), "cycle\n")

    def test_parallel_edges_and_reordering_are_invariant(self):
        variants = (
            (4, (2, 0), (3, 2)),
            (4, (0, 2, 0), (2, 3, 2)),
        )
        for row in variants:
            self.assertEqual(topo.oracle(*row), indegree_oracle(*row))
        self.assertEqual(topo.oracle(*variants[0]), topo.oracle(*variants[1]))

    def test_malformed_arguments_take_precedence_over_cycle(self):
        self.assertEqual(topo.oracle(-1, (0,), ()), "error vertex_count\n")
        self.assertEqual(topo.oracle(2, (0, 1, 9), (1, 0)), "error edge_shape\n")
        self.assertEqual(topo.oracle(2, (0, 1, 9), (1, 0, 0)), "error edge_endpoint\n")

    def test_tampered_harness_and_boolean_member_are_rejected(self):
        for field, value, error in (
            ("harness", topo.harness(1, (), ()), "harness"),
            ("arguments", {"n": 1, "src": [False], "dst": [0]}, "integers"),
        ):
            original = json.loads(topo.DATA.read_text(encoding="utf-8"))
            original["cases"][0][field] = value
            with self.subTest(field=field), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "candidate.json"
                path.write_text(json.dumps(original), encoding="utf-8")
                with patch.object(topo, "DATA", path), self.assertRaisesRegex(ValueError, error):
                    topo.validate()


if __name__ == "__main__":
    unittest.main()
