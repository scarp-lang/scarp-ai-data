import copy
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from scarp_data.snapshot_layout import FILES, SPLITS, verify_layout, verify_manifest_shape


class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'snapshot'
        for name in FILES | {'manifest.json'}:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('fixture', encoding='utf-8')

    def symlink(self, link, target, directory=False):
        try:
            link.symlink_to(target, target_is_directory=directory)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f'links unavailable: {exc}')

    def test_exact_tree(self):
        verify_layout(self.root)

    def test_unlisted_root_file(self):
        (self.root / '.env').write_text('fixture')
        with self.assertRaisesRegex(ValueError, 'unexpected snapshot file'):
            verify_layout(self.root)

    def test_unlisted_nested_file(self):
        (self.root / 'data/other.jsonl').write_text('fixture')
        with self.assertRaisesRegex(ValueError, 'unexpected snapshot file'):
            verify_layout(self.root)

    def test_unlisted_empty_directory(self):
        (self.root / 'cache').mkdir()
        with self.assertRaisesRegex(ValueError, 'unexpected snapshot directory'):
            verify_layout(self.root)

    def test_missing_file(self):
        (self.root / 'data/test.jsonl').unlink()
        with self.assertRaisesRegex(ValueError, 'incomplete snapshot layout'):
            verify_layout(self.root)

    def test_directory_replaces_file(self):
        path = self.root / 'README.md'
        path.unlink(); path.mkdir()
        with self.assertRaises(ValueError):
            verify_layout(self.root)

    def test_manifest_symlink(self):
        path = self.root / 'manifest.json'
        target = self.root.parent / 'external.json'
        path.rename(target); self.symlink(path, target)
        with self.assertRaisesRegex(ValueError, 'linked snapshot path'):
            verify_layout(self.root)

    def test_directory_symlink(self):
        path = self.root / 'data'
        target = self.root.parent / 'outside'
        path.rename(target); self.symlink(path, target, directory=True)
        with self.assertRaisesRegex(ValueError, 'linked snapshot path'):
            verify_layout(self.root)

    def test_dangling_symlink(self):
        self.symlink(self.root / 'extra', self.root.parent / 'missing')
        with self.assertRaisesRegex(ValueError, 'linked snapshot path'):
            verify_layout(self.root)

    def test_root_symlink(self):
        alias = self.root.parent / 'alias'
        self.symlink(alias, self.root, directory=True)
        with self.assertRaisesRegex(ValueError, 'linked snapshot path'):
            verify_layout(alias)

    @unittest.skipUnless(hasattr(os, 'mkfifo'), 'POSIX FIFO unavailable')
    def test_fifo_replaces_file(self):
        path = self.root / 'manifest.json'
        path.unlink(); os.mkfifo(path)
        with self.assertRaisesRegex(ValueError, 'non-regular snapshot entry'):
            verify_layout(self.root)

    def test_missing_directory(self):
        shutil.rmtree(self.root / 'evidence')
        with self.assertRaisesRegex(ValueError, 'incomplete snapshot layout'):
            verify_layout(self.root)


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.manifest = {'schema_version': 1, 'revision': 'v1', 'compiler': {},
                         'candidate_sha256': 'a'*64, 'records': 3,
                         'splits': dict.fromkeys(SPLITS, 1), 'licenses': {'MIT': 3},
                         'files': {name: {'sha256': 'b'*64, **({'records': 1} if name.startswith('data/') else {})} for name in FILES}}

    def reject(self, mutate):
        value = copy.deepcopy(self.manifest)
        mutate(value)
        with self.assertRaises(ValueError):
            verify_manifest_shape(value)

    def test_valid(self):
        verify_manifest_shape(self.manifest)

    def test_boolean_schema(self):
        self.reject(lambda m: m.update(schema_version=True))

    def test_boolean_split(self):
        self.reject(lambda m: m['splits'].update(train=True))

    def test_boolean_file_count(self):
        self.reject(lambda m: m['files']['data/train.jsonl'].update(records=True))

    def test_float_count(self):
        self.reject(lambda m: m.update(records=3.0))

    def test_invalid_split_count(self):
        self.reject(lambda m: m['splits'].update(train=0))

    def test_license_count_mismatch(self):
        self.reject(lambda m: m['licenses'].update(MIT=2))

    def test_wrong_file_count(self):
        self.reject(lambda m: m['files']['data/train.jsonl'].update(records=2))

    def test_path_injection(self):
        self.reject(lambda m: m['files'].update({'../secret': {'sha256': 'a'*64}}))

    def test_bad_hash(self):
        self.reject(lambda m: m['files']['README.md'].update(sha256='G'*64))

    def test_nonstring_hash(self):
        self.reject(lambda m: m.update(candidate_sha256=1))

    def test_extra_metadata(self):
        self.reject(lambda m: m.update(unreviewed=True))

    def test_missing_file(self):
        self.reject(lambda m: m['files'].pop('README.md'))


if __name__ == '__main__':
    unittest.main()
