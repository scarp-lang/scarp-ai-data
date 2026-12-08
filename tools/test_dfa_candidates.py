"""Independent invariant and verifier fixtures for binary DFA candidates."""
from itertools import product
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import check_dfa_candidates as dfa


def independent_partition():
    # Partition all states of all automata together without enumerating input
    # words. Refine until a state cannot disagree with another in its block
    # on acceptance or on either labelled transition.
    entries = tuple(product(range(64), (0, 1)))
    partition = {
        (d, state): bool(d & (1 << (4 + state))) for d, state in entries
    }
    def target(descriptor, state, symbol):
        return int(bool(descriptor & (1 << (2 * state + symbol))))
    while True:
        signatures = {}
        refined = {}
        for item in entries:
            descriptor, state = item
            signature = (
                partition[item],
                partition[descriptor, target(descriptor, state, 0)],
                partition[descriptor, target(descriptor, state, 1)],
            )
            refined[item] = signatures.setdefault(signature, len(signatures))
        if len(set(partition.values())) == len(signatures):
            return refined
        partition = refined


class OracleLawTests(unittest.TestCase):
    def test_entire_equivalence_matrix_matches_independent_partition_refinement(self):
        classes = independent_partition()
        for left, right in product(range(64), repeat=2):
            want = classes[left, 0] == classes[right, 0]
            result = dfa.reference_value("difference", [left, right])
            self.assertEqual(result == "equivalent", want, (left, right))
            self.assertEqual(result, dfa.reference_value("difference", [right, left]))
            if not want:
                _, width, value = result.split()
                width, value = int(width), int(value)
                self.assertTrue(0 <= width <= 3 and 0 <= value < 1 << width)
                word = dfa.symbols(width, value)
                self.assertNotEqual(dfa.observed(left, 0, word)[1], dfa.observed(right, 0, word)[1])

    def test_checkpoint_law_for_every_descriptor_and_word_of_width_four(self):
        for descriptor, start, code, split in product(range(64), range(2), range(16), range(5)):
            whole = dfa.reference_value("run", [descriptor, start, 4, code])
            remainder_width = 4 - split
            prefix, suffix = divmod(code, 1 << remainder_width)
            checkpoint = dfa.reference_value("run", [descriptor, start, split, prefix])
            prefix_state = int(checkpoint.split()[1])
            self.assertEqual(
                dfa.reference_value("run", [descriptor, prefix_state, remainder_width, suffix]),
                whole,
            )

    def test_prefix_count_difference_is_acceptance_of_each_nonempty_prefix(self):
        for descriptor, code in product(range(64), range(16)):
            previous = 0
            for width in range(1, 5):
                word = code >> (4 - width)
                value = dfa.reference_value("prefixes", [descriptor, width, word])
                count = int(value.split()[1])
                run = dfa.reference_value("run", [descriptor, 0, width, word]).split()
                self.assertEqual(count - previous, int(run[-1] == "true"))
                previous = count

    def test_leading_zero_and_empty_witness_are_not_lost(self):
        self.assertEqual(dfa.reference_value("run", [17, 0, 2, 1]), "some 0 true")
        self.assertEqual(dfa.reference_value("run", [17, 0, 1, 1]), "some 0 true")
        self.assertEqual(dfa.reference_value("run", [17, 0, 2, 2]), "some 1 false")
        self.assertEqual(dfa.reference_value("prefixes", [17, 0, 0]), "some 0")
        self.assertEqual(dfa.reference_value("difference", [0, 16]), "witness 0 0")
        self.assertEqual(dfa.reference_value("difference", [17, 29]), "witness 2 0")
        for args in ([False, 0], ["17", 0], [1 << 63, 0], [0], [0, 1, 2]):
            with self.assertRaisesRegex(ValueError, "unsafe argument shape"):
                dfa.harness("difference", args, 0)

    def test_matrix_and_signed_boundaries_have_no_duplicate_rows(self):
        for name, expected in (("difference", 4128), ("run", 4072), ("prefixes", 2036)):
            rows = dfa.candidate_cases(name)
            self.assertEqual(len(rows), expected)
            self.assertEqual(len(set(rows)), expected)
            for bound in (dfa.I64_MIN, dfa.I64_MAX):
                self.assertTrue(any(bound in row for row in rows))


class GateTests(unittest.TestCase):
    def test_changed_fixture_expected_value_is_not_treated_as_truth(self):
        with tempfile.TemporaryDirectory() as root:
            copied = Path(root) / "family"
            shutil.copytree(dfa.FAMILY, copied)
            manifest = copied / "manifest.json"
            value = json.loads(manifest.read_text())
            value["tasks"]["difference"]["cases"][4][2] = "witness 2 1"
            manifest.write_text(json.dumps(value), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "expected value mismatch"):
                dfa.read_all(copied)

    def test_compiler_and_review_gates_are_enforced(self):
        for field, replacement, diagnostic in (
            ("compiler", "0" * 40, "source pin"),
            ("candidate_status", "validated", "promotion"),
            ("license_status", "checked", "promotion"),
        ):
            with tempfile.TemporaryDirectory() as root:
                copied = Path(root) / "family"
                shutil.copytree(dfa.FAMILY, copied)
                manifest = copied / "manifest.json"
                value = json.loads(manifest.read_text())
                value[field] = replacement
                manifest.write_text(json.dumps(value), encoding="utf-8")
                with self.subTest(field=field), self.assertRaisesRegex(ValueError, diagnostic):
                    dfa.read_all(copied)

    def test_mutation_edits_must_select_exactly_one_site(self):
        with self.assertRaisesRegex(ValueError, "site drift"):
            dfa.mutate("answer", [("missing", "replacement")])
        with self.assertRaisesRegex(ValueError, "ambiguous replacement"):
            dfa.mutate("answer answer", [("answer", "replacement")])
        tasks, programs, _ = dfa.read_all()
        for name, mutants in dfa.MUTANTS.items():
            fixtures = {label for label, _, _ in tasks[name]["cases"]}
            for _, label, edits in mutants:
                self.assertIn(label, fixtures)
                self.assertNotEqual(programs[name], dfa.mutate(programs[name], edits))


if __name__ == "__main__":
    unittest.main()
