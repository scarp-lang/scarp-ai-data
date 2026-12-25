from collections import deque
from copy import deepcopy
from itertools import product
import json
import unittest

from check_target_group_swaps import (
    DOCUMENT, I64_MAX, I64_MIN, batches, curated, expected, harness,
    parse_integer, systematic,
)


def mask(values: tuple[int, ...], target: int) -> int:
    return sum(1 << i for i, v in enumerate(values) if v == target)


def shortest_swap_distances(n: int, goal: int) -> dict[int, int]:
    """Breadth-first search through actual two-index exchanges."""
    visited = {goal: 0}
    queue = deque([goal])
    while queue:
        state = queue.popleft()
        for i in range(n):
            for j in range(i + 1, n):
                if ((state >> i) ^ (state >> j)) & 1:
                    swap = state ^ (1 << i) ^ (1 << j)
                    if swap not in visited:
                        visited[swap] = visited[state] + 1
                        queue.append(swap)
    return visited


def exchange_oracle(n: int, width: int) -> dict[int, str]:
    if width == 0:
        return {0: "ok 0 0 1\n"}
    by_state: dict[int, list[int]] = {}
    for start in range(n - width + 1):
        goal = ((1 << width) - 1) << start
        for state, d in shortest_swap_distances(n, goal).items():
            by_state.setdefault(state, []).append(d)
    outputs = {}
    for state, ds in by_state.items():
        best = min(ds)
        first = next(i for i, d in enumerate(ds) if d == best)
        ties = sum(d == best for d in ds)
        outputs[state] = f"ok {best} {first} {ties}\n"
    return outputs


class TargetGroupSwapsTest(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads(DOCUMENT.read_text(encoding="utf-8"))

    def test_curated_pin_and_output_exact(self):
        self.assertGreaterEqual(len(curated(self.doc)), 25)

    def test_curated_rejects_wrong_case_output(self):
        doc = deepcopy(self.doc)
        doc["cases"][0]["expected"]["stdout"] = "ok 0 0 0\n"
        with self.assertRaisesRegex(ValueError, "oracle drift"):
            curated(doc)

    def test_curated_rejects_stale_harness(self):
        doc = deepcopy(self.doc)
        doc["cases"][0]["harness"] += "\n"
        with self.assertRaisesRegex(ValueError, "harness drift"):
            curated(doc)

    def test_curated_rejects_duplicate_same_input(self):
        doc = deepcopy(self.doc)
        row = deepcopy(doc["cases"][0])
        row["id"] += "-duplicate"
        doc["cases"].append(row)
        with self.assertRaisesRegex(ValueError, "duplicate curated input"):
            curated(doc)

    def test_curated_rejects_duplicate_case_name(self):
        doc = deepcopy(self.doc)
        doc["cases"][0]["id"] = doc["cases"][1]["id"]
        with self.assertRaisesRegex(ValueError, "duplicate case id"):
            curated(doc)

    def test_curated_rejects_changed_compiler(self):
        doc = deepcopy(self.doc)
        doc["compiler"]["commit"] = "0" * 40
        with self.assertRaisesRegex(ValueError, "official alpha.2 pin"):
            curated(doc)

    def test_licensing_and_validation_stay_pending(self):
        for key, value in (("license_status", "approved"), ("validation", {"status": "passed"})):
            doc = deepcopy(self.doc)
            doc[key] = value
            with self.assertRaisesRegex(ValueError, "pending review and validation"):
                curated(doc)

    def test_integer_encoding_is_exact_and_canonical(self):
        self.assertEqual(parse_integer(str(I64_MIN)), I64_MIN)
        self.assertEqual(parse_integer(str(I64_MAX)), I64_MAX)
        for value in (-1, "-0", "000", "+2", " 1", "1e6", "", str(I64_MIN - 1), str(I64_MAX + 1)):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_integer(value)

    def test_bfs_against_window_oracle_all_binary_states(self):
        count = 0
        for n in range(10):
            all_by_width = [exchange_oracle(n, w) for w in range(n + 1)]
            for xs in product((0, 1), repeat=n):
                width = sum(xs)
                self.assertEqual(expected(xs, 1), all_by_width[width][mask(xs, 1)], xs)
                count += 1
        self.assertEqual(count, 1023)

    def test_bfs_against_curated_labeled_sequences(self):
        for name,(xs,target) in curated(self.doc):
            if len(xs) <= 9:
                self.assertEqual(expected(xs, target),
                                 exchange_oracle(len(xs), xs.count(target))[mask(xs, target)],
                                 name)

    def test_relabeling_preserves_all_results(self):
        for xs in product((0, 1, 2), repeat=5):
            mapped = tuple((I64_MAX, I64_MIN, -1)[x] for x in xs)
            self.assertEqual(expected(xs, 1), expected(mapped, I64_MIN))

    def test_reverse_preserves_cost_and_count_but_not_earliest(self):
        for n in range(2, 9):
            for xs in product((0, 1), repeat=n):
                a = expected(xs, 0).split()
                b = expected(xs[::-1], 0).split()
                self.assertEqual((a[1], a[3]), (b[1], b[3]))
        self.assertNotEqual(expected((1, 1, 0), 1), expected((0, 1, 1), 1))

    def test_no_target_uses_one_empty_answer(self):
        self.assertEqual(expected(tuple(range(64)), -1), "ok 0 0 1\n")

    def test_oversize_rejection_precedes_empty_case(self):
        self.assertEqual(expected((1,) * 65, 0), "error length\n")

    def test_single_target_is_already_grouped(self):
        self.assertEqual(expected((2, 3, I64_MIN, 4), I64_MIN), "ok 0 2 1\n")

    def test_non_wrapping_policy(self):
        self.assertEqual(expected((1, 0, 0, 0, 1), 1), "ok 1 0 2\n")

    def test_systematic_has_both_sides_of_length_cap(self):
        sizes = {len(xs) for xs,_ in systematic()}
        self.assertTrue({0, 63, 64, 65, 66} <= sizes)

    def test_harness_checks_original_and_typed_empty_input(self):
        self.assertIn("assert(original == [list: <integer>]);", harness((), I64_MIN))
        self.assertIn(str(I64_MIN), harness((), I64_MIN))

    def test_batches_preserve_all_input_order(self):
        rows = list(systematic())[:49]
        groups = list(batches(rows))
        self.assertEqual(list(map(len, groups)), [24, 24, 1])
        self.assertEqual([case for batch in groups for case in batch], rows)


if __name__ == "__main__":
    unittest.main()
