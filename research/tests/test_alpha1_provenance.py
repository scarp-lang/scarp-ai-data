from collections import Counter
from copy import deepcopy
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import alpha1_provenance as batch
import release_corpus as release


def canonical_digest(rows):
    return release.sha(release.bytes_for(rows))


class Alpha1ProvenanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.corpora = {name: read() for name, read in batch.READERS.items()}

    def changed(self, name, change):
        corpora = deepcopy(self.corpora)
        rows, _ = corpora[name]
        change(rows)
        corpora[name] = (rows, canonical_digest(rows))
        return corpora

    def test_inventory_covers_every_explicit_registry_entry_and_preserves_native_citations(self):
        references = batch.collect(self.corpora)
        counts = Counter(r.corpus for r in references)
        self.assertEqual(set(counts), set(batch.READERS))
        self.assertEqual(len(counts), 14)
        self.assertEqual(sum(len(rows) for rows, _ in self.corpora.values()), 85)
        self.assertEqual(sum(counts.values()), 192)
        self.assertEqual(counts['native-parity'], len(self.corpora['native-parity'][0]))
        self.assertEqual({r.commit for r in references}, {release.PIN['commit']})
        self.assertTrue(all(r.asserted_blob for r in references))
        self.assertEqual(len({r.path for r in references}), 33)

    def test_missing_corpus_false_digest_and_unexpected_inventory_are_rejected(self):
        clean = self.corpora
        for broken in (
            {key: value for key, value in clean.items() if key != 'module-runtime'},
            {**clean, 'unreviewed': clean['combinatorics']},
            {**clean, 'combinatorics': (clean['combinatorics'][0], '0' * 64)},
        ):
            with self.subTest(keys=tuple(broken)), self.assertRaises(ValueError):
                batch.collect(broken)

    def test_collision_across_corpora_and_candidate_promotion_are_rejected(self):
        existing_id = self.corpora['collection-release'][0][0]['id']
        for fields in (
            {'id': existing_id},
            {'id': 'invalid/identifier'},
            {'compiler': {'version': release.PIN['version'], 'commit': '0' * 40}},
            {'license_status': 'approved'},
            {'validation': {'status': 'compiler_verified'}},
        ):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                batch.collect(self.changed('combinatorics', lambda rows: rows[0].update(**fields)))

    def test_citation_shape_rejects_url_alias_wrong_commit_and_unasserted_blob(self):
        def update(rows, **fields):
            rows[0]['provenance']['source_references'][0].update(fields)

        prefix = release.SOURCE
        for fields in (
            {'url': prefix + '../docs/bigint.md'},
            {'url': prefix + 'docs/bigint.md?ref=main'},
            {'url': prefix + 'docs/%62igint.md'},
            {'url': prefix.replace(release.PIN['commit'], 'main') + 'docs/bigint.md'},
            {'git_blob_sha': ''}, {'git_blob_sha': True}, {'git_blob': 'a' * 40},
        ):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                batch.collect(self.changed('combinatorics', lambda rows: update(rows, **fields)))

    def test_rejects_duplicates_and_conflicting_native_citation_formats(self):
        with self.assertRaisesRegex(ValueError, 'duplicate source citation'):
            batch.collect(self.changed('combinatorics', lambda rows:
                          rows[0]['provenance']['source_references'].__imul__(2)))
        with self.assertRaisesRegex(ValueError, 'ambiguous native citation format'):
            batch.collect(self.changed('native-parity', lambda rows: rows[0].update(provenance={})))

    def test_wrong_peeled_tag_cannot_supply_a_git_tree(self):
        with patch.object(batch.source, 'git', side_effect=[b'sha1\n', b'a' * 40]) as git:
            with self.assertRaisesRegex(ValueError, 'tag does not resolve'):
                batch.checked_tree(Path('.'))
            self.assertEqual(git.call_count, 2)

    def test_real_git_blob_payloads_are_read_by_object_identity(self):
        with TemporaryDirectory() as directory:
            repo = Path(directory)
            subprocess.run(['git', 'init', '-q', str(repo)], check=True)
            payload = b'program text\r\n\0literal bytes'
            oid = batch.source.git(repo, 'hash-object', '-w', '--stdin',
                                   input_bytes=payload).strip().decode('ascii')
            batch.verify_blob_contents(repo, [oid, oid])

    def test_blob_payload_mismatch_and_size_bounds_are_rejected(self):
        oid = 'a' * 40
        for replies, message in (
            ([b'4\n', b'no'], 'size disagrees'),
            ([b'2\n', b'no'], 'payload disagrees'),
            ([str(batch.MAX_SOURCE_BYTES + 1).encode('ascii')], 'outside the audit bound'),
        ):
            with self.subTest(replies=replies), patch.object(batch.source, 'git', side_effect=replies):
                with self.assertRaisesRegex(ValueError, message):
                    batch.verify_blob_contents(Path('.'), [oid])

    def test_audit_cannot_skip_missing_objects_or_infer_license(self):
        refs = batch.collect(self.corpora)
        tree = {r.path: r.asserted_blob for r in refs}
        with patch.object(batch, 'checked_tree', return_value=tree), \
                patch.object(batch.source, 'check_objects') as present, \
                patch.object(batch, 'verify_blob_contents') as rehash:
            first = batch.audit(Path('.'))
            second = batch.audit(Path('.'))
        self.assertEqual(first, second)
        present.assert_called()
        rehash.assert_called()
        self.assertFalse(first['license_approval'])
        self.assertFalse(first['compiler_execution'])
        self.assertIsNone(first['archive_identity'])
        self.assertEqual(first['reference_count'], 192)


if __name__ == '__main__':
    unittest.main()
