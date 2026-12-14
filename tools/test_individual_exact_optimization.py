"""Audit exact-algorithm oracles with unrelated models and boundary witnesses."""
from fractions import Fraction
from itertools import combinations
import unittest

from check_individual_batch import DATA_DIR, expected_output
from individual_exact_optimization import (
    DET, PART, FLOOR, MINIMUM, MAXIMUM, TASKS, domains, det_args, part_args, floor_args,
)
from individual_properties import cases
from individual_quality import mutations, render_harness
from individual_record import read_record


def gaussian_det(n, cells):
    """Gaussian elimination over rational numbers (not permutation expansion)."""
    rows = [[Fraction(value) for value in cells[i*n:(i+1)*n]] for i in range(n)]
    result = Fraction(1)
    for i in range(n):
        choice = next((j for j in range(i,n) if rows[j][i]), None)
        if choice is None:
            return 0
        if choice != i:
            rows[i], rows[choice] = rows[choice], rows[i]
            result = -result
        pivot = rows[i][i]
        result *= pivot
        for j in range(i+1,n):
            coefficient = rows[j][i] / pivot
            for k in range(i+1,n):
                rows[j][k] -= coefficient * rows[i][k]
    return int(result)


def dynamic_partition(values, groups):
    """Best maxima for prefixes in exactly k groups rather than enumerating all cuts."""
    if not values:
        return 0
    previous = {0: 0}
    for step in range(1,groups+1):
        current = {}
        for end in range(step,len(values)+1):
            current[end] = min(max(previous[start], sum(values[start:end]))
                               for start in previous if start < end)
        previous = current
    return previous[len(values)]


class ExactOptimization(unittest.TestCase):
    def test_rational_elimination_matches_all_permutation_answers(self):
        for args in domains(DET):
            n = int(args["size"])
            values = list(map(int,args["cells"]))
            if 0 <= n <= 5 and len(values) == n*n:
                self.assertEqual(expected_output(DET,args), f"ok {gaussian_det(n,values)}\n", args)

    def test_elementary_row_operations_and_wide_sign(self):
        row = [8, -3, 2, 5, 4, 1, -7, 9, -1]
        base = gaussian_det(3,row)
        for l,r in combinations(range(3),2):
            sign_flipped = row[:]
            sign_flipped[3*l:3*l+3], sign_flipped[3*r:3*r+3] = row[3*r:3*r+3], row[3*l:3*l+3]
            self.assertEqual(expected_output(DET,det_args(3,sign_flipped)),f"ok {-base}\n")
            combined = row[:]
            combined[3*l:3*l+3] = [a-3*b for a,b in zip(row[3*l:3*l+3],row[3*r:3*r+3])]
            self.assertEqual(expected_output(DET,det_args(3,combined)),f"ok {base}\n")
        cells = [MINIMUM if l==r else 0 for l in range(5) for r in range(5)]
        self.assertEqual(expected_output(DET,det_args(5,cells)),f"ok {MINIMUM**5}\n")

    def test_prefix_dynamic_model_matches_cut_sets(self):
        for args in domains(PART):
            values = list(map(int,args["values"]))
            groups = int(args["groups"])
            if (not values and groups == 0) or (1 <= groups <= len(values) and min(values) >= 0):
                independent = dynamic_partition(values,groups)
                self.assertEqual(expected_output(PART,args),f"ok {independent}\n",args)

    def test_partition_monotonicity_and_greedy_boundary(self):
        values = [MAXIMUM,0,1,MAXIMUM,999,1,0,MAXIMUM]
        levels = [int(expected_output(PART,part_args(values,k)).split()[1])
                  for k in range(1,len(values)+1)]
        self.assertEqual(levels[0], sum(values))
        self.assertEqual(levels[-1], max(values))
        self.assertEqual(levels,sorted(levels,reverse=True))
        self.assertEqual(expected_output(PART,part_args([1,4,4],2)),"ok 5\n")
        self.assertEqual(expected_output(PART,part_args([-1],2)),"error groups\n")

    def test_direct_signed_floors_match_periodic_oracle(self):
        for args in domains(FLOOR):
            n,a,b,m = (int(args[k]) for k in ("count","slope","offset","modulus"))
            if 0 <= n <= 100 and 1 <= m <= 256:
                total = sum((a*i+b)//m for i in range(n))
                self.assertEqual(expected_output(FLOOR,args),f"ok {total}\n",args)

    def test_large_floor_sum_splits_at_arbitrary_index(self):
        pairs = [(MAXIMUM, MINIMUM, 251), (MINIMUM, MAXIMUM, 255), (-1, -38, 200)]
        amount = 2**29 + 31
        for a,b,m in pairs:
            # Use modulus-period split at a huge index without requiring b+a*amount
            # as an i64 argument. Normalization splits that shift into quotient and residue.
            full = int(expected_output(FLOOR,floor_args(MAXIMUM,a,b,m)).split()[1])
            leading = int(expected_output(FLOOR,floor_args(amount,a,b,m)).split()[1])
            quotient,remainder = divmod(b+a*amount,m)
            tail_count = MAXIMUM - amount
            trailing = int(expected_output(FLOOR,floor_args(tail_count,a,remainder,m)).split()[1])
            self.assertEqual(full,leading+trailing+quotient*tail_count)
        self.assertEqual(expected_output(FLOOR,floor_args(-1,0,0,0)),"error count\n")
        self.assertEqual(expected_output(FLOOR,floor_args(0,0,0,0)),"error modulus\n")

    def test_candidate_fixtures_and_mutants_are_registered(self):
        for slug, count in TASKS.items():
            record = read_record(DATA_DIR / (slug + ".json"))
            self.assertEqual(len(record["cases"]),count)
            self.assertEqual(len(list(mutations(slug,record))),3)
            self.assertGreater(len(cases(slug,record,expected_output)),200)
            for case in record["cases"]:
                self.assertEqual(case["harness"],render_harness(slug,case["arguments"]))
        with self.assertRaises(ValueError):
            render_harness(FLOOR,floor_args(MAXIMUM+1,0,0,1))
        with self.assertRaises(ValueError):
            render_harness(DET,{"size":1,"cells":[True]})


if __name__ == "__main__":
    unittest.main()
