import json
from itertools import product
from pathlib import Path
import shutil
import tempfile
import unittest

from check_affine_ring_candidates import (
    ARITY, DIRECTORY, DOMAIN, MUTANTS, candidates, expected, harness, oracle, records
)


class AffineRingOracleTests(unittest.TestCase):
    def test_power_matches_literal_repetition_at_every_seed(self):
        for a, b in product(DOMAIN, repeat=2):
            previous = DOMAIN
            for exponent in range(25):
                coefficient, offset = oracle("power", (a, b, exponent))
                actual = tuple((coefficient * x + offset) % 12 for x in DOMAIN)
                self.assertEqual(actual, previous, (a, b, exponent))
                previous = tuple((a * x + b) % 12 for x in previous)

    def test_power_composition_for_large_exponents(self):
        exponents = (0, 1, 2, 7, 25, 2 ** 31 + 2, 2 ** 62)
        for a, b in product(DOMAIN, repeat=2):
            for m, n in product(exponents, repeat=2):
                if m + n >= 2 ** 63:
                    continue
                left, dx = oracle("power", (a, b, m))
                right, dy = oracle("power", (a, b, n))
                want = ((left * right) % 12, (left * dy + dx) % 12)
                self.assertEqual(oracle("power", (a, b, m + n)), want, (a, b, m, n))

    def test_inverse_identity_from_both_ends(self):
        for a, b in product(DOMAIN, repeat=2):
            inverse = oracle("inverse", (a, b))
            if inverse is None:
                self.assertTrue(any(oracle("fiber", (a, b, x))[0] != 1 for x in DOMAIN))
                continue
            coefficient, offset = inverse
            for x in DOMAIN:
                y = (a * x + b) % 12
                t = (coefficient * x + offset) % 12
                self.assertEqual((coefficient * y + offset) % 12, x)
                self.assertEqual((a * t + b) % 12, x)

    def test_fibers_partition_domain_and_cardinality_is_constant(self):
        for a, b in product(DOMAIN, repeat=2):
            nonempty_sizes = set()
            union = total = 0
            for key in DOMAIN:
                size, bits = oracle("fiber", (a, b, key))
                self.assertEqual(size, bin(bits).count("1"))
                self.assertEqual(bits & union, 0)
                if size:
                    nonempty_sizes.add(size)
                union |= bits
                total += size
            self.assertEqual((union, total), ((1 << 12) - 1, 12))
            self.assertEqual(len(nonempty_sizes), 1)

    def test_orbit_first_repeat_cross_checked_with_powers(self):
        for a, b, x in product(DOMAIN, repeat=3):
            tail, cycle, entry = oracle("orbit", (a, b, x))
            self.assertGreaterEqual(tail, 0)
            self.assertGreaterEqual(cycle, 1)
            self.assertLessEqual(tail + cycle, 12)
            first_traversal = []
            for n in range(tail + cycle + 1):
                coefficient, offset = oracle("power", (a, b, n))
                first_traversal.append((coefficient * x + offset) % 12)
            self.assertEqual(len(set(first_traversal[:-1])), len(first_traversal) - 1)
            self.assertEqual(first_traversal[-1], first_traversal[tail])
            self.assertEqual(first_traversal[-1], entry)

    def test_none_distinguishes_invalid_fiber_from_valid_empty(self):
        self.assertEqual(expected("fiber", (4, 1, 0)), "some 0 0")
        self.assertEqual(expected("fiber", (4, 1, 12)), "none")

    def test_generated_rows_unique_and_domain_exhaustive(self):
        for name, size in {"inverse":152, "fiber":1740, "orbit":1740, "power":1594}.items():
            rows = candidates(name)
            self.assertEqual(len(rows), size)
            self.assertEqual(len(rows), len(set(rows)))
            expected_small = set(product(DOMAIN, repeat=ARITY[name])) if name != "power" else {
                (a, b, step) for a, b, step in product(DOMAIN, DOMAIN, range(5))
            }
            self.assertTrue(expected_small.issubset(rows))


class AffineRingInventoryTests(unittest.TestCase):
    def setUp(self):
        staging = tempfile.TemporaryDirectory()
        self.addCleanup(staging.cleanup)
        self.root = Path(staging.name) / "research"
        shutil.copytree(DIRECTORY, self.root)
        self.path = self.root / "manifest.json"

    def edit(self, change):
        data = json.loads(self.path.read_text())
        change(data)
        self.path.write_text(json.dumps(data))

    def test_actual_inventory_exposes_all_six_hashed_source_files(self):
        tasks, sources, hashes = records(self.root)
        self.assertEqual(set(tasks), set(ARITY))
        self.assertEqual(set(sources), set(ARITY))
        self.assertEqual(set(hashes), {"manifest.json", "common.srp"} | {f"{t}.srp" for t in tasks})
        for name, mutations in MUTANTS.items():
            for _, _, before, _ in mutations:
                self.assertEqual(sources[name].count(before), 1)

    def test_fixture_drift_fails_closed(self):
        self.edit(lambda m: m["tasks"]["power"]["cases"][0].__setitem__(2, "some 0 1"))
        with self.assertRaisesRegex(ValueError, "fixture drift"):
            records(self.root)

    def test_duplicate_inputs_rejected(self):
        self.edit(lambda m: m["tasks"]["power"]["cases"].append(["dupe", [0, 9, 0], "some 1 0"]))
        with self.assertRaisesRegex(ValueError, "repeated or unsafe"):
            records(self.root)

    def test_duplicate_json_key_rejected(self):
        raw = self.path.read_text()
        self.path.write_text(raw.replace('"validation":', '"format": "duplicate", "validation":'))
        with self.assertRaisesRegex(ValueError, "duplicate object key"):
            records(self.root)

    def test_promotion_rejected(self):
        self.edit(lambda m: m["validation"].__setitem__("status", "passed"))
        with self.assertRaisesRegex(ValueError, "review gate"):
            records(self.root)

    def test_unstable_syntax_reference_rejected(self):
        self.edit(lambda m: m["syntax_references"].__setitem__(0, "https://github.com/scarp-lang/scarp/blob/main/README.md"))
        with self.assertRaisesRegex(ValueError, "unstable syntax"):
            records(self.root)

    def test_harness_rejects_noninteger_and_unsupported_cases(self):
        for bad in ((True, 1), ("1); print(0", 0), (1, 2 ** 63), (1,)):
            with self.assertRaisesRegex(ValueError, "unsafe affine"):
                harness("inverse", bad, 0)
        with self.assertRaisesRegex(ValueError, "unsafe affine"):
            harness("unknown", (0,), 0)


if __name__ == "__main__":
    unittest.main()
