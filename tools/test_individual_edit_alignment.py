import copy
from itertools import product
from math import comb
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from check_edit_alignment import DATA, audit, optimum, systematic


def complete_scripts(left, right, i=0, j=0):
    """Enumerate full operation strings and their costs without minimization."""
    if i == len(left) and j == len(right):
        yield "", 0
        return
    choices = []
    if i < len(left):
        choices.append(("D", 1, i+1, j))
    if j < len(right):
        choices.append(("I", 1, i, j+1))
    if i < len(left) and j < len(right):
        cost = int(left[i] != right[j])
        choices.append(("R" if cost else "M", cost, i+1, j+1))
    a, b = left[i:i+2], right[j:j+2]
    if len(a) == len(b) == 2 and a[0] != a[1] and a[::-1] == b:
        choices.append(("T", 1, i+2, j+2))
    for op, cost, ni, nj in choices:
        for suffix, remaining in complete_scripts(left, right, ni, nj):
            yield op + suffix, cost + remaining


class AlignmentOracleTest(unittest.TestCase):
    def test_exhaustive_complete_scripts(self):
        words = [w for n in range(4) for w in product((-1, 0, 2), repeat=n)]
        for a, b in product(words, repeat=2):
            scripts = dict(complete_scripts(a, b))
            least = min(scripts.values())
            self.assertEqual(optimum((a, b)), (least, sum(c == least for c in scripts.values())), (a, b))

    def test_transposition_changes_optimum(self):
        self.assertEqual(optimum(((1, 2), (2, 1))), (1, 1))
        self.assertEqual(optimum(((1, 2, 3, 4), (2, 1, 4, 3))), (2, 1))

    def test_consumed_token_cannot_move_again(self):
        self.assertEqual(optimum(((3, 1), (1, 2, 3))), (3, 5))

    def test_all_optimal_deletion_positions(self):
        self.assertEqual(optimum(((1,)*32, (1,)*16)), (16, comb(32, 16)))

    def test_swap_ties_with_other_operations(self):
        self.assertEqual(optimum(((0, 0, 1), (1, 1, 1, 0))), (3, 3))

    def test_single_empty_script(self):
        self.assertEqual(optimum(((), ())), (0, 1))

    def test_empty_inputs_have_forced_paths(self):
        for n in (1, 7, 31, 32):
            self.assertEqual(optimum(((), (1,)*n)), (n, 1))
            self.assertEqual(optimum(((2,)*n, ())), (n, 1))

    def test_length_precedence(self):
        for pair in (((5,)*33, ()), ((), (8,)*33), ((3,)*33, (2,)*33)):
            self.assertEqual(optimum(pair), "length")

    def test_symmetry_of_optimal_edge_paths(self):
        for a, b in dict.fromkeys(systematic()):
            self.assertEqual(optimum((a, b)), optimum((b, a)), (a, b))

    def test_renaming_tokens_preserves_paths(self):
        for a, b in list(systematic())[::17]:
            f = lambda row: tuple(31-v for v in row)
            self.assertEqual(optimum((a, b)), optimum((f(a), f(b))))

    def test_substitution_is_not_two_gaps(self):
        self.assertEqual(optimum(((-1,), (1,))), (1, 1))

    def test_extreme_signed_values_require_only_comparison(self):
        self.assertEqual(optimum(((-(1<<63), (1<<63)-1), ((1<<63)-1, -(1<<63)))), (1, 1))


class AlignmentRecordTest(unittest.TestCase):
    def setUp(self):
        self.record = json.loads(DATA.read_text())

    def check_rejected(self, updater):
        record = copy.deepcopy(self.record)
        updater(record)
        with TemporaryDirectory() as folder:
            target = Path(folder) / "candidate.json"
            target.write_text(json.dumps(record))
            with self.assertRaises(ValueError):
                audit(target)

    def test_committed_record(self):
        _, cases, seen = audit()
        self.assertEqual(len(cases), 32)
        self.assertEqual(len(seen), 32)

    def test_harness_drift(self):
        self.check_rejected(lambda r: r["cases"][0].update(harness="print(0);\n"))

    def test_count_drift(self):
        self.check_rejected(lambda r: r["cases"][0]["expected"].update(stdout="ok 0 0\n"))

    def test_exit_boolean_not_integer(self):
        self.check_rejected(lambda r: r["cases"][0]["expected"].update(exit_code=False))

    def test_pin_drift(self):
        self.check_rejected(lambda r: r["compiler"].update(commit="0"*40))

    def test_promotion_rejected(self):
        self.check_rejected(lambda r: r.update(validation={"status": "verified"}))

    def test_license_drift(self):
        self.check_rejected(lambda r: r.update(license_status="approved"))

    def test_duplicate_labels(self):
        self.check_rejected(lambda r: r["cases"][1].update(id=r["cases"][0]["id"]))

    def test_duplicate_rows(self):
        self.check_rejected(lambda r: r["cases"].append(dict(r["cases"][0], id="new_label")))
