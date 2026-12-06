import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import module_corpus as shared
import module_corpus_specs as specs
import module_runtime_corpus as runtime
import release_corpus as release


class ModuleRuntimeCorpusTests(unittest.TestCase):
    def setUp(self):
        self.rows, self.digest = shared.check(runtime.DATA,runtime.generate)
        self.case = self.rows[0]['cases'][1]

    def test_separate_source_graph_catalog_and_ordered_call_locations(self):
        self.assertEqual(len(self.rows),2)
        self.assertEqual(sum(len(row['cases']) for row in self.rows),6)
        existing = {row['id'] for row in specs.generate()}
        self.assertFalse(existing.intersection(row['id'] for row in self.rows))
        self.assertEqual(self.case['expected']['primary_source'],'lib/leaf.srp')
        self.assertEqual(self.case['expected']['related_sources'],['lib/wrap.srp','main.srp'])
        self.assertEqual(self.case['expected']['stdout'],'')
        for row in self.rows:
            self.assertEqual(row['compiler'],release.PIN)
            self.assertEqual(row['validation'],{'status':'pending'})
            self.assertEqual(row['license_status'],'pending_review')

    def test_exec_diagnostic_runs_with_json_and_requires_atomic_output(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()

            def execute(args, owner):
                self.assertEqual(owner,root)
                self.assertEqual(args[:-1],['exec','--max-steps','100000','--diagnostic-format=json','--'])
                self.assertEqual(Path(args[-1]),root/'main.srp')
                self.assertTrue((root/'lib/leaf.srp').is_file())
                payload = {
                    'schema_version':1,'severity':'error','code':'E0008',
                    'message':'division by zero','span_encoding':'utf-8-bytes',
                    'column_encoding':'unicode-scalar','position_base':1,
                    'primary':{'path':str(root/'lib/leaf.srp')},
                    'related':[{'location':{'path':'lib/wrap.srp'}},
                               {'location':{'path':str(root/'main.srp')}}],
                }
                return {'exit_code':1,'stdout':'','stderr':json.dumps(payload)}

            status, observed = shared.observe(self.case,root,execute)
        self.assertEqual(status,'pass')
        self.assertEqual(observed['related_sources'],['lib/wrap.srp','main.srp'])
        self.assertEqual(shared.replay_status(self.case,{**observed,'stdout':'prefix\n'}),'fail')
        self.assertEqual(shared.replay_status(self.case,{**observed,'related_sources':['main.srp','lib/wrap.srp']}),'fail')
        self.assertEqual(shared.replay_status(self.case,{**observed,'related_sources':None}),'fail')

    def test_owner_requires_root_relative_location_not_matching_basename(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            self.assertIsNone(shared.owned_location({'path':str(root.parent/'main.srp')},root))
            self.assertIsNone(shared.owned_location({'path':'../main.srp'},root))
            self.assertEqual(shared.owned_location({'path':'lib/wrap.srp'},root),'lib/wrap.srp')

    def test_runtime_case_requires_trace_sources_in_source_graph(self):
        for invalid in (['missing.srp'],[None],['main.srp']*17,'main.srp',None):
            edited = {**self.case,'expected':{**self.case['expected'],'related_sources':invalid}}
            with self.assertRaisesRegex(ValueError,'runtime call locations'):
                shared.validate_case(edited)
        edited = {**self.case,'expected':{**self.case['expected'],'mode':'verify_diagnostic'}}
        with self.assertRaisesRegex(ValueError,'invalid diagnostic expectation'):
            shared.validate_case(edited)
