from itertools import product
import unittest

from check_lattice_hull_candidates import (
    ARITY, DIRECTORY, GRID, candidates, determinant, harness, location, oracle, original, records, supports
)


def rotate(mask):
    return sum(2 ** ((2 - GRID[i][1]) * 3 + GRID[i][0]) for i in original(mask))


class GeometryProperties(unittest.TestCase):
    def test_reported_convex_vertices_are_input_subset(self):
        for mask in range(512):
            count, hull_mask = oracle("vertices", (mask,))
            self.assertEqual(hull_mask & mask, hull_mask)
            self.assertEqual(bin(hull_mask).count("1"), count)

    def test_strict_vertex_reduction_preserves_exact_hull_observables(self):
        queries = tuple(product(range(5), repeat=2))
        for mask in range(512):
            _, vertices = oracle("vertices", (mask,))
            self.assertEqual(oracle("vertices", (vertices,)), oracle("vertices", (mask,)))
            self.assertEqual(oracle("pick", (vertices,)), oracle("pick", (mask,)))
            self.assertEqual(oracle("diameter", (vertices,)), oracle("diameter", (mask,)))
            self.assertTrue(all(location(vertices, p) == location(mask, p) for p in queries))

    def test_every_polygon_satisfies_integer_pick_identity(self):
        for mask in range(512):
            count, _ = oracle("vertices", (mask,))
            area, boundary, interior = oracle("pick", (mask,))
            if count < 3:
                self.assertEqual((area, interior), (0, 0))
            else:
                self.assertGreater(area, 0)
                self.assertEqual(area, 2 * interior + boundary - 2)
            self.assertLessEqual(boundary + interior, 9)

    def test_rotate_preserves_geometry_and_rotates_query(self):
        for mask in range(512):
            rotated = rotate(mask)
            self.assertEqual(oracle("pick", (mask,)), oracle("pick", (rotated,)))
            _, vertices = oracle("vertices", (mask,))
            _, rotated_vertices = oracle("vertices", (rotated,))
            self.assertEqual(rotate(vertices), rotated_vertices)
            for x, y in product(range(5), repeat=2):
                self.assertEqual(location(mask, (x, y)), location(rotated, (4-y, x)))
            if mask:
                self.assertEqual(oracle("diameter", (mask,))[0], oracle("diameter", (rotated,))[0])

    def test_adding_any_occupied_cell_cannot_shrink_hull(self):
        for mask in range(512):
            before_area, _, _ = oracle("pick", (mask,))
            inside_before = {p for p in product(range(5), repeat=2) if location(mask, p)}
            for v in range(9):
                expanded = mask | (1 << v)
                self.assertGreaterEqual(oracle("pick", (expanded,))[0], before_area)
                self.assertTrue(all(location(expanded, p) != 0 for p in inside_before))

    def test_oriented_supports_enclose_every_occupied_point(self):
        for mask in range(512):
            cells = [GRID[i] for i in original(mask)]
            for edge in supports(mask):
                for cell in cells:
                    self.assertGreaterEqual(determinant(*edge, cell), 0)

    def test_half_grid_distinguishes_boundary_interior_and_outside(self):
        self.assertEqual(location(325, (0, 3)), 1)
        self.assertEqual(location(325, (1, 3)), 2)
        self.assertEqual(location(7, (1, 3)), 0)
        self.assertEqual(location(7, (0, 3)), 1)


class EvidenceInventory(unittest.TestCase):
    def test_inventory_exact_and_has_hashes(self):
        tasks, sources, hashes = records(DIRECTORY)
        self.assertEqual(set(tasks), set(ARITY))
        self.assertEqual(set(sources), set(ARITY))
        self.assertEqual(len(hashes), 6)

    def test_generated_inventory_exhausts_half_grid_without_duplicates(self):
        for name in ARITY:
            rows = candidates(name)
            self.assertEqual(len(set(rows)), len(rows))
            self.assertTrue({row[0] for row in rows} >= set(range(512)))
        self.assertEqual(len(candidates("location")), 512 * 25 + 12)

    def test_harness_rejects_invalid_shape_even_before_compile(self):
        for args in ((True, 0, 1), (4, 0), (0, 1, -2**63-1), (0, "4);", 0)):
            with self.assertRaisesRegex(ValueError, "unsafe"):
                harness("location", args, 0)


if __name__ == "__main__":
    unittest.main()
