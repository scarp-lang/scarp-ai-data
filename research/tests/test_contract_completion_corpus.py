from collections import Counter
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

import contract_completion_corpus as corpus


def observation(wanted):
    stdout = wanted['stdout']
    stderr = ''
    if 'contract' in wanted:
        coords = wanted['locations']
        path = '<fixture>/main.srp'
        stderr = json.dumps({
            'schema_version':1, 'severity':'error', 'message':wanted['contract'], 'code':'E0026',
            'span_encoding':'utf-8-bytes', 'column_encoding':'unicode-scalar', 'position_base':1,
            'primary': {**coords['primary'], 'path':path},
            'related': [{'message':'synthetic call site', 'location':{**note,'path':path}}
                        for note in coords['related']],
        })
    return {'exit_code':wanted['exit_code'],'stdout':stdout,'stderr':stderr}


class ContractCompletionTests(unittest.TestCase):
    def test_failure_phase_and_locations_are_not_optional(self):
        before = corpus.shifted_cases()[0]['expected']
        after = corpus.shifted_cases()[2]['expected']
        self.assertTrue(corpus.matches(before,observation(before)))
        self.assertTrue(corpus.matches(after,observation(after)))
        wrong = observation(before)
        wrong['stderr'] = wrong['stderr'].replace('needs contract','ensures contract')
        self.assertFalse(corpus.matches(before,wrong))
        wrong = observation(before)
        diagnostic = json.loads(wrong['stderr'])
        diagnostic['related'][0]['location']['span'][0] += 1
        wrong['stderr'] = json.dumps(diagnostic)
        self.assertFalse(corpus.matches(before,wrong))

    def test_failed_completion_rejects_leaked_stdout_and_stderr(self):
        expected = corpus.shifted_cases()[2]['expected']
        actual = observation(expected)
        self.assertFalse(corpus.matches(expected,{**actual,'stdout':'queued\n'}))
        self.assertFalse(corpus.matches(expected,{**actual,'stderr':'uncommitted\n'+actual['stderr']}))

    def test_unicode_runtime_span_selects_the_clause_and_call_site(self):
        failing = next(item for item in corpus.shadow_cases() if item['expected']['exit_code'])
        src = failing['files']['main.srp'].encode('utf-8')
        self.assertIn('\r\n',src.decode())
        locations = failing['expected']['locations']
        lo, hi = locations['primary']['span']
        self.assertEqual(src[lo:hi].decode(),'ensures result == source_value;')
        lo, hi = locations['related'][0]['span']
        self.assertEqual(src[lo:hi].decode(),'recover(8, 4, false)')

    def test_snapshot_assertions_compare_value_not_backing_identity(self):
        checked = {case['id']:case['expected'] for case in corpus.aggregate_cases()}
        self.assertEqual(checked['contract_saved_array_preserves_sign']['stdout'],'0 -19\n')
        self.assertEqual(checked['contract_return_new_backing_with_same_values']['stdout'],'2 5\n')
        self.assertEqual(checked['contract_bad_alias_changes_visible_array']['token'],'E0026')

    def test_replay_recomputes_failures_and_rejects_edited_verdicts(self):
        rows,digest = corpus.checked(corpus.DATA)
        results = [
            {'record':r['id'],'case':case['id'],'expected':deepcopy(case['expected']),
             'observed':observation(case['expected']),'pass':True}
            for r in rows for case in r['cases']
        ]
        header = corpus.report_header(rows,digest,corpus.release.TARGET['linux_x64']['sha256'])
        report = {**header,**corpus.summarize(results),'results':results}
        self.assertFalse(corpus.replay(rows,digest,report)['compiler_execution'])
        with self.assertRaisesRegex(ValueError,'identity mismatch'):
            corpus.replay(rows,digest,{**report,'archive_sha256':'0'*64})
        results[0]['observed']['stdout'] = 'leak'
        with self.assertRaisesRegex(ValueError,'verdict'):
            corpus.replay(rows,digest,report)
        results[0]['pass'] = False
        report.update(corpus.summarize(results))
        self.assertEqual(corpus.replay(rows,digest,report)['outcomes'],{'pass':21,'fail':1})

    def test_inventory_and_canonical_gate(self):
        records,digest = corpus.checked(corpus.DATA)
        cases = [case for record in records for case in record['cases']]
        self.assertEqual(len(records),4)
        self.assertEqual(len({case['id'] for case in cases}),22)
        self.assertEqual(Counter(case['expected']['exit_code'] for case in cases),{0:12,1:10})
        self.assertEqual(digest,corpus.release.sha(corpus.DATA.read_bytes()))
        for row in records:
            self.assertEqual(row['compiler'],corpus.release.PIN)
            self.assertEqual(row['license_status'],'pending_review')
            self.assertEqual(row['validation'],{'status':'pending'})
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'mutated.jsonl'
            path.write_bytes(corpus.DATA.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError,'canonical'):
                corpus.checked(path)


if __name__ == '__main__':
    unittest.main()
