from fractions import Fraction
from itertools import product
import unittest

from check_apportionment_candidates import (
    ALLOCATION, DIRECTORY, NAMES, candidates, expected, oracle, records, safe_arguments
)
from scarp_research_manifest import canonical_arguments


class ApportionmentProperties(unittest.TestCase):
    def test_conservation_nonnegative_and_zero_claim_exclusion(self):
        for claims in product(range(4), repeat=4):
            if not any(claims):
                continue
            for name, house in product(ALLOCATION, (0, 1, 4, 7, 12, 24)):
                result = oracle(name, (claims, house))
                self.assertEqual(sum(result), house, (name, claims, house))
                self.assertTrue(all(seats >= 0 for seats in result))
                self.assertTrue(all(claim != 0 or seats == 0 for claim, seats in zip(claims, result)))

    def test_hamilton_respects_lower_and_upper_quota(self):
        for claims in product(range(5), repeat=4):
            if not any(claims):
                continue
            denominator = sum(claims)
            for house in range(25):
                result = oracle("hamilton", (claims, house))
                for claim, seats in zip(claims, result):
                    floor, rem = divmod(claim * house, denominator)
                    self.assertLessEqual(floor, seats, (claims, house))
                    self.assertLessEqual(seats, floor + bool(rem), (claims, house))

    def test_divisor_methods_add_exactly_one_seat_on_house_growth(self):
        for claims in product(range(4), repeat=4):
            if not any(claims):
                continue
            for method in ("dhondt", "sainte_lague"):
                previous = (0, 0, 0, 0)
                for house in range(1, 25):
                    new = oracle(method, (claims, house))
                    differences = tuple(a - b for a, b in zip(new, previous))
                    self.assertEqual(sorted(differences), [0, 0, 0, 1])
                    previous = new

    def test_house_growth_paradox_reproducible_only_for_largest_remainder(self):
        claims = (1, 3, 3, 0)
        self.assertEqual(oracle("hamilton", (claims, 3)), (1, 1, 1, 0))
        self.assertEqual(oracle("hamilton", (claims, 4)), (0, 2, 2, 0))
        for method in ("dhondt", "sainte_lague"):
            base = oracle(method, (claims, 3))
            grown = oracle(method, (claims, 4))
            self.assertTrue(all(old <= new for old, new in zip(base, grown)))

    def test_all_methods_invariant_under_bounded_common_scaling(self):
        for claims in product(range(4), repeat=4):
            if not any(claims):
                continue
            scaled = tuple(weight * 333 for weight in claims)
            for name in ALLOCATION:
                for house in (0, 1, 2, 9, 24):
                    self.assertEqual(oracle(name, (claims, house)), oracle(name, (scaled, house)))

    def test_divisor_outcomes_crosschecked_by_pairwise_boundary(self):
        def divisor(method, assigned):
            return assigned + 1 if method == 0 else assigned * 2 + 1

        def marks_votes(offers, claims, method):
            awarded = []
            available = []
            for party, (seats, weight) in enumerate(zip(offers, claims)):
                if seats:
                    awarded.append((Fraction(weight, divisor(method, seats - 1)), -party))
                available.append((Fraction(weight, divisor(method, seats)), -party))
            return not awarded or max(available) <= min(awarded)

        for claims in product(range(3), repeat=4):
            if not any(claims):
                continue
            # Enumerate every nonnegative seat vector for houses at most six.
            for offers in product(range(7), repeat=4):
                house = sum(offers)
                if house > 6:
                    continue
                for method in (0, 1):
                    result = oracle("audit", (claims, house, method, offers))
                    self.assertEqual(result, marks_votes(offers, claims, method), (claims, offers, method))

    def test_audit_distinguishes_configuration_rejection_from_wrong_offer(self):
        claim = (1, 0, 0, 0)
        self.assertIsNone(oracle("audit", (claim, 3, 9, (3, 0, 0, 0))))
        self.assertIsNone(oracle("audit", (claim, -1, 0, (3, 0, 0, 0))))
        self.assertFalse(oracle("audit", (claim, 3, 0, (-1, 4, 0, 0))))
        self.assertTrue(oracle("audit", (claim, 3, 0, (3, 0, 0, 0))))

    def test_low_index_wins_exact_rational_ties(self):
        self.assertEqual(expected("dhondt", ((8, 4, 0, 0), 2)), "some 2 0 0 0")
        self.assertEqual(expected("dhondt", ((4, 8, 0, 0), 2)), "some 1 1 0 0")
        self.assertEqual(expected("sainte_lague", ((12, 4, 0, 0), 2)), "some 2 0 0 0")
        self.assertEqual(expected("sainte_lague", ((4, 12, 0, 0), 2)), "some 1 1 0 0")


class InventoryTests(unittest.TestCase):
    def test_nested_manifests_and_hashes(self):
        tasks, source, hashes = records(DIRECTORY)
        self.assertEqual(set(tasks), NAMES)
        self.assertEqual(set(source), NAMES)
        self.assertEqual(len(hashes), 6)
        self.assertEqual(canonical_arguments([[1, 2, 3, 4], 2, 1, [0, 0, 1, 1]]),
                         ((1, 2, 3, 4), 2, 1, (0, 0, 1, 1)))

    def test_generated_rows_all_unique_and_safely_renderable(self):
        for name in NAMES:
            rows = candidates(name)
            self.assertTrue(all(safe_arguments(name, row) for row in rows))
            self.assertEqual(len(rows), len(set(rows)))

    def test_harness_rejects_unsafe_nested_arguments(self):
        for votes in ((1, "0\nprint(1);", 0, 1), (True, 1, 3, 4),
                      (1, 2, 3), (1, 2, 3, 1 << 64), (1, 2, [], 3)):
            self.assertFalse(safe_arguments("hamilton", (votes, 1)))

    def test_certificate_routes_array_and_method_are_both_checked(self):
        self.assertFalse(safe_arguments("audit", ((1, 2, 3, 4), 1, True, (0, 0, 0, 1))))
        self.assertFalse(safe_arguments("audit", ((1, 2, 3, 4), 1, 1, (0, 0, 1))))
        self.assertFalse(safe_arguments("audit", ((1, 2, 3, 4), 1, 1, (0, 0, 0, False))))


if __name__ == "__main__":
    unittest.main()
