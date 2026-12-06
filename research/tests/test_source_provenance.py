from collections import Counter
from io import BytesIO
from pathlib import Path
import copy
import json
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import source_provenance as provenance
import contrastive
import release_corpus


class SourcesTests(unittest.TestCase):
    def source(self, path, commit=provenance.TARGET['commit']):
        return f'https://github.com/scarp-lang/scarp/blob/{commit}/{path}'

    def corpora(self):
        baseline = provenance.pin(provenance.BASELINE)
        curated = {'id':'exercise','compiler':baseline,'provenance':{'syntax_references':[
            self.source('tests/oracle.rs',baseline['commit']),
        ]}}
        return {'curated':[curated],'contrastive':contrastive.generate(),'release':release_corpus.generate()}

    def test_collects_only_reviewed_forms_and_does_not_invent_curated_hash(self):
        old = provenance.pin(provenance.BASELINE)
        new = provenance.pin(provenance.TARGET)
        sources = {
            'curated': [{'id':'text','compiler':old,'provenance':{'syntax_references':[
                self.source('tests/text.rs',old['commit']),
            ]}}],
            'contrastive': [{'id':'order','compiler':old,'provenance':{'syntax_references':[
                {'url':self.source('examples/order.srp',old['commit']),'git_blob':'a'*40},
            ]}}],
            'release': [{'id':'bits','compiler':new,'provenance':{'source_references':[
                {'url':self.source('examples/bits.srp'),'git_blob_sha':'b'*40},
            ]}}],
        }
        refs = provenance.collect(sources)
        self.assertEqual(refs, [
            provenance.Reference('curated','text',old['commit'],'tests/text.rs',None),
            provenance.Reference('contrastive','order',old['commit'],'examples/order.srp','a'*40),
            provenance.Reference('release','bits',new['commit'],'examples/bits.srp','b'*40),
        ])
        result = provenance.verify_references(refs[:1],{old['commit']:{'tests/text.rs':'f'*40}})
        self.assertFalse(result[0]['asserted'])
        self.assertEqual(result[0]['blob_sha'],'f'*40)

    def test_all_canonical_corpus_citations_are_retained_per_record(self):
        corpora = {name:rows for name,(rows,_) in provenance.read_corpora().items()}
        expected = Counter()
        for name, field in (
            ('curated','syntax_references'), ('contrastive','syntax_references'),
            ('release','source_references'),
        ):
            for record in corpora[name]:
                for entry in record['provenance'][field]:
                    url = entry if isinstance(entry,str) else entry['url']
                    _, path = url.split('/blob/',1)[1].split('/',1)
                    expected[(name,record['id'],path)] += 1
        self.assertTrue(expected)
        captured = Counter((r.corpus,r.record_id,r.path) for r in provenance.collect(corpora))
        self.assertEqual(captured, expected)

    def test_requires_immutable_canonical_source_url(self):
        good = self.source('tests/example.rs')
        self.assertEqual(provenance.reference_path(good,provenance.TARGET['commit']), 'tests/example.rs')
        bad = [
            good.replace('github.com/','another.example/'),
            good.replace('/blob/','/raw/'),
            good.replace(provenance.TARGET['commit'],'main'),
            good+'#L12',
            good.replace('/tests/','/tests/../'),
            good.replace('/tests/','/tests/%2e%2e/'),
            good.replace('/tests/','/tests//'),
            good.replace('https://','http://'),
        ]
        for url in bad:
            with self.subTest(url=url), self.assertRaises(ValueError):
                provenance.reference_path(url,provenance.TARGET['commit'])

    def test_missing_duplicate_and_wrong_pin_are_detected(self):
        original = self.corpora()
        for mutate in [
            lambda r:r['curated'][0]['provenance'].update(syntax_references=[]),
            lambda r:r['curated'][0]['provenance']['syntax_references'].__imul__(2),
            lambda r:r['curated'][0].update(compiler=provenance.pin(provenance.TARGET)),
            lambda r:r['release'][0]['provenance']['source_references'][0].update(git_blob_sha=None),
        ]:
            changed = copy.deepcopy(original)
            mutate(changed)
            with self.assertRaises(ValueError):
                provenance.collect(changed)

    def test_missing_special_or_wrong_blob_fails(self):
        ref = provenance.Reference('release','example','c'*40,'tests/example.rs','a'*40)
        for files in ({}, {ref.path:None}, {ref.path:'b'*40}):
            with self.subTest(files=files), self.assertRaises(ValueError):
                provenance.verify_references([ref],{ref.commit:files})

    def test_nul_tree_inventory_captures_file_kind_and_uses_tab_boundary(self):
        rows = [
            b'100644 blob '+b'a'*40+b'\tfile.rs',
            b'100755 blob '+b'b'*40+b'\tbin/file with tabs\tinside',
            b'120000 blob '+b'c'*40+b'\tlink',
            b'160000 commit '+b'd'*40+b'\tsubmodule',
        ]
        refs = provenance.tree_entries(b'\0'.join(rows)+b'\0')
        self.assertEqual(refs,{'file.rs':'a'*40,'bin/file with tabs\tinside':'b'*40,
                               'link':None,'submodule':None})
        for bad in (rows[0], rows[0]+b'\0'+rows[0]+b'\0'):
            with self.assertRaises(ValueError):
                provenance.tree_entries(bad)

    def test_wrong_peeled_tag_fails_before_tree_read(self):
        with patch.object(provenance,'git',side_effect=[b'sha1\n', b'0'*40+b'\n']) as run:
            with self.assertRaisesRegex(ValueError,'tag does not resolve'):
                provenance.read_trees(Path('.'))
            self.assertEqual(run.call_count,2)

    def test_real_git_batch_rejects_missing_objects(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            subprocess.run(['git','init','-q',str(repo)],check=True)
            oid = provenance.git(repo,'hash-object','-w','--stdin',input_bytes=b'reviewed source').strip().decode()
            provenance.check_objects(repo,[oid,oid])
            with self.assertRaisesRegex(ValueError,'absent or not a blob'):
                provenance.check_objects(repo,[oid,'0'*40])


class ArchiveTests(unittest.TestCase):
    def asset(self, path, change=None, duplicate=False, linked=False):
        release = copy.deepcopy(provenance.TARGET)
        prefix = f"scarp-{release['version']}-{provenance.RELEASE_TARGET}/"
        build = {**provenance.pin(release),'target':provenance.RELEASE_TARGET,'working_tree':'clean'}
        build.update(change or {})
        fields = {
            'BUILD-INFO.txt':''.join(f'{k}={v}\n' for k,v in build.items()).encode(),
            'RELEASE-METADATA.json':json.dumps({'schema_version':1,'version':release['version']}).encode(),
        }
        with tarfile.open(path, mode='w:gz') as archive:
            for name,data in fields.items():
                entry = tarfile.TarInfo(prefix+name)
                if linked and name=='BUILD-INFO.txt':
                    entry.type = tarfile.SYMTYPE
                    entry.linkname = 'other'
                    archive.addfile(entry)
                else:
                    entry.size = len(data)
                    archive.addfile(entry,BytesIO(data))
                    if duplicate and name=='BUILD-INFO.txt':
                        archive.addfile(entry,BytesIO(data))
        release['linux_x64']['sha256'] = provenance.digest_bytes(path.read_bytes())
        return release

    def run_asset(self, **kwargs):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/'test.tar.gz'
            release = self.asset(p,**kwargs)
            return provenance.inspect_archive(p,release)

    def test_inspects_matching_bounded_archive_metadata(self):
        result = self.run_asset()
        self.assertEqual(result['build_identity']['commit'], provenance.TARGET['commit'])
        self.assertEqual(result['build_identity']['working_tree'],'clean')

    def test_rejects_changed_build_identity_even_after_hash_matches(self):
        for change in ({'commit':'0'*40},{'version':'0.0.9'},{'working_tree':'dirty'},{'target':'unexpected'}):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError,'embedded build identity'):
                self.run_asset(change=change)

    def test_rejects_archive_duplicate_and_symlinked_metadata(self):
        with self.assertRaisesRegex(ValueError,'one bounded regular'):
            self.run_asset(duplicate=True)
        with self.assertRaisesRegex(ValueError,'one bounded regular'):
            self.run_asset(linked=True)

    def test_digest_rejected_before_opening_archive(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/'tampered.tar.gz'
            p.write_bytes(b'not the pinned release')
            with patch.object(provenance.tarfile,'open') as open_archive:
                with self.assertRaisesRegex(ValueError,'archive SHA-256 mismatch'):
                    provenance.inspect_archive(p,provenance.TARGET)
                open_archive.assert_not_called()

    def test_build_info_duplicate_field_is_not_silently_overwritten(self):
        with self.assertRaisesRegex(ValueError,'duplicate'):
            provenance.build_info(b'commit=original\ncommit=forged\n')
