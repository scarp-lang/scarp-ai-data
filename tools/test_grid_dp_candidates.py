"""Offline invariants for monotone-grid oracle and source evidence."""
from itertools import product
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import check_grid_dp_candidates as grid


class GridLaws(unittest.TestCase):
    def test_route_shape_and_lexicographic_order_are_fixed(self):
        codes = (7, 11, 13, 14, 19, 21, 22, 25, 26, 28)
        self.assertEqual(tuple(code for code, _ in grid.UNFILTERED), codes)
        for _, cells in grid.UNFILTERED:
            self.assertEqual(cells[0], 0)
            self.assertEqual(cells[-1], 11)
            self.assertEqual(len(set(cells)), 6)
            differences = tuple(b - a for a, b in zip(cells, cells[1:]))
            self.assertEqual(differences.count(1), 3)
            self.assertEqual(differences.count(4), 2)
            self.assertTrue(all(a % 4 != 3 for a, b in zip(cells, cells[1:]) if b - a == 1))

    def test_additional_obstacles_cannot_generate_routes(self):
        for mask in range(4096):
            before = set(grid.allowed_paths(mask))
            for parked in range(12):
                after = set(grid.allowed_paths(mask | (1 << parked)))
                self.assertLessEqual(after, before)
                self.assertTrue(all(parked not in route for _, route in after))

    def test_through_cell_accounting_matches_total_number_of_path_cells(self):
        for mask in range(4096):
            paths = grid.allowed_paths(mask)
            through = [int(grid.answer("visit", [mask, index]).split()[1]) for index in range(12)]
            self.assertEqual(through[0], len(paths))
            self.assertEqual(through[11], len(paths))
            self.assertEqual(sum(through), 6 * len(paths))

    def test_rank_order_strictly_increases_and_never_returns_blocked_paths(self):
        for mask in range(4096):
            prior = -1
            paths = grid.allowed_paths(mask)
            for rank, (code, _) in enumerate(paths):
                actual = int(grid.answer("kth", [mask, rank]).split()[1])
                self.assertEqual(actual, code)
                self.assertGreater(actual, prior)
                prior = actual
            self.assertEqual(grid.answer("kth", [mask, len(paths)]), "none")

    def test_uniform_signed_costs_choose_first_available_route_and_charge_endpoints(self):
        for mask, cost in product(range(4096), (-1_000_000, 0, 1_000_000)):
            paths = grid.allowed_paths(mask)
            actual = grid.answer("best", [mask, [cost] * 12])
            if not paths:
                self.assertEqual(actual, "none")
            else:
                self.assertEqual(actual, f"some {6 * cost} {paths[0][0]}")

    def test_best_route_cost_is_unchanged_by_a_valid_blocked_cell_penalty(self):
        costs = (0, 0, 0, 0, 0, -4, 3, 0, 0, 0, 0, 0)
        blocked = 1 << 5
        changed = (*costs[:5], -1_000_000, *costs[6:])
        self.assertEqual(grid.answer("best", [blocked, costs]), "some 0 7")
        self.assertEqual(grid.answer("best", [blocked, changed]), "some 0 7")
        self.assertEqual(grid.answer("best", [0, costs]), "some -4 11")
        invalid = (*costs[:5], -1_000_001, *costs[6:])
        self.assertEqual(grid.answer("best", [blocked, invalid]), "none")

    def test_generated_case_inventory_stays_distinct_and_includes_i64_bounds(self):
        def leaves(row):
            for value in row:
                yield from leaves(value) if type(value) is tuple else (value,)
        for task in grid.ARITY:
            cases = grid.candidates(task)
            self.assertEqual(len(cases), len(set(cases)))
            self.assertIn(grid.I64_MIN, set(leaves(cases)))
            self.assertIn(grid.I64_MAX, set(leaves(cases)))

class EvidenceGates(unittest.TestCase):
    def test_interpolation_rejects_unrepresentable_and_non_integer_values(self):
        for args in ([False], [1.0], [1 << 63], ["0); print(7);"]):
            with self.assertRaisesRegex(ValueError, "unsafe interpolation"):
                grid.harness("count", args, 0)
        with self.assertRaisesRegex(ValueError, "unsafe interpolation"):
            grid.harness("best", [0, [0] * 11], 0)

    def test_disputed_fixture_is_rejected_before_execution(self):
        with tempfile.TemporaryDirectory() as folder:
            copied = Path(folder) / "family"
            shutil.copytree(grid.FAMILY, copied)
            here = copied / "manifest.json"
            candidate = json.loads(here.read_bytes())
            candidate["tasks"]["kth"]["cases"][0][2] = "some 28"
            here.write_text(json.dumps(candidate), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "expected fixture drift"):
                grid.records(copied)

    def test_pinned_scope_requires_unique_sites_and_existing_mutant_witnesses(self):
        tasks, sources, _ = grid.records()
        self.assertEqual(set(tasks), set(grid.MUTANTS))
        for name, mutants in grid.MUTANTS.items():
            self.assertEqual(len({data[0] for data in mutants}), 2)
            cases = {label for label, _, _ in tasks[name]["cases"]}
            for _, label, original, replacement in mutants:
                self.assertIn(label, cases)
                self.assertNotEqual(original, replacement)
                self.assertEqual(sources[name].count(original), 1)


if __name__ == "__main__":
    unittest.main()
