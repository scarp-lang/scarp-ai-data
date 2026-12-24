"""Review boundary regressions independent of the actual pinned compiler replay."""
from __future__ import annotations

import copy
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from behavior_pack.delta import compare_evidence, evidence_view
from behavior_pack.overlap import GRAM, review_overlap, shape
from behavior_pack.projection import project_review, validate_receipt, verify_review_bundle
from behavior_pack.replay import (
    REPLAY_KIND, ProcessReply, ReplayError, _check_reply, _offset_to_position, invoke,
    normalized_json, owned_scratch, test_env,
)
from behavior_pack.spec import PackError, decode_json, digest, load_pack, regular_or_directory, safe_name
from check_behavior_pack import parse_cli, write_receipt, write_review_bundle

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "datasets" / "behavior" / "0.0.8-alpha.6"
PACK = load_pack(DATA)
SCRATCH = Path(os.environ.get("SCARP_BEHAVIOR_TEST_SCRATCH", tempfile.gettempdir())).resolve()


def replace_case_metadata(root: Path, identity: str, change) -> None:
    file = root / "cases" / identity / "case.json"
    value = json.loads(file.read_bytes())
    change(value)
    file.write_bytes(normalized_json(value))


def toy_receipt(pack=PACK) -> dict:
    """Synthetic structurally valid receipt. It never pretends to run Scarp."""
    checked = []
    for case in pack.cases:
        stdout = case.expected if case.expected is not None else b""
        error = case.expected_stderr or b""
        problem = None
        if case.operation == "static-diagnostic":
            assert case.diagnostic is not None
            lines = case.source.splitlines(keepends=True)
            offset = sum(len(line) for line in lines[:case.diagnostic.line - 1])
            end_offset = offset + 1
            error = b'{"toy":"not a real compiler output"}'
            problem = {
                "code": case.diagnostic.code,
                "severity": "error",
                "file": "case.srp",
                "start": list(_offset_to_position(case.source, offset)),
                "end": list(_offset_to_position(case.source, end_offset)),
                "span": [offset, end_offset],
                "message_sha256": digest(b"toy test only"),
            }
        command = ["verify", "--diagnostic-format=json", "case.srp"]
        if case.operation in {"execute", "execute-streams"}:
            command = ["exec", *(["--input-file", "case.stdin"] if case.stdin is not None else []), "case.srp"]
        checked.append({
            "id": case.id,
            "family": case.family,
            "operation": case.operation,
            "status": "verified_exact",
            "exit_code": 1 if problem else 0,
            "version": pack.pin.version,
            "argv": command,
            "source_sha256": case.source_hash,
            "metadata_sha256": case.metadata_hash,
            "expected_sha256": case.fixture_hash,
            "expected_stderr_sha256": case.stderr_fixture_hash,
            "stdin_sha256": case.stdin_hash,
            "stdout_sha256": digest(stdout),
            "stderr_sha256": digest(error),
            "stdout_bytes": len(stdout),
            "stderr_bytes": len(error),
            "diagnostic": problem,
        })
    return {
        "schema": REPLAY_KIND,
        "pack_id": pack.id,
        "compiler": pack.pin.version,
        "compiler_commit": pack.pin.commit,
        "compiler_executable_sha256": pack.pin.executable_sha256,
        "pack_manifest_sha256": pack.manifest_hash,
        "scope": "complete-pack",
        "status": "verified_exact",
        "verified": len(checked),
        "requested": len(checked),
        "rows": checked,
        "failures": [],
        "data_license_review": "pending",
        "train_export_authorized": False,
        "distribution_authorized": False,
        "public_regression_is_not_blind": True,
    }


