import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
import release_corpus as c
from release_diagnostics import locate
from compatibility import TARGET, pin


def diagnostic(code='E0015', **changes):
    obj={'schema_version':1,'severity':'error','code':code,'message':'fixture diagnostic',
         'span_encoding':'utf-8-bytes','column_encoding':'unicode-scalar','position_base':1,
         'primary':None,'related':[],'help':None}
    obj.update(changes)
    return {'exit_code':1,'stdout':'','stderr':json.dumps(obj)+'\n'}


def expected_actual(expected):
    if expected['mode'] != 'verify_diagnostic':
        return {k: expected[k] for k in ('exit_code', 'stdout', 'stderr')}
    change = {}
    if 'locations' in expected:
        locations = expected['locations']
        change = {'primary': {'path': '/input.srp', **locations['primary']},
                  'related': [{'message': 'related declaration',
                               'location': {'path': '/input.srp', **location}}
                              for location in locations['related']]}
    return diagnostic(expected['diagnostic_code'], **change)


class CorpusTests(unittest.TestCase):
    def setUp(self):
        self.rows=c.generate(); self.by_id={r['id'].removeprefix('scarp-v008-'):r for r in self.rows}
    def expected(self, record, case):
        return next(k['expected']['stdout'] for k in self.by_id[record]['cases'] if k['id']==case)
    def test_count(self):
        self.assertEqual(c.inventory(self.rows),{'records':28,'cases':111,'categories':{'code_generation':10,'diagnostic_repair':18},'diagnostic_cases':18,'compiler_verified_records':0,'license_approved_records':0})
    def test_generated_bytes(self):
        self.assertEqual(c.check(c.DATA)[0],self.rows)
        self.assertEqual(c.bytes_for(self.rows),c.bytes_for(c.generate()))
        self.assertEqual(json.loads(c.bytes_for(self.rows).splitlines()[0]),self.rows[0])
    def test_all_pending(self):
        for r in self.rows:
            self.assertEqual(r['compiler'],pin(TARGET)); self.assertEqual(r['validation'],{'status':'pending'}); self.assertEqual(r['license_status'],'pending_review')
            self.assertTrue(all(pin(TARGET)['commit'] in s['url'] and len(s['git_blob_sha'])==40 for s in r['provenance']['source_references']))
    def test_list_boundaries(self):
        for i in ('empty','negative','one_past','minimum','maximum'):
            self.assertEqual(self.expected('safe-list-index',i),'missing\n')
        self.assertEqual(self.expected('safe-list-index','zero_value'),'found 0\n')
        self.assertEqual(self.expected('safe-list-index','last'),'found -7\n')
    def test_false_and_empty_are_found(self):
        self.assertEqual(self.expected('fixed-array-signal','first_false'),'found false\n')
        self.assertEqual(self.expected('fixed-array-signal','empty_string'),'found \n')
    def test_map_key_type_and_case(self):
        self.assertEqual(self.expected('generic-map-lookup','boolean_false'),'found 0\n')
        self.assertEqual(self.expected('generic-map-lookup','string_false'),'found false\n')
        self.assertEqual(self.expected('generic-map-lookup','string_case'),'missing\n')
        self.assertEqual(self.expected('generic-map-lookup','unicode'),'found 9\n')
    def test_nested_lookup(self):
        for i in ('missing_key','empty_list','negative','one_past','empty_map'):
            self.assertEqual(self.expected('nested-cell-lookup',i),'missing\n')
        self.assertEqual(self.expected('nested-cell-lookup','multiple_keys'),'found 8\n')
    def test_persistence_and_existing_zero(self):
        self.assertEqual(self.expected('persistent-insert-missing','present_zero'),'1 1\ntrue 0 0\n')
        self.assertEqual(self.expected('persistent-insert-missing','new_key'),'1 2\ntrue 1 1\nfalse 0 2\n')
    def test_exact_number_theory_boundaries(self):
        self.assertEqual(self.expected('euclidean-phase','minimum'), '9223372036854775806\n')
        self.assertEqual(self.expected('euclidean-phase','no_overflow'), '9223372036854775806\n')
        self.assertEqual(self.expected('exact-fraction-order','below_float_resolution'), '1\n')
        self.assertEqual(self.expected('exact-fraction-order','equivalent'), '0\n')
        self.assertEqual(self.expected('bigint-binomial','beyond_i64'), '14226520737620288370\n')
        self.assertEqual(self.expected('bigint-binomial','largest_center'),
                         '90548514656103281165404177077484163874504589675413336841320\n')

    def test_word_updates_preserve_unselected_bits(self):
        self.assertEqual(self.expected('signed-word-nibble-replace','set_sign'), '-9223372036854775808\n')
        self.assertEqual(self.expected('signed-word-nibble-replace','clear_sign'), '0\n')
        self.assertEqual(self.expected('signed-word-nibble-replace','overwrite'), '-1\n')
        for row in self.by_id['signed-word-nibble-replace']['cases']:
            args = row['arguments']
            word, offset, field = (int(args[key]) for key in ('word', 'offset', 'field'))
            result = int(row['expected']['stdout'])
            self.assertEqual((result >> offset) & 15, field)
            self.assertEqual((result ^ word) & ~(15 << offset) & (2**64 - 1), 0)

    def test_row_gram_symmetry_and_strides(self):
        self.assertEqual(self.expected('tensor-row-gram','third_feature'), '4.0 -6.0 -6.0 9.0\n')
        self.assertEqual(self.expected('tensor-row-gram','cancelling'), '3.0 0.0 0.0 6.0\n')
        for row in self.by_id['tensor-row-gram']['cases']:
            a, b, c_, d = map(float, row['expected']['stdout'].split())
            self.assertEqual(b, c_)
            self.assertGreaterEqual(a*d - b*c_, 0)

    def test_repair_pairs(self):
        for r in self.rows:
            if r['category']=='diagnostic_repair':
                broken,fixed=r['cases']
                self.assertEqual(broken['expected']['mode'],'verify_diagnostic')
                self.assertEqual(fixed['expected']['mode'],'exec_exact')
                self.assertNotEqual(broken['source'],fixed['source'])
                if 'locations' not in broken['expected']:
                    self.assertEqual(fixed['expected'],c.success('ok\n'))
    def test_tamper(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'corpus.jsonl'; rows=copy.deepcopy(self.rows); rows[0]['cases'][0]['expected']['stdout']='tampered'; p.write_bytes(c.bytes_for(rows))
            with self.assertRaisesRegex(ValueError,'canonical'): c.check(p)
    def test_missing_or_extra_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'corpus.jsonl'; p.write_bytes(c.bytes_for(self.rows)+b'\n')
            with self.assertRaises(ValueError): c.check(p)
    def test_python_negative_index_not_accepted(self):
        self.assertEqual(c.lookup_oracle([10,20],-1),'missing\n')
    def test_literal_type_is_strict(self):
        for value in (1.0,None,2**63):
            with self.assertRaises(ValueError): c.text(value)
        self.assertEqual(c.text(True),'true'); self.assertEqual(c.text('a"\\b'),'"a\\"\\\\b"')


class DiagnosticTests(unittest.TestCase):
    def test_correct_code(self): self.assertEqual(c.match_outcome(c.failure('E0015'),diagnostic()),'pass')
    def test_wrong_code(self): self.assertEqual(c.match_outcome(c.failure('E0015'),diagnostic('E0024')),'fail')
    def test_wrong_exit(self): self.assertEqual(c.match_outcome(c.failure('E0015'),dict(diagnostic(),exit_code=0)),'fail')
    def test_stdout_leak(self): self.assertEqual(c.match_outcome(c.failure('E0015'),dict(diagnostic(),stdout='unwanted\n')),'fail')
    def test_false_version(self): self.assertEqual(c.match_outcome(c.failure('E0015'),diagnostic(schema_version=True)),'fail')
    def test_float_version(self): self.assertEqual(c.match_outcome(c.failure('E0015'),diagnostic(schema_version=1.0)),'fail')
    def test_null_code(self): self.assertEqual(c.match_outcome(c.failure('E0015'),diagnostic(None)),'fail')
    def test_wrong_severity(self): self.assertEqual(c.match_outcome(c.failure('E0015'),diagnostic(severity='warning')),'fail')
    def test_wrong_encoding(self): self.assertEqual(c.match_outcome(c.failure('E0015'),diagnostic(span_encoding='characters')),'fail')
    def test_wrong_position_base(self): self.assertEqual(c.match_outcome(c.failure('E0015'),diagnostic(position_base=True)),'fail')
    def test_nonfinite_value(self): self.assertEqual(c.match_outcome(c.failure('E0015'),diagnostic(help=float('nan'))),'fail')
    def test_blank_message(self): self.assertEqual(c.match_outcome(c.failure('E0015'),diagnostic(message=' ')),'fail')
    def test_multiple_objects(self): self.assertEqual(c.match_outcome(c.failure('E0015'),dict(diagnostic(),stderr=diagnostic()['stderr']*2)),'fail')
    def test_duplicate_key(self): self.assertEqual(c.match_outcome(c.failure('E0015'),dict(diagnostic(),stderr=diagnostic()['stderr'].replace('"code":','"code":"E0015", "code":'))),'fail')
    def test_text_diagnostic(self): self.assertEqual(c.match_outcome(c.failure('E0015'),dict(diagnostic(),stderr='E0015')),'fail')
    def test_infrastructure_is_separate(self): self.assertEqual(c.match_outcome(c.failure('E0015'),{'status':'infrastructure_error','reason':'timeout'}),'infrastructure_error')
    def test_bool_exit_is_malformed(self):
        with self.assertRaises(ValueError): c.match_outcome(c.success(''),{'exit_code':False,'stdout':'','stderr':''})
    def test_exact_output(self): self.assertEqual(c.match_outcome(c.success('ok\n'),{'exit_code':0,'stdout':'ok','stderr':''}),'fail')


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        self.rows=c.generate(); self.att={'compiler':pin(TARGET),'archive_sha256':TARGET['linux_x64']['sha256'],'binary_sha256':'b'*64,'image':'sha256:'+'a'*64}
        self.outcomes={c.program(r,k):k['expected'] for r in self.rows for k in r['cases']}
    def execute(self,image,args,stdin='',code=None):
        self.assertEqual(image,self.att['image']); self.assertEqual(stdin,'')
        if args==['--version']: return {'exit_code':0,'stdout':'scarp '+TARGET['version']+'\n','stderr':''}
        if code=='print(42);\n': return {'exit_code':0,'stdout':'42\n' if args==c.RUN_ARGS else '', 'stderr':''}
        if code=='bind n: integer = "x";\n': return diagnostic()
        e=self.outcomes[code]; self.assertEqual(args,c.VERIFY_ARGS if e['mode']=='verify_diagnostic' else c.RUN_ARGS)
        return expected_actual(e)
    def test_all_cases_executed_individually(self):
        run=Mock(side_effect=self.execute); report=c.evaluate(self.rows,self.att,run)
        self.assertEqual(run.call_count,115); self.assertTrue(report['all_passed']); self.assertEqual(report['cases'],{'pass':111}); self.assertEqual(report['records'],{'pass':28})
    def test_failure_rejects_whole_record(self):
        bad=c.program(self.rows[0],self.rows[0]['cases'][0]); report=c.evaluate(self.rows,self.att,lambda image,args,stdin='',code=None: {'exit_code':0,'stdout':'wrong','stderr':''} if code==bad else self.execute(image,args,stdin,code))
        self.assertFalse(report['all_passed']); self.assertEqual(report['records'],{'fail':1,'pass':27}); self.assertEqual(report['cases']['fail'],1)
    def test_bad_verifier_preflight(self):
        def run(image,args,stdin='',code=None):
            if args==c.VERIFY_ARGS and code=='print(42);\n': return {'exit_code':0,'stdout':'42\n','stderr':''}
            return self.execute(image,args,stdin,code)
        with self.assertRaisesRegex(ValueError,'static verification'): c.evaluate(self.rows,self.att,run)
    def test_bad_diagnostic_preflight(self):
        def run(image,args,stdin='',code=None):
            if code=='bind n: integer = "x";\n': return diagnostic('E0024')
            return self.execute(image,args,stdin,code)
        with self.assertRaisesRegex(ValueError,'diagnostic preflight'): c.evaluate(self.rows,self.att,run)
    def test_invalid_pin(self):
        run=Mock(side_effect=self.execute); self.att['compiler']['version']='0.0.7-alpha.5'
        with self.assertRaises(ValueError): c.evaluate(self.rows,self.att,run)
        run.assert_not_called()
    def test_infrastructure_failure_not_a_diagnostic_pass(self):
        bad=c.program(self.rows[0],self.rows[0]['cases'][0]); report=c.evaluate(self.rows,self.att,lambda image,args,stdin='',code=None: {'status':'infrastructure_error','reason':'timeout'} if code==bad else self.execute(image,args,stdin,code))
        self.assertEqual(report['cases']['infrastructure_error'],1); self.assertFalse(report['all_passed'])


    def report(self):
        digest=c.sha(c.bytes_for(self.rows))
        return digest,{'schema_version':1,'corpus_sha256':digest,'compiler':copy.deepcopy(TARGET),
                       'attestation':copy.deepcopy(self.att),**c.evaluate(self.rows,self.att,self.execute)}
    def test_report_consistency(self):
        digest,report=self.report(); result=c.verify_report(self.rows,digest,report)
        self.assertTrue(result['all_passed']); self.assertEqual(result['evidence_authenticity'],'not independently established')
    def test_report_wrong_corpus(self):
        digest,report=self.report(); report['corpus_sha256']='0'*64
        with self.assertRaises(ValueError): c.verify_report(self.rows,digest,report)
    def test_report_cannot_downgrade_location_expectation(self):
        digest, report = self.report()
        report = copy.deepcopy(report)
        row = next(r for r in report['results'] if r['id']=='scarp-v008-immutable-write-span')
        del row['cases'][0]['expected']['locations']
        with self.assertRaisesRegex(ValueError,'report case identity'):
            c.verify_report(self.rows,digest,report)
    def test_report_wrong_binary(self):
        digest,report=self.report(); report['attestation']['binary_sha256']='wrong'
        with self.assertRaises(ValueError): c.verify_report(self.rows,digest,report)
    def test_report_replayed_record(self):
        digest,report=self.report(); report['results'][0]=report['results'][1]
        with self.assertRaises(ValueError): c.verify_report(self.rows,digest,report)
    def test_report_missing_case(self):
        digest,report=self.report(); report['results'][0]['cases'].pop()
        with self.assertRaises(ValueError): c.verify_report(self.rows,digest,report)
    def test_report_changed_source(self):
        digest,report=self.report(); report['results'][0]['cases'][0]['source_sha256']='f'*64
        with self.assertRaises(ValueError): c.verify_report(self.rows,digest,report)
    def test_report_false_pass(self):
        digest,report=self.report(); report['results'][0]['cases'][0]['actual']['stderr']='not a diagnostic'
        with self.assertRaises(ValueError): c.verify_report(self.rows,digest,report)
    def test_report_float_count(self):
        digest,report=self.report(); report['cases']['pass']=111.0
        with self.assertRaises(ValueError): c.verify_report(self.rows,digest,report)
    def test_report_fake_authenticity(self):
        digest,report=self.report(); report['evidence_authenticity']='verified'
        with self.assertRaises(ValueError): c.verify_report(self.rows,digest,report)
    def test_report_consistent_failure(self):
        digest,report=self.report(); first=report['results'][0]; first['cases'][0]['actual']['stderr']='not a diagnostic'; first['cases'][0]['status']='fail';first['status']='fail'
        report['records']={'pass':27,'fail':1};report['cases']={'pass':110,'fail':1};report['all_passed']=False
        self.assertFalse(c.verify_report(self.rows,digest,report)['all_passed'])


if __name__=='__main__': unittest.main()
