"""Archive extraction and fixture tests; synthetic artifacts never go to Docker."""
import hashlib
import io
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import individual_compiler as loader

PAYLOAD = b"scarp fixture, not executable\n"
MEMBER = loader.ARCHIVE_ROOT + "/scarp"
PIN = dict(version=loader.VERSION, commit=loader.COMMIT,
           archive_url=loader.ARCHIVE_URL, archive_sha256=loader.ARCHIVE_SHA256)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def make_archive(path, entries):
    with tarfile.open(path, "w:gz") as tar:
        for name, value in entries:
            info = tarfile.TarInfo(name)
            if value is None:
                info.type = tarfile.SYMTYPE
                info.linkname = "elsewhere"
                tar.addfile(info)
            else:
                info.size = len(value)
                tar.addfile(info, io.BytesIO(value))


class CompilerArchiveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.input = self.root / "fixture.tgz"
        self.output = self.root / "scarp"
        self.pin = PIN.copy()

    def test_pin_is_checked_before_fetching_or_opening(self):
        with patch.object(loader.urllib.request, "urlopen") as request:
            for key in PIN:
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, f"wrong compiler {key}"):
                    loader.prepare_compiler(self.root, {**self.pin, key: "bad"})
            request.assert_not_called()

    def test_local_archive_never_downloads_and_checks_executable(self):
        outside = self.root.name + "-escaped"
        make_archive(self.input, [("../" + outside, b"data"), (MEMBER, PAYLOAD)])
        archive_digest = sha(self.input.read_bytes())
        self.pin["archive_sha256"] = archive_digest
        with (patch.object(loader, "ARCHIVE_SHA256", archive_digest),
              patch.object(loader, "BINARY_SHA256", sha(PAYLOAD)),
              patch.object(loader.urllib.request, "urlopen") as request):
            self.assertEqual(loader.prepare_compiler(self.root, self.pin, self.input), self.output)
            request.assert_not_called()
        self.assertEqual(self.output.read_bytes(), PAYLOAD)
        self.assertFalse((self.root.parent / outside).exists())

    def test_download_without_local_archive_uses_only_pinned_url(self):
        make_archive(self.input, [(MEMBER, PAYLOAD)])
        content = self.input.read_bytes()
        archive_digest = sha(content)
        self.pin["archive_sha256"] = archive_digest
        with (patch.object(loader, "ARCHIVE_SHA256", archive_digest),
              patch.object(loader, "BINARY_SHA256", sha(PAYLOAD)),
              patch.object(loader.urllib.request, "urlopen", return_value=io.BytesIO(content)) as request):
            self.assertEqual(loader.prepare_compiler(self.root, self.pin), self.output)
            request.assert_called_once_with(loader.ARCHIVE_URL, timeout=30)

    def test_invalid_local_archive_rejected_before_tar_parsing(self):
        self.input.write_bytes(b"corrupted archive")
        with patch.object(loader.tarfile, "open") as read:
            with self.assertRaisesRegex(ValueError, "archive hash mismatch"):
                loader.prepare_compiler(self.root, self.pin, self.input)
            read.assert_not_called()
        self.assertFalse((self.root / "scarp.tar.gz").exists())
        self.assertFalse(self.output.exists())

    def test_executor_artifact_must_be_unique_regular_member_at_expected_path(self):
        for entries in (
            [("surprising/path/scarp", PAYLOAD)],
            [(MEMBER, None)],
            [(MEMBER, PAYLOAD), (MEMBER, None)],
            [(MEMBER, PAYLOAD), (MEMBER, PAYLOAD)],
        ):
            with self.subTest(entries=entries):
                make_archive(self.input, entries)
                with self.assertRaisesRegex(ValueError, "executable inventory"):
                    loader.extract_binary(self.input, self.output)
                self.assertFalse(self.output.exists())

    def test_wrong_executable_digest_leaves_no_output(self):
        make_archive(self.input, [(MEMBER, PAYLOAD)])
        with self.assertRaisesRegex(ValueError, "executable hash mismatch"):
            loader.extract_binary(self.input, self.output)
        self.assertFalse(self.output.exists())

    def test_byte_limit_and_truncation_rejected_before_chmod(self):
        for data, size, limit, error in (
            (PAYLOAD, None, 4, "sample too large"),
            (PAYLOAD, len(PAYLOAD) + 1, 100, "sample size mismatch"),
            (b"", None, 100, "sample size mismatch"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                loader.copy_verified(io.BytesIO(data), self.output, sha(data), "sample", size, limit)
            self.assertFalse(self.output.exists())

    def test_both_commands_require_live_with_local_archive(self):
        for name in ("check_individual_lookup.py", "check_individual_batch.py"):
            with self.subTest(name=name):
                script = Path(__file__).with_name(name)
                p = subprocess.run([sys.executable, script, "--archive", self.input],
                                   capture_output=True, text=True, timeout=10)
                self.assertEqual(p.returncode, 2)
                self.assertIn("--archive requires --live", p.stderr)


if __name__ == "__main__":
    unittest.main()