class SourceReviewTests(unittest.TestCase):
    def test_repository_layout_and_partitions_are_exact(self) -> None:
        observed = PACK.summary()
        self.assertEqual(sum(row["cases"] for row in observed["splits"].values()), len(PACK.cases))
        self.assertFalse(observed["train_export_authorized"])
        self.assertTrue(observed["public_regression_is_not_blind"])
        names = {family.id for family in PACK.families}
        self.assertEqual({case.family for case in PACK.cases}, names)
        self.assertEqual(list(observed["splits"]), ["development", "public-regression"])

    def test_duplicate_json_fields_and_nonfinite_numbers_fail(self) -> None:
        for raw in (b'{"mode":1,"mode":2}', b'{"score": NaN}', b'{"score": Infinity}'):
            with self.subTest(data=raw):
                with self.assertRaises(PackError):
                    decode_json(raw, "toy")

    def test_case_slug_never_points_to_path_or_reserved_device(self) -> None:
        for name in (".", "..", "x/other", "x\\other", "aux", "NUL", "case--double", "case\u202e"):
            with self.subTest(name=name):
                with self.assertRaises(PackError):
                    safe_name(name)

    def test_exact_source_mutation_breaks_provenance(self) -> None:
        with owned_scratch(SCRATCH) as temp:
            copy_root = Path(shutil.copytree(DATA, temp / "pack"))
            case = PACK.cases[0]
            (copy_root / "cases" / case.id / "source.srp").write_bytes(case.source + b"\n")
            with self.assertRaisesRegex(PackError, "declared SHA-256"):
                load_pack(copy_root)

    def test_nonordinary_pack_file_fails_before_decoding(self) -> None:
        with owned_scratch(SCRATCH) as temp:
            target = temp / "directory-not-file"
            target.mkdir()
            with self.assertRaisesRegex(PackError, "filesystem member type"):
                regular_or_directory(target)

    def test_counterparts_cannot_cross_family_or_partition(self) -> None:
        paired = next(row for row in PACK.cases if row.counterpart is not None)
        other_family = next(row.id for row in PACK.families if row.id != paired.family)
        with owned_scratch(SCRATCH) as temp:
            copy_root = Path(shutil.copytree(DATA, temp / "pack"))
            replace_case_metadata(copy_root, paired.id, lambda row: row.update(family=other_family))
            with self.assertRaisesRegex(PackError, "counterpart cannot cross"):
                load_pack(copy_root)

    def test_new_unlisted_case_and_unknown_material_are_rejected(self) -> None:
        with owned_scratch(SCRATCH) as temp:
            copy_root = Path(shutil.copytree(DATA, temp / "pack"))
            (copy_root / "cases" / "stray-case").mkdir()
            with self.assertRaisesRegex(PackError, "unexpected member layout"):
                load_pack(copy_root)

    def test_case_cannot_declare_stable_or_import_external_source(self) -> None:
        with owned_scratch(SCRATCH) as temp:
            copy_root = Path(shutil.copytree(DATA, temp / "pack"))
            identity = PACK.cases[0].id
            replace_case_metadata(copy_root, identity, lambda row: row.update(review="ready"))
            with self.assertRaisesRegex(PackError, "pending licensing review"):
                load_pack(copy_root)
            path = copy_root / "cases" / identity / "source.srp"
            changed = b'import "../outside.srp";\n' + PACK.cases[0].source
            path.write_bytes(changed)
            replace_case_metadata(copy_root, identity, lambda row: (
                row.update(review="pending_data_license_review"),
                row["files"].update({"source.srp": digest(changed)}),
            ))
            with self.assertRaisesRegex(PackError, "standalone source"):
                load_pack(copy_root)


