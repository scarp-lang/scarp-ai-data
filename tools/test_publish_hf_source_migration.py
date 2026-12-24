import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from publish_hf_card import CARD, PublicationBlocked
from publish_hf_source_migration import BUNDLE, PREFIX, members, prepare, publish
from test_publish_hf_review_snapshot import Hub


class SourceMigrationTests(unittest.TestCase):
    def test_exact_bundle(self):
        files = prepare()
        manifest = json.loads(files[PREFIX + "manifest.json"])
        inputs = json.loads((BUNDLE.parent / "source-migration-inputs.json").read_bytes())
        self.assertEqual([row["number"] for row in manifest["prs"]],
                         [1, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 20, 21, 22])
        self.assertEqual({k: manifest[k] for k in inputs}, inputs)
        self.assertEqual(set(members(files[PREFIX + "main.zip"])),
                         {p.removeprefix(PREFIX + "main/") for p in files
                          if p.startswith(PREFIX + "main/")})
        self.assertIn(PREFIX + "main/LICENSE", files)

    def test_one_commit_preserves_previous_files_and_retry_is_noop(self):
        files = prepare()
        untouched = {"review/open-pr-changes.jsonl": b"previous review", ".gitattributes": b"lfs"}
        card = CARD.read_bytes()
        hub = Hub({"README.md": card.replace(b"The [source migration]", b"The previous [source migration]"),
                   **untouched})
        revision, result = publish(hub, hub.download, dict, card, files)
        self.assertEqual(len(hub.calls), 1)
        self.assertEqual(set(hub.revisions[revision]), {"README.md", *files, *untouched})
        self.assertTrue(all(hub.download(name, revision) == body for name, body in untouched.items()))
        self.assertEqual(publish(hub, hub.download, dict, card, files)[1], "already current")
        self.assertEqual(len(hub.calls), 1)

    def test_existing_unmanaged_migration_file_prevents_writes(self):
        hub = Hub({"README.md": CARD.read_bytes(), PREFIX + "unexpected.txt": b"leave unchanged"})
        with self.assertRaisesRegex(PublicationBlocked, "unexpected previous"):
            publish(hub, hub.download, dict, CARD.read_bytes(), prepare())
        self.assertEqual(hub.calls, [])

    def test_wrong_archive_hash_rejected(self):
        from shutil import copytree
        with tempfile.TemporaryDirectory() as tmp:
            copied = Path(tmp) / "bundle"
            copytree(BUNDLE, copied)
            with (copied / "main.zip").open("ab") as stream:
                stream.write(b"mismatch")
            with self.assertRaisesRegex(PublicationBlocked, "digest mismatch"):
                prepare(copied)

    def test_unsafe_paths_and_credential_shapes_rejected(self):
        with self.subTest("traversal"):
            data = io.BytesIO()
            with zipfile.ZipFile(data, "w") as zf:
                zf.writestr("../private", b"blocked")
            with self.assertRaisesRegex(PublicationBlocked, "unsafe"):
                members(data.getvalue())
        with self.subTest("credential"):
            data = io.BytesIO()
            with zipfile.ZipFile(data, "w") as zf:
                zf.writestr("example", b"hf_" + b"X" * 31)
            with self.assertRaisesRegex(PublicationBlocked, "credential"):
                members(data.getvalue())
