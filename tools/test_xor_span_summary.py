"""Independent oracle and structural protection tests for the XOR span candidate."""
import copy
from functools import reduce
import json
from operator import xor
from pathlib import Path
import tempfile
import unittest

from check_xor_span_summary import (
    DATA,
    MAXIMUM,
    MINIMUM,
    check,
    harness,
    mutants,
    no_duplicates,
    oracle,
    signed_integer,
    systematic_cases,
    unpack_compiler,
)


def interval_oracle(xs, target):
    """Explicitly reduce each independent slice, no shared prefix or rolling state."""
    if len(xs) > 64:
        return "error length\n"
    hits = [(stop - start, start, stop)
            for start in range(len(xs)) for stop in range(start + 1, len(xs) + 1)
            if reduce(xor, xs[start:stop], 0) == target]
    start, stop = min(hits)[1:] if hits else (-1, -1)
    return f"ok {len(hits)} {start} {stop}\n"


class XorSpanSummaryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = json.loads(DATA.read_text(encoding="utf-8"), object_pairs_hook=no_duplicates)

    def test_exact_expected_boundaries(self):
        self.assertEqual(oracle([], 0), "ok 0 -1 -1\n")
        self.assertEqual(oracle([MINIMUM, MAXIMUM], -1), "ok 1 0 2\n")
        self.assertEqual(oracle([0] * 64, 0), "ok 2080 0 1\n")
        self.assertEqual(oracle([0] * 65, 0), "error length\n")

    def test_witness_ties_and_later_shorter(self):
        self.assertEqual(oracle([5, 1, 5], 5), "ok 2 0 1\n")
        self.assertEqual(oracle([1, 2, 3], 3), "ok 2 2 3\n")
        self.assertEqual(oracle([1, 2, 4, 1, 2], 3), "ok 2 0 2\n")

    def test_exhaustive_and_long_prefix_oracle_crosscheck(self):
        inputs = set(systematic_cases())
        self.assertGreater(len(inputs), 5600)
        for xs, target in inputs:
            self.assertEqual(oracle(xs, target), interval_oracle(xs, target), (xs, target))

    def test_all_curated_records_and_anchors(self):
        self.assertEqual(len(check(self.record)), 24)
        for case in self.record["cases"]:
            self.assertEqual(interval_oracle(**case["arguments"]), case["expected"]["stdout"])

    def test_reversal_preserves_count_and_reflects_unique_shortest_witness(self):
        xs = [1, 2, 3]
        self.assertEqual(oracle(xs, 3), "ok 2 2 3\n")
        self.assertEqual(oracle(xs[::-1], 3), "ok 2 0 1\n")

    def test_masking_and_signed_integer_boundary(self):
        self.assertTrue(signed_integer(MINIMUM))
        self.assertTrue(signed_integer(MAXIMUM))
        for value in (MINIMUM - 1, MAXIMUM + 1, True, False, 0.0, "0"):
            self.assertFalse(signed_integer(value))

    def test_corrupted_rows_correctly_rejected(self):
        for key, value in (("xs", [True]), ("target", MAXIMUM + 1), ("target", 0.0)):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                bad = copy.deepcopy(self.record)
                bad["cases"][0]["arguments"][key] = value
                check(bad)
        for key, value in (("harness", "print(0);"), ("expected", {"exit_code": 0, "stdout": "", "stderr": ""})):
            with self.subTest(key=key), self.assertRaises(ValueError):
                bad = copy.deepcopy(self.record)
                bad["cases"][0][key] = value
                check(bad)

    def test_duplicate_argument_and_identifier_gate(self):
        for rename in (False, True):
            bad = copy.deepcopy(self.record)
            dup = copy.deepcopy(bad["cases"][-1])
            if rename:
                dup["id"] = "extra_case"
            bad["cases"].append(dup)
            with self.assertRaises(ValueError):
                check(bad)
        with self.assertRaises(ValueError):
            json.loads('{"value":1,"value":2}', object_pairs_hook=no_duplicates)

    def test_compiler_pin_and_review_gates(self):
        for key, wrong in (("license_status", "approved"), ("validation", {"status": "verified"})):
            bad = copy.deepcopy(self.record)
            bad[key] = wrong
            with self.assertRaises(ValueError):
                check(bad)
        bad = copy.deepcopy(self.record)
        bad["compiler"]["commit"] = "0" * 40
        with self.assertRaises(ValueError):
            check(bad)

    def test_named_harness_scopes_and_input_immutability_assertion(self):
        rendered = harness([MINIMUM, 2], -1, 4)
        self.assertIn("bind original_4 = [list: -9223372036854775808, 2]", rendered)
        self.assertIn("xor_span_summary(original_4, -1)", rendered)
        self.assertIn("assert(original_4 ==", rendered)
        self.assertIn("match on answer_4", rendered)

    def test_distinct_negative_control_variants(self):
        reference = self.record["reference"]
        variants = dict(mutants(reference))
        self.assertEqual(len(variants), 8)
        self.assertEqual(len(set(variants.values())), 8)
        self.assertNotIn(reference, variants.values())

    def test_invalid_binary_is_not_extracted(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            archive = path / "bogus.tar.gz"
            archive.write_bytes(b"not a pinned tarball")
            with self.assertRaisesRegex(ValueError, "archive digest"):
                unpack_compiler(archive, path)
            self.assertFalse((path / "scarp").exists())


if __name__ == "__main__":
    unittest.main()
