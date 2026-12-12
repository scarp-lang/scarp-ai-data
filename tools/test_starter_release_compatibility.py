from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import check_starter_release_compatibility as qualify


SILENT = {"exit_code": 0, "stdout": "", "stderr": ""}
RESULT = {"exit_code": 0, "stdout": "ok 42\n", "stderr": ""}
SHA = "c" * 40


def archive_bytes(version="0.0.8-alpha.1", build=None, binary=b"private test bytes",
                  duplicate=False, symlink=False):
    parent = f"scarp-{version}-{qualify.TARGET}"
    data = io.BytesIO()
    if build is None:
        build = (
            f"version={version}\ntarget={qualify.TARGET}\ncommit={SHA}\nworking_tree=clean\n"
        ).encode()
    with tarfile.open(fileobj=data, mode="w:gz") as tar:
        def add(name, content, link=False):
            info = tarfile.TarInfo(parent + "/" + name)
            if link:
                info.type = tarfile.SYMTYPE
                info.linkname = "another-file"
                tar.addfile(info)
            else:
                info.size = len(content)
                tar.addfile(info, io.BytesIO(content))
        add("scarp", binary, symlink)
        if duplicate:
            add("scarp", binary)
        add("BUILD-INFO.txt", build)
        # This path is deliberately outside the official member set.
        add("../ignored-outside-file", b"must never be extracted")
    return data.getvalue(), binary


def release_pin(raw, binary, version=qualify.VERSIONS[0]):
    return {"version": version, "commit": SHA,
            "archive_sha256": qualify.sha256(raw), "binary_sha256": qualify.sha256(binary)}


