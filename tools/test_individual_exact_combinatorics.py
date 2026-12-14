"""Cross-check modular powers and credited words against enumerated models."""
from itertools import combinations
from math import comb
import unittest

from check_individual_batch import DATA_DIR, expected_output
from individual_exact_combinatorics import (
    GEOM, BALLOT, MINIMUM, MAXIMUM, TASKS, args_for, domains,
)
from individual_properties import cases
from individual_quality import mutations, render_harness
from individual_record import read_record


def word_count(up, down, credit):
    count = 0
    for selected in combinations(range(up+down),down):
        downs = set(selected)
        balance = credit
        for i in range(up+down):
            balance += -1 if i in downs else 1
            if balance < 0:
                break
        else:
            count += 1
    return count


class ExactCombinatoricsTests(unittest.TestCase):
    def test_every_small_geometric_sum_against_direct_powers(self):
        for args in domains(GEOM):
            base,count,modulus = (int(args[k]) for k in ("base","count","modulus"))
            if 0 <= count <= 20 and modulus > 0:
                reference = sum(pow(base,i,modulus) for i in range(count)) % modulus
                self.assertEqual(expected_output(GEOM,args),f"ok {reference}\n",args)

    def test_huge_geometric_composition_and_coefficient_boundaries(self):
        evaluate = lambda b,n,m: int(expected_output(GEOM,args_for(GEOM,b,n,m)).split()[1])
        for b,m in ((MINIMUM,MAXIMUM), (MAXIMUM,2**40), (-2,99), (9,32), (0,17), (1,17)):
            first = 2**41+7
            tail = MAXIMUM-first
            merged = (evaluate(b,first,m)+pow(b,first,m)*evaluate(b,tail,m))%m
            self.assertEqual(evaluate(b,MAXIMUM,m),merged)
        self.assertEqual(evaluate(-1,MAXIMUM,17),1)
        self.assertEqual(evaluate(-1,MAXIMUM-1,17),0)
        self.assertEqual(expected_output(GEOM,args_for(GEOM,5,-1,0)),"error count\n")

    def test_word_enumeration_matches_the_credited_grid_oracle(self):
        for args in domains(BALLOT):
            u,d,k = (int(args[key]) for key in ("up","down","credit"))
            if min(u,d,k) >= 0 and max(u,d,k) <= 6:
                self.assertEqual(expected_output(BALLOT,args),f"ok {word_count(u,d,k)}\n",args)

    def test_wide_ballot_counts_match_independent_closed_form(self):
        for u,d,k in ((80,80,0),(80,80,80),(79,80,1),(80,79,5),(40,80,39),(40,80,40)):
            # Endpoint feasibility and a distinct closed-form reference.
            if d > u+k:
                wanted = 0
            else:
                crossed = comb(u+d,d-k-1) if d > k else 0
                wanted = comb(u+d,d)-crossed
            self.assertEqual(expected_output(BALLOT,args_for(BALLOT,u,d,k)),f"ok {wanted}\n")
        self.assertGreater(comb(160,80)//81,MAXIMUM)

    def test_exact_boundaries_are_qualified_and_mutants_have_distinct_cases(self):
        for slug,count in TASKS.items():
            rec = read_record(DATA_DIR/(slug+".json"))
            self.assertEqual(len(rec["cases"]),count)
            self.assertEqual(len(list(mutations(slug,rec))),3)
            self.assertGreater(len(cases(slug,rec,expected_output)),300)
            for case in rec["cases"]:
                self.assertEqual(case["harness"],render_harness(slug,case["arguments"]))
        with self.assertRaises(ValueError):
            render_harness(GEOM,{"base":True,"count":0,"modulus":1})


if __name__ == "__main__":
    unittest.main()
