"""Offline checks for the reverse-DP shortest forward jump candidate."""

from itertools import combinations, product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import check_shortest_forward_jumps as task


def enumerate_paths(xs):
    """Third method: enumerate all subsets of intermediate positions."""
    if len(xs) > 64:
        return "error length\n"
    if any(x < 0 for x in xs):
        return "error negative\n"
    if not xs:
        return "ok -1 0 -1\n"
    if len(xs) == 1:
        return "ok 0 1 -1\n"
    goal = len(xs) - 1
    for hops in range(1, len(xs)):
        paths = []
        for interior in combinations(range(1, goal), hops - 1):
            chain = (0, *interior, goal)
            if all(j - i <= xs[i] for i, j in zip(chain, chain[1:])):
                paths.append(chain)
        if paths:
            return f"ok {hops} {len(paths)} {min(paths)[1]}\n"
    return "ok -1 0 -1\n"


class OracleTests(unittest.TestCase):
    def test_forward_bfs_matches_independent_subset_enumeration(self):
        for n in range(7):
            for xs in product((-1, 0, 1, 2), repeat=n):
                with self.subTest(xs=xs):
                    self.assertEqual(task.oracle(xs), enumerate_paths(xs))

    def test_validate_all_entries_after_length_cap(self):
        self.assertEqual(task.oracle((task.MIN_I64,) + (1,) * 64), "error length\n")
        self.assertEqual(task.oracle((0, 0, task.MIN_I64)), "error negative\n")

    def test_nonzero_count_at_zero_distance(self):
        self.assertEqual(task.oracle((0,)), "ok 0 1 -1\n")
        self.assertEqual(task.oracle(()), "ok -1 0 -1\n")

    def test_only_shortest_and_smallest_first_landing(self):
        self.assertEqual(task.oracle((2, 2, 1, 0)), "ok 2 2 1\n")
        self.assertEqual(task.oracle((1, 2, 2, 1, 0)), "ok 3 2 1\n")
        self.assertEqual(task.oracle((2, 1, 2, 0, 0)), "ok 2 1 2\n")
        self.assertEqual(task.oracle((4, 3, 2, 1, 0)), "ok 1 1 4\n")

    def test_destination_and_64_hop_boundary(self):
        self.assertEqual(task.oracle((1,) * 63 + (0,)), "ok 63 1 1\n")
        self.assertEqual(task.oracle((1,) * 65), "error length\n")
        self.assertEqual(task.oracle((1, task.MAX_I64, 0, 0)), "ok 2 1 1\n")

    def test_branching_layer_count_exceeds_signed_32_bits(self):
        layered = task.curated()["limit_many_paths"]
        self.assertEqual(len(layered), 64)
        self.assertEqual(task.oracle(layered), f"ok 32 {2**31} 1\n")

    def test_clamping_does_not_change_graph(self):
        rng_inputs = task.systematic(task.curated().values())
        positive = (xs for xs in rng_inputs if 0 < len(xs) <= 64 and min(xs) >= 0)
        for xs in positive:
            clamped = tuple(min(capacity, len(xs) - i - 1) for i, capacity in enumerate(xs))
            self.assertEqual(task.oracle(xs), task.oracle(clamped))


class CheckTests(unittest.TestCase):
    def test_live_cases_have_unique_inputs_and_mutation_anchors(self):
        reference, rows = task.load_cases()
        self.assertEqual(len(rows), 24)
        variants = {task.mutate(reference, name) for name in task.MUTANTS}
        self.assertEqual(len(variants), 8)
        self.assertNotIn(reference, variants)

    def test_systematic_excludes_curated_and_spans_invalid_inputs(self):
        inputs = list(task.systematic(task.curated().values()))
        self.assertEqual(len(inputs), len(set(inputs)))
        self.assertTrue(set(inputs).isdisjoint(task.curated().values()))
        self.assertTrue(any(len(xs) == 64 and min(xs) >= 0 for xs in inputs))
        self.assertTrue(any(len(xs) == 66 for xs in inputs))
        self.assertTrue(any(xs and min(xs) < 0 for xs in inputs))
        self.assertEqual([argument for group in task.groups(inputs) for argument in group], inputs)

    def test_rejects_noncanonical_case_inputs(self):
        original = json.loads(task.RECORD.read_text(encoding="utf-8"))
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "candidate.json"
            for changed in ("+0", 0, "9223372036854775808"):
                with self.subTest(changed=changed):
                    original["cases"][1]["arguments"]["xs"] = [changed]
                    file.write_text(json.dumps(original), encoding="utf-8")
                    with patch.object(task, "RECORD", file), self.assertRaises(ValueError):
                        task.load_cases()

    def test_review_cannot_be_promoted_by_changing_record(self):
        data = json.loads(task.RECORD.read_text(encoding="utf-8"))
        data["validation"]["status"] = "verified"
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "candidate.json"
            file.write_text(json.dumps(data), encoding="utf-8")
            with patch.object(task, "RECORD", file), self.assertRaisesRegex(ValueError, "validation"):
                task.load_cases()

    def test_rejects_archive_before_unpacking(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            wrong = folder / "bad.tar.gz"
            wrong.write_bytes(b"not the official package")
            with self.assertRaisesRegex(ValueError, "digest"):
                task.compiler_from(wrong, folder)
            self.assertFalse((folder / "scarp").exists())


if __name__ == "__main__":
    unittest.main()
