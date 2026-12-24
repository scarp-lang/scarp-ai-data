import json
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from publish_hf_card import CARD, REPO
from publish_hf_review_snapshot import FILES, PREFIX, PublicationBlocked, publish, validate_bundle


BUNDLE = CARD.parent / "review"


class Hub:
    def __init__(self, existing):
        self.parent = "parent"
        self.revisions = {self.parent: dict(existing)}
        self.calls = []

    def repo_info(self, repo_id, **kwargs):
        assert repo_id == REPO
        return SimpleNamespace(sha=self.parent)

    def list_repo_files(self, repo_id, revision, **kwargs):
        assert repo_id == REPO
        return list(self.revisions[revision])

    def download(self, name, revision):
        return self.revisions[revision][name]

    def create_commit(self, **kwargs):
        assert kwargs["repo_id"] == REPO
        assert kwargs["repo_type"] == "dataset"
        assert kwargs["revision"] == "main"
        assert kwargs["parent_commit"] == self.parent
        self.calls.append(kwargs)
        content = self.revisions[self.parent].copy()
        content.update({x["path_in_repo"]: x["path_or_fileobj"] for x in kwargs["operations"]})
        self.parent = "new"
        self.revisions[self.parent] = content
        return SimpleNamespace(oid=self.parent)


class ReviewSnapshotTests(unittest.TestCase):
    def test_bundle_has_expected_exact_sources_and_does_not_export_records(self):
        files = validate_bundle(BUNDLE)
        data = json.loads(files[PREFIX + "manifest.json"])
        self.assertEqual(len(data["views"]) - 1, data["counts"]["open_prs"])
        self.assertGreater(data["counts"]["changes"], 100)
        self.assertTrue(all(x["distribution"] == "metadata_only"
                            for x in map(json.loads, files[PREFIX + "candidate-index.jsonl"].splitlines())))

    def test_publishes_all_changes_and_card_in_one_guarded_commit(self):
        auth = b"---\nlicense: apache-2.0\n---\n"
        original = auth + b"<!-- scarp-ai-data:managed-card-v1 -->\nprevious text\n"
        hub = Hub({"README.md": original, ".gitattributes": b"approved unchanged"})
        files = validate_bundle(BUNDLE)
        result = publish(hub, hub.download, dict, CARD.read_bytes(), files)
        self.assertEqual(result[0], "new")
        self.assertEqual(len(hub.calls), 1)
        self.assertEqual({x["path_in_repo"] for x in hub.calls[0]["operations"]},
                         {"README.md", PREFIX + "manifest.json", *(PREFIX + f for f in FILES)})
        self.assertTrue(hub.download("README.md", "new").startswith(auth))
        self.assertEqual(hub.download(".gitattributes", "new"), b"approved unchanged")
        self.assertEqual(publish(hub, hub.download, dict, CARD.read_bytes(), files)[1],
                         "already current")
        self.assertEqual(len(hub.calls), 1)

    def test_unmanaged_hub_review_namespace_never_writes(self):
        hub = Hub({"README.md": CARD.read_bytes(), PREFIX + "alien": b"do not touch"})
        with self.assertRaises(PublicationBlocked):
            publish(hub, hub.download, dict, CARD.read_bytes(), validate_bundle(BUNDLE))
        self.assertEqual(hub.calls, [])

    def test_file_changed_after_manifest_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            copy = Path(temp) / "review"
            shutil.copytree(BUNDLE, copy)
            with (copy / FILES[0]).open("ab") as stream:
                stream.write(b"{}")
            with self.assertRaisesRegex(PublicationBlocked, "digest"):
                validate_bundle(copy)