class StarterCompatibilityTests(unittest.TestCase):
    def test_real_manifest_keeps_two_release_roles_and_historical_scope(self):
        manifest, digest = qualify.load_manifest()
        self.assertEqual(len(digest), 64)
        self.assertEqual(manifest["target"], qualify.TARGET)
        self.assertEqual(manifest["corpus"]["declared_compiler"], qualify.VERSIONS[0])
        cases = qualify.prepare_cases(qualify.ROOT, manifest["corpus"], manifest["releases"][0])
        self.assertEqual(len(cases), 112)
        self.assertEqual(len({task for task, _, _, _ in cases}), 10)
        self.assertEqual(len({(task, label) for task, label, _, _ in cases}), 112)

    def test_duplicate_nested_json_keys_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            qualify.parse_json(b'{"a":{"version":1,"version":2}}')

    def test_report_pins_refuse_absent_or_swapped_compilers(self):
        manifest, _ = qualify.load_manifest()
        manifest["releases"].reverse()
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            p = root / qualify.MANIFEST
            p.parent.mkdir()
            p.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "invalid release pair"):
                qualify.load_manifest(root)
            damaged = deepcopy(manifest)
            damaged["releases"].clear()
            p.write_text(json.dumps(damaged))
            with self.assertRaisesRegex(ValueError, "invalid release pair"):
                qualify.load_manifest(root)

    def test_manifest_cannot_point_outside_pinned_paths_or_use_mirror(self):
        original, _ = qualify.load_manifest()
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            p = root / qualify.MANIFEST
            p.parent.mkdir()
            mutations = (
                (("corpus", "directory"), "../historical"),
                (("corpus", "declared_compiler"), qualify.VERSIONS[1]),
                (("releases", 0, "archive_url"), "https://mirror.invalid/compiler.tar.gz"),
            )
            for keys, changed in mutations:
                manifest = deepcopy(original)
                ptr = manifest
                for key in keys[:-1]:
                    ptr = ptr[key]
                ptr[keys[-1]] = changed
                p.write_text(json.dumps(manifest))
                with self.subTest(keys=keys), self.assertRaises(ValueError):
                    qualify.load_manifest(root)

    def test_exact_record_bytes_matter_and_nearby_candidates_are_not_run(self):
        manifest, _ = qualify.load_manifest()
        corpus = manifest["corpus"]
        compiler = manifest["releases"][0]
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            folder = root / qualify.CORPUS
            shutil.copytree(qualify.ROOT / qualify.CORPUS, folder)
            (folder / "unlisted-new-candidate.json").write_text("never parse or execute this")
            self.assertEqual(len(qualify.prepare_cases(root, corpus, compiler)), 112)
            record = folder / next(iter(corpus["records"]))
            record.write_bytes(record.read_bytes() + b" ")
            with self.assertRaisesRegex(ValueError, "exact record digest mismatch"):
                qualify.prepare_cases(root, corpus, compiler)

    def test_pending_status_cannot_be_recast_even_with_new_record_digest(self):
        manifest, _ = qualify.load_manifest()
        corpus = deepcopy(manifest["corpus"])
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            folder = root / qualify.CORPUS
            shutil.copytree(qualify.ROOT / qualify.CORPUS, folder)
            name = next(iter(corpus["records"]))
            record = folder / name
            row = json.loads(record.read_text())
            row["validation"] = {"status": "passed"}
            record.write_text(json.dumps(row))
            corpus["records"][name]["sha256"] = qualify.sha256(record.read_bytes())
            with self.assertRaisesRegex(ValueError, "historical review status changed"):
                qualify.prepare_cases(root, corpus, manifest["releases"][0])

    def test_missing_static_success_does_not_trigger_execution(self):
        calls = []
        version = qualify.VERSIONS[0]
        verify_failure = {"exit_code": 1, "stdout": "", "stderr": "invalid\n"}

        def run(binary, args, root):
            calls.append(tuple(args))
            if args == ["--version"]:
                return dict(SILENT, stdout=f"scarp {version}\n")
            return verify_failure

        with tempfile.TemporaryDirectory() as d:
            row = qualify.run_release(
                Path("scarp"), {"version": version}, [("test", "case", b"code", RESULT)], Path(d), run
            )[0]
        self.assertEqual(calls, [("--version",), ("verify", "case.srp")])
        self.assertFalse(row["passed"])
        self.assertEqual(row["mismatch"]["execute"], {"fault": "static_verification_failed"})
        self.assertEqual(row["mismatch"]["verify"], verify_failure)

    def test_static_success_does_not_hide_wrong_exit_or_output(self):
        version = qualify.VERSIONS[1]
        for incorrect in (dict(RESULT, exit_code=1), dict(RESULT, stdout="ok 42"),
                          dict(RESULT, stderr="unexpected\n"), {"fault": "timeout"}):
            def run(binary, args, root):
                if args == ["--version"]:
                    return dict(SILENT, stdout=f"scarp {version}\n")
                if args[0] == "verify":
                    return SILENT
                self.assertEqual(args, ["exec", "--max-steps", "100000", "--", "case.srp"])
                self.assertEqual((root / "case.srp").read_bytes(), b"code")
                return incorrect

            with self.subTest(incorrect=incorrect), tempfile.TemporaryDirectory() as d:
                row = qualify.run_release(Path("scarp"), {"version": version},
                                          [("test", "case", b"code", RESULT)], Path(d), run)[0]
                self.assertFalse(row["passed"])
                self.assertEqual(row["mismatch"]["execute"], incorrect)
                self.assertEqual(row["source_sha256"], qualify.sha256(b"code"))

    def test_success_report_keeps_output_digests_instead_of_duplicate_payload(self):
        version = qualify.VERSIONS[1]

        def run(binary, args, root):
            if args[0] == "--version":
                return dict(SILENT, stdout=f"scarp {version}\n")
            return SILENT if args[0] == "verify" else RESULT

        with tempfile.TemporaryDirectory() as d:
            row = qualify.run_release(Path("scarp"), {"version": version},
                                      [("test", "case", b"code", RESULT)], Path(d), run)[0]
        self.assertTrue(row["passed"])
        self.assertNotIn("mismatch", row)
        self.assertEqual(row["execute"], row["expected"])
        self.assertEqual(row["execute"]["stdout_sha256"], qualify.sha256(b"ok 42\n"))

    def test_report_marks_either_release_mismatch_and_does_not_promote_records(self):
        alpha1, alpha2 = qualify.VERSIONS
        manifest, _ = qualify.load_manifest()
        with patch.object(qualify, "prepare_compiler", return_value={"working_tree": "clean"}), \
                patch.object(qualify, "run_release", side_effect=[
                    [{"passed": True}] * 112, [{"passed": True}] * 111 + [{"passed": False}]
                ]) as run:
            report = qualify.compatibility_report(qualify.ROOT, (Path("a1"), Path("a2")))
        self.assertFalse(report["passed"])
        self.assertEqual(report["scope"], qualify.SCOPE)
        self.assertEqual(report["corpus"], manifest["corpus"])
        self.assertEqual([a[0][1]["version"] for a in run.call_args_list], [alpha1, alpha2])
        self.assertEqual([row["passed_count"] for row in report["releases"]], [112, 111])

    def test_all_archive_pins_are_checked_before_any_compiler_runs(self):
        with patch.object(qualify, "prepare_compiler", side_effect=[{}, ValueError("bad alpha.2 pin")]), \
                patch.object(qualify, "run_release") as run:
            with self.assertRaisesRegex(ValueError, "bad alpha.2 pin"):
                qualify.compatibility_report(qualify.ROOT, (Path("a1"), Path("a2")))
        run.assert_not_called()

    def test_reads_only_bounded_regular_named_members(self):
        raw, binary = archive_bytes()
        pin = release_pin(raw, binary)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            arc = root / "input.tar.gz"
            arc.write_bytes(raw)
            dest = root / "scarp"
            result = qualify.prepare_compiler(arc, qualify.TARGET, pin, dest)
            self.assertEqual(dest.read_bytes(), binary)
            self.assertEqual(dest.stat().st_mode & 0o777, 0o700)
            self.assertEqual(result["commit"], SHA)
            self.assertFalse((root / "ignored-outside-file").exists())

    def test_duplicate_regular_or_symlink_compiler_member_is_rejected(self):
        for kwargs in ({"duplicate": True}, {"symlink": True}):
            raw, binary = archive_bytes(**kwargs)
            with self.subTest(kwargs=kwargs), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                arc = root / "input.tar.gz"
                arc.write_bytes(raw)
                dest = root / "scarp"
                with self.assertRaisesRegex(ValueError, "bounded regular"):
                    qualify.prepare_compiler(arc, qualify.TARGET, release_pin(raw, binary), dest)
                self.assertFalse(dest.exists())

    def test_wrong_archive_binary_or_build_identity_rejected(self):
        raw, binary = archive_bytes()
        pin = release_pin(raw, binary)
        wrong = [
            (dict(pin, archive_sha256="0" * 64), "archive checksum mismatch"),
            (dict(pin, binary_sha256="0" * 64), "executable checksum mismatch"),
            (dict(pin, commit="0" * 40), "build identity mismatch"),
        ]
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            arc = root / "input.tar.gz"
            arc.write_bytes(raw)
            dest = root / "scarp"
            for changed, exc in wrong:
                with self.subTest(exc=exc), self.assertRaisesRegex(ValueError, exc):
                    qualify.prepare_compiler(arc, qualify.TARGET, changed, dest)
                self.assertFalse(dest.exists())

    def test_bounds_and_faults_are_explicit(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "one"
            p.write_bytes(b"abc")
            self.assertEqual(qualify.read_bounded(p, 3), b"abc")
            with self.assertRaisesRegex(ValueError, "byte limit"):
                qualify.read_bounded(p, 2)
        with patch.object(qualify.subprocess, "run", side_effect=subprocess.TimeoutExpired("scarp", 10)):
            self.assertEqual(qualify.run_command(Path("scarp"), [], Path(".")), {"fault": "timeout"})
        with patch.object(qualify.subprocess, "run", return_value=subprocess.CompletedProcess(
            ["scarp"], 0, b"\xff", b""
        )):
            self.assertEqual(qualify.run_command(Path("scarp"), [], Path(".")), {"fault": "non_utf8_output"})
        with patch.object(qualify.subprocess, "run", return_value=subprocess.CompletedProcess(
            ["scarp"], 0, b"a" * (qualify.MAX_OUTPUT_BYTES + 1), b""
        )):
            self.assertEqual(qualify.run_command(Path("scarp"), [], Path(".")), {"fault": "output_limit"})

    def test_report_exit_codes_distinguish_mismatch_from_blocked_pins(self):
        arguments = ["--alpha1-archive", "a1", "--alpha2-archive", "a2"]
        for passed, status in ((True, 0), (False, 1)):
            with self.subTest(passed=passed), patch.object(qualify, "compatibility_report", return_value={
                "passed": passed, "scope": qualify.SCOPE
            }), redirect_stdout(io.StringIO()) as out:
                self.assertEqual(qualify.main(arguments), status)
                self.assertEqual(json.loads(out.getvalue())["passed"], passed)
        with patch.object(qualify, "compatibility_report", side_effect=ValueError("no pin")), \
                redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
            self.assertEqual(qualify.main(arguments), 2)
            self.assertEqual(out.getvalue(), "")
            self.assertIn("blocked: no pin", err.getvalue())


if __name__ == "__main__":
    unittest.main()
