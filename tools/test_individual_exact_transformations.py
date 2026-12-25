"""Test combinatorial rank against explicit permutations and edit costs against alignments."""
from functools import lru_cache
from itertools import permutations
from math import factorial
import unittest

from check_individual_batch import DATA_DIR, expected_output
from individual_exact_transformations import (
    EDIT, RANK, MINIMUM, MAXIMUM, TASKS, domains, edit_args, rank_args,
)
from individual_properties import cases
from individual_quality import mutations, render_harness
from individual_record import read_record


def all_alignment_costs(left, right, ins, delete, sub):
    @lru_cache(None)
    def visit(i, j):
        if i == len(left):
            return {(len(right)-j) * ins}
        if j == len(right):
            return {(len(left)-i) * delete}
        results = {cost + ins for cost in visit(i, j+1)}
        results.update(cost + delete for cost in visit(i+1, j))
        offset = 0 if left[i] == right[j] else sub
        results.update(cost + offset for cost in visit(i+1, j+1))
        return results
    return visit(0, 0)


class ExactTransformationTests(unittest.TestCase):
    def test_weighted_short_alignments_have_independently_enumerated_answer(self):
        for args in domains(EDIT):
            left, right = (tuple(map(int, args[k])) for k in ("left", "right"))
            ins, delete, sub = (int(args[k]) for k in ("insertion", "deletion", "replacement"))
            actual = expected_output(EDIT, args)
            if min(ins, delete, sub) < 0:
                self.assertEqual(actual, "error cost\n")
            else:
                minimum = min(all_alignment_costs(left, right, ins, delete, sub))
                self.assertEqual(actual, f"ok {minimum}\n", args)
                mirror = expected_output(EDIT, edit_args(right, left, delete, ins, sub))
                self.assertEqual(actual, mirror, args)

    def test_edit_costs_preserve_free_matches_and_nonatomic_transposition(self):
        test = lambda l, r, i, d, s: expected_output(EDIT, edit_args(l, r, i, d, s))
        self.assertEqual(test([1,2], [2,1], 4, 4, 1), "ok 2\n")
        self.assertEqual(test([1], [2], 1, 2, 7), "ok 3\n")
        self.assertEqual(test([MINIMUM,MAXIMUM], [MINIMUM,MAXIMUM], 1, 1, MAXIMUM), "ok 0\n")
        self.assertEqual(test([], [2,3], MAXIMUM, 0, 0), f"ok {2*MAXIMUM}\n")
        self.assertEqual(test([1]*12, [2]*12, MAXIMUM, MAXIMUM, MAXIMUM), f"ok {12*MAXIMUM}\n")

    def test_small_multiset_ranks_match_explicit_permutation_order(self):
        for args in domains(RANK):
            values = tuple(map(int, args["values"]))
            if len(values) <= 5:
                candidates = sorted(set(permutations(values)))
                self.assertEqual(int(expected_output(RANK, args)), candidates.index(values), args)

    def test_rank_contiguous_for_nontrivial_multiset(self):
        alternatives = sorted(set(permutations([MAXIMUM, MINIMUM, 0, 0, MAXIMUM, 0])))
        self.assertEqual(len(alternatives), 60)
        for index, candidate in enumerate(alternatives):
            self.assertEqual(expected_output(RANK, rank_args(candidate)), f"{index}\n")

    def test_wide_distinct_ranks_and_specific_multiset_block_boundaries(self):
        distinct = list(range(24))
        big_rank = factorial(24) - 1
        self.assertGreater(big_rank, MAXIMUM)
        self.assertEqual(expected_output(RANK, rank_args(distinct)), "0\n")
        self.assertEqual(expected_output(RANK, rank_args(reversed(distinct))), f"{big_rank}\n")
        first_block = [0, 0, 1, 1, 1]
        next_block = [1, 0, 0, 1, 1]
        self.assertEqual(expected_output(RANK, rank_args(first_block)), "0\n")
        self.assertEqual(expected_output(RANK, rank_args(next_block)), "4\n")

    def test_output_is_unchanged_by_order_preserving_symbol_relabeling(self):
        before = (-2, 0, -2, 3, 0)
        after = (MINIMUM, 12, MINIMUM, MAXIMUM, 12)
        self.assertEqual(expected_output(RANK, rank_args(before)), expected_output(RANK, rank_args(after)))
        self.assertEqual(expected_output(EDIT, edit_args(before, before[::-1], 9, 12, 6)),
                         expected_output(EDIT, edit_args(after, after[::-1], 9, 12, 6)))

    def test_fixtures_require_verified_harnesses_mutants_and_numeric_bounds(self):
        for slug, count in TASKS.items():
            record = read_record(DATA_DIR / (slug + ".json"))
            self.assertEqual(len(record["cases"]), count)
            self.assertEqual(len(list(mutations(slug, record))), 3)
            self.assertGreater(len(cases(slug, record, expected_output)), 340)
            for row in record["cases"]:
                self.assertEqual(row["harness"], render_harness(slug, row["arguments"]))
                self.assertIn("assert(original == ", row["harness"])
        malformed = ({"values": ["01"]}, {"values": ["0"] * 25},
                     {"values": [True]}, {"values": [str(MAXIMUM+1)]})
        for args in malformed:
            with self.subTest(args=args), self.assertRaises(ValueError):
                render_harness(RANK, args)


if __name__ == "__main__":
    unittest.main()
