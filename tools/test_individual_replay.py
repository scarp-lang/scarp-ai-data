"""Synthetic report fixtures for offline checks; no execution attestation."""
import copy
import hashlib
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from replay_individual_reports import (
    BINARY_SHA256, DATA, check_all, expected_output, read, read_report, replay,
)
from individual_properties import chunks, identity
from individual_quality import mutations
from individual_record import case_source, source_sha256
from individual_runtime import PROBES, run_probes
from test_individual_runtime import stand_in


def fixture(first, rows, execute=None):
    def run(source, stand_in):
        return execute(source) if execute is not None else stand_in.copy()

    def task(path, data):
        return {"task": data["id"], "dataset_sha256": hashlib.sha256(path.read_bytes()).hexdigest()}

    def explicit(path, data):
        results = []
        for case in data["cases"]:
            source = case_source(data["reference"], case)
            results.append({"id": case["id"], "source_sha256": source_sha256(source),
                            "expected": case["expected"], "passed": True,
                            "actual": run(source, case["expected"])})
        return {**task(path, data), "results": results}

    shared = {"compiler": first[1]["compiler"], "binary_sha256": BINARY_SHA256,
              "image": "sha256:" + "0" * 64,  # Deliberately synthetic, never a Docker claim.
              "version_output": {"exit_code": 0, "stdout": "scarp 0.0.8-alpha.1\n", "stderr": ""}}
    mutation_rows, properties = [], []
    for path, data in [first, *rows]:
        for name, case, mutant in mutations(path.stem, data):
            wrong = {"exit_code": 0, "stdout": "purposely wrong\n", "stderr": ""}
            source = case_source(mutant, case)
            mutation_rows.append({"task": data["id"], "mutant": name, "case": case["id"],
                                  "source_sha256": source_sha256(source),
                                  "expected": case["expected"], "behaviorally_rejected": True,
                                  "actual": run(source, wrong)})
        changed = [
            {**identity(chunk), "passed": True, "actual": run(chunk["source"], chunk["expected"])}
            for chunk in chunks(path.stem, data, expected_output)
        ]
        properties.append({**task(path, data), "case_count": sum(len(c["case_ids"]) for c in changed),
                           "chunks": changed})
    return {**shared, **explicit(*first)}, {
        **shared, "tasks": [explicit(*row) for row in rows],
        "mutations": mutation_rows, "properties": properties,
        # This test fixture fabricates JSON outcomes, even when execute exercises normal sources.
        "runtime_probes": run_probes(lambda _, source: stand_in(next(p for p in PROBES if p.source == source))),
    }


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.first = DATA, read(DATA)
        cls.rows = check_all()
        cls.single, cls.batch = fixture(cls.first, cls.rows)

    def setUp(self):
        self.lookup, self.rest = copy.deepcopy((self.single, self.batch))

    def verify(self):
        return replay(self.first, self.rows, self.lookup, self.rest)

    def test_complete_reports(self):
        explicit_count = len(self.first[1]["cases"]) + sum(len(d["cases"]) for _, d in self.rows)
        self.assertEqual(self.verify(), (explicit_count, len(self.batch["mutations"]),
                                         sum(item["case_count"] for item in self.batch["properties"])))

    def test_old_batch_report_requires_runtime_evidence_regeneration(self):
        self.rest.pop("runtime_probes")
        with self.assertRaisesRegex(ValueError, "missing atomic runtime probes; regenerate live reports"):
            self.verify()

    def test_missing_case_cannot_be_hidden(self):
        self.rest["tasks"][0]["results"].pop()
        with self.assertRaisesRegex(ValueError, "incomplete"):
            self.verify()

    def test_swapped_case_ids_are_detected(self):
        self.lookup["results"][0:2] = self.lookup["results"][1::-1]
        with self.assertRaisesRegex(ValueError, "case identity"):
            self.verify()

    def test_boolean_exit_code_is_not_a_successful_exit(self):
        self.lookup["results"][0]["actual"]["exit_code"] = False
        with self.assertRaisesRegex(ValueError, "invalid exit code"):
            self.verify()

    def test_run_failure_cannot_be_hidden_behind_pass_flag(self):
        self.lookup["results"][0]["actual"]["stderr"] = "failure"
        with self.assertRaisesRegex(ValueError, "execution mismatch"):
            self.verify()

    def test_lookup_source_is_bound_to_the_exact_utf8_bytes(self):
        data = self.first[1]
        case = data["cases"][0]
        recorded = self.lookup["results"][0]["source_sha256"]
        self.assertEqual(recorded, hashlib.sha256(
            (data["reference"] + "\n" + case["harness"]).encode("utf-8")).hexdigest())
        self.lookup["results"][0]["source_sha256"] = hashlib.sha256(
            (data["reference"] + case["harness"]).encode("utf-8")).hexdigest()
        with self.assertRaisesRegex(ValueError, "case source checksum"):
            self.verify()

    def test_batch_case_from_another_source_is_rejected(self):
        first, next_case = self.rest["tasks"][0]["results"][:2]
        first["source_sha256"] = next_case["source_sha256"]
        with self.assertRaisesRegex(ValueError, "case source checksum"):
            self.verify()

    def test_legacy_case_without_source_hash_requires_rerun(self):
        self.lookup["results"][0].pop("source_sha256")
        with self.assertRaisesRegex(ValueError, "missing source digest; regenerate live reports"):
            self.verify()

    def test_unsigned_change_to_mutant_template_invalidates_old_outcome(self):
        def changed(slug, data):
            # Labels, case arguments, record digests and expected outputs all survive
            # this tools-only edit; only the source used for the mutant is newer.
            for name, case, program in mutations(slug, data):
                yield name, case, program + "\n"
        with patch("replay_individual_reports.mutations", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "mutant source checksum"):
                self.verify()

    def test_mutant_crash_is_not_behavioral_rejection(self):
        self.rest["mutations"][0]["actual"]["exit_code"] = 1
        with self.assertRaisesRegex(ValueError, "not behaviorally rejected"):
            self.verify()

    def test_wrong_property_source_hash_is_detected(self):
        self.rest["properties"][0]["chunks"][0]["source_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "chunk identity"):
            self.verify()

    def test_property_offset_must_be_an_integer(self):
        for invalid in (False, 0.0):
            with self.subTest(invalid=invalid):
                self.rest["properties"][0]["chunks"][0]["offset"] = invalid
                with self.assertRaisesRegex(ValueError, "chunk identity"):
                    self.verify()

    def test_property_expected_exit_must_be_an_integer(self):
        for invalid in (False, 0.0):
            with self.subTest(invalid=invalid):
                self.rest["properties"][0]["chunks"][0]["expected"]["exit_code"] = invalid
                with self.assertRaisesRegex(ValueError, "invalid exit code"):
                    self.verify()

    def test_report_pair_must_share_one_image(self):
        self.rest["image"] = "sha256:" + "1" * 64
        with self.assertRaisesRegex(ValueError, "different container images"):
            self.verify()

    def test_report_pair_must_share_one_version_outcome(self):
        self.rest["version_output"] = {**self.rest["version_output"],
                                       "stdout": "scarp 0.0.8-alpha.1\nextra output"}
        with self.assertRaisesRegex(ValueError, "different version outcomes"):
            self.verify()

    def test_wrong_binary_checksum_is_detected(self):
        self.rest["binary_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "binary checksum"):
            self.verify()

    def test_report_dataset_hash_must_match_checkout(self):
        self.lookup["dataset_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "dataset checksum"):
            self.verify()

    def test_report_json_rejects_duplicates_and_oversize(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "report.json"
            path.write_text('{"same": 1, "same": 2}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
                read_report(path)
            for number in ("NaN", "Infinity", "-Infinity"):
                with self.subTest(number=number):
                    path.write_text('{"number": ' + number + "}", encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "non-standard JSON number"):
                        read_report(path)
            with path.open("wb") as data:
                data.truncate(8 * 1024 * 1024 + 1)
            with self.assertRaisesRegex(ValueError, "report too large"):
                read_report(path)
