import json
from pathlib import Path
import tempfile
import unittest

import exec_corpus as corpus


class ExecCorpusTests(unittest.TestCase):
    def test_canonical_inventory_is_pinned_pending_and_complete(self):
        rows, digest = corpus.checked(corpus.DATA)
        self.assertEqual(len(rows),4)
        keys = [(row['id'], case['id']) for row in rows for case in row['cases']]
        self.assertEqual(len(set(keys)),14)
        self.assertRegex(digest,r'^[a-f0-9]{64}$')
        for row in rows:
            self.assertEqual(row['compiler'],corpus.release.PIN)
            self.assertEqual(row['license_status'],'pending_review')
            self.assertEqual(row['validation'],{'status':'pending'})
            for fixture in row['cases']:
                for label in fixture['files']:
                    self.assertFalse(corpus.path_for(label).is_absolute())

    def test_byte_mismatch_rejects_even_a_semantically_equal_corpus(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work)/'candidate.jsonl'
            path.write_bytes(corpus.DATA.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError,'exactly match'):
                corpus.checked(path)

    def test_only_reviewed_fixture_path_forms_are_accepted(self):
        for label in ('../outside','dir/../outside','/tmp/filename',
                      'c:/temp','nested\\file','--unexpected','dir//name','.'):
            with self.subTest(label=label), self.assertRaises(ValueError):
                corpus.path_for(label)
        self.assertEqual(str(corpus.path_for('--interactive')),'--interactive')

    def test_usage_expectation_rejects_text_wrong_exit_and_leaked_stdout(self):
        expected = {'exit_code':2,'stdout':'','stderr':'json_message','token':'requires'}
        diagnostic = {'schema_version':1,'severity':'error','message':'requires path','code':None}
        valid = {'exit_code':2,'stdout':'','stderr':json.dumps(diagnostic)}
        self.assertTrue(corpus.matches(expected,valid))
        variants = (
            {**valid,'exit_code':1},
            {**valid,'stdout':'unexpected\n'},
            {**valid,'stderr':'error: requires path'},
            {**valid,'stderr':valid['stderr']+'\n'+valid['stderr']},
            {**valid,'stderr':json.dumps({**diagnostic,'schema_version':True})},
            {**valid,'stderr':json.dumps({**diagnostic,'code':'E0004'})},
            {**valid,'stderr':json.dumps(diagnostic).replace('"code":', '"code": null, "code":')},
        )
        for outcome in variants:
            with self.subTest(outcome=outcome):
                self.assertFalse(corpus.matches(expected,outcome))

    def test_text_diagnostic_does_not_accept_json_containing_same_words(self):
        expected = {'exit_code':1,'stdout':'','stderr':'text','token':'quota'}
        self.assertTrue(corpus.matches(expected,{'exit_code':1,'stdout':'','stderr':'error: quota'}))
        self.assertFalse(corpus.matches(expected,{'exit_code':1,'stdout':'','stderr':' {"message":"quota"}'}))


if __name__=='__main__':
    unittest.main()
