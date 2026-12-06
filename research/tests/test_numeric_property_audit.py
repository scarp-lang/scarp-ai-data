import copy
from collections import Counter
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numeric_property_audit as audit
import release_corpus as corpus


class PropertyTests(unittest.TestCase):
    def setUp(self):
        self.rows = corpus.generate()
        self.cases = audit.prepare(self.rows)
        self.outcomes = {
            case['source']:{k:case['expected'][k] for k in ('exit_code','stdout','stderr')}
            for case in self.cases
        }
        self.mutants = {case['mutated_source']:case for case in self.cases}

    def reference(self, source):
        return self.outcomes[source]

    def test_deterministic_inventory_distinct_from_public_cases(self):
        self.assertEqual(self.cases,audit.prepare(self.rows))
        self.assertEqual(Counter(c['task'] for c in self.cases),
                         {task:audit.CASES_PER_TASK for task in audit.PROPERTIES})
        visible = {corpus.program(row,c) for row in self.rows for c in row['cases']}
        private = {c['source'] for c in self.cases}
        self.assertEqual(len(private),120)
        self.assertFalse(private & visible)
        self.assertEqual(corpus.sha(audit.canonical(self.cases).encode()),
                         'fdcfc315b9914526597b816c32d75a75a3110a701ef1100b82bdd148e5a06603')

    def test_boundary_inputs_really_exercise_signed_and_exact_semantics(self):
        by = {slug:[c for c in self.cases if c['task']==slug] for slug in audit.PROPERTIES}
        self.assertEqual(by['euclidean-phase'][0]['arguments'][0], audit.MIN)
        for task in by['euclidean-phase']:
            n,period = task['arguments']
            r = int(task['expected']['stdout'])
            self.assertEqual((n-r)%period,0)
            self.assertTrue(0<=r<period)
        for task in by['exact-fraction-order'][::3]:
            a,b,c,d = task['arguments']
            self.assertEqual(a/b,c/d)
            self.assertNotEqual(a*d,c*b)
            self.assertNotEqual(int(task['expected']['stdout']),0)
        self.assertTrue(any(int(c['expected']['stdout'])>audit.MAX for c in by['bigint-binomial']))
        self.assertEqual({c['arguments'][1] for c in by['signed-word-nibble-replace']}, set(range(0,64,4)))
        for task in by['tensor-row-gram']:
            a,b,c,d = map(float,task['expected']['stdout'].split())
            self.assertEqual(b,c)
            self.assertGreaterEqual(a*d-b*c,0)

    def test_wrong_reference_and_infrastructure_failures_are_visible(self):
        first, second = (self.cases[i]['source'] for i in range(2))
        def execute(source):
            if source == first:
                return {'exit_code':0,'stdout':'incorrect\n','stderr':''}
            if source == second:
                return {'status':'infrastructure_error','reason':'verification timed out'}
            if source in self.mutants:
                return {'exit_code':0,'stdout':'mutant\n','stderr':''}
            return self.reference(source)

        result = audit.audit(self.cases, execute)
        self.assertFalse(result['all_passed'])
        self.assertEqual(len(result['mutation_witnesses']),5)
        self.assertEqual(len(result['failures']),2)
        self.assertEqual(result['failures'][1]['actual']['status'],'infrastructure_error')

    def test_only_executable_wrong_behavior_is_a_mutation_witness(self):
        def execute(source):
            if source in self.mutants:
                return {'exit_code':1,'stdout':'','stderr':'invalid source'}
            return self.reference(source)
        report = audit.audit(self.cases, execute)
        self.assertFalse(report['all_passed'])
        self.assertEqual(report['mutation_witnesses'],{})
        self.assertEqual(report['missed_mutations'],sorted(audit.PROPERTIES))

    def test_report_passes_only_with_reference_and_mutation_witnesses(self):
        def execute(source):
            if source in self.mutants:
                return {'exit_code':0,'stdout':'mutant\n','stderr':''}
            return self.reference(source)
        report = audit.audit(self.cases, execute)
        self.assertTrue(report['all_passed'])
        self.assertEqual(report['passed'], {slug:24 for slug in audit.PROPERTIES})
        self.assertEqual(len(report['mutation_witnesses']),5)

    def test_changed_reference_mutation_site_requires_review(self):
        rows = copy.deepcopy(self.rows)
        task = next(r for r in rows if r['id']=='scarp-v008-euclidean-phase')
        task['reference'] = task['reference'].replace('    if rem < 0', '    if  rem < 0')
        with self.assertRaisesRegex(ValueError,'reviewed mutation target changed'):
            audit.prepare(rows)

    def test_archive_digest_mismatch_precedes_extraction(self):
        with tempfile.TemporaryDirectory() as location:
            root = Path(location)
            source = root/'other.tar.gz'
            source.write_bytes(b'not the release')
            with patch.object(audit.platform,'system',return_value='Linux'), \
                    patch.object(audit.platform,'machine',return_value='x86_64'), \
                    patch.object(audit.subprocess,'run') as execute:
                with self.assertRaisesRegex(ValueError,'archive digest differs'):
                    audit.checked_archive(source,root)
                execute.assert_not_called()
