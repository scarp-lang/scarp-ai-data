"""Challenge hull and witness oracles with independent classifications."""
from itertools import combinations
from math import gcd
import unittest

from check_individual_batch import DATA_DIR, expected_output
from individual_exact_witnesses import (
    HULL, PRODUCT, GCDSPAN, MINIMUM, MAXIMUM, TASKS, domains, gcd_args, hull_args, product_args,
)
from individual_properties import cases
from individual_quality import mutations, render_harness
from individual_record import read_record


def gift_wrapped(points):
    """Choose farthest collinear turn at each step instead of all support edges."""
    points = sorted(set(points))
    if len(points) < 2:
        return len(points), 0
    hull = []
    current = points[0]
    while current not in hull:
        hull.append(current)
        candidate = next(p for p in points if p != current)
        for point in points:
            ax, ay = (candidate[i]-current[i] for i in range(2))
            bx, by = (point[i]-current[i] for i in range(2))
            cross = ax*by-ay*bx
            if cross < 0 or (cross == 0 and bx*bx+by*by > ax*ax+ay*ay):
                candidate = point
        current = candidate
    if current != hull[0]:
        raise AssertionError("unexpected disconnected hull")
    area = abs(sum(p[0]*q[1]-p[1]*q[0] for p,q in zip(hull,hull[1:]+hull[:1])))
    return len(hull), area


def prefix_product_witness(row):
    """Use prefix quotients and zero counts; enumerate admissible windows by ending index."""
    if not row:
        return "none\n"
    prefix = [1]
    zeros = [0]
    for value in row:
        prefix.append(prefix[-1] * (value or 1))
        zeros.append(zeros[-1] + (value == 0))
    result = None
    for end in range(1,len(row)+1):
        for start in range(end):
            product = 0 if zeros[end] != zeros[start] else prefix[end] // prefix[start]
            key = (product,-start,-end)
            if result is None or key > result:
                result = key
    return f"some {result[0]} {-result[1]} {-result[2]}\n"


def tree_gcd_query(row, left, right):
    """Reduce adjacent ranges in pairs until a single exact GCD remains."""
    level = row[left:right]
    while len(level) > 1:
        level = [gcd(*level[pos:pos+2]) for pos in range(0,len(level),2)]
    return abs(level[0])


class ExactWitnessTests(unittest.TestCase):
    def test_every_hull_matches_independent_gift_wrapping(self):
        for args in domains(HULL):
            points = [tuple(map(int,p)) for p in args["points"]]
            count, area = gift_wrapped(points)
            self.assertEqual(expected_output(HULL,args),f"{count} {area}\n",args)

    def test_hull_invariance_and_wide_area(self):
        polygon = [(0,0),(0,4),(3,5),(3,-1),(3,3),(1,2),(0,1)]
        reference = expected_output(HULL,hull_args(polygon))
        self.assertEqual(reference,expected_output(HULL,hull_args(polygon[::-1])))
        self.assertEqual(reference,expected_output(HULL,hull_args([(100-y,40+x) for x,y in polygon])))
        limit = MAXIMUM - MINIMUM
        square = [(MINIMUM,MINIMUM),(MAXIMUM,MINIMUM),(MAXIMUM,MAXIMUM),(MINIMUM,MAXIMUM)]
        self.assertEqual(expected_output(HULL,hull_args(square)),f"4 {2*limit*limit}\n")

    def test_every_product_witness_matches_zero_aware_prefix_quotients(self):
        for args in domains(PRODUCT):
            values = list(map(int,args["values"]))
            self.assertEqual(expected_output(PRODUCT,args),prefix_product_witness(values),args)
        self.assertEqual(expected_output(PRODUCT,product_args([-2,3,-4])),"some 24 0 3\n")
        self.assertEqual(expected_output(PRODUCT,product_args([2,1])),"some 2 0 1\n")

    def test_gcd_queries_match_independent_reduction_and_length_order(self):
        for args in domains(GCDSPAN):
            values = list(map(int,args["values"]))
            target = int(args["target"])
            if target < 0:
                self.assertEqual(expected_output(GCDSPAN,args),"error target\n")
                continue
            spans = [(i,j) for i,j in combinations(range(len(values)+1),2)
                     if tree_gcd_query(values,i,j) == target]
            if not spans:
                self.assertEqual(expected_output(GCDSPAN,args),"none\n")
            else:
                first, last = sorted(spans,key=lambda p:(p[1]-p[0],p[0]))[0]
                self.assertEqual(expected_output(GCDSPAN,args),f"some {first} {last}\n",args)

    def test_gcd_witness_equivalent_suffixes_and_signed_minimum(self):
        span = lambda values,target: expected_output(GCDSPAN,gcd_args(values,target))
        self.assertEqual(span([6,6,10],2),"some 1 3\n")
        self.assertEqual(span([-6,35,6],6),"some 0 1\n")
        self.assertEqual(span([MINIMUM,MAXIMUM],1),"some 0 2\n")
        self.assertEqual(span([MINIMUM,MAXIMUM],MAXIMUM),"some 1 2\n")
        self.assertEqual(span([MINIMUM,9],0),"none\n")
        self.assertEqual(span([MINIMUM,0],0),"some 1 2\n")

    def test_candidate_bindings_limits_and_mutant_inventory(self):
        for slug,count in TASKS.items():
            rec = read_record(DATA_DIR/(slug+".json"))
            self.assertEqual(len(rec["cases"]),count)
            self.assertGreater(len(cases(slug,rec,expected_output)),300)
            self.assertEqual(len(list(mutations(slug,rec))),3)
            for case in rec["cases"]:
                self.assertEqual(case["harness"],render_harness(slug,case["arguments"]))
                self.assertIn("assert(original == ",case["harness"])
        for slug,args in ((HULL,{"points":[["0"]]}), (PRODUCT,{"values":[str(MAXIMUM+1)]}),
                          (GCDSPAN,{"values":["0"]*17,"target":"0"})):
            with self.subTest(slug=slug), self.assertRaises(ValueError):
                render_harness(slug,args)


if __name__ == "__main__":
    unittest.main()
