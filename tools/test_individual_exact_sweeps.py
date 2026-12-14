"""Independent bounded-rank and discrete-time claims for exact sweeps."""
import unittest

from check_individual_batch import DATA_DIR, expected_output
from individual_exact_sweeps import INV, MAX, MIN, PEAK, TASKS, domains, inv_args, peak_args
from individual_properties import cases
from individual_quality import mutations, render_harness
from individual_record import read_record


def rank_frequency_count(values):
    """Count prior values above the present compressed rank using prefix sums."""
    ranks = {value: i+1 for i, value in enumerate(sorted(set(values)))}
    tree = [0]*(len(ranks)+1)
    inversions = 0
    for seen, value in enumerate(values):
        i = ranks[value]
        nonlarger = 0
        while i > 0:
            nonlarger += tree[i]
            i -= i & -i
        inversions += seen-nonlarger
        i = ranks[value]
        while i < len(tree):
            tree[i] += 1
            i += i & -i
    return inversions


def discrete_time_peak(rows):
    """An intentionally dense unit-grid model for small integer coordinates."""
    domain = [i for a,b,_ in rows for i in range(a,b)]
    if not domain:
        return "none\n"
    tally = dict.fromkeys(range(min(domain),max(domain)+1),0)
    for a,b,weight in rows:
        for i in range(a,b):
            tally[i] += weight
    x = max(tally,key=tally.__getitem__)
    return f"some {x} {tally[x]}\n"


class ExactSweepTests(unittest.TestCase):
    def test_rank_frequency_and_reversal_against_pair_oracle(self):
        for args in domains(INV):
            values = tuple(map(int,args["values"]))
            if len(values) <= 64:
                answer = rank_frequency_count(values)
                self.assertEqual(expected_output(INV,args),f"ok {answer}\n",values)
                reverse = rank_frequency_count(values[::-1])
                equal_pairs = sum(values.count(v)*(values.count(v)-1)//2 for v in set(values))
                self.assertEqual(answer+reverse,len(values)*(len(values)-1)//2-equal_pairs)
        self.assertEqual(expected_output(INV,inv_args(range(64,0,-1))),"ok 2016\n")
        self.assertEqual(expected_output(INV,inv_args(range(65,0,-1))),"error length\n")

    def test_dense_time_against_slab_oracle_permutation_and_translation(self):
        for args in domains(PEAK):
            rows = tuple(tuple(map(int,row)) for row in args["intervals"])
            if len(rows) > 24 or any(a > b or a < -4 or b > 4 for a,b,_ in rows):
                continue
            wanted = discrete_time_peak(rows)
            self.assertEqual(expected_output(PEAK,args),wanted,rows)
            self.assertEqual(expected_output(PEAK,peak_args(reversed(rows))),wanted)
            moved = tuple((a+9,b+9,w) for a,b,w in rows)
            if wanted != "none\n":
                _, coordinate, total = wanted.split()
                wanted = f"some {int(coordinate)+9} {total}\n"
            self.assertEqual(expected_output(PEAK,peak_args(moved)),wanted)

    def test_exact_overflow_endpoint_ties_and_validation_precedence(self):
        self.assertEqual(expected_output(PEAK,peak_args(((MIN,MAX,MIN),)*2)),f"some {MIN} {2*MIN}\n")
        self.assertEqual(expected_output(PEAK,peak_args(((MIN,0,MAX),(0,MAX,MAX)))),f"some {MIN} {MAX}\n")
        self.assertEqual(expected_output(PEAK,peak_args(((MIN,-2,MIN),(2,MAX,MIN)))),"some -2 0\n")
        self.assertEqual(expected_output(PEAK,peak_args(((0,1,0),)*24+((1,0,0),))),"error length\n")
        self.assertEqual(expected_output(PEAK,peak_args(((1,0,0),(0,1,1)))),"error inverted\n")

    def test_records_mutants_and_invalid_encoded_values(self):
        for slug,count in TASKS.items():
            record = read_record(DATA_DIR/(slug+".json"))
            self.assertEqual(len(record["cases"]),count)
            self.assertGreaterEqual(len(list(mutations(slug,record))),3)
            self.assertGreater(len(cases(slug,record,expected_output)),200)
            for case in record["cases"]:
                self.assertEqual(case["harness"],render_harness(slug,case["arguments"]))
        for value in ("-0", "+1", "9223372036854775808", 2, True):
            with self.assertRaises(ValueError):
                expected_output(INV,{"values":[value]})
        with self.assertRaises(ValueError):
            render_harness(PEAK,{"intervals":[["0","9"]]})


if __name__ == "__main__":
    unittest.main()
