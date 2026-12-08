import json
from itertools import combinations, permutations, product
from pathlib import Path
import shutil
import tempfile
import unittest

from check_interval_sweep_candidates import (
    ARITY, DIRECTORY, LIMIT, MUTANTS, candidates, expected, flatten, harness,
    inclusion_exclusion_coverage, oracle, records, safe_arguments, weights_value,
)
from scarp_research_release import I64_MAX, I64_MIN


class IntervalSweepOracleTests(unittest.TestCase):
    def test_inclusion_exclusion_matches_enumerated_unit_cells(self):
        intervals = list(combinations(range(-3, 4), 2)) + [(0, 0), (-2, -2)]
        for schedule in product(intervals, repeat=3):
            coverage = [sum(start <= x < end for start, end in schedule) for x in range(-3, 4)]
            self.assertEqual(
                inclusion_exclusion_coverage(schedule),
                (sum(depth >= 1 for depth in coverage), sum(depth >= 2 for depth in coverage)),
                schedule,
            )

    def test_weighted_answers_match_direct_discrete_time(self):
        choices = ((-4, 0), (-2, 2), (0, 4), (-4, 4), (1, 1))
        for schedule in product(choices, repeat=3):
            tape = flatten(schedule)
            for weights in product((0, 2, 7), repeat=3):
                packed = weights_value(weights)
                # Each time bucket is an independently enumerated set of owners.
                cells = {x: {i for i, (lo, hi) in enumerate(schedule) if lo <= x < hi}
                         for x in range(-4, 4)}
                row = [(x, sum(weights[i] for i in owners)) for x, owners in cells.items()]
                peak = max(load for _, load in row)
                first = next((x for x, load in row if load == peak and peak), 0)
                self.assertEqual(oracle("peak", (*tape, packed)), (peak, first))
                for limit in (0, 3, 7, 21):
                    witness = next(((x, load) for x, load in row if load > limit), (0, 0))
                    self.assertEqual(oracle("overload", (*tape, packed, limit)), witness)

    def test_pairs_match_intersection_of_integer_occupancy_sets(self):
        choices = ((-3, -1), (-2, 2), (0, 3), (1, 1), (2, 5), (3, 6))
        for schedule in product(choices, repeat=4):
            occupied = [set(range(a, b)) for a, b in schedule]
            wanted = [(i, j) for i, j in combinations(range(4), 2) if occupied[i] & occupied[j]]
            self.assertEqual(
                oracle("pairs", flatten(schedule)),
                (len(wanted), *wanted[0]) if wanted else (0, -1, -1),
                schedule,
            )

    def test_reordering_weighted_slots_keeps_load_and_coverage(self):
        intervals = ((-3, 3), (-1, 6), (2, 3), (3, 8))
        weighted = tuple(zip(intervals, (4, 1, 7, 5)))
        for permuted in permutations(weighted):
            slots, weights = zip(*permuted)
            tape = flatten(slots)
            peak = oracle("peak", (*tape, weights_value(weights)))
            overload = oracle("overload", (*tape, weights_value(weights), 10))
            self.assertEqual(peak, (12, 2))
            self.assertEqual(overload, (2, 12))
            self.assertEqual(oracle("coverage", tape), (11, 7))
            self.assertEqual(oracle("pairs", tape)[0], 4)

    def test_translation_moves_finite_witnesses_without_changing_masses(self):
        schedule = ((-4, 4), (-3, 0), (1, 9), (5, 12))
        original = flatten(schedule)
        packed = weights_value((2, 5, 6, 4))
        want_peak, peak_time = oracle("peak", (*original, packed))
        over_time, want_over = oracle("overload", (*original, packed, 6))
        for shift in (-10_000, -1, 0, 1, 10_000, I64_MAX - 12):
            moved = flatten(tuple((lo + shift, hi + shift) for lo, hi in schedule))
            self.assertEqual(oracle("peak", (*moved, packed)), (want_peak, peak_time + shift))
            self.assertEqual(oracle("overload", (*moved, packed, 6)), (over_time + shift, want_over))
            self.assertEqual(oracle("coverage", moved), oracle("coverage", original))
            self.assertEqual(oracle("pairs", moved), oracle("pairs", original))

    def test_full_range_is_not_invalid_for_unmeasured_candidates(self):
        schedule = flatten(((I64_MIN, I64_MAX),))
        self.assertIsNone(oracle("coverage", schedule))
        self.assertEqual(oracle("peak", (*schedule, 7)), (7, I64_MIN))
        self.assertEqual(oracle("overload", (*schedule, 1, 0)), (I64_MIN, 1))
        self.assertEqual(oracle("pairs", schedule), (0, -1, -1))
        self.assertEqual(oracle("coverage", flatten(((I64_MIN, -1),))), (I64_MAX, 0))
        self.assertIsNone(oracle("coverage", flatten(((I64_MIN, -1), (0, 1)))))

    def test_padding_does_not_validate_or_replace_active_slots(self):
        real = ((1, 3),)
        base = flatten(real)
        poison = flatten(real, ((I64_MAX, I64_MIN), (0, I64_MAX), (4, 3)))
        for name in ARITY:
            tail = {"peak": (4095,), "overload": (4095, 6)}.get(name, ())
            self.assertEqual(oracle(name, (*base, *tail)), oracle(name, (*poison, *tail)))
            self.assertNotEqual(oracle(name, (*base, *tail)), oracle(name, (4, *poison[1:], *tail)))

    def test_generated_rows_are_unique_safe_and_cover_positional_cases(self):
        for name in ARITY:
            test_rows = candidates(name)
            self.assertEqual(len(test_rows), len(set(test_rows)))
            self.assertGreaterEqual(len(test_rows), 1000)
            self.assertTrue(all(safe_arguments(name, args) for args in test_rows))
            self.assertTrue(any(args[0] == I64_MIN for args in test_rows))
            self.assertTrue(any(args[0] == I64_MAX for args in test_rows))
            outcomes = {expected(name, args).split()[0] for args in test_rows}
            self.assertEqual(outcomes, {"some", "none"})


class IntervalSweepInventoryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "research"
        shutil.copytree(DIRECTORY, self.root)
        self.manifest = self.root / "manifest.json"

    def edit(self, mutation):
        data = json.loads(self.manifest.read_text())
        mutation(data)
        self.manifest.write_text(json.dumps(data))

    def test_sources_have_unique_live_mutation_sites_and_witnesses(self):
        tasks, sources, hashes = records(self.root)
        self.assertEqual(set(tasks), set(ARITY))
        self.assertEqual(set(sources), set(ARITY))
        self.assertEqual(set(hashes), {"manifest.json", "common.srp"} | {f"{name}.srp" for name in ARITY})
        for name, specs in MUTANTS.items():
            by_id = {label: args for label, args, _ in tasks[name]["cases"]}
            for _, label, before, after in specs:
                self.assertEqual(sources[name].count(before), 1)
                self.assertNotEqual(before, after)
                self.assertIn(label, by_id)

    def test_fixture_drift_is_not_silently_replaced(self):
        self.edit(lambda m: m["tasks"]["peak"]["cases"][0].__setitem__(2, "some 4 1"))
        with self.assertRaisesRegex(ValueError, "fixture drift"):
            records(self.root)

    def test_invalid_manifest_cannot_grant_a_promotion(self):
        self.edit(lambda m: m["validation"].__setitem__("status", "passed"))
        with self.assertRaisesRegex(ValueError, "review gate"):
            records(self.root)

    def test_repeated_input_rejected_even_when_label_is_distinct(self):
        def duplicate_row(m):
            cases = m["tasks"]["pairs"]["cases"]
            _, args, result = cases[0]
            cases.append(["new_id", args, result])
        self.edit(duplicate_row)
        with self.assertRaisesRegex(ValueError, "repeated or unsafe"):
            records(self.root)

    def test_harness_never_interpolates_raw_source_or_out_of_range_integers(self):
        scheduled = flatten(((0, 2),))
        for bad in ((True, *scheduled[1:]), (1, "1); print(2", *scheduled[2:]), (1, I64_MAX + 1, *scheduled[2:])):
            with self.assertRaisesRegex(ValueError, "unsafe"):
                harness("pairs", bad, 0)
        for index in (-1, LIMIT, True, "0"):
            with self.assertRaisesRegex(ValueError, "unsafe"):
                harness("pairs", scheduled, index)
        with self.assertRaisesRegex(ValueError, "unsafe"):
            harness("unknown", scheduled, 0)


if __name__ == "__main__":
    unittest.main()
