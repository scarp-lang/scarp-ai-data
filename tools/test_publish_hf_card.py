"""Network-free checks for the single-file publishing safety contract."""
from hashlib import sha256
import unittest
from types import SimpleNamespace
from publish_hf_card import CARD, LIMIT, REPO, main, plan, publish, validate_card

OLD = "1" * 40
NEW = "2" * 40


class FakeHub:
    def __init__(self, existing=None):
        self.existing = existing
        self.uploads = []
        self.contents = {OLD: existing}
        self.info = SimpleNamespace(sha=OLD, id=REPO, private=False, gated=False)
        self.extra_files = []
    def repo_info(self, repo, **kw):
        assert repo == REPO
        assert kw == {"repo_type":"dataset", "revision":"main"}
        return self.info
    def list_repo_files(self, repo, **kw):
        assert repo == REPO and kw["revision"] == OLD
        return [".gitattributes", *self.extra_files] + (["README.md"] if self.existing is not None else [])
    def upload_file(self, **kw):
        self.uploads.append(kw)
        assert kw["repo_id"] == REPO and kw["repo_type"] == "dataset"
        assert kw["path_in_repo"] == "README.md" and kw["parent_commit"] == OLD
        self.contents[NEW] = kw["path_or_fileobj"]
        return SimpleNamespace(oid=NEW)
    def download(self, revision):
        return self.contents[revision]


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.card = CARD.read_bytes()
    def apply(self, hub, card=None, *, download=None, parent=OLD, digest=None):
        card = self.card if card is None else card
        predicted = plan(hub, hub.download, card)
        return publish(hub, download or hub.download, card, expected_parent=parent,
                       expected_sha256=digest or predicted.receipt()["proposed_sha256"])

    def test_card_valid(self):
        self.assertEqual(validate_card(self.card), self.card)
    def test_first_upload_and_readback(self):
        hub = FakeHub()
        self.assertEqual(self.apply(hub), (NEW, "published and verified"))
        self.assertEqual(len(hub.uploads), 1)
    def test_idempotent(self):
        hub = FakeHub(self.card)
        self.assertEqual(self.apply(hub), (OLD, "already current"))
        self.assertEqual(hub.uploads, [])
    def test_unmanaged_card_preserved(self):
        hub = FakeHub(b"# Existing user content\n")
        with self.assertRaises(ValueError):
            self.apply(hub)
        self.assertFalse(hub.uploads)
    def test_metadata_only_card_preserved(self):
        for metadata in (b"---\n---\n", b"---\nlicense: apache-2.0\n---\n"):
            with self.subTest(metadata=metadata):
                hub = FakeHub(metadata)
                self.assertEqual(self.apply(hub), (NEW, "published and verified"))
                self.assertEqual(hub.contents[NEW], metadata + self.card)
                current = FakeHub(metadata + self.card)
                self.assertEqual(self.apply(current), (OLD, "already current"))
                self.assertFalse(current.uploads)
    def test_metadata_and_unmanaged_body_preserved(self):
        hub = FakeHub(b"---\nlicense: apache-2.0\n---\n# Existing content\n")
        with self.assertRaises(ValueError):
            self.apply(hub)
        self.assertFalse(hub.uploads)
    def test_remote_mismatch_rejected(self):
        hub = FakeHub()
        with self.assertRaises(ValueError):
            self.apply(hub, download=lambda revision: b"wrong")
    def test_invalid_card_rejected(self):
        hub = FakeHub()
        with self.assertRaises(ValueError):
            self.apply(hub, b"unapproved data")
        self.assertFalse(hub.uploads)

    def test_preview_is_read_only_and_binds_exact_metadata(self):
        metadata = b"---\r\nlicense: apache-2.0\r\n---\r\n"
        hub = FakeHub(metadata)
        receipt = plan(hub, hub.download, self.card).receipt()
        self.assertEqual(receipt, {
            "repository": REPO, "revision": "main", "parent_commit": OLD,
            "path": "README.md", "change_required": True,
            "existing_sha256": sha256(metadata).hexdigest(),
            "proposed_sha256": sha256(metadata + self.card).hexdigest(),
            "candidate_records_uploaded": 0,
        })
        self.assertFalse(hub.uploads)

    def test_stale_parent_blocks_any_upload(self):
        hub = FakeHub()
        with self.assertRaisesRegex(ValueError, "Hub head changed"):
            self.apply(hub, parent="3" * 40)
        self.assertFalse(hub.uploads)

    def test_changed_bytes_block_any_upload(self):
        hub = FakeHub()
        with self.assertRaisesRegex(ValueError, "README changed"):
            self.apply(hub, digest="3" * 64)
        self.assertFalse(hub.uploads)

    def test_unexpected_remote_data_blocks_even_managed_card(self):
        hub = FakeHub(self.card)
        hub.extra_files = ["data/train.jsonl"]
        with self.assertRaisesRegex(ValueError, "non-card files"):
            plan(hub, hub.download, self.card)
        self.assertFalse(hub.uploads)

    def test_wrong_target_or_visibility_blocks(self):
        for attr, bad in (("id", "other/scarp-ai-data"), ("private", True), ("gated", "auto"),
                          ("sha", None), ("sha", "main")):
            with self.subTest(attr=attr, bad=bad):
                hub = FakeHub(self.card)
                setattr(hub.info, attr, bad)
                with self.assertRaises(ValueError):
                    plan(hub, hub.download, self.card)
                self.assertFalse(hub.uploads)

    def test_existing_readme_size_cap(self):
        hub = FakeHub(b" " * (LIMIT + 1))
        with self.assertRaisesRegex(ValueError, "remote README exceeds"):
            plan(hub, hub.download, self.card)
        self.assertFalse(hub.uploads)

    def test_applying_without_review_inputs_dies_before_hub_import(self):
        with self.assertRaises(SystemExit) as caught:
            main(["--publish"])
        self.assertEqual(caught.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