class ReplayBoundaryTests(unittest.TestCase):
    def test_fixture_environment_does_not_inherit_caller_token(self) -> None:
        with owned_scratch(SCRATCH) as temp:
            with patch.dict(os.environ, {"SCARP_TEST_SECRET_FIXTURE": "do-not-propagate"}):
                self.assertNotIn("SCARP_TEST_SECRET_FIXTURE", test_env(temp))
                result = invoke(Path(sys.executable).resolve(), (
                    "-I", "-B", "-c",
                    "import os;print('SCARP_TEST_SECRET_FIXTURE' in os.environ)",
                ), temp)
            self.assertEqual(result.exit_code, 0)
            self.assertEqual(result.stdout.strip(), b"False")

    def test_output_cap_for_actual_controlled_subprocess(self) -> None:
        with owned_scratch(SCRATCH) as temp:
            with self.assertRaisesRegex(ReplayError, "bounded output capture"):
                invoke(Path(sys.executable).resolve(), (
                    "-I", "-B", "-c", "import sys;sys.stdout.buffer.write(b'x'*90000)",
                ), temp)

    def test_verifier_requires_empty_success_output_and_exact_runtime_bytes(self) -> None:
        static = next(case for case in PACK.cases if case.operation == "static-pass")
        execute = next(case for case in PACK.cases if case.operation == "execute")
        with self.assertRaisesRegex(ReplayError, "stdout differs"):
            _check_reply(ProcessReply(("verify",), 0, b"improper runtime output", b""), static, SCRATCH)
        with self.assertRaisesRegex(ReplayError, "stdout differs"):
            _check_reply(ProcessReply(("exec",), 0, (execute.expected or b"") + b" ", b""), execute, SCRATCH)

    def test_offsets_are_unicode_scalar_positions_not_utf8_byte_counts(self) -> None:
        text = "Aé🚲\nZ".encode()
        self.assertEqual(_offset_to_position(text, 1), (1, 2))
        self.assertEqual(_offset_to_position(text, 3), (1, 3))
        self.assertEqual(_offset_to_position(text, 8), (2, 1))
        with self.assertRaisesRegex(ReplayError, "splits a UTF-8 code point"):
            _offset_to_position(text, 2)

    def test_receipt_and_review_outputs_cannot_overwrite_or_use_tracked_path(self) -> None:
        with owned_scratch(SCRATCH) as temp:
            pointer = temp / "behavior-test.json"
            write_receipt(pointer, {"valid": True})
            with self.assertRaises(FileExistsError):
                write_receipt(pointer, {"valid": False})
            self.assertEqual(json.loads(pointer.read_bytes()), {"valid": True})
            with self.assertRaisesRegex(PackError, "outside the repository"):
                write_receipt(ROOT / "behavior-test.json", {"should_not_write": True})
            directory = temp / "behavior-review-control"
            write_review_bundle(directory, b'{"toy":true}\n', b'{"format":1}\n')
            self.assertEqual({file.name for file in directory.iterdir()}, {"manifest.json", "review-prompts.jsonl"})
            with self.assertRaises(FileExistsError):
                write_review_bundle(directory, b"x", b"y")

    def test_parse_does_not_offer_publishing_or_train_export(self) -> None:
        selected = parse_cli(["project-review", "--receipt", str(SCRATCH / "behavior-source.json"),
                              "--split", "public-regression", "--destination", str(SCRATCH / "behavior-review-test")])
        self.assertEqual(selected.mode, "project-review")
        self.assertEqual(selected.split, "public-regression")


