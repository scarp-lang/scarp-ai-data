"""Strict candidate and report JSON boundary tests."""
import json
import tempfile
import unittest
from pathlib import Path

from check_individual_lookup import DATA
from individual_record import read_record
from replay_individual_reports import read_report


class IndividualJsonInputTests(unittest.TestCase):
    def report(self, raw):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "report.json")
            path.write_bytes(raw)
            return read_report(path)

    def record(self, raw):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, DATA.name)
            path.write_bytes(raw)
            return read_record(path)

    def test_report_rejects_non_finite_decimal_exponents_even_in_nested_objects(self):
        for literal in (b"1e400", b"-1E+400", b"1.7976931348623159e308"):
            with self.subTest(literal=literal):
                with self.assertRaisesRegex(ValueError, "non-finite JSON number"):
                    self.report(b'{"items":[{"metric":' + literal + b'}]}')

    def test_report_accepts_finite_large_numbers_and_combined_surrogate_pairs(self):
        value = self.report(b'{"\\ud83d\\ude80":{"label":"\\ud83d\\ude80","value":1.7e308}}')
        self.assertEqual(value, {"🚀": {"label": "🚀", "value": 1.7e308}})

    def test_report_rejects_isolated_surrogate_in_a_key_or_value(self):
        for raw in (b'{"head":["\\ud800"]}', b'{"head":{"\\udfff":0}}'):
            with self.subTest(raw=raw):
                with self.assertRaisesRegex(ValueError, "unpaired Unicode surrogate"):
                    self.report(raw)

    def test_record_labels_invalid_source_unicode_with_filename(self):
        sample = json.loads(DATA.read_text(encoding="utf-8"))
        sample["reference"] += "\ud800"
        with self.assertRaisesRegex(
            ValueError, r"safe-list-index\.json: unpaired Unicode surrogate"
        ):
            self.record(json.dumps(sample).encode("utf-8"))

    def test_record_rejects_nonfinite_metadata_nested_in_arguments(self):
        sample = json.loads(DATA.read_text(encoding="utf-8"))
        sample["cases"][0]["arguments"]["extra"] = ["OVERFLOW_MARKER"]
        raw = json.dumps(sample).encode("utf-8").replace(b'"OVERFLOW_MARKER"', b'1e400')
        with self.assertRaisesRegex(
            ValueError, r"safe-list-index\.json: non-finite JSON number"
        ):
            self.record(raw)

    def test_strict_decoder_preserves_duplicate_and_nonstandard_number_checks(self):
        for raw, error in (
            (b'{"a":0,"\\u0061":1}', "duplicate JSON key"),
            (b'{"metric":NaN}', "non-standard JSON number"),
            (b'{"metric":Infinity}', "non-standard JSON number"),
        ):
            with self.subTest(raw=raw):
                with self.assertRaisesRegex(ValueError, error):
                    self.report(raw)
