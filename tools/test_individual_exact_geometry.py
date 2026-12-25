"""Geometry oracle triangulation and qualification-boundary tests."""
import itertools
import unittest

from check_individual_batch import DATA_DIR, expected_output
from individual_exact_geometry import (
    MAXIMUM, MINIMUM, POLYGON, RECT, TASKS, domains, polygon_args, rectangle_args,
)
from individual_properties import cases, chunks
from individual_quality import mutations, render_harness
from individual_record import read_record


def discrete_coverage(boxes):
    # All coordinates are integral. Counting unit squares independently
    # gives the exact Lebesgue area for these particular small bounds.
    return len({(x, y) for lo_x, lo_y, hi_x, hi_y in boxes
                for x in range(lo_x, hi_x) for y in range(lo_y, hi_y)})


class ExactGeometryTests(unittest.TestCase):
    def test_rectangle_inclusion_exclusion_matches_grid_count(self):
        comparisons = 0
        for args in domains(RECT):
            boxes = [tuple(map(int, row)) for row in args["rectangles"]]
            if any(x0 > x1 or y0 > y1 for x0, y0, x1, y1 in boxes):
                self.assertEqual(expected_output(RECT, args), "error inverted\n")
                continue
            if any(abs(edge) > 25 for row in boxes for edge in row):
                continue
            comparisons += 1
            self.assertEqual(expected_output(RECT, args), f"ok {discrete_coverage(boxes)}\n")
        self.assertGreater(comparisons, 100)

    def test_rectangle_permutation_translation_and_duplicate_invariance(self):
        boxes = ((-4,-2,1,1), (-1,-1,3,4), (1,0,2,1))
        baseline = expected_output(RECT, rectangle_args(boxes))
        for ordering in itertools.permutations(boxes):
            shifted = tuple((x0+5, y0-9, x1+5, y1-9) for x0, y0, x1, y1 in ordering)
            self.assertEqual(expected_output(RECT, rectangle_args(shifted)), baseline)
            self.assertEqual(expected_output(RECT, rectangle_args(ordering + ordering)), baseline)

    def test_full_i64_span_has_area_beyond_signed_i128(self):
        whole = (MINIMUM, MINIMUM, MAXIMUM, MAXIMUM)
        slices = [(MINIMUM, MINIMUM, 0, MAXIMUM), (0, MINIMUM, MAXIMUM, MAXIMUM)]
        exact = (2**64 - 1)**2
        self.assertGreater(exact, 2**127 - 1)
        for boxes in ((whole,), slices, (*slices, whole)):
            self.assertEqual(expected_output(RECT, rectangle_args(boxes)), f"ok {exact}\n")
        self.assertEqual(expected_output(RECT, rectangle_args([(5, 1, 4, 1)])), "error inverted\n")

    def test_triangle_by_inequality_covers_ray_vertex_and_edge_ties(self):
        triangle = [(0, 0), (5, 0), (0, 5)]
        for x, y in itertools.product(range(-2, 8), repeat=2):
            if x < 0 or y < 0 or x+y > 5:
                result = "outside"
            elif x == 0 or y == 0 or x+y == 5:
                result = "boundary"
            else:
                result = "inside"
            self.assertEqual(expected_output(POLYGON, polygon_args(triangle, (x, y))), result+"\n")

    def test_polygon_reversal_rotation_and_reflection_preserve_location(self):
        for args in domains(POLYGON):
            vertices = [tuple(map(int, row)) for row in args["vertices"]]
            if not vertices:
                continue
            point = tuple(map(int, args["point"]))
            result = expected_output(POLYGON, args)
            for transformed in [vertices[::-1], vertices[1:] + vertices[:1]]:
                self.assertEqual(expected_output(POLYGON, polygon_args(transformed, point)), result)
            reflected = [(-x-1, y) for x, y in vertices]
            flipped = (-point[0]-1, point[1])  # Reflection preserves both i64 extremes.
            self.assertEqual(expected_output(POLYGON, polygon_args(reflected, flipped)), result)

    def test_even_traces_and_degenerate_segments_still_detect_boundary(self):
        square = [(0, 0), (4, 0), (4, 4), (0, 4)]
        twice = square + square
        self.assertEqual(expected_output(POLYGON, polygon_args(twice, (1, 1))), "outside\n")
        self.assertEqual(expected_output(POLYGON, polygon_args(twice, (0, 1))), "boundary\n")
        line = [(0, 0), (8, 4), (4, 2)]
        self.assertEqual(expected_output(POLYGON, polygon_args(line, (2, 1))), "boundary\n")
        self.assertEqual(expected_output(POLYGON, polygon_args(line, (10, 5))), "outside\n")

    def test_records_preserve_harness_and_keep_budgeted_chunk_order(self):
        for slug, count in TASKS.items():
            data = read_record(DATA_DIR / (slug + ".json"))
            self.assertEqual(len(data["cases"]), count)
            self.assertEqual(len(list(mutations(slug, data))), 3)
            generated = cases(slug, data, expected_output)
            planned = list(chunks(slug, data, expected_output))
            self.assertEqual([case for chunk in planned for case in chunk["case_ids"]],
                             [entry["id"] for entry in generated])
            if slug == RECT:
                self.assertTrue(all(len(chunk["case_ids"]) <= 3 for chunk in planned))
            for case in data["cases"]:
                self.assertIn("assert(original == ", case["harness"])
                self.assertEqual(render_harness(slug, case["arguments"]), case["harness"])

    def test_malformed_coordinate_encodings_are_not_rendered(self):
        for p in ([], ["0", "1", "2"], ["-0", "1"], [True, "0"]):
            with self.subTest(point=p), self.assertRaises(ValueError):
                render_harness(POLYGON, {"point": p, "vertices": []})
        with self.assertRaises(ValueError):
            render_harness(RECT, rectangle_args([(0, 0, 1, 1)]*7))


if __name__ == "__main__":
    unittest.main()
