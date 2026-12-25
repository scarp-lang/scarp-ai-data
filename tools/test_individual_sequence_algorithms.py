"""Cross-check rank brackets and canonical witnesses independently."""
import itertools
import unittest

from check_individual_batch import DATA_DIR, expected_output
from individual_properties import cases, chunks
from individual_quality import mutations, render_harness
from individual_record import read_record
from individual_sequence_algorithms import (
    COMMON, HISTOGRAM, LIMIT, MAXIMUM, MINIMUM, PAIR, TASKS,
    common_args, domains, histogram_args, pair_args,
)


def payload(slug, arguments):
    return expected_output(slug, arguments).split()


def decoded_witness(slug, arguments, skip=0):
    return tuple(map(int, payload(slug, arguments)[skip:]))


def brute_histogram(heights):
    choices = [(0, 0, 0)]
    for lo in range(len(heights)):
        for hi in range(lo + 1, len(heights) + 1):
            area = min(heights[lo:hi]) * (hi - lo)
            if area > 0:
                choices.append((-area, lo, hi))
    area, lo, hi = min(choices)
    return -area, lo, hi


def brute_common(left, right):
    candidates = [(0, 0, 0)]
    for lo, ro in itertools.product(range(len(left)), range(len(right))):
        length = 0
        while lo + length < len(left) and ro + length < len(right):
            if left[lo + length] != right[ro + length]:
                break
            length += 1
        if length:
            candidates.append((-length, lo, ro))
    length, lo, ro = min(candidates)
    return -length, lo, ro


class SequenceAlgorithms(unittest.TestCase):
    def test_pair_values_bracket_every_generated_valid_rank(self):
        for args in domains(PAIR):
            values = tuple(map(int, args["values"]))
            rank = int(args["rank"])
            result = payload(PAIR, args)
            if not 1 <= rank <= len(values) * (len(values) - 1) // 2:
                self.assertEqual(result, ["error", "rank"], args)
            elif tuple(sorted(values)) != values:
                self.assertEqual(result, ["error", "order"], args)
            else:
                self.assertEqual(result[0], "ok", args)
                distance = int(result[1])
                less = 0
                at_most = 0
                for j in range(1, len(values)):
                    for i in range(j):
                        less += values[j] - values[i] < distance
                        at_most += values[j] - values[i] <= distance
                self.assertLess(less, rank, args)
                self.assertGreaterEqual(at_most, rank, args)

    def test_distinct_pairs_at_same_distance_are_separate_ranks(self):
        values = [1, 1, 3, 5]
        expected = [0, 2, 2, 2, 4, 4]
        for rank, distance in enumerate(expected, 1):
            self.assertEqual(payload(PAIR, pair_args(values, rank)), ["ok", str(distance)])
        ends = pair_args([MINIMUM, MAXIMUM], 1)
        self.assertEqual(payload(PAIR, ends), ["ok", str(2**64 - 1)])

    def test_histogram_threshold_oracle_matches_full_interval_enumeration(self):
        for args in domains(HISTOGRAM):
            heights = tuple(map(int, args["heights"]))
            if any(height < 0 for height in heights):
                self.assertEqual(payload(HISTOGRAM, args), ["error", "negative"])
            else:
                self.assertEqual(decoded_witness(HISTOGRAM, args, 1), brute_histogram(heights), args)

    def test_histogram_ties_and_exact_maximum_area(self):
        tied = [([4, 0, 4], (4, 0, 1)), ([2, 1], (2, 0, 1)),
                ([3, 3, 0, 2, 2, 2], (6, 0, 2)), ([0, 0], (0, 0, 0))]
        for bars, expected in tied:
            self.assertEqual(decoded_witness(HISTOGRAM, histogram_args(bars), 1), expected)
        self.assertEqual(decoded_witness(HISTOGRAM, histogram_args([MAXIMUM] * LIMIT), 1),
                         (MAXIMUM * LIMIT, 0, LIMIT))

    def test_common_window_oracle_matches_endpoint_extension(self):
        for args in domains(COMMON):
            left, right = (tuple(map(int, args[key])) for key in ("left", "right"))
            self.assertEqual(decoded_witness(COMMON, args), brute_common(left, right), args)
            # Changing the orientation may change which occurrence is
            # chosen, but must not change the maximum run length.
            self.assertEqual(decoded_witness(COMMON, args)[0],
                             decoded_witness(COMMON, common_args(right, left))[0], args)

    def test_common_witness_distinguishes_subsequence_and_both_ties(self):
        self.assertEqual(decoded_witness(COMMON, common_args([1, 0, 2], [1, 2])),
                         (1, 0, 0))
        self.assertEqual(decoded_witness(COMMON, common_args([1, 2, 7, 3, 4], [3, 4, 9, 1, 2])),
                         (2, 0, 3))
        self.assertEqual(decoded_witness(COMMON, common_args([1, 2], [1, 2, 9, 1, 2])),
                         (2, 0, 0))

    def test_current_record_harnesses_bind_both_input_snapshots(self):
        for slug, case_count in TASKS.items():
            record = read_record(DATA_DIR / (slug + ".json"))
            self.assertEqual(len(record["cases"]), case_count)
            for row in record["cases"]:
                with self.subTest(slug=slug, case=row["id"]):
                    self.assertIn("assert(original == ", row["harness"])
                    if slug == COMMON:
                        self.assertIn("assert(other == ", row["harness"])
                    self.assertEqual(row["harness"], render_harness(slug, row["arguments"]))
            self.assertEqual(len(list(mutations(slug, record))), 3)
            self.assertGreater(len(cases(slug, record, expected_output)), 200)

    def test_wide_pair_distances_are_partitioned_into_bounded_chunks(self):
        record = read_record(DATA_DIR / (PAIR + ".json"))
        generated = cases(PAIR, record, expected_output)
        planned = list(chunks(PAIR, record, expected_output))
        indices = []
        for chunk in planned:
            self.assertEqual(chunk["offset"], len(indices))
            self.assertLessEqual(len(chunk["case_ids"]), 4)
            indices.extend(chunk["case_ids"])
        self.assertEqual(indices, [case["id"] for case in generated])

    def test_rejects_noncanonical_ints_and_oversized_literal_lists(self):
        for invalid in (True, "-0", "01", "1;print(5)", str(MINIMUM - 1), str(MAXIMUM + 1)):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                render_harness(PAIR, {"values": [invalid], "rank": "1"})
        with self.assertRaises(ValueError):
            render_harness(HISTOGRAM, histogram_args([9] * (LIMIT + 1)))
        with self.assertRaises(ValueError):
            render_harness(COMMON, {"left": [], "right": [], "extra": []})


if __name__ == "__main__":
    unittest.main()
