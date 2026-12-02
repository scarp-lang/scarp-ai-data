"""Network-free checks for the single-file publishing safety contract."""
import unittest
from types import SimpleNamespace
from publish_hf_card import CARD, REPO, publish, validate_card


class FakeHub:
    def __init__(self, existing=None):
        self.existing = existing
        self.uploads = []
        self.contents = {"old": existing}
    def repo_info(self, repo, **kw):
        assert repo == REPO
        assert kw == {"repo_type":"dataset", "revision":"main"}
        return SimpleNamespace(sha="old")
    def list_repo_files(self, repo, **kw):
        assert repo == REPO and kw["revision"] == "old"
        return [".gitattributes"] + (["README.md"] if self.existing is not None else [])
    def upload_file(self, **kw):
        self.uploads.append(kw)
        assert kw["repo_id"] == REPO and kw["repo_type"] == "dataset"
        assert kw["path_in_repo"] == "README.md" and kw["parent_commit"] == "old"
        self.contents["new"] = kw["path_or_fileobj"]
        return SimpleNamespace(oid="new")
    def download(self, revision):
        return self.contents[revision]


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.card = CARD.read_bytes()
    def test_card_valid(self):
        self.assertEqual(validate_card(self.card), self.card)
    def test_first_upload_and_readback(self):
        hub = FakeHub()
        self.assertEqual(publish(hub, hub.download, self.card), ("new", "published and verified"))
        self.assertEqual(len(hub.uploads), 1)
    def test_idempotent(self):
        hub = FakeHub(self.card)
        self.assertEqual(publish(hub, hub.download, self.card), ("old", "already current"))
        self.assertEqual(hub.uploads, [])
    def test_unmanaged_card_preserved(self):
        hub = FakeHub(b"# Existing user content\n")
        with self.assertRaises(ValueError):
            publish(hub, hub.download, self.card)
        self.assertFalse(hub.uploads)
    def test_metadata_only_card_preserved(self):
        for metadata in (b"---\n---\n", b"---\nlicense: apache-2.0\n---\n"):
            with self.subTest(metadata=metadata):
                hub = FakeHub(metadata)
                self.assertEqual(publish(hub, hub.download, self.card), ("new", "published and verified"))
                self.assertEqual(hub.contents["new"], metadata + self.card)
                current = FakeHub(metadata + self.card)
                self.assertEqual(publish(current, current.download, self.card), ("old", "already current"))
                self.assertFalse(current.uploads)
    def test_metadata_and_unmanaged_body_preserved(self):
        hub = FakeHub(b"---\nlicense: apache-2.0\n---\n# Existing content\n")
        with self.assertRaises(ValueError):
            publish(hub, hub.download, self.card)
        self.assertFalse(hub.uploads)
    def test_remote_mismatch_rejected(self):
        hub = FakeHub()
        with self.assertRaises(ValueError):
            publish(hub, lambda revision: b"wrong", self.card)
    def test_invalid_card_rejected(self):
        hub = FakeHub()
        with self.assertRaises(ValueError):
            publish(hub, hub.download, b"unapproved data")
        self.assertFalse(hub.uploads)


if __name__ == "__main__":
    unittest.main()
