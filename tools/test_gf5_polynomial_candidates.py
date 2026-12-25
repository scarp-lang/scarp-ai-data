from collections import Counter
import json
from pathlib import Path
import tempfile
import unittest

from check_gf5_polynomial_candidates import (
    ARITY, FAMILY, answer, candidates, digits, divide, harness, load,
    modulo_convolve, packed, trimmed,
)

class PolynomialCandidates(unittest.TestCase):
    def test_word_encoding_is_a_bijection(self):
        self.assertEqual(len({digits(a) for a in range(625)}), 625)
        self.assertEqual([packed(digits(a)) for a in range(625)], list(range(625)))

    def test_all_declared_witnesses_are_distinct_and_bounded(self):
        manifest, payloads, digests = load()
        self.assertEqual(set(manifest), set(ARITY))
        self.assertEqual(set(manifest), set(payloads))
        self.assertEqual(len(digests), 6)
        for name in manifest:
            explicit = [tuple(args) for _, args, _ in manifest[name]["cases"]]
            self.assertEqual(len(explicit), len(set(explicit)))
            self.assertTrue(all(len(row) == ARITY[name] for row in candidates(name)))
            self.assertEqual(len(candidates(name)), len({tuple(a) for a in candidates(name)}))
            self.assertIn(f"gf5_{name}(", harness(name, explicit[0], 11))

    def test_divisions_reconstruct_each_coefficient_and_bound_residue(self):
        for a, b in candidates("division"):
            result = answer("division", (a, b))
            if result is None:
                self.assertTrue(not 0 <= a < 625 or not 0 < b < 625)
                continue
            quotient, remainder = map(digits, result)
            product = modulo_convolve(digits(b), quotient)
            self.assertLess(len(remainder), len(digits(b)))
            n = max(len(product), len(remainder))
            original = trimmed([
                ((product[i] if i < len(product) else 0)
                 + (remainder[i] if i < len(remainder) else 0)) % 5
                for i in range(n)
            ])
            self.assertEqual(original, digits(a))

    def test_monic_gcd_is_symmetric_and_bezout_invertibility_agrees(self):
        for a, b in candidates("gcd"):
            g = answer("gcd", (a, b))
            self.assertEqual(g, answer("gcd", (b, a)))
            if g not in (None, (0,)):
                self.assertEqual(digits(g[0])[-1], 1)
                self.assertFalse(divide(digits(a), digits(g[0]))[1])
                self.assertFalse(divide(digits(b), digits(g[0]))[1])
            if 0 <= a < 625 and 5 <= b < 625:
                self.assertEqual(answer("inverse", (a, b)) is not None, g == (1,))

    def test_root_certificate_matches_linear_factor_count_and_degree(self):
        hist = Counter()
        for word in range(1, 625):
            roots, repeated = answer("roots", (word,))
            self.assertEqual(repeated & ~roots, 0)
            self.assertLessEqual(roots.bit_count() + repeated.bit_count(), len(digits(word)) - 1)
            hist[roots.bit_count()] += 1
        self.assertEqual(set(hist), {0, 1, 2, 3})
        self.assertEqual(answer("roots", (0,)), (31, 31))

    def test_gate_refuses_license_promotion_or_moving_labeled_case(self):
        for change in ("license", "wrong_result"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                for path in FAMILY.glob("*.srp"):
                    (root / path.name).write_bytes(path.read_bytes())
                manifest = json.loads((FAMILY / "manifest.json").read_text())
                if change == "license":
                    manifest["license_status"] = "approved"
                else:
                    manifest["tasks"]["division"]["cases"][0][2] = "some 1 1"
                (root / "manifest.json").write_text(json.dumps(manifest))
                with self.assertRaises(ValueError):
                    load(root)

if __name__ == "__main__":
    unittest.main()
