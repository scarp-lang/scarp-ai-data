"""Offline algebraic and evidence regressions for canonical prefix coding."""
from fractions import Fraction
import itertools
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import check_prefix_code_candidates as prefix


class PrefixLaws(unittest.TestCase):
    def test_complete_four_symbol_depth_shapes_are_exact(self):
        tables = set(itertools.permutations((1, 2, 3, 3))) | {(2, 2, 2, 2)}
        self.assertEqual(set(prefix.CODEBOOKS), tables)
        for lengths in itertools.product(range(0, 5), repeat=4):
            self.assertEqual(prefix.codebook_oracle(lengths) is not None, lengths in tables)

    def test_every_complete_book_covers_all_depth_three_leaves_exactly_once(self):
        deepest = tuple("".join(bits) for bits in itertools.product("01", repeat=3))
        for lengths in prefix.CODEBOOKS:
            codes = prefix.codebook_oracle(lengths)
            self.assertEqual(tuple(map(len, codes)), lengths)
            for leaf in deepest:
                self.assertEqual(sum(leaf.startswith(code) for code in codes), 1)
            for index, later in itertools.combinations(range(4), 2):
                if lengths[index] == lengths[later]:
                    self.assertLess(int(codes[index], 2), int(codes[later], 2))

    def test_every_message_round_trips_without_losing_explicit_width(self):
        for lengths in prefix.CODEBOOKS:
            codes = prefix.codebook_oracle(lengths)
            for message in itertools.product(range(4), repeat=4):
                width, bits = prefix.encode_oracle(codes, message)
                self.assertEqual(prefix.decode_oracle(codes, width, bits), message)
                self.assertEqual(sum(lengths[symbol] for symbol in message), width)
                self.assertIsNone(prefix.decode_oracle(codes, width - 1, bits >> 1))
                if width < 12:
                    self.assertIsNone(prefix.decode_oracle(codes, width + 1, bits << 1))

    def test_zero_payload_is_not_empty_and_tail_padding_is_not_a_symbol(self):
        codes = prefix.codebook_oracle((3, 3, 2, 1))
        self.assertEqual(prefix.encode_oracle(codes, (3, 3, 3, 3)), (4, 0))
        self.assertEqual(prefix.decode_oracle(codes, 4, 0), (3, 3, 3, 3))
        for width, bits in ((0, 0), (3, 0), (5, 0), (4, 16), (13, 0), (4, -1)):
            self.assertIsNone(prefix.decode_oracle(codes, width, bits))

    def test_weighted_cost_matches_independent_closed_four_leaf_formula(self):
        for weights in itertools.product((0, 1, 3, 21, 1_000_000), repeat=4):
            lo, mid_lo, mid_hi, hi = sorted(weights)
            balanced = 2 * sum(weights)
            unbalanced = 3 * (lo + mid_lo) + 2 * mid_hi + hi
            widths = prefix.widths_oracle(weights)
            self.assertEqual(sum(w * width for w, width in zip(weights, widths)),
                             min(balanced, unbalanced))
            self.assertEqual(sum(Fraction(1, 2**width) for width in widths), 1)
        self.assertEqual(prefix.widths_oracle((0, 0, 0, 0)), (3, 3, 2, 1))
        self.assertEqual(prefix.widths_oracle((1, 1, 1, 4)), (3, 3, 2, 1))
        self.assertEqual(prefix.widths_oracle((1, 1, 1, 1)), (2, 2, 2, 2))

    def test_generated_rows_have_no_duplicates_and_reach_signed_bounds(self):
        def flat(items):
            for item in items:
                yield from flat(item) if isinstance(item, tuple) else (item,)
        for name in prefix.ARITY:
            cases = prefix.generated(name)
            self.assertEqual(len(cases), len(set(cases)))
            inventory = set(flat(tuple(cases)))
            self.assertIn(prefix.I64_MIN, inventory)
            self.assertIn(prefix.I64_MAX, inventory)


class VerificationGates(unittest.TestCase):
    def test_non_integer_fields_never_enter_source(self):
        for args in ([False, 0, 0, 0], [1, 2, 3, "0); print(7);"], [1, 2, 3], [1, 2, 3, 1 << 63]):
            with self.assertRaisesRegex(ValueError, "unsafe"):
                prefix.harness("lengths", [args], 0)
        for width in (False, 1.0, "3"):
            with self.assertRaisesRegex(ValueError, "unsafe"):
                prefix.harness("decode", [[2, 2, 2, 2], width, 0], 0)

    def test_invalid_expected_and_promotion_never_slip_through(self):
        with tempfile.TemporaryDirectory() as root:
            copied = Path(root) / "family"
            shutil.copytree(prefix.FAMILY, copied)
            path = copied / "manifest.json"
            valid = json.loads(path.read_bytes())
            modified = json.loads(path.read_bytes())
            modified["tasks"]["decode"]["cases"][2][2] = "some 0 0 0 0"
            path.write_text(json.dumps(modified), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "fixture drift"):
                prefix.records(copied)
            valid["validation"]["status"] = "validated"
            path.write_text(json.dumps(valid), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "review gate"):
                prefix.records(copied)

    def test_shared_codebook_and_huffman_reference_have_separate_lineage(self):
        with tempfile.TemporaryDirectory() as root:
            copied = Path(root) / "family"
            shutil.copytree(prefix.FAMILY, copied)
            _, references, hashes = prefix.records(copied)
            common = copied / "common.srp"
            common.write_text(common.read_text() + "\n", encoding="utf-8")
            _, changed, second = prefix.records(copied)
            self.assertNotEqual(hashes["common.srp"], second["common.srp"])
            self.assertEqual(references["lengths"], changed["lengths"])
            for name in ("book", "encode", "decode"):
                self.assertNotEqual(references[name], changed[name])

    def test_each_mutant_identifies_one_executable_site_and_explicit_witness(self):
        tasks, sources, _ = prefix.records()
        for name, mutations in prefix.MUTANTS.items():
            self.assertEqual(len({label for label, _, _, _ in mutations}), 2)
            cases = {label for label, _, _ in tasks[name]["cases"]}
            for _, case, original, mutant in mutations:
                self.assertIn(case, cases)
                self.assertEqual(sources[name].count(original), 1)
                self.assertNotEqual(original, mutant)


if __name__ == "__main__":
    unittest.main()
