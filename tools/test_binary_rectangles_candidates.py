"""Independent structure and candidate-contract tests for bounded rectangles."""
import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from check_binary_rectangles_candidates import (
    CATALOGUE, MUTANTS, ROOT, SUPERSETS, accepts, candidates, harness, occupied,
    records, solve, transpose,
)
from scarp_research_release import I64_MAX, I64_MIN


class RectangleCandidateTests(unittest.TestCase):
    def test_complete_catalogue_has_canonical_keys(self):
        self.assertEqual(len(CATALOGUE), 100)
        self.assertEqual(len(dict(CATALOGUE)), 100)
        self.assertEqual(dict(CATALOGUE)[15], frozenset(
            (r, c) for r in range(4) for c in range(4)
        ))
        self.assertFalse(SUPERSETS[15])
        self.assertIn(15, SUPERSETS[0])

    def test_full_empty_and_singletons(self):
        expectations = {
            "solid": (0, 100, 1),
            "corners": (0, 36, 0),
            "maximal": (0, 1, 1),
        }
        for family, expected in expectations.items():
            actual = tuple(solve(family, (mask,))[0] for mask in (0, 65535, 32768))
            self.assertEqual(actual, expected)
        self.assertIsNone(solve("largest", (0,)))
        self.assertEqual(solve("largest", (65535,)), (16, 15))
        self.assertEqual(solve("largest", (32768,)), (1, 255))

    def test_four_corners_do_not_require_the_inside(self):
        mask = 0x9009
        self.assertEqual(solve("corners", (mask,)), (1,))
        self.assertEqual(solve("solid", (mask,)), (4,))
        self.assertEqual(solve("maximal", (mask,)), (4,))

    def test_containment_and_global_area_do_not_mean_the_same_thing(self):
        # A lower-right singleton is maximal by containment even with
        # an upper-left solid rectangle of larger area.
        mask = 0x8033
        self.assertEqual(solve("maximal", (mask,)), (2,))
        self.assertEqual(solve("largest", (mask,)), (4, 5))

    def test_tie_checks_all_four_coordinates(self):
        self.assertEqual(solve("largest", (5,)), (1, 0))
        self.assertEqual(solve("largest", (279,)), (3, 2))
        self.assertEqual(solve("largest", (0x0505,)), (1, 0))

    def test_geometry_is_preserved_by_transposition_on_generated_masks(self):
        inputs = candidates("solid")
        for (mask,) in inputs[::5]:
            if not 0 <= mask <= 65535:
                continue
            transformed = transpose(mask)
            self.assertEqual(mask, transpose(transformed))
            for family in ("corners", "solid", "maximal"):
                self.assertEqual(solve(family, (mask,)), solve(family, (transformed,)))
            largest = solve("largest", (mask,))
            turned = solve("largest", (transformed,))
            self.assertEqual(None if largest is None else largest[0],
                             None if turned is None else turned[0])

    def test_solid_and_corner_counts_are_monotone(self):
        for (mask,) in candidates("corners")[::11]:
            if not 0 <= mask < 65535:
                continue
            first_gap = next((r, c) for r in range(4) for c in range(4)
                             if (r, c) not in occupied(mask))
            filled = mask | 1 << (first_gap[0] * 4 + first_gap[1])
            for name in ("solid", "corners"):
                self.assertLessEqual(solve(name, (mask,)), solve(name, (filled,)))

    def test_deterministic_generated_inventory_includes_all_boundaries(self):
        bank = candidates("largest")
        self.assertEqual(bank, candidates("largest"))
        self.assertEqual(len(set(bank)), len(bank))
        self.assertGreater(len(bank), 2500)
        for value in (I64_MIN, -1, 65536, I64_MAX):
            self.assertIn((value,), bank)
            for name in MUTANTS:
                self.assertIsNone(solve(name, (value,)))
        self.assertFalse(accepts("solid", (True,)))
        self.assertFalse(accepts("solid", (2**63,)))
        self.assertFalse(accepts("solid", (0, 1)))

    def test_manifest_hashes_and_mutant_witness_contract(self):
        tasks, sources, hashes = records()
        self.assertEqual(set(tasks), set(MUTANTS))
        self.assertEqual(len(hashes), 6)
        for name, changed in MUTANTS.items():
            case_ids = {case[0] for case in tasks[name]["cases"]}
            for _, witness, old, new in changed:
                self.assertIn(witness, case_ids)
                self.assertEqual(sources[name].count(old), 1)
                self.assertNotEqual(old, new)

    def test_reject_manifest_promotion_and_false_explicit_claims(self):
        original = json.loads((ROOT / "manifest.json").read_text())
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            for source in ROOT.glob("*.srp"):
                (folder / source.name).write_bytes(source.read_bytes())
            for invalid in ("license", "false_case"):
                manifest = copy.deepcopy(original)
                if invalid == "license":
                    manifest["license_status"] = "approved"
                else:
                    manifest["tasks"]["solid"]["cases"][0][2] = "some 99"
                (folder / "manifest.json").write_text(json.dumps(manifest))
                with self.assertRaises(ValueError):
                    records(folder)

    def test_harness_never_interpolates_unvalidated_arguments(self):
        self.assertIn("rect_solid(1)", harness("solid", (1,), 0))
        self.assertIn("v[0], v[1]", harness("largest", (1,), 0))
        with self.assertRaises(ValueError):
            harness("largest", ("0); print(99);",), 0)


if __name__ == "__main__":
    unittest.main()
