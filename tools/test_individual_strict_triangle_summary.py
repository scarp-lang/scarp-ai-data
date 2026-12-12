from copy import deepcopy
from itertools import combinations, permutations, product
import json
from math import comb
from pathlib import Path
import tempfile
import unittest

import check_strict_triangle_summary as candidate


def geometric_triples(xs):
    # Enumerate unordered index sets by independently choosing a mask.
    for bits in range(1 << len(xs)):
        if bits.bit_count() != 3:
            continue
        indices = tuple(i for i in range(len(xs)) if bits >> i & 1)
        a, b, c = (xs[i] for i in indices)
        if candidate.heron_positive(a, b, c):
            yield indices


class StrictTriangleSummary(unittest.TestCase):
    def setUp(self):
        self.record = candidate.load_task()

    def read(self, document):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "task.json"
            path.write_text(json.dumps(document), encoding="utf-8")
            return candidate.load_task(path)

    def test_exact_pins_and_unchanged_gate(self):
        self.assertEqual(self.record["compiler"]["archive_sha256"], candidate.ARCHIVE_HASH)
        self.assertEqual(self.record["compiler"]["commit"], candidate.COMMIT)
        self.assertEqual(self.record["license_status"], "pending_review")
        self.assertEqual(self.record["validation"], {"status": "pending"})

    def test_pins_cannot_be_replaced(self):
        self.record["compiler"]["commit"] = "0" * 40
        with self.assertRaisesRegex(ValueError, "pin"):
            self.read(self.record)

    def test_gate_cannot_be_changed(self):
        self.record["license_status"] = "approved"
        with self.assertRaisesRegex(ValueError, "promotion"):
            self.read(self.record)

    def test_fixture_count_and_shape(self):
        self.assertEqual(len(self.record["cases"]), 30)
        self.assertEqual(len({tuple(x["arguments"]["sides"])
                              for x in self.record["cases"]}), 30)

    def test_wrong_outcome_is_rejected(self):
        self.record["cases"][0]["expected"]["stdout"] = "ok 0 0 0 0\n"
        with self.assertRaisesRegex(ValueError, "case mismatch"):
            self.read(self.record)

    def test_harness_tampering_is_rejected(self):
        self.record["cases"][0]["harness"] = 'print("ok", 0, -1, -1, -1);\n'
        with self.assertRaisesRegex(ValueError, "case mismatch"):
            self.read(self.record)

    def test_duplicate_case_id_is_rejected(self):
        self.record["cases"][1]["id"] = self.record["cases"][0]["id"]
        with self.assertRaisesRegex(ValueError, "repeated"):
            self.read(self.record)

    def test_duplicate_case_payload_is_rejected(self):
        extra = deepcopy(self.record["cases"][0])
        extra["id"] = "new-empty"
        self.record["cases"].append(extra)
        with self.assertRaisesRegex(ValueError, "repeated"):
            self.read(self.record)

    def test_malformed_shape(self):
        for item in ({}, [], {"sides": 2}, {"sides": [], "ignored": []}):
            with self.subTest(item=item), self.assertRaises(ValueError):
                candidate.decode(item)

    def test_decimal_has_canonical_spelling_and_range(self):
        max_value, min_value = candidate.MAX_I64, candidate.MIN_I64
        for bad in (True, 1, "", "+1", "-0", "00", " 1", "1a", "１",
                    str(max_value + 1), str(min_value - 1), "9"*6000):
            with self.subTest(bad=str(bad)[:24]), self.assertRaises(ValueError):
                candidate.decode({"sides": [bad]})
        self.assertEqual(candidate.decode({"sides": [str(min_value), str(max_value)]}),
                         [min_value, max_value])

    def test_minimum_integer_has_no_out_of_range_literal(self):
        self.assertEqual(candidate.literal((candidate.MIN_I64,)),
                         "[list: (-9223372036854775807 - 1)]")
        self.assertEqual(candidate.literal(()), "[list: <integer>]")

    def test_validation_precedes_short_or_empty_fast_path(self):
        self.assertEqual(candidate.optimum(()), (0, -1, -1, -1))
        self.assertEqual(candidate.optimum((5, 1)), (0, -1, -1, -1))
        self.assertEqual(candidate.optimum((-2,)), "nonpositive")
        self.assertEqual(candidate.optimum((0, 1)), "nonpositive")

    def test_length_precedes_nonpositive(self):
        for invalid in (0, -1, candidate.MIN_I64):
            self.assertEqual(candidate.optimum([invalid] + [1] * 32), "length")
            self.assertEqual(candidate.optimum([1] * 31 + [invalid]), "nonpositive")

    def test_strict_boundary_in_all_side_orders(self):
        for row in permutations((1, 2, 3)):
            self.assertEqual(candidate.optimum(row), (0, -1, -1, -1))
        for row in permutations((1, 3, 3)):
            self.assertEqual(candidate.optimum(row), (1, 0, 1, 2))

    def test_maximum_side_values_and_overflow_free_truth(self):
        m = candidate.MAX_I64
        self.assertEqual(candidate.optimum([m, m - 1, 1]), (0, -1, -1, -1))
        self.assertEqual(candidate.optimum([m, m - 1, 2]), (1, 0, 1, 2))
        self.assertEqual(candidate.optimum([m] * 32), (comb(32, 3), 0, 1, 2))

    def test_duplicate_side_values_are_distinct_indices(self):
        self.assertEqual(candidate.optimum([2] * 7), (35, 0, 1, 2))
        self.assertEqual(candidate.optimum([1, 8, 8, 8]), (4, 0, 1, 2))

    def test_lexicographic_index_witness_is_not_first_value_witness(self):
        self.assertEqual(candidate.optimum([1, 4, 8, 7, 7]), (5, 0, 3, 4))
        self.assertEqual(candidate.optimum([1, 3, 4, 6]), (1, 1, 2, 3))

    def test_exact_mask_enumeration_of_short_sequences(self):
        alphabet = (1, 2, 4, candidate.MAX_I64)
        for n in range(6):
            for xs in product(alphabet, repeat=n):
                matches = list(geometric_triples(xs))
                expected = (len(matches), *min(matches, default=(-1, -1, -1)))
                self.assertEqual(candidate.optimum(xs), expected, xs)

    def test_scaling_and_permutation_metamorphism(self):
        for xs in combinations(range(1, 13), 4):
            output = candidate.optimum(xs)
            self.assertEqual(output, candidate.optimum([x*1009 for x in xs]))
            self.assertEqual(output[0], candidate.optimum(xs[::-1])[0])

    def test_systematic_cases_distinct_and_cover_all_boundaries(self):
        curated = {tuple(candidate.decode(x["arguments"]))
                   for x in self.record["cases"]}
        cases = list(candidate.systematic(curated))
        self.assertEqual(len(cases), len(set(cases)))
        self.assertFalse(curated.intersection(cases))
        self.assertGreater(len(cases), 15_000)
        self.assertTrue({0, 1, 2, 3, 31, 32, 33}.issubset(set(map(len, cases)) | set(map(len, curated))))

    def test_mutations_have_unique_nonidentity_source(self):
        mutations = list(candidate.mutants(self.record["reference"]))
        self.assertEqual(len(mutations), 11)
        self.assertEqual(len({x[1] for x in mutations}), 11)
        self.assertNotIn(self.record["reference"], (x[1] for x in mutations))

    def test_mutation_anchors_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "mutation anchor"):
            list(candidate.mutants(""))

    def test_batch_partitions_preserve_order_and_long_isolated(self):
        rows = [(1,), (2,), (1,) * 32, (3,), (4,)]
        batches = list(candidate.batches(rows, limit=2))
        self.assertEqual(batches, [rows[:2], rows[2:3], rows[3:]])
        self.assertTrue(candidate.batch_source(self.record["reference"], rows).startswith(self.record["reference"]))


if __name__ == "__main__":
    unittest.main()
