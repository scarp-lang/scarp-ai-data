"""Independently check weighted-schedule fixture coverage and source binding."""
from itertools import permutations
import unittest

from check_individual_batch import DATA_DIR, expected_output
from individual_properties import MAX, MIN, cases, domains
from individual_quality import render_harness
from individual_record import read_record


SLUG = "weighted-interval-schedule"


def arguments(jobs):
    return {"jobs": [list(map(str, job)) for job in jobs]}


def oracle(jobs):
    return int(expected_output(SLUG, arguments(jobs)))


class WeightedScheduleTests(unittest.TestCase):
    def test_reference_expected_cases_expose_profit_and_earliest_finish_greed(self):
        short_but_late = ((0, 3, 4), (1, 2, 2), (3, 4, 1))
        self.assertEqual(oracle(short_but_late), 5)
        highest_profit_incompatible = ((0, 4, 9), (0, 2, 7), (2, 4, 7))
        self.assertEqual(oracle(highest_profit_incompatible), 14)

    def test_exact_signed_endpoints_and_bigint_profit(self):
        extremes = ((MIN, -1, MAX), (-1, 0, MAX), (0, MAX, MAX))
        for jobs in permutations(extremes):
            with self.subTest(jobs=jobs):
                self.assertEqual(oracle(jobs), 3 * MAX)
        self.assertEqual(oracle(((MIN, MAX, MIN),)), 0)
        self.assertEqual(oracle(((MIN, MAX, MAX), (MIN, MAX, MAX))), MAX)

    def test_empty_choice_and_touching_nonoverlap(self):
        self.assertEqual(oracle(()), 0)
        self.assertEqual(oracle(((0, 1, -1), (1, 3, -1))), 0)
        self.assertEqual(oracle(((0, 1, 1), (1, 3, 1))), 2)
        self.assertEqual(oracle(((0, 2, 1), (1, 3, 1))), 1)

    def test_qualification_oracle_against_exhaustive_ordered_path_search(self):
        # Enumerate time-compatible paths over input indices rather than
        # validating every unordered subset with pairwise inequalities.
        def path_score(jobs, available, last_end):
            return max([0] + [
                profit + path_score(jobs, available - {index}, end)
                for index in available
                for start, end, profit in [jobs[index]]
                if last_end is None or start >= last_end
            ])

        for sample in domains(SLUG):
            jobs = [tuple(map(int, row)) for row in sample["jobs"]]
            if len(jobs) <= 4:
                self.assertEqual(oracle(jobs), path_score(jobs, set(range(len(jobs))), None))

    def test_harness_rejects_invalid_shapes_and_bounds(self):
        for jobs in (None, [["0", "1"]], [[]], [["2", "1", "0"]],
                     [["0", "0", "0"]], [["-0", "1", "1"]],
                     [["0", "1", True]], [["0", "1", str(MAX + 1)]],
                     [["0", "1", "1"]] * 13):
            with self.subTest(jobs=jobs), self.assertRaises(ValueError):
                render_harness(SLUG, {"jobs": jobs})
        with self.assertRaises(ValueError):
            render_harness(SLUG, {"jobs": [], "output": "0"})

    def test_harness_preserves_job_order_and_readonly_source(self):
        jobs = ((0, 1, MAX), (MIN, 0, MIN), (MIN, 0, MIN))
        source = render_harness(SLUG, arguments(jobs))
        literal = f"[list: (0, 1, {MAX}), ({MIN}, 0, {MIN}), ({MIN}, 0, {MIN})]"
        self.assertIn(f"bind original = {literal};", source)
        self.assertIn("schedule_profit(original)", source)
        self.assertIn(f"assert(original == {literal});", source)
        self.assertIn("print(answer);", source)
        empty = render_harness(SLUG, arguments([]))
        self.assertIn("[list: <tuple<integer, integer, integer>>]", empty)

    def test_wide_curated_and_generated_inputs_cover_distinct_sign_patterns(self):
        path = DATA_DIR / (SLUG + ".json")
        data = read_record(path)
        expected = {c["id"]: c["expected"]["stdout"] for c in data["cases"]}
        self.assertEqual(expected["maximum_jobs"], f"{12 * MAX}\n")
        generated = cases(SLUG, data, expected_output)
        large = [c for c in generated if len(c["arguments"]["jobs"]) == 12]
        self.assertEqual(len(large), 5)
        self.assertEqual({c["stdout"] for c in large}, {"0\n", "12\n", f"{12 * MAX}\n"})