class ProjectionReviewTests(unittest.TestCase):
    def test_toy_complete_receipt_separates_prompt_records_and_expectation(self) -> None:
        proof = validate_receipt(PACK, normalized_json(toy_receipt()))
        self.assertTrue(proof.whole_pack)
        development = project_review(PACK, proof, "development")
        public = project_review(PACK, proof, "public-regression")
        dev_rows = [json.loads(line) for line in development.payload.splitlines()]
        public_rows = [json.loads(line) for line in public.payload.splitlines()]
        self.assertFalse({row["family"] for row in dev_rows} & {row["family"] for row in public_rows})
        self.assertTrue(all("expected_stdout" not in row and "diagnostic" not in row for row in public_rows))
        self.assertFalse(json.loads(public.index)["train_export_authorized"])
        self.assertFalse(json.loads(development.index)["blind_eval"])
        self.assertEqual(json.loads(development.index)["prompt_jsonl_sha256"], digest(development.payload))
        self.assertEqual(project_review(PACK, proof, "development").payload, development.payload)

    def test_subset_receipt_is_valid_only_as_selected_scope_and_cannot_project(self) -> None:
        small = toy_receipt()
        small["scope"] = "selected-only"
        small["rows"] = small["rows"][:1]
        small["verified"] = small["requested"] = 1
        proof = validate_receipt(PACK, normalized_json(small))
        self.assertFalse(proof.whole_pack)
        with self.assertRaisesRegex(PackError, "complete-pack"):
            project_review(PACK, proof, "development")
        small["scope"] = "complete-pack"
        with self.assertRaisesRegex(PackError, "completeness"):
            validate_receipt(PACK, normalized_json(small))

    def test_toy_report_pin_row_argv_and_export_flags_are_verified(self) -> None:
        for change, expected in [
            (lambda r: r.update(compiler_executable_sha256="0" * 64), "compiler_executable"),
            (lambda r: r.update(train_export_authorized=True), "review boundaries"),
            (lambda r: r["rows"][0].update(argv=["exec", "--interactive", "outside.srp"]), "argv"),
            (lambda r: r["rows"][0].update(source_sha256="1" * 64), "source_sha256"),
            (lambda r: r["rows"][0].update(stdout_sha256="3" * 64), "observed output"),
        ]:
            with self.subTest(expected=expected):
                v = copy.deepcopy(toy_receipt())
                change(v)
                with self.assertRaisesRegex(PackError, expected):
                    validate_receipt(PACK, normalized_json(v))

    def test_review_bundle_verifier_rejects_consistent_but_unauthorized_rewrites(self) -> None:
        original = validate_receipt(PACK, normalized_json(toy_receipt()))
        projected = project_review(PACK, original, "development")
        with owned_scratch(SCRATCH) as temp:
            path = temp / "behavior-review-portable"
            write_review_bundle(path, projected.payload, projected.index)
            checked = verify_review_bundle(PACK, original, "development", path)
            self.assertEqual(checked["status"], "exact_local_match")
            modified = projected.payload + b"{}\n"
            (path / "review-prompts.jsonl").write_bytes(modified)
            with self.assertRaisesRegex(PackError, "local manifest pin"):
                verify_review_bundle(PACK, original, "development", path)
            manifest = json.loads(projected.index)
            manifest["prompt_jsonl_sha256"] = digest(modified)
            (path / "manifest.json").write_bytes(normalized_json(manifest))
            with self.assertRaisesRegex(PackError, "exact reproduced"):
                verify_review_bundle(PACK, original, "development", path)

    def test_same_complete_receipt_is_classified_as_same_occurrence_not_a_training_claim(self) -> None:
        raw = normalized_json(toy_receipt())
        identical = evidence_view(PACK, raw)
        delta = compare_evidence(identical, exact_after := evidence_view(PACK, raw))
        self.assertEqual(delta["counts"]["unchanged"], len(PACK.cases))
        self.assertEqual(delta["compiler_fields_changed"], [])
        self.assertFalse(delta["training_ready"])
        self.assertEqual(delta["after_receipt_sha256"], exact_after.receipt.receipt_hash)

    def test_stderr_receipt_must_match_the_independent_expected_bytes(self) -> None:
        case = next(row for row in PACK.cases if row.operation == "execute-streams")
        authored = toy_receipt()
        observation = next(row for row in authored["rows"] if row["id"] == case.id)
        self.assertGreater(observation["stderr_bytes"], 0)
        self.assertEqual(observation["stderr_sha256"], case.stderr_fixture_hash)
        validate_receipt(PACK, normalized_json(authored))
        observation["stderr_sha256"] = digest(b"merged output is not a separate stream")
        with self.assertRaisesRegex(PackError, "observed standard error"):
            validate_receipt(PACK, normalized_json(authored))

    def test_stdout_cannot_absorb_an_expected_stderr_fixture(self) -> None:
        case = next(row for row in PACK.cases if row.operation == "execute-streams" and row.expected)
        stdout, stderr = case.expected or b"", case.expected_stderr or b""
        self.assertIsNone(_check_reply(ProcessReply(("exec",), 0, stdout, stderr), case, SCRATCH))
        with self.assertRaisesRegex(ReplayError, "stdout differs"):
            _check_reply(ProcessReply(("exec",), 0, stdout + stderr, b""), case, SCRATCH)
        with self.assertRaisesRegex(ReplayError, "stderr differs"):
            _check_reply(ProcessReply(("exec",), 0, stdout, b""), case, SCRATCH)

    def test_semantic_overlap_is_not_claimed_from_the_syntax_hint(self) -> None:
        one = shape(b'bind count = 42;\nprint("control");\n')
        two = shape(b'bind other = 5;\nprint("different"); // omitted comment\n')
        self.assertEqual(one.tokens, two.tokens)
        self.assertEqual(len(next(iter(one.grams))), GRAM)
        saw = review_overlap(PACK)
        self.assertFalse(saw["blind_eval"])
        self.assertFalse(saw["train_export_authorized"])
        self.assertIn("heuristic", saw["status"])


if __name__ == "__main__":
    unittest.main()
