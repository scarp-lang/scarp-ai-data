"""Test the separate native report schema and bounded local invocation."""
import copy
import io
import json
import platform
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import check_individual_release_direct as direct
from check_individual_lookup import DATA
from individual_properties import chunks
from individual_quality import mutations
from individual_record import case_source, read_record
from individual_runtime import PROBES
from replay_individual_reports import read_report, replay as replay_container


def successful(stdout):
    return {"exit_code": 0, "stdout": stdout, "stderr": ""}


def fake_outcomes(path, record):
    """Construct narrow replay fixtures; these are never qualification evidence."""
    planned = {direct.SMOKE_SOURCE: direct.SMOKE_EXPECTED}
    for case in record["cases"]:
        planned[case_source(record["reference"], case)] = case["expected"]
    for _, case, mutant in mutations(path.stem, record):
        planned[case_source(mutant, case)] = successful("deliberately wrong\n")
    for chunk in chunks(path.stem, record, direct.expected_output):
        planned[chunk["source"]] = chunk["expected"]
    for probe in PROBES:
        if not probe.code:
            planned[probe.source] = successful(probe.stdout)
            continue
        diagnostic = {
            "schema_version": 1, "position_base": 1, "span_encoding": "utf-8-bytes",
            "column_encoding": "unicode-scalar", "severity": "error", "code": probe.code,
            "primary": {"path": "./input.srp", **probe.diagnostic_span()},
        }
        planned[probe.source] = {"exit_code": 1, "stdout": "", "stderr": json.dumps(diagnostic)}
    return planned


class NativeReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.row = DATA, read_record(DATA)
        path, record = cls.row
        cls.planned = fake_outcomes(path, record)

        def execute(args, source=None):
            if source is None:
                return successful("scarp 0.0.8-alpha.1\n")
            return cls.planned[source]

        with redirect_stdout(io.StringIO()):
            cls.report = direct.collect([cls.row], execute)

    def test_distinct_native_format_roundtrip(self):
        expected = (len(self.row[1]["cases"]), 1,
                    sum(len(plan["case_ids"]) for plan in chunks(DATA.stem, self.row[1], direct.expected_output)),
                    len(PROBES))
        self.assertEqual(direct.replay([self.row], self.report), expected)
        self.assertEqual(self.report["execution"]["kind"], "native-direct")
        self.assertEqual(self.report["execution"]["isolation"], "none")
        self.assertNotIn("image", self.report)
        self.assertNotIn("image", self.report["execution"])
        with self.assertRaisesRegex(ValueError, "unexpected fields"):
            replay_container(self.row, [], self.report, self.report)

    def test_mutation_exit_failure_cannot_pass_as_behavioral_rejection(self):
        report = copy.deepcopy(self.report)
        report["mutations"][0]["actual"]["exit_code"] = 1
        with self.assertRaisesRegex(ValueError, "not behaviorally rejected"):
            direct.replay([self.row], report)

    def test_each_evidence_lane_rejects_tampering(self):
        changes = (
            ("version", lambda r: r["version_output"].update(stdout="scarp 0.0.8-alpha.10")),
            ("smoke digest", lambda r: r["smoke"].update(source_sha256="0" * 64)),
            ("case digest", lambda r: r["tasks"][0]["results"][0].update(source_sha256="0" * 64)),
            ("case argument", lambda r: r["tasks"][0]["results"][0]["actual"].update(exit_code=False)),
            ("mutation digest", lambda r: r["mutations"][0].update(source_sha256="0" * 64)),
            ("property coverage", lambda r: r["properties"][0]["chunks"].pop()),
            ("runtime probes", lambda r: r["runtime_probes"].pop()),
            ("binary digest", lambda r: r.update(binary_sha256="0" * 64)),
            ("require native", lambda r: r["execution"].update(kind="container")),
            ("integer identity", lambda r: r["execution"].update(execution_timeout_seconds=15.0)),
            ("unknown image", lambda r: r.update(image="sha256:" + "0" * 64)),
        )
        for label, edit in changes:
            with self.subTest(label=label), self.assertRaises(ValueError):
                report = copy.deepcopy(self.report)
                edit(report)
                direct.replay([self.row], report)

    def test_atomic_write_and_offline_reader_preserve_first_result(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "native.json"
            direct.write_report(path, self.report)
            self.assertEqual(read_report(path), self.report)
            first = path.read_bytes()
            with self.assertRaises(FileExistsError):
                direct.write_report(path, {"unrelated": "new result"})
            self.assertEqual(path.read_bytes(), first)
            self.assertEqual(list(Path(directory).iterdir()), [path])

    def test_incomplete_output_never_overwrites_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "target"
            target.write_bytes(b"keep")
            path = target.with_name("native.json")
            path.symlink_to(target)
            with self.assertRaises(FileExistsError):
                direct.write_report(path, self.report)
            self.assertTrue(path.is_symlink())
            self.assertEqual(target.read_bytes(), b"keep")

    def test_oversize_and_nonfinite_reports_do_not_create_files(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "native.json"
            with patch.object(direct, "MAX_REPORT_BYTES", 10):
                with self.assertRaisesRegex(ValueError, "report too large"):
                    direct.write_report(path, self.report)
            with self.assertRaises(ValueError):
                direct.write_report(path, {"float": float("nan")})
            self.assertFalse(path.exists())

    def test_change_during_run_invalidates_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / DATA.name
            path.write_bytes(DATA.read_bytes())

            def execute(args, source=None):
                if source is None:
                    return successful("scarp 0.0.8-alpha.1\n")
                if source == direct.SMOKE_SOURCE:
                    path.write_bytes(path.read_bytes() + b" ")
                return self.planned[source]

            with redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(ValueError, "changed during native run"):
                    direct.collect([(path, self.row[1])], execute)

    @unittest.skipUnless(sys.platform == "linux" and platform.machine().lower() in {"x86_64", "amd64"},
                         "native Linux x86-64 only")
    def test_wrong_archive_never_emits_evidence(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(direct, "load_rows", return_value=[self.row]):
            archive = Path(directory) / "wrong.tar.gz"
            archive.write_bytes(b"not the pinned archive")
            path = archive.with_name("report.json")
            with self.assertRaisesRegex(ValueError, "archive hash mismatch"):
                direct.run_release(path, archive)
            self.assertFalse(path.exists())


@unittest.skipUnless(sys.platform == "linux", "native pipe runner uses Linux descriptors")
class NativeProcessTests(unittest.TestCase):
    def call(self, source, **kwargs):
        with tempfile.TemporaryDirectory() as directory:
            return direct.invoke([sys.executable, "-c", source], directory, **kwargs)

    def test_streams_status_and_empty_stdin_are_observed_exactly(self):
        actual = self.call("import os,sys; assert sys.stdin.buffer.read() == b''; "
                           "os.write(1, '日本語'.encode()); os.write(2, b'problem'); sys.exit(7)")
        self.assertEqual(actual, {"exit_code": 7, "stdout": "日本語", "stderr": "problem"})

    def test_each_stream_must_fit_before_decoding(self):
        self.assertEqual(self.call("import os; os.write(1, b'x' * 100)", output_limit=100)["stdout"], "x" * 100)
        for fd, name in ((1, "stdout"), (2, "stderr")):
            with self.subTest(stream=name), self.assertRaisesRegex(ValueError, f"{name} exceeded"):
                self.call(f"import os; os.write({fd}, b'x' * 101)", output_limit=100)
        with self.assertRaises(UnicodeDecodeError):
            self.call("import os; os.write(2, b'\\xff')")

    def test_deadline_applies_even_after_child_closes_both_streams(self):
        start = time.monotonic()
        for source in ("import time; time.sleep(8)", "import os,time; os.close(1); os.close(2); time.sleep(8)"):
            with self.assertRaises(TimeoutError):
                self.call(source, timeout=0.3)
        self.assertLess(time.monotonic() - start, 5)

    def test_native_executor_only_binds_slice_source_and_fixed_command(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(direct, "invoke", return_value={}) as invoke:
            cwd = Path(directory)
            binary = cwd / "scarp"
            run = direct.native_executor(binary, cwd)
            with self.assertRaisesRegex(ValueError, "version invocation only"):
                run(["exec"])
            with self.assertRaisesRegex(ValueError, "unexpected native compiler arguments"):
                run(["exec", "--", "../outside.srp"], "print(42);\n")
            run(direct.EXEC_ARGS, 'print("é");\n')
            self.assertEqual((cwd / "input.srp").read_bytes(), 'print("é");\n'.encode())
            invoke.assert_called_once_with([binary, *direct.EXEC_ARGS[:-1], "./input.srp"], cwd)
            with patch.object(direct, "MAX_SOURCE_BYTES", 3):
                with self.assertRaisesRegex(ValueError, "source exceeded"):
                    run(direct.EXEC_ARGS, "éé")
            self.assertEqual(invoke.call_count, 1)


if __name__ == "__main__":
    unittest.main()
