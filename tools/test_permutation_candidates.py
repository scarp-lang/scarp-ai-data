"""Offline tests for the permutation candidate verifier."""
import collections
import itertools
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import check_permutation_candidates as candidate
from scarp_research_release import parse_build_info


class OracleTests(unittest.TestCase):
    @staticmethod
    def composition(left, right):
        return tuple(map(int, candidate.expected("compose", [left, right]).split()[1:]))

    def test_composition_group_laws_and_operand_order(self):
        identity = (0, 1, 2, 3)
        left = (1, 0, 2, 3)
        right = (0, 2, 1, 3)
        self.assertNotEqual(self.composition(left, right), self.composition(right, left))
        values = set(candidate.PERMUTATIONS)
        for a, b in itertools.product(values, repeat=2):
            ab = self.composition(a, b)
            self.assertIn(ab, values)
            for c in values:
                self.assertEqual(self.composition(ab, c),
                                 self.composition(a, self.composition(b, c)))
        for a in values:
            self.assertEqual(self.composition(a, identity), a)
            self.assertEqual(self.composition(identity, a), a)
        for pair in ((identity, (0, 1, 1, 2)), ((-1, 0, 1, 2), identity)):
            self.assertEqual(candidate.expected("compose", pair), "none")

    def test_unrank_and_successor_visit_each_permutation(self):
        current = (0, 1, 2, 3)
        seen = set()
        for rank in range(24):
            self.assertNotIn(current, seen)
            seen.add(current)
            recovered = candidate.expected("unrank", rank)
            self.assertEqual(tuple(map(int, recovered.split()[1:])), current)
            next_ = candidate.expected("next", current).split()
            if rank < 23:
                self.assertEqual(next_[0], "next")
                updated = tuple(map(int, next_[1:]))
                self.assertGreater(updated, current)
                current = updated
            else:
                self.assertEqual(next_, ["last"])
        self.assertEqual(len(seen), 24)

    def test_inverse_is_two_sided_and_the_cycle_histogram_is_complete(self):
        counts = collections.Counter()
        for permutation in candidate.PERMUTATIONS:
            line = candidate.expected("inverse", permutation)
            inverse = tuple(map(int, line.split()[1:]))
            self.assertEqual(tuple(inverse[i] for i in permutation), (0, 1, 2, 3))
            self.assertEqual(tuple(permutation[i] for i in inverse), (0, 1, 2, 3))
            cycle_number = int(candidate.expected("cycles", permutation).split()[1])
            counts[cycle_number] += 1
        self.assertEqual(counts, {1: 6, 2: 11, 3: 6, 4: 1})

    def test_invalid_arguments_distinguish_terminal_and_invalid_successors(self):
        self.assertEqual(candidate.expected("next", [3, 2, 1, 0]), "last")
        for argument in ([3, 2, 1, 3], [-1, 1, 2, 3], [0, 1, 2, 4],
                         [candidate.I64_MIN, 1, 2, 3], [0, 1, 2, candidate.I64_MAX]):
            self.assertEqual(candidate.expected("next", argument), "error invalid_permutation")
            for name in ("inverse", "cycles"):
                self.assertEqual(candidate.expected(name, argument), "none")
        for rank in (candidate.I64_MIN, -1, 24, candidate.I64_MAX):
            self.assertEqual(candidate.expected("unrank", rank), "none")

    def test_fixture_arguments_are_strict_before_source_interpolation(self):
        for argument in (True, 1.0, 1 << 63, -(1 << 63) - 1, "0); print(99);"):
            with self.subTest(argument=argument):
                with self.assertRaises(ValueError):
                    candidate.harness("unrank", argument, 0)
        for argument in ([0, 1, 2, True], [0, 1, 2], [0, 1, 2, "3"]):
            with self.subTest(argument=argument):
                with self.assertRaises(ValueError):
                    candidate.harness("cycles", argument, 0)
        self.assertIn(str(candidate.I64_MIN), candidate.harness("unrank", candidate.I64_MIN, 9))

    def test_generated_family_includes_signed_edges_and_all_canonical_arrays(self):
        rows = [tuple(item) for item in candidate.property_arguments("inverse")]
        self.assertEqual(len(set(rows)), len(rows))
        all_canonical = set(itertools.product(range(4), repeat=4))
        self.assertLessEqual(all_canonical, set(rows))
        self.assertEqual(len(set(rows) - all_canonical), 16)
        for pos in range(4):
            for edge in (-1, 4, candidate.I64_MIN, candidate.I64_MAX):
                self.assertTrue(any(row[pos] == edge for row in rows))
        ranks = candidate.property_arguments("unrank")
        self.assertEqual(len(set(ranks)), 30)
        self.assertLessEqual(set(range(24)), set(ranks))


class EvidenceValidationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "family"
        shutil.copytree(candidate.FAMILY, self.path)

    def mutate(self, edit):
        path = self.path / "manifest.json"
        data = json.loads(path.read_text())
        edit(data)
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_manifest_binds_exact_transitive_reference_bytes(self):
        manifest, sources, files = candidate.read_family(self.path)
        validate = self.path / "validate.srp"
        self.assertEqual(set(manifest["tasks"]), candidate.NAMES)
        self.assertEqual(set(files), {"manifest.json", *[f"{item}.srp" for item in candidate.NAMES],
                                      "validate.srp"})
        self.assertEqual(candidate.sha256(validate.read_bytes()), files["validate.srp"])
        validate.write_bytes(validate.read_bytes() + b"\n")
        _, changed, hashes = candidate.read_family(self.path)
        self.assertNotEqual(hashes["validate.srp"], files["validate.srp"])
        self.assertEqual(hashes["manifest.json"], files["manifest.json"])
        self.assertEqual(changed["unrank"], sources["unrank"])
        self.assertNotEqual(changed["compose"], sources["compose"])

    def test_review_gate_cannot_be_advanced_by_a_local_verification(self):
        self.mutate(lambda manifest: manifest["validation"].update({"status": "validated"}))
        with self.assertRaisesRegex(ValueError, "review gates"):
            candidate.read_family(self.path)

    def test_archive_identity_and_source_citation_are_exact(self):
        self.mutate(lambda manifest: manifest["compiler"].update({"archive_sha256": "0" * 64}))
        with self.assertRaisesRegex(ValueError, "pin mismatch"):
            candidate.read_family(self.path)

    def test_citation_cannot_escape_the_fixed_commit(self):
        self.mutate(lambda manifest: manifest["syntax_references"].__setitem__(
            0, manifest["syntax_references"][0].replace(candidate.COMMIT, "main")
        ))
        with self.assertRaisesRegex(ValueError, "citation identity"):
            candidate.read_family(self.path)

    def test_declared_expected_output_is_not_accepted_as_truth(self):
        self.mutate(lambda manifest: manifest["tasks"]["compose"]["cases"][2].__setitem__(2, "some 2 0 1 3"))
        with self.assertRaisesRegex(ValueError, "fixture oracle mismatch"):
            candidate.read_family(self.path)

    def test_repeated_declared_arguments_fail_even_under_different_ids(self):
        def replace(manifest):
            cases = manifest["tasks"]["compose"]["cases"]
            cases[-1] = ["different_id", *cases[0][1:]]
        self.mutate(replace)
        with self.assertRaisesRegex(ValueError, "duplicate argument"):
            candidate.read_family(self.path)

    def test_source_path_is_fixed_and_not_manifest_controlled(self):
        self.mutate(lambda manifest: manifest["tasks"]["compose"].update({"reference": "../compose.srp"}))
        with self.assertRaisesRegex(ValueError, "source references"):
            candidate.read_family(self.path)

    def test_nested_duplicate_json_fields_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate object key"):
            candidate.parse_json('{"outer":{"review":false,"review":true}}')

    def test_every_mutant_has_unique_site_and_an_explicit_witness(self):
        manifest, sources, _ = candidate.read_family(self.path)
        self.assertEqual(set(candidate.MUTANTS), candidate.NAMES)
        for name, mutants in candidate.MUTANTS.items():
            with self.subTest(task=name):
                self.assertEqual(len({mutant[0] for mutant in mutants}), 2)
                cases = {case[0] for case in manifest["tasks"][name]["cases"]}
                for _, witness, before, after in mutants:
                    self.assertIn(witness, cases)
                    self.assertNotEqual(before, after)
                    self.assertEqual(sources[name].count(before), 1)

    def test_actual_host_output_must_match_value_and_cardinality(self):
        with self.assertRaisesRegex(ValueError, "absent observations"):
            candidate.check_observations("unrank", [0, 1], ["some 0 1 2 3"])
        with self.assertRaisesRegex(ValueError, "expected 'some 4'"):
            candidate.check_observations("cycles", [[0, 1, 2, 3]], ["some 1"])

    def test_archive_tampering_is_rejected_before_extraction(self):
        fake = Path(self.tmp.name) / "scarp.tar.gz"
        fake.write_bytes(b"not an archive")
        with self.assertRaisesRegex(ValueError, "archive SHA-256 mismatch"):
            candidate.extract_compiler(fake, Path(self.tmp.name))
        self.assertFalse((Path(self.tmp.name) / "scarp").exists())

    def test_build_info_from_another_commit_and_duplicate_fields_fail(self):
        good = (f"version={candidate.VERSION}\n"
                "target=x86_64-unknown-linux-gnu\n"
                f"commit={candidate.COMMIT}\nworking_tree=clean\n").encode()
        self.assertEqual(parse_build_info(good)["commit"], candidate.COMMIT)
        with self.assertRaisesRegex(ValueError, "source identity mismatch"):
            parse_build_info(good.replace(candidate.COMMIT.encode(), b"0" * 40))
        with self.assertRaisesRegex(ValueError, "duplicate object key"):
            parse_build_info(good + b"working_tree=dirty\n")


if __name__ == "__main__":
    unittest.main()
