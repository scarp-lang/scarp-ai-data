"""Offline proofs and report-gate regressions for bounded space candidates."""
from collections import Counter
from itertools import product
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import check_space_map_candidates as space


def success_cells(line):
    return tuple(map(int, line.split()[1:]))


class SpaceLaws(unittest.TestCase):
    def test_valid_relocation_conserves_each_owner_and_is_reversible(self):
        successful_classes = Counter()
        for fixture in space.generated("move"):
            cells, owner, start, destination, width = fixture
            result = space.expected("move", fixture)
            if not result.startswith("ok "):
                continue
            offset = destination - start
            relation = ("identity" if not offset else "left_overlap" if -width < offset < 0
                        else "right_overlap" if 0 < offset < width else "disjoint")
            successful_classes[relation] += 1
            after = success_cells(result)
            self.assertEqual(Counter(after), Counter(cells))
            self.assertEqual(after[destination:destination + width], (owner,) * width)
            undone = space.expected("move", (after, owner, destination, start, width))
            self.assertEqual(success_cells(undone), cells)
            combined = set(range(start, start + width)) | set(range(destination, destination + width))
            self.assertTrue(all(after[i] == cells[i] for i in range(8) if i not in combined))
        self.assertEqual(successful_classes, {"identity":9, "disjoint":41,
                                              "left_overlap":5, "right_overlap":4})

    def test_release_changes_only_a_valid_owned_span(self):
        successes = 0
        for fixture in space.generated("release"):
            cells, owner, start, width = fixture
            result = space.expected("release", fixture)
            if not result.startswith("ok "):
                continue
            successes += 1
            updated = success_cells(result)
            before_counts, after_counts = Counter(cells), Counter(updated)
            self.assertEqual(after_counts[0] - before_counts[0], width)
            self.assertEqual(before_counts[owner] - after_counts[owner], width)
            self.assertEqual(updated[:start], cells[:start])
            self.assertEqual(updated[start + width:], cells[start + width:])
        self.assertGreater(successes, 40)

    def test_free_run_size_gives_largest_legal_first_fit_for_every_bitmap(self):
        for cells in product((0, 1), repeat=8):
            _, total, largest, runs = space.expected("stats", (cells,)).split()
            total, largest, runs = int(total), int(largest), int(runs)
            self.assertEqual(total, cells.count(0))
            self.assertEqual(runs, sum(tag == 0 and (i == 0 or cells[i-1] != 0)
                                       for i, tag in enumerate(cells)))
            for width in range(1, 9):
                candidate = space.expected("first_fit", (cells, width, 1))
                self.assertEqual(candidate == "none", width > largest)

    def test_first_fit_cannot_return_a_later_or_misaligned_start(self):
        for cells, width, alignment in product(space.MAPS, range(1, 9), space.ALIGNMENTS):
            actual = space.expected("first_fit", (cells, width, alignment))
            candidates = [start for start in range(0, 9 - width, alignment)
                          if cells[start:start + width] == (0,) * width]
            want = f"some {candidates[0]}" if candidates else "none"
            self.assertEqual(actual, want)

    def test_conflict_and_invalid_precedence_preserve_the_entire_alias(self):
        previous = [0, 1, 2, 0, 0, 0, 0, 2]
        self.assertEqual(space.expected_alias("move", [previous, 1, 1, 6, 2]),
                         "error source_conflict alias 0 1 2 0 0 0 0 2")
        self.assertEqual(space.expected_alias("move", [previous, 1, 1, 7, 2]),
                         "error invalid alias 0 1 2 0 0 0 0 2")
        source = [0, 1, 1, 0, 0, 0, 0, 1]
        self.assertEqual(space.expected_alias("move", [source, 1, 1, 6, 2]),
                         "error destination_conflict alias 0 1 1 0 0 0 0 1")
        self.assertEqual(space.expected_alias("move", [source, 1, 1, 2, 2]),
                         "ok 0 0 1 1 0 0 0 1 alias 0 1 1 0 0 0 0 1")

    def test_generated_schedules_have_no_duplicates_and_cover_int_endpoints(self):
        for name in space.ARITY:
            rows = space.generated(name)
            self.assertEqual(len(set(rows)), len(rows))
            flattened = [value for first, *rest in rows for value in [*first, *rest]]
            self.assertIn(space.I64_MIN, flattened)
            self.assertIn(space.I64_MAX, flattened)


class GateTests(unittest.TestCase):
    def test_shape_validation_blocks_non_i64_interpolation(self):
        okay = [0] * 8
        for args in ([okay[:-1], 1, 1], [[False] * 8, 1, 1], [okay, 1, "1); print(3);"], [okay, 1 << 63, 1]):
            with self.assertRaisesRegex(ValueError, "unsafe argument shape"):
                space.harness("first_fit", args, 0)
        self.assertEqual(space.expected("first_fit", [okay, space.I64_MIN, 8]), "error invalid")

    def test_snapshots_are_strictly_compared_after_both_release_paths(self):
        args = [([0, 1, 1, 0, 0, 0, 0, 0], 1, 1, 2),
                ([0, 2, 1, 0, 0, 0, 0, 0], 1, 1, 2)]
        baseline = [space.expected_alias("release", item) for item in args]
        space.check_outputs("release", args, baseline)
        with self.assertRaisesRegex(ValueError, "alias"):
            space.check_outputs("release", args, [
                baseline[0].replace("alias 0 1 1", "alias 0 0 0"), baseline[1],
            ])
        with self.assertRaisesRegex(ValueError, "alias"):
            space.check_outputs("release", args, [
                baseline[0], baseline[1].replace("alias 0 2 1", "alias 0 0 1"),
            ])

    def test_disputed_fixture_and_unpinned_reference_are_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            cloned = Path(root) / "family"
            shutil.copytree(space.FAMILY, cloned)
            path = cloned / "manifest.json"
            starter = json.loads(path.read_text())
            broken = json.loads(path.read_text())
            broken["tasks"]["first_fit"]["cases"][0][2] = "some 1"
            path.write_text(json.dumps(broken), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "declared result mismatch"):
                space.records(cloned)
            starter["syntax_references"][0] = starter["syntax_references"][0].replace(space.COMMIT, "main")
            path.write_text(json.dumps(starter), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "unexpected syntax sources"):
                space.records(cloned)

    def test_all_mutants_have_distinct_exact_edit_sites_and_witnesses(self):
        tasks, sources, _ = space.records()
        for name in space.ARITY:
            rows = space.MUTANTS[name]
            self.assertEqual(len({case[0] for case in rows}), 2)
            cases = {case[0] for case in tasks[name]["cases"]}
            for _, label, before, after in rows:
                self.assertNotEqual(before, after)
                self.assertEqual(sources[name].count(before), 1)
                self.assertIn(label, cases)


if __name__ == "__main__":
    unittest.main()
