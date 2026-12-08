"""Canonical witnesses and exact rational period checks."""
from collections import deque
from fractions import Fraction
import itertools
import unittest

from check_individual_batch import DATA_DIR, expected_output
from individual_exact_counting import (
    CHANGE, DECIMAL, MAXIMUM, MINIMUM, TASKS, change_args, decimal_args, domains,
)
from individual_properties import cases, chunks
from individual_quality import mutations, render_harness
from individual_record import read_record


def bfs_change(coins, amount):
    frontier = deque([(0, ())])
    visited = {0}
    while frontier:
        total, path = frontier.popleft()
        if total == amount:
            return path
        for coin in sorted(set(coins)):
            value = total + coin
            if value <= amount and value not in visited:
                visited.add(value)
                frontier.append((value, (*path, coin)))
    return None


def decode_change(result):
    words = result.split()
    if words[0] == "none":
        return None
    if words[0] != "some":
        raise ValueError(result)
    coins = tuple(map(int, words[2:]))
    if len(coins) != int(words[1]):
        raise ValueError(result)
    return coins


def fractional_rank(n, d, offset, digits):
    # Floor residue of |n|/d shifted by a power of ten, after omitting any
    # integer places. The next fixed-width block follows from exact division.
    shifted = abs(n) * 10**offset % d
    return shifted * 10**digits // d


def materialize_rational(n, d, prefix_len, cycle_len):
    prefix = fractional_rank(n, d, 0, prefix_len)
    value = Fraction(prefix, 10**prefix_len)
    if cycle_len:
        cycle = fractional_rank(n, d, prefix_len, cycle_len)
        value += Fraction(cycle, 10**prefix_len * (10**cycle_len - 1))
    return value


class ExactCountingTests(unittest.TestCase):
    def test_coin_count_vector_oracle_agrees_with_breadth_first_paths(self):
        for args in domains(CHANGE):
            coins = tuple(map(int, args["coins"]))
            amount = int(args["amount"])
            actual = expected_output(CHANGE, args)
            if not 0 <= amount <= 40:
                self.assertEqual(actual, "error amount\n", args)
            elif any(coin <= 0 for coin in coins):
                self.assertEqual(actual, "error coin\n", args)
            else:
                decoded = decode_change(actual)
                self.assertEqual(decoded, bfs_change(coins, amount), args)
                if decoded is not None:
                    self.assertEqual(sum(decoded), amount)
                    self.assertEqual(tuple(sorted(decoded)), decoded)

    def test_coin_witness_independent_of_order_duplicates_and_large_unused_coins(self):
        for coins in itertools.permutations((1, 2, 3, 4)):
            repeated = (*coins, 1, 3, MAXIMUM)
            self.assertEqual(decode_change(expected_output(CHANGE, change_args(repeated, 5))),
                             (1, 4))
        self.assertEqual(decode_change(expected_output(CHANGE, change_args([1, 3, 4], 6))),
                         (3, 3))
        self.assertIsNone(decode_change(expected_output(CHANGE, change_args([4, 6], 7))))
        self.assertEqual(decode_change(expected_output(CHANGE, change_args([], 0))), ())

    def test_exact_decimal_shapes_reconstruct_the_actual_fractional_part(self):
        for args in domains(DECIMAL):
            n, d = int(args["numerator"]), int(args["denominator"])
            result = expected_output(DECIMAL, args)
            if not 1 <= d <= 256:
                self.assertEqual(result, "error denominator\n")
                continue
            _, prefix, cycle = result.split()
            prefix, cycle = int(prefix), int(cycle)
            desired = Fraction(abs(n) % d, d)
            self.assertEqual(materialize_rational(n, d, prefix, cycle), desired)
            if prefix:
                self.assertNotEqual(materialize_rational(n, d, prefix-1, cycle), desired)
            for divisor in range(1, cycle):
                if cycle % divisor == 0:
                    self.assertNotEqual(materialize_rational(n, d, prefix, divisor), desired)

    def test_decimal_known_shapes_and_sign_normalization(self):
        examples = {(1, 6): (1, 1), (1, 12): (2, 1), (1, 28): (2, 6),
                    (1, 40): (3, 0), (1, 97): (0, 96), (1, 256): (8, 0),
                    (96, 96): (0, 0), (6, 12): (1, 0), (14, 42): (0, 1)}
        for (n, d), expected in examples.items():
            for signed in (n, -n, n + 11*d):
                self.assertEqual(expected_output(DECIMAL, decimal_args(signed, d)),
                                 f"ok {expected[0]} {expected[1]}\n")
        self.assertEqual(expected_output(DECIMAL, decimal_args(MINIMUM, 256)), "ok 0 0\n")

    def test_explicit_records_use_exact_harnesses_and_budgeted_wide_chunks(self):
        for slug, count in TASKS.items():
            record = read_record(DATA_DIR / (slug + ".json"))
            self.assertEqual(len(record["cases"]), count)
            self.assertEqual(len(list(mutations(slug, record))), 3)
            generated = cases(slug, record, expected_output)
            self.assertGreater(len(generated), 350)
            plan = list(chunks(slug, record, expected_output))
            self.assertEqual([key for group in plan for key in group["case_ids"]],
                             [case["id"] for case in generated])
            if slug == DECIMAL:
                self.assertTrue(all(len(group["case_ids"]) <= 2 for group in plan))
            for row in record["cases"]:
                self.assertEqual(row["harness"], render_harness(slug, row["arguments"]))

    def test_rejects_malformed_numeric_values_before_rendering(self):
        for numerator in ("-0", "42\n", str(MAXIMUM + 1), True):
            with self.subTest(numerator=numerator), self.assertRaises(ValueError):
                render_harness(DECIMAL, {"numerator": numerator, "denominator": "2"})
        with self.assertRaises(ValueError):
            render_harness(CHANGE, change_args([1] * 9, 10))


if __name__ == "__main__":
    unittest.main()
