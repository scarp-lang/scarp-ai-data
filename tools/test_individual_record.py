"""Tests for exact candidate layout and malformed task records."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from check_individual_batch import DATA_DIR, TASKS, check_all
from check_individual_lookup import DATA
from individual_record import RECORD_BYTES, check_inventory, read_record


class IndividualRecordTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = read_record(DATA)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "safe-list-index.json"

    def test_actual_inventory_and_all_registered_records(self):
        check_inventory(DATA_DIR, {"safe-list-index", *TASKS})
        self.assertEqual(len(check_all()), len(TASKS))

    def test_unregistered_and_missing_records_are_named(self):
        self.path.write_text("{}", encoding="utf-8")
        wrong = self.root / "unregistered.json"
        wrong.write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "missing tasks .*required.json.*unregistered tasks .*unregistered.json"):
            check_inventory(self.root, ["safe-list-index", "required"])

    def test_batch_gate_rejects_extra_task_even_before_reading_existing_records(self):
        self.path.write_text("{}", encoding="utf-8")
        (self.root / "unexpected.json").write_text("{}", encoding="utf-8")
        with patch("check_individual_batch.DATA_DIR", self.root):
            with self.assertRaisesRegex(ValueError, "unregistered tasks .*unexpected.json"):
                check_all()

    def test_inventory_rejects_sidecar_wrong_case_and_subdirectory(self):
        self.path.write_text("{}", encoding="utf-8")
        for name, kind in (("Safe-List-Index.json", "file"), ("ignored.md", "file"), ("docs.json", "directory")):
            with self.subTest(name=name):
                wrong = self.root / name
                if kind == "file":
                    wrong.write_text("{}", encoding="utf-8")
                else:
                    wrong.mkdir()
                with self.assertRaisesRegex(ValueError, "unexpected entry"):
                    check_inventory(self.root, ["safe-list-index"])
                wrong.unlink() if kind == "file" else wrong.rmdir()

    def test_file_symlink_is_not_a_registered_candidate(self):
        try:
            self.path.symlink_to(DATA)
        except (NotImplementedError, OSError):
            self.skipTest("symlinks not supported in this test environment")
        with self.assertRaisesRegex(ValueError, "regular task file"):
            read_record(self.path)
        with self.assertRaisesRegex(ValueError, "unexpected entry"):
            check_inventory(self.root, ["safe-list-index"])

    def test_parser_rejects_duplicate_key_invalid_utf8_and_nonstandard_numbers(self):
        for raw, reason in (
            (b'{"cases":[{"id":"a","id":"b"}]}', "duplicate JSON key"),
            (b'{"a":"\xff"}', "invalid start byte"),
            (b'{"a": NaN}', "non-standard JSON number: NaN"),
            (b'{"a": -Infinity}', "non-standard JSON number: -Infinity"),
        ):
            with self.subTest(reason=reason):
                self.path.write_bytes(raw)
                with self.assertRaisesRegex(ValueError, reason):
                    read_record(self.path)

    def test_parser_discards_oversize_record_before_json_decode(self):
        with self.path.open("wb") as file:
            file.truncate(RECORD_BYTES + 1)
        with self.assertRaisesRegex(ValueError, "exceeds byte limit"):
            read_record(self.path)

    def test_provenance_citations_bind_the_repository_commit_and_path(self):
        origin = self.record["provenance"]["syntax_references"][0]
        for bad in (
            origin.replace("github.com", "example.org"),
            origin.replace("/scarp-lang/scarp/", "/other/scarp/"),
            origin.replace("/blob/", "/tree/"),
            origin.replace("/tests/", "/../tests/"),
            origin.replace("/tests/", "/%2e%2e/tests/"),
            origin.replace("/tests/", "//tests/"),
            origin.replace("/tests/", "/bad space/"),
            origin.replace("/tests/", "/tests/../"),
            origin.replace(self.record["compiler"]["commit"], "main") + "?pin=" + self.record["compiler"]["commit"],
            origin + "#L12-L9",
            origin + "#L00",
            origin + "#L1-L1000000000",
            origin + "#other",
            origin + "?download=1",
        ):
            with self.subTest(bad=bad):
                changed = copy.deepcopy(self.record)
                changed["provenance"]["syntax_references"] = [bad]
                self.path.write_text(json.dumps(changed), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "release-pinned GitHub source"):
                    read_record(self.path)

    def test_release_pinned_citations_accept_optional_ordered_line_spans(self):
        origin = self.record["provenance"]["syntax_references"][0]
        changed = copy.deepcopy(self.record)
        changed["provenance"]["syntax_references"] = [origin, origin + "#L5", origin + "#L5-L30"]
        self.path.write_text(json.dumps(changed), encoding="utf-8")
        self.assertEqual(read_record(self.path), changed)

    def test_shape_lint_rejects_metadata_or_case_drift(self):
        for edit, reason in (
            (lambda d: d.pop("explanation"), "missing .*explanation"),
            (lambda d: d.update(private_notes="unreviewed"), "unexpected .*private_notes"),
            (lambda d: d.update(title=" "), "title: expected bounded non-empty text"),
            (lambda d: d["compiler"].update(version_hint="current"), "unexpected .*version_hint"),
            (lambda d: d.update(difficulty="expert"), "unknown difficulty"),
            (lambda d: d["provenance"].update(syntax_references=[]), "missing or excessive syntax references"),
            (lambda d: d["provenance"].update(syntax_references=d["provenance"]["syntax_references"] * 2), "duplicate syntax references"),
            (lambda d: d["validation"].update(preview_approved=True), "unexpected .*preview_approved"),
            (lambda d: d["cases"][1].update(id=d["cases"][0]["id"]), "duplicate case identity"),
            (lambda d: d["cases"][0].update(arguments=[]), "expected argument object"),
            (lambda d: d["cases"][0]["expected"].update(exit_code=False), "invalid exit code type"),
        ):
            with self.subTest(reason=reason):
                changed = copy.deepcopy(self.record)
                edit(changed)
                self.path.write_text(json.dumps(changed, ensure_ascii=False), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, reason):
                    read_record(self.path)


if __name__ == "__main__":
    unittest.main()
