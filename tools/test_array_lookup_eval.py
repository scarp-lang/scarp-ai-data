import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import check_array_lookup_eval as audit


class ArrayEvaluation(unittest.TestCase):
    def test_catalog_has_success_and_distinct_diagnostics(self):
        cases = audit.load_cases(audit.DATA)
        self.assertEqual(len(cases), 18)
        self.assertEqual({row["expected"]["diagnostic"] for row in cases},
                         {None, "E0008", "E0015", "E0063"})

    def test_duplicate_ids_and_wrong_pin_are_rejected(self):
        for error in ("duplicate", "pin"):
            with self.subTest(error=error), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "cases.json"
                data = json.loads(audit.DATA.read_text(encoding="utf-8"))
                if error == "duplicate":
                    data["cases"][1]["id"] = data["cases"][0]["id"]
                else:
                    data["linux_archive_sha256"] = "0" * 64
                path.write_text(json.dumps(data), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, error):
                    audit.load_cases(path)

    def test_diagnostic_receipt_preserves_stdout_and_rejects_duplicates(self):
        result = subprocess.CompletedProcess([], 1, b"prefix\n",
            b'{"schema_version":1,"severity":"error","code":"E0063"}\n')
        self.assertEqual(audit.observed(result),
            {"exit": 1, "stdout": "prefix\n", "diagnostic": "E0063"})
        result.stderr = b'{"schema_version":1,"severity":"error","code":"E0063","code":"E0008"}'
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            audit.observed(result)

    def test_no_diagnostic_on_success_and_no_stdout_coercion(self):
        result = subprocess.CompletedProcess([], 0, "खाली\n".encode(), b"")
        self.assertEqual(audit.observed(result),
            {"exit": 0, "stdout": "खाली\n", "diagnostic": None})


if __name__ == "__main__":
    unittest.main()
