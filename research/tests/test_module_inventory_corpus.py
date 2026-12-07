from collections import Counter
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

import module_inventory_corpus as corpus


class ModuleInventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, cls.digest = corpus.check(corpus.DATA)

    def test_import_spans_are_file_local_utf8_and_keep_original_spelling(self):
        for fixture in corpus.aliases_cases():
            entry = fixture['files']['main.srp'].encode('utf-8')
            result = fixture['expected']
            root, dependency = result['modules']
            self.assertEqual(root['dependencies'], [1])
            self.assertEqual(dependency['dependents'], [0])
            self.assertEqual([edge['target'] for edge in root['imports']], [1, 1])
            for edge in root['imports']:
                left, right = edge['alias_span']
                self.assertEqual(entry[left:right].decode('utf-8'), edge['alias'])
                left, right = edge['path_span']
                self.assertEqual(entry[left:right].decode('utf-8'), json.dumps(edge['path']))

    def test_private_signatures_choose_schema_and_shape_without_leaking_values(self):
        records = corpus.signatures_cases()
        self.assertEqual([case['expected']['schema_version'] for case in records], [1, 2, 3, 3])
        for record in records:
            root, dep = record['expected']['modules']
            self.assertEqual(root['symbols'], [])
            function, = dep['symbols']
            parameter, = function['parameters']
            self.assertFalse(function['public'])
            self.assertEqual(set(parameter), {'name', 'type', 'has_default', 'span'})
            left, right = parameter['span']
            source = record['files']['probe.srp'].encode('utf-8')
            self.assertEqual(source[left:right], b'payload')
        self.assertTrue(records[0]['expected']['modules'][1]['symbols'][0]['parameters'][0]['has_default'])

    def test_scope_limited_path_normalization_preserves_the_whole_inventory(self):
        doc = deepcopy(corpus.aliases_cases()[0]['expected'])
        doc['modules'][1]['path'] = '/fixture/lib/levels.srp'
        observed = corpus.normalize_observation(
            0, json.dumps(doc), '', {'main.srp': 'main.srp', '/fixture/lib/levels.srp': 'lib/levels.srp'})
        self.assertTrue(corpus.matches(corpus.aliases_cases()[0]['expected'], observed))
        doc['modules'][1]['path'] = '/elsewhere/levels.srp'
        with self.assertRaisesRegex(ValueError, 'outside its fixture'):
            corpus.normalize_observation(0, json.dumps(doc), '', {'main.srp':'main.srp'})

    def test_no_partial_inventory_can_pass_with_a_good_diagnostic(self):
        wanted = corpus.static_cases()[0]['expected']
        template = {'schema_version': 1, 'severity': 'error', 'code': 'E0041', 'message': 'synthetic',
                    'span_encoding': 'utf-8-bytes', 'column_encoding': 'unicode-scalar',
                    'position_base': 1, 'primary': {'path': 'main.srp'}}
        normalized = {'main.srp': 'main.srp'}
        self.assertTrue(corpus.matches(wanted, corpus.normalize_observation(1, '', json.dumps(template), normalized)))
        self.assertFalse(corpus.matches(wanted, corpus.normalize_observation(1, '{}', json.dumps(template), normalized)))
        self.assertFalse(corpus.matches(wanted, corpus.normalize_observation(1, '', 'error[E0041]', normalized)))

    def test_catalogue_and_compiler_results_are_bound_in_offline_replay(self):
        results = []
        for row in self.rows:
            for fixture in row['cases']:
                expected = fixture['expected']
                actual = ({'exit_code': 1, **expected} if 'diagnostic_code' in expected
                          else {'exit_code': 0, 'inventory': deepcopy(expected)})
                results.append({'record':row['id'], 'case':fixture['id'], 'expected':expected,
                                'observed':actual, 'pass':True})
        header = corpus.header(self.rows, self.digest, corpus.release.TARGET['linux_x64']['sha256'])
        report = {**header, **corpus.summary(results), 'results':results}
        replay = corpus.replay(self.rows, self.digest, report)
        self.assertFalse(replay['compiler_execution'])
        self.assertEqual(replay['outcomes'], {'pass': 14})
        for altered in ({'license_approval':True}, {'results':results[1:]}, {'results':results[::-1]}):
            with self.subTest(altered=tuple(altered)), self.assertRaises(ValueError):
                corpus.replay(self.rows, self.digest, {**report, **altered})
        results[0]['observed']['inventory']['modules'][0]['dependencies'].append(1)
        with self.assertRaisesRegex(ValueError, 'verdict'):
            corpus.replay(self.rows, self.digest, report)
        results[0]['pass'] = False
        report.update(corpus.summary(results))
        self.assertEqual(corpus.replay(self.rows, self.digest, report)['outcomes'], {'pass': 13, 'fail': 1})

    def test_candidate_status_and_static_diagnostic_case_counts(self):
        fixtures = [fixture for row in self.rows for fixture in row['cases']]
        self.assertEqual(len({fixture['id'] for fixture in fixtures}), 14)
        self.assertEqual(Counter(fixture['expected'].get('diagnostic_code') for fixture in fixtures),
                         {None:11, 'E0041':1, 'E0015':1, 'E0038':1})
        for row in self.rows:
            self.assertEqual(row['compiler'], corpus.release.PIN)
            self.assertEqual(row['license_status'], 'pending_review')
            self.assertEqual(row['validation'], {'status':'pending'})

    def test_canonical_reader_rejects_changed_fixtures(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'bad.jsonl'
            for data in (b'', corpus.DATA.read_bytes() + b'\n', b'x' * (corpus.MAX_BYTES + 1)):
                path.write_bytes(data)
                with self.assertRaisesRegex(ValueError, 'canonical'):
                    corpus.check(path)


if __name__ == '__main__':
    unittest.main()
