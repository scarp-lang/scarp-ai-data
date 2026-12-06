import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import module_corpus as modules
import module_corpus_specs as specs
import release_corpus


def diagnostic(path, code='E0015'):
    return {'exit_code':1,'stdout':'','stderr':json.dumps({
        'schema_version':1,'severity':'error','code':code,'message':'fixture error',
        'span_encoding':'utf-8-bytes','column_encoding':'unicode-scalar','position_base':1,
        'primary':{'path':str(path),'span':[0,1]},'related':[],
    })+'\n'}


class ModuleTests(unittest.TestCase):
    def setUp(self):
        self.rows = specs.generate()
        self.by_id = {row['id'].removeprefix('scarp-v008-module-'):row for row in self.rows}
        self.broken = self.by_id['check-unused']['cases'][1]

    def test_deterministic_inventory_and_disjoint_single_file_ids(self):
        rows,digest = modules.check(modules.DATA)
        self.assertEqual(rows,self.rows)
        self.assertEqual(digest,modules.digest_bytes(modules.bytes_for(self.rows)))
        self.assertEqual(len(rows),7)
        self.assertEqual(sum(len(r['cases']) for r in rows),23)
        self.assertFalse({r['id'] for r in rows}&{r['id'] for r in release_corpus.generate()})
        self.assertTrue(all(r['validation']=={'status':'pending'} and r['license_status']=='pending_review' for r in rows))

    def test_corrupted_input_never_runs_uncanonical_source_graph(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'tampered.jsonl'
            p.write_bytes(modules.DATA.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError,'canonical generated'):
                modules.check(p)

    def test_portable_fixture_paths_fail_closed(self):
        self.assertEqual(modules.case_path('lib/test_data.srp').as_posix(),'lib/test_data.srp')
        for path in ('../../escape.srp','./test.srp','a//x.srp','/absolute.srp','C:/x.srp',
                     'lib\\x.srp','aux.srp','nul/normal.srp','a/b/c/d/e.srp','X.srp','bad.txt'):
            with self.subTest(path=path),self.assertRaises(ValueError):
                modules.case_path(path)

    def test_case_checks_entry_file_and_diagnostic_owner(self):
        wrong=copy.deepcopy(self.broken)
        wrong['entry']='lib/unused.srp'
        with self.assertRaisesRegex(ValueError,'entry file'):
            modules.validate_case(wrong)
        wrong=copy.deepcopy(self.broken)
        wrong['expected']['primary_source']='lib/not_found.srp'
        with self.assertRaisesRegex(ValueError,'diagnostic expectation'):
            modules.validate_case(wrong)

    def test_case_checks_individual_and_aggregate_source_byte_budgets(self):
        wrong=copy.deepcopy(self.broken)
        wrong['files']['main.srp']='é'*5000
        with self.assertRaisesRegex(ValueError,'source exceeds'):
            modules.validate_case(wrong)
        wrong['files'].update({f'lib/large{i}.srp':'b'*8192 for i in range(5)})
        wrong['files']['main.srp']='print(1);'
        with self.assertRaisesRegex(ValueError,'total exceeds'):
            modules.validate_case(wrong)

    def test_native_diagnostic_uses_exact_imported_owner_not_basename(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            def execute(args, directory):
                self.assertEqual(args[:3],['verify','--diagnostic-format=json','--'])
                self.assertEqual(directory,root)
                self.assertEqual(Path(args[-1]).read_text(),self.broken['files']['main.srp'])
                self.assertEqual((root/'lib/unused.srp').read_text(),self.broken['files']['lib/unused.srp'])
                return diagnostic(root/'lib/unused.srp')
            result,data=modules.observe(self.broken,root,execute)
            self.assertEqual(result,'pass')
            self.assertEqual(data['primary_source'],'lib/unused.srp')
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            result,data=modules.observe(self.broken,root,lambda *_:diagnostic(root/'unused.srp'))
            self.assertEqual(result,'fail')
            self.assertEqual(data['primary_source'],'unused.srp')

    def test_right_owner_with_wrong_diagnostic_or_outside_owner_fails(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            status,_=modules.observe(self.broken,root,lambda *_:diagnostic(root/'lib/unused.srp','E0021'))
            self.assertEqual(status,'fail')
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            status, report=modules.observe(self.broken,root,lambda *_:diagnostic(root.parent/'unused.srp'))
            self.assertEqual(status,'fail')
            self.assertIsNone(report['primary_source'])

    def test_infrastructure_errors_cannot_satisfy_diagnostic_expectations(self):
        with tempfile.TemporaryDirectory() as d:
            status,outcome=modules.observe(self.broken,Path(d),lambda *_: {
                'status':'infrastructure_error','reason':'compiler timeout',
            })
            self.assertEqual(status,'infrastructure_error')
            self.assertEqual(outcome['reason'],'compiler timeout')

    def test_runtime_result_is_byte_exact_with_graph_digest(self):
        row = self.by_id['relative-graph']
        def execute(args,root):
            self.assertEqual(args[:4],['exec','--max-steps','100000','--'])
            entry=Path(args[-1]).read_text()
            expected=next(c['expected'] for c in row['cases'] if c['files']['main.srp']==entry)
            return {k:expected[k] for k in ('exit_code','stdout','stderr')}
        results=modules.evaluate([row],execute)
        self.assertTrue(all(r['status']=='pass' for r in results))
        self.assertEqual(len({r['source_graph_sha256'] for r in results}),len(row['cases']))

    def test_checksum_is_enforced_before_running_binary(self):
        with tempfile.TemporaryDirectory() as d:
            directory=Path(d)
            archive=directory/'bad.tar.gz'
            archive.write_bytes(b'not the correct artifact')
            with patch.object(modules.platform,'system',return_value='Linux'), \
                    patch.object(modules.platform,'machine',return_value='x86_64'), \
                    patch.object(modules.subprocess,'check_output') as execute:
                with self.assertRaisesRegex(ValueError,'checksum pin'):
                    modules.prepare_compiler(archive,directory)
                execute.assert_not_called()
