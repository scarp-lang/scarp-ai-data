import json
import unittest

import release_corpus as corpus
from release_diagnostics import locate
from test_release_corpus import expected_actual


class LocationsTests(unittest.TestCase):
    def setUp(self):
        rows = corpus.generate()
        self.by_id = {r['id'].removeprefix('scarp-v008-'): r for r in rows}
        self.expected = self.by_id['immutable-write-span']['cases'][0]['expected']

    def mutate(self, mutate):
        outcome = expected_actual(self.expected)
        value = json.loads(outcome['stderr'])
        mutate(value)
        outcome['stderr'] = json.dumps(value)
        return corpus.match_outcome(self.expected, outcome)

    def test_checked_in_repair_has_distinct_original_and_replacement(self):
        records = [r for r in self.by_id.values()
                   if 'locations' in r['cases'][0]['expected']]
        self.assertEqual(len(records), 10)
        self.assertEqual(len({r['cases'][0]['expected']['diagnostic_code'] for r in records}), 10)
        for row in records:
            broken, repaired = row['cases']
            self.assertNotEqual(broken['source'], repaired['source'])
            self.assertEqual(repaired['expected']['mode'], 'exec_exact')
            self.assertNotIn('«', broken['source'])
            self.assertNotIn('»', broken['source'])

    def test_location_coordinates_have_independent_golden_values(self):
        source, locations = locate('é\r\n🌍«p:x» = «r:é»;\n')
        self.assertEqual(source, 'é\r\n🌍x = é;\n')
        self.assertEqual(locations, {
            'primary': {'span': [8,9], 'start': {'line': 2,'column': 2},
                        'end': {'line': 2,'column': 3}},
            'related': [{'span': [12,15], 'start': {'line': 2,'column': 6},
                         'end': {'line': 2,'column': 8}}],
        })

    def test_eof_primary_is_zero_width_at_last_scalar(self):
        source, locations = locate('🌍é«p:»')
        self.assertEqual(source, '🌍é')
        self.assertEqual(locations['primary'], {
            'span':[6,6], 'start':{'line':1,'column':3}, 'end':{'line':1,'column':3},
        })

    def test_bad_template_is_rejected(self):
        for bad in ('no marker', '«p:a»«p:b»', '«p:a', '«p:a» «r:b'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                locate(bad)

    def test_accepts_another_staging_path_with_same_owner(self):
        def move(diag):
            diag['primary']['path'] = '/tmp/café/input.srp'
            diag['related'][0]['location']['path'] = diag['primary']['path']

        self.assertEqual(self.mutate(move), 'pass')

    def test_rejects_right_code_but_wrong_coordinates(self):
        def swap(diag):
            primary, related = diag['primary'], diag['related'][0]['location']
            diag['primary'], diag['related'][0]['location'] = related, primary

        mutations = [
            swap,
            lambda d: d['primary']['span'].__setitem__(0, d['primary']['span'][0] + 1),
            lambda d: d['primary']['start'].__setitem__('line', True),
            lambda d: d['primary']['end'].__setitem__('column', float(d['primary']['end']['column'])),
            lambda d: d.update(primary=None),
            lambda d: d.update(related=[]),
            lambda d: d['related'][0]['location'].update(path='/other.srp'),
            lambda d: d['related'][0].update(message=' '),
        ]
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                self.assertEqual(self.mutate(mutate), 'fail')
