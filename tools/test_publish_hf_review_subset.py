
from pathlib import Path
from types import SimpleNamespace
import shutil
import tempfile
import unittest

import publish_hf_review_subset as release

ROOT = Path(__file__).resolve().parents[1] / "distribution/huggingface/public-review-releases/2026-12-24-alpha7-positive-273"

class FakeHub:
    def __init__(self, current=release.PARENT):
        self.current = current
        self.files = {}
        self.actions = []
        self.return_id = "f" * 40
    def repo_info(self, **kwargs):
        return SimpleNamespace(sha=self.current)
    def fetch(self, name, revision):
        return self.files.get((name, revision))
    def create_commit(self, **kwargs):
        self.actions.append(kwargs)
        for name, blob in kwargs["operations"]:
            self.files[name,self.return_id] = blob
        self.current = self.return_id
        return SimpleNamespace(oid=self.return_id)

class ReviewRelease(unittest.TestCase):
    def test_exact_validation(self):
        self.assertEqual(set(release.validate(ROOT)), set(release.FILES))
    def test_scope_confirmation_is_required_before_any_write(self):
        hub=FakeHub()
        with self.assertRaisesRegex(ValueError, "confirmation"):
            release.publish(hub, hub.fetch, lambda n,b:(n,b), ROOT, "validate-only")
        self.assertEqual(hub.actions,[])
    def test_changed_parent_is_rejected(self):
        hub=FakeHub("a"*40)
        with self.assertRaisesRegex(ValueError, "parent moved"):
            release.publish(hub, hub.fetch, lambda n,b:(n,b), ROOT, release.APPROVAL)
        self.assertEqual(hub.actions,[])
    def test_partial_bundle_is_never_overwritten(self):
        hub=FakeHub()
        hub.files[(release.PREFIX+"records.jsonl", release.PARENT)] = b"not the plan"
        with self.assertRaisesRegex(ValueError, "partial"):
            release.publish(hub, hub.fetch, lambda n,b:(n,b), ROOT, release.APPROVAL)
        self.assertEqual(hub.actions,[])
    def test_five_files_in_one_commit_and_idempotent_after_acceptance(self):
        hub=FakeHub()
        fn=lambda n,b:(n,b)
        first=release.publish(hub, hub.fetch, fn, ROOT, release.APPROVAL)
        self.assertEqual(first["status"], "published")
        self.assertEqual(len(hub.actions),1)
        want={release.PREFIX+f for f in release.FILES}
        self.assertEqual({n for n,b in hub.actions[0]["operations"]},want)
        self.assertEqual(hub.actions[0]["parent_commit"],release.PARENT)
        self.assertEqual(hub.actions[0]["repo_id"], release.REPO)
        self.assertEqual(release.publish(hub, hub.fetch, fn, ROOT, release.APPROVAL)["status"],"already_present")
        self.assertEqual(len(hub.actions),1)
    def test_mutated_data_is_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            dest=Path(root)/"bundle"
            shutil.copytree(ROOT,dest)
            (dest/"records.jsonl").write_bytes(b'{}\n')
            with self.assertRaisesRegex(ValueError,"digest"):
                release.validate(dest)
    def test_extra_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            dest=Path(root)/"bundle"
            shutil.copytree(ROOT,dest)
            (dest/"extra.json").write_bytes(b'{}')
            with self.assertRaisesRegex(ValueError,"paths"):
                release.validate(dest)

if __name__=="__main__":
    unittest.main()
