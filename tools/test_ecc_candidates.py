from itertools import combinations, product
import json
from pathlib import Path
import unittest

from check_ecc_candidates import (
    ARITY, CODEBOOK, DIRECTORY, OCTETS, candidates, harness, oracle, records, weight
)


class CodeProperties(unittest.TestCase):
    def test_full_rank_systematic_codebook_with_minimum_distance_four(self):
        self.assertEqual(set(CODEBOOK), set(range(16)))
        self.assertEqual(len(set(CODEBOOK.values())), 16)
        distances = [weight(a ^ b) for a, b in combinations(CODEBOOK.values(), 2)]
        self.assertEqual(min(distances), 4)
        self.assertEqual(set(distances), {4, 8})

    def test_linearity_under_xor(self):
        for a, b in product(range(16), repeat=2):
            self.assertEqual(CODEBOOK[a ^ b], CODEBOOK[a] ^ CODEBOOK[b])

    def test_every_clean_and_single_flip_decodes_with_correct_index(self):
        for data, code in CODEBOOK.items():
            self.assertEqual(oracle("hard", (code,)), (0, data, -1))
            for bit in range(8):
                self.assertEqual(oracle("hard", (code ^ 2 ** bit,)), (1, data, bit))

    def test_each_double_flip_is_detected_without_fake_repair(self):
        for code in CODEBOOK.values():
            for a, b in combinations(range(8), 2):
                self.assertEqual(oracle("hard", (code ^ 2 ** a ^ 2 ** b,)), (2, -1, -1))

    def test_erasure_discards_the_received_value_in_unknown_bits(self):
        for data, code in CODEBOOK.items():
            for mask in OCTETS:
                correct = oracle("erasure", (code, mask))
                self.assertEqual(oracle("erasure", (code ^ mask, mask)), correct)
                if weight(mask) <= 3:
                    self.assertEqual(correct, (1, data), (data, mask))

    def test_erasure_ambiguity_is_distinct_from_no_match(self):
        self.assertEqual(oracle("erasure", (0, 135)), (2, -1))
        self.assertEqual(oracle("erasure", (3, 0)), (0, -1))
        self.assertEqual(oracle("erasure", (255, 255)), (16, -1))

    def test_global_trust_scales_only_distance(self):
        for word in OCTETS:
            before = oracle("weighted", (word, 0))
            after = oracle("weighted", (word, 255))
            self.assertEqual(after, (3 * before[0], before[1], before[2]))

    def test_unweighted_matches_hard_decode_on_unique_nearby_codewords(self):
        for word in OCTETS:
            status, data, _ = oracle("hard", (word,))
            dist, ties, nearest = oracle("weighted", (word, 0))
            if status == 2:
                self.assertEqual(dist, 2)
                self.assertGreater(ties, 1)
            else:
                self.assertEqual((dist, ties, nearest), (status, 1, data))

    def test_every_weighted_winner_cost_is_monotone_under_more_trust(self):
        for word in OCTETS:
            prior = oracle("weighted", (word, 0))[0]
            for mask in (1, 3, 7, 15, 31, 63, 127, 255):
                current = oracle("weighted", (word, mask))[0]
                self.assertGreaterEqual(current, prior)
                prior = current

    def test_nondefault_trust_can_change_the_minimizer(self):
        self.assertEqual(oracle("weighted", (3, 0)), (2, 4, 0))
        self.assertEqual(oracle("weighted", (3, 1)), (2, 3, 1))


class CheckInputTests(unittest.TestCase):
    def test_generated_cases_unique(self):
        for name in ARITY:
            rows = candidates(name)
            self.assertEqual(len(set(rows)), len(rows))
            self.assertTrue({word for word, *_ in rows} >= set(range(16 if name == "encode" else 256)))

    def test_inventory_and_independent_oracle_are_in_sync(self):
        tasks, sources, hashes = records(DIRECTORY)
        self.assertEqual(set(tasks), set(ARITY))
        self.assertEqual(set(sources), set(ARITY))
        self.assertEqual(len(hashes), 6)
        self.assertTrue(all(len(task["cases"]) == 7 for task in tasks.values()))

    def test_invalid_shape_type_and_large_integer_do_not_render(self):
        for name, args in (("encode", (True,)), ("weighted", ("1);", 1)),
                           ("erasure", (1, 1 << 64)), ("hard", (1, 2))):
            with self.assertRaisesRegex(ValueError, "unsafe"):
                harness(name, args, 0)

    def test_no_unpublished_pointer_in_candidate_manifest(self):
        data = json.loads(Path(DIRECTORY, "manifest.json").read_text())
        self.assertEqual(data["validation"], {"status":"pending"})
        self.assertEqual(data["license_status"], "pending_review")
        self.assertTrue(all("/main/" not in url for url in data["syntax_references"]))


if __name__ == "__main__":
    unittest.main()
