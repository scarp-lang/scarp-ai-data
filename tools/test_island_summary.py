import copy
from itertools import product
import json
from pathlib import Path
import tempfile
import unittest

from check_island_summary import DATA, audit, domain, harness, output, summary


def subset_oracle(bits, width):
    """Enumerate every land subset; a minimal nonempty closed one is a component."""
    lands = frozenset(divmod(i, width) for i, bit in enumerate(bits) if bit)
    ordered = tuple(sorted(lands))
    components = []
    for mask in range(1, 1 << len(ordered)):
        chosen = frozenset(pt for i, pt in enumerate(ordered) if mask & (1 << i))
        if any(c <= chosen for c in components):
            continue
        if any(abs(r - y) + abs(c - x) == 1 for r, c in chosen for y, x in lands - chosen):
            continue
        components.append(chosen)
    sides = set()
    for row, col in lands:
        top, bottom = ("h", row, col), ("h", row + 1, col)
        left, right = ("v", row, col), ("v", row, col + 1)
        sides.symmetric_difference_update((top, bottom, left, right))
    largest = max(map(len, components), default=0)
    seed = min((row * width + col for c in components if len(c) == largest
                for row, col in c), default=-1)
    return len(components), len(sides), largest, seed


class IslandSummaryTests(unittest.TestCase):
    def test_fixture(self):
        _, names, rows = audit()
        self.assertEqual(len(names), len(rows))
        self.assertGreaterEqual(len(rows), 30)

    def test_all_small_subsets(self):
        for width, height in ((2, 3), (3, 2), (2, 4), (3, 3)):
            for mask in product((0, 1), repeat=width * height):
                self.assertEqual(summary(mask, width), subset_oracle(mask, width))

    def test_transpose_preserves_count_perimeter_and_largest_area(self):
        for width, height in ((3, 3), (2, 4), (4, 2)):
            for mask in product((0, 1), repeat=width * height):
                transposed = tuple(mask[i * width + j] for j in range(width) for i in range(height))
                self.assertEqual(summary(mask, width)[:3], summary(transposed, height)[:3])

    def test_seed_tie(self):
        self.assertEqual(summary((0, 1, 1, 0, 1, 1), 6), (2, 12, 2, 1))

    def test_later_larger(self):
        self.assertEqual(summary((1, 0, 0, 1, 1, 0, 0, 0, 0, 1), 5), (2, 12, 3, 3))

    def test_diagonal_and_wrap_are_not_neighbors(self):
        self.assertEqual(summary((0, 1, 1, 0), 2), (2, 8, 1, 1))
        self.assertEqual(summary((1, 0, 0, 1), 2), (2, 8, 1, 0))

    def test_ring_counts_hole_sides(self):
        self.assertEqual(summary((1, 1, 1, 1, 0, 1, 1, 1, 1), 3), (1, 16, 8, 0))

    def test_empty_and_full(self):
        self.assertEqual(summary((), 4), (0, 0, 0, -1))
        self.assertEqual(summary((1,) * 64, 8), (1, 32, 64, 0))

    def test_shape_precedes_bad_cell(self):
        for args in (((2,), 0), ((2,), 8), ((2,) * 65, 8), ((2,) * 9, 1), ((2,) * 9, 9)):
            self.assertEqual(summary(*args), "shape")
        for cell in (-1, 2, -(2**63), 2**63 - 1):
            self.assertEqual(summary((cell,), 1), "cell")

    def test_exact_exit_output_shapes(self):
        self.assertEqual(output((1, 4, 1, 0)), "ok 1 4 1 0\n")
        self.assertEqual(output("shape"), "error shape\n")
        self.assertIn("assert(input == [list: <integer>]);", harness((), 8))

    def test_generated_domain_unique(self):
        args = domain()
        self.assertEqual(args, sorted(set(args)))
        self.assertGreater(len(args), 2400)
        self.assertIn("shape", {summary(*key) for key in args})
        self.assertIn("cell", {summary(*key) for key in args})

    def test_rejects_unreviewed_edits_to_metadata_or_fixtures(self):
        original = json.loads(DATA.read_text())

        def altered(change):
            fixture = copy.deepcopy(original)
            change(fixture)
            with tempfile.TemporaryDirectory() as work:
                path = Path(work) / "fixture.json"
                path.write_text(json.dumps(fixture))
                with self.assertRaises(ValueError):
                    audit(path)

        for key, value in (
            ("id", "unrelated-task"),
            ("signature", "funcra false_signature"),
            ("compiler", {}),
            ("provenance", {}),
            ("license_status", "approved"),
            ("validation", {"status": "complete"}),
            ("intended_use", "training"),
        ):
            with self.subTest(key=key):
                altered(lambda d: d.__setitem__(key, value))

        for change in (
            lambda d: d["cases"][0]["expected"].__setitem__("exit_code", False),
            lambda d: d["cases"][0]["expected"].__setitem__("stdout", "ok 0 0 0 0\n"),
            lambda d: d["cases"][0].__setitem__("harness", "print(0);"),
            lambda d: d["cases"][0]["arguments"].__setitem__("width", "01"),
            lambda d: d["cases"][0]["arguments"].__setitem__("width", "9223372036854775808"),
            lambda d: d["cases"][0]["arguments"].__setitem__("cells", [0]),
            lambda d: d["cases"].append(copy.deepcopy(d["cases"][0])),
            lambda d: d["cases"].pop(0),
        ):
            altered(change)


if __name__ == "__main__":
    unittest.main()
