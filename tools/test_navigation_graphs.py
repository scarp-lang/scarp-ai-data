from collections import Counter
from copy import deepcopy
from pathlib import Path
import unittest

from check_navigation_graphs import (
    FIXTURES, Site, annotated, compare, lookup_report, read_fixture, source_path,
)


ROOT = Path("/example/navigation")
FILE = ROOT / "main.srp"
SOURCE = 'bind value = 1;\nprint("é🌍", value);\n'


def location(start, end, line, column, last_column):
    return {
        "source": 3,
        "span": [start, end],
        "start": {"line": line, "column": column},
        "end": {"line": line, "column": last_column},
    }


def report():
    return {
        "schema_version": 1, "kind": "scarp.references", "span_encoding": "utf-8-bytes",
        "column_encoding": "unicode-scalar", "position_base": 1,
        "files": [{"id": 3, "path": str(FILE)}],
        "symbols": [{
            "id": 71, "name": str(FILE), "kind": "module", "owner": None,
            "public": False, "mutable": False, "target_module": 3,
            "location": location(0, 0, 1, 1, 1),
        }, {
            "id": 29, "name": "value", "kind": "binding", "owner": 71,
            "public": False, "mutable": False, "target_module": None,
            "location": location(5, 10, 1, 6, 11),
        }],
        "references": [{
            "kind": "read", "target": 29,
            "location": location(32, 37, 2, 13, 18),
        }],
    }


class MarkerTests(unittest.TestCase):
    def test_byte_offsets_and_scalar_columns_disagree_after_non_ascii(self):
        code, marks = annotated("main.srp", 'print("é🌍", [[r:read:outer|x]]);\n')
        self.assertEqual(code, 'print("é🌍", x);\n')
        self.assertEqual(marks[0], (["r", "read", "outer"], "x", Site(
            "main.srp", (16, 17), (1, 13), (1, 14),
        )))

    def test_malformed_marker_does_not_leak_to_release_source(self):
        with self.assertRaisesRegex(ValueError, "unparsed marker"):
            annotated("main.srp", "print([[r:read:outer]]);\n")

    def test_fixture_paths_cannot_escape_or_use_backslashes(self):
        for name in ("../escape.srp", "/absolute.srp", "a/../escape.srp",
                     "a\\escape.srp", "name.txt", "a//name.srp"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                source_path(name)

    def test_shift_changes_spans_but_not_root_module_definition_or_edge_count(self):
        path = FIXTURES / "shadow.json"
        before = read_fixture(path)
        header = "// हिंदी 🌍\n\n"
        after = read_fixture(path, header)
        self.assertEqual(before[:2], after[:2])
        self.assertEqual(len(before[4]), len(after[4]))
        first = Site("main.srp", (0, 0), (1, 1), (1, 1))
        self.assertEqual(before[3][first], after[3][first])
        for left, right in zip(sorted(before[4], key=lambda ref: (ref[0].file, ref[0].span)),
                               sorted(after[4], key=lambda ref: (ref[0].file, ref[0].span)),
                               strict=True):
            self.assertEqual(right[0].span[0] - left[0].span[0], len(header.encode("utf-8")))
            self.assertEqual(right[0].start[0] - left[0].start[0], 2)
            self.assertEqual(right[0].start[1], left[0].start[1])


class ObservationTests(unittest.TestCase):
    def normalized(self, observed, command="references"):
        return lookup_report(observed, command, ROOT, {"main.srp": SOURCE})

    def test_wire_ids_are_resolved_to_sites_not_compared_as_raw_numbers(self):
        original = report()
        changed = deepcopy(original)
        changed["files"][0]["id"] = 11
        for row in (*changed["symbols"], *changed["references"]):
            row["location"]["source"] = 11
        changed["symbols"][0]["target_module"] = 11
        changed["symbols"][1]["id"] = 9
        changed["references"][0]["target"] = 9
        self.assertEqual(self.normalized(original), self.normalized(changed))

    def test_same_source_with_wrong_read_target_is_rejected(self):
        original = report()
        changed = deepcopy(original)
        changed["references"][0]["target"] = 71
        with self.assertRaisesRegex(ValueError, "unexpected"):
            compare(self.normalized(changed)[1], self.normalized(original)[1], "read target")

    def test_symbol_metadata_and_ownership_are_part_of_identity_check(self):
        original = report()
        for field, value in (("owner", None), ("public", True), ("mutable", True)):
            changed = deepcopy(original)
            changed["symbols"][1][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "unexpected"):
                compare(self.normalized(changed)[0].items(), self.normalized(original)[0].items(), field)

    def test_duplicate_edge_is_not_hidden_by_set_conversion(self):
        original = report()
        changed = deepcopy(original)
        changed["references"] *= 2
        edges = self.normalized(changed)[1]
        self.assertEqual(tuple(edges.values()), (2,))
        with self.assertRaisesRegex(ValueError, "unexpected"):
            compare(edges, self.normalized(original)[1], "duplicate edge")

    def test_incorrect_scalar_position_cannot_accompany_correct_bytes(self):
        changed = report()
        changed["references"][0]["location"]["start"]["column"] += 4
        with self.assertRaisesRegex(ValueError, "invalid start scalar position"):
            self.normalized(changed)

    def test_symbols_command_must_not_expose_a_reference_list(self):
        changed = report()
        changed["kind"] = "scarp.symbols"
        with self.assertRaisesRegex(ValueError, "symbols-only"):
            self.normalized(changed, "symbols")
        del changed["references"]
        self.assertEqual(self.normalized(changed, "symbols")[1], Counter())

    def test_report_rejects_duplicate_ids_and_unexpected_files(self):
        changed = report()
        changed["symbols"][1]["id"] = changed["symbols"][0]["id"]
        with self.assertRaisesRegex(ValueError, "duplicate report id"):
            self.normalized(changed)
        changed = report()
        changed["files"][0]["path"] = str(ROOT / "different.srp")
        with self.assertRaisesRegex(ValueError, "files differ"):
            self.normalized(changed)


if __name__ == "__main__":
    unittest.main()
