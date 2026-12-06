import json
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import combinatorics_corpus as runner
import lexical_compatibility_corpus as lexical
import release_corpus as release


class LexicalCompatibilityTests(unittest.TestCase):
    def test_candidate_inventory_keeps_distinct_sources_and_stable_pins(self):
        rows, digest = lexical.check(lexical.DATA)
        self.assertEqual(digest, release.sha(lexical.DATA.read_bytes()))
        self.assertEqual(len(rows),4)
        cases = [case for row in rows for case in row['cases']]
        self.assertEqual(len({case['source'] for case in cases}),14)
        self.assertEqual(sum(case['expected']['mode'] == 'verify_diagnostic'
                             for case in cases), 5)
        for row in rows:
            self.assertEqual(row['compiler'],release.PIN)
            self.assertEqual(row['validation'],{'status':'pending'})
            self.assertEqual(row['license_status'],'pending_review')
            self.assertTrue(all(release.PIN['commit'] in ref['url']
                                for ref in row['provenance']['source_references']))

    def test_byte_spans_and_scalar_columns_differ_for_utf8_bom(self):
        cases = lexical.generate()[0]['cases']
        for case in cases[:2]:
            location = case['expected']['locations']['primary']
            start, end = location['span']
            file = case['source'].encode('utf-8')
            self.assertEqual(file[start:end], b'\xef\xbb\xbf')
            prefix = file[:start].decode('utf-8')
            self.assertEqual(location['start']['column'],len(prefix)+1)
            self.assertEqual(location['end']['column'],len(prefix)+2)

    def test_three_line_endings_stay_byte_distinct(self):
        cases = lexical.generate()[1]['cases']
        self.assertEqual({case['expected']['stdout'] for case in cases[1:]}, {'7\n8\n'})
        cr, lf, crlf = [case['source'].encode('utf-8') for case in cases[1:]]
        self.assertNotIn(b'\n',cr)
        self.assertNotIn(b'\r',lf)
        self.assertEqual(crlf.replace(b'\r\n',b'\n'),lf)

    def test_gate_rejects_a_line_ending_edit_even_if_output_would_match(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'edited.jsonl'
            edited = lexical.DATA.read_bytes().replace(b'\\r\\n',b'\\n',1)
            self.assertNotEqual(edited,lexical.DATA.read_bytes())
            path.write_bytes(edited)
            with self.assertRaisesRegex(ValueError, 'canonical'):
                lexical.check(path)

    def test_shared_runner_routes_diagnostics_to_json_verify_not_exec(self):
        row = lexical.generate()[0]
        examples = [row['cases'][0], row['cases'][-1]]
        row = {**row, 'cases':examples}
        expected = examples[0]['expected']
        location = expected['locations']['primary']
        json_error = json.dumps({
            'schema_version':1, 'severity':'error', 'span_encoding':'utf-8-bytes',
            'column_encoding':'unicode-scalar', 'position_base':1, 'message':'invalid',
            'code':'E0001', 'primary':{**location,'path':'main.srp'}, 'related':[],
        })

        def execute(args, **_):
            raw = Path(args[-1]).read_bytes()
            if raw == examples[0]['source'].encode():
                self.assertEqual(args[1:-1],release.VERIFY_ARGS[:-1])
                return CompletedProcess(args,1,b'',json_error.encode())
            self.assertEqual(raw,examples[1]['source'].encode())
            self.assertEqual(args[1:-1],release.RUN_ARGS[:-1])
            return CompletedProcess(args,0,b'7\n',b'')

        with patch.object(runner.module_corpus,'prepare_compiler',
                          return_value=(Path('/pinned/scarp'),'sha')), \
                patch.object(runner.subprocess,'run',side_effect=execute):
            digest, report = runner.verify([row],Path('archive'))
        self.assertEqual(digest,'sha')
        self.assertEqual([case['outcome'] for case in report],['pass','pass'])
