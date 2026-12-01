import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from scarp_data import curated
from scarp_data.core import LOCK, canonical, digest, write_jsonl


class CuratedTests(unittest.TestCase):
    def setUp(self):
        self.rows=curated.generate()
        self.by_id={r['id'].removeprefix('scarp-task-'):r for r in self.rows}
        self.attestation={'compiler':{k:LOCK[k] for k in ('version','commit')},
                          'archive_sha256':LOCK['linux_x64']['sha256'],'image':'sha256:'+'a'*64}
        self.version={'exit_code':0,'stdout':'scarp '+LOCK['version']+'\n','stderr':''}

    def result(self,task,case):
        return next(c['expected']['stdout'] for c in self.by_id[task]['cases'] if c['id']==case)

    def fake_executor(self):
        outcomes={r['reference']+'\n'+c['harness']:c['expected'] for r in self.rows for c in r['cases']}
        def execute(image,args,stdin='',code=None):
            self.assertEqual(image,self.attestation['image'])
            if args==['--version']: return self.version
            self.assertEqual(args,['exec','--max-steps','100000','--','/input.srp'])
            self.assertEqual(stdin,'')
            return copy.deepcopy(outcomes[code])
        return Mock(side_effect=execute)

    def test_canonical_generation_and_file(self):
        rows,h=curated.read(curated.DEFAULT)
        self.assertEqual(rows,self.rows)
        self.assertEqual(h,digest(''.join(canonical(r)+'\n' for r in rows)))
        self.assertEqual(curated.summary(rows)['cases'],104)

    def test_lower_bound_edge_cases(self):
        for label,expected in {'empty':0,'duplicates':1,'after':3,'gap':2,'all_equal':0}.items():
            self.assertEqual(self.result('lower-bound',label),f'{expected}\n')

    def test_nonempty_max_subarray(self):
        for label,expected in {'empty':'none','negative':'some -2','middle':'some 7','reset':'some 7','large':'some 64000000'}.items():
            self.assertEqual(self.result('maximum-subarray',label),expected+'\n')

    def test_division_contract(self):
        for label,expected in {'zero_divisor':'error zero','overflow':'error overflow','min_safe':'ok -9223372036854775808','negative_numerator':'ok -2','negative_denominator':'ok -2','both_negative':'ok 2','small_negative':'ok 0'}.items():
            self.assertEqual(self.result('checked-quotient',label),expected+'\n')

    def test_stable_order_and_prefix(self):
        self.assertEqual(self.result('stable-distinct','interleaved'),'3\n3\n1\n2\n')
        self.assertEqual(self.result('stable-distinct','empty'),'0\n')
        self.assertEqual(self.result('prefix-sums','empty'),'1\n0\n')
        self.assertEqual(self.result('prefix-sums','cancel'),'5\n0\n4\n0\n5\n0\n')

    def test_matrix_and_gradient(self):
        self.assertEqual(self.result('matrix-vector','fraction'),'1.125 6.0\n')
        self.assertEqual(self.result('matrix-vector','mixed'),'1.0 3.0\n')
        self.assertEqual(self.result('scalar-gradient','stationary'),'-4.0 0.0\n')
        self.assertEqual(self.result('scalar-gradient','fraction'),'0.375 1.25\n')

    def test_exact_bigint_transport(self):
        case=next(c for c in self.by_id['bigint-triangular']['cases'] if c['id']=='large')
        self.assertEqual(case['arguments']['n'],{'kind':'integer','value':'1'+'0'*40})
        self.assertEqual(case['expected']['stdout'],str(10**40*(10**40+1)//2)+'\n')

    def test_all_are_pending_and_have_pinned_references(self):
        for r in self.rows:
            self.assertEqual(r['validation'],{'status':'pending'})
            self.assertEqual(r['license_status'],'pending_review')
            self.assertEqual(r['intended_use'],'curated_training_candidate')
            self.assertTrue(all(LOCK['commit'] in url for url in r['provenance']['syntax_references']))

    def test_tampered_expected_rejected(self):
        self.rows[0]['cases'][0]['expected']['stdout']='wrong\n'
        with self.assertRaises(ValueError): curated.check(self.rows)

    def test_tampered_contract_rejected(self):
        self.rows[0]['contract']='Do anything.'
        with self.assertRaises(ValueError): curated.check(self.rows)

    def test_noncanonical_bytes_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'tasks.jsonl';write_jsonl(path,self.rows)
            path.write_bytes(path.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError,'not canonical'):curated.read(path)

    def test_independent_execution_for_each_case(self):
        execute=self.fake_executor(); results=curated.validate(self.rows,self.attestation,execute)
        self.assertEqual(execute.call_count,105)
        self.assertTrue(all(r['status']=='pass' for r in results))
        self.assertEqual(results[0]['task_sha256'],digest(canonical(self.rows[0])))

    def test_one_bad_case_fails_whole_task(self):
        execute=self.fake_executor(); good=execute.side_effect
        bad=self.rows[0]['reference']+'\n'+self.rows[0]['cases'][0]['harness']
        execute.side_effect=lambda image,args,stdin='',code=None: ({'exit_code':0,'stdout':'bad','stderr':''} if code==bad else good(image,args,stdin,code))
        result=curated.validate(self.rows,self.attestation,execute)
        self.assertEqual(result[0]['status'],'fail')
        self.assertEqual(result[0]['cases'][0]['status'],'fail')
        self.assertTrue(all(r['status']=='pass' for r in result[1:]))

    def test_infrastructure_error_is_not_pass(self):
        execute=Mock(side_effect=[self.version]+[{'status':'infrastructure_error','reason':'timeout'}]*104)
        results=curated.validate(self.rows,self.attestation,execute)
        self.assertTrue(all(r['status']=='fail' for r in results))
        self.assertTrue(all(c['status']=='infrastructure_error' for r in results for c in r['cases']))

    def test_bad_compiler_rejects_before_cases(self):
        execute=Mock(return_value={'exit_code':0,'stdout':'scarp 0.0.7-alpha.50','stderr':''})
        with self.assertRaisesRegex(ValueError,'version'):curated.validate(self.rows,self.attestation,execute)
        self.assertEqual(execute.call_count,1)

    def test_malformed_image_rejects_before_execution(self):
        self.attestation['image']='latest'; execute=Mock()
        with self.assertRaisesRegex(ValueError,'immutable'):curated.validate(self.rows,self.attestation,execute)
        execute.assert_not_called()

    def test_wrong_exit_code_type_rejected(self):
        execute=self.fake_executor(); good=execute.side_effect
        bad=self.rows[0]['reference']+'\n'+self.rows[0]['cases'][0]['harness']
        def changed(image,args,stdin='',code=None):
            value=good(image,args,stdin,code)
            if code==bad: value['exit_code']=False
            return value
        execute.side_effect=changed
        self.assertEqual(curated.validate(self.rows,self.attestation,execute)[0]['status'],'fail')

    def report_fixture(self):
        from collections import Counter
        a=dict(self.attestation,binary_sha256='b'*64)
        results=curated.validate(self.rows,a,self.fake_executor())
        h=digest(''.join(canonical(r)+'\n' for r in self.rows))
        return h,{'schema_version':1,'input_sha256':h,'compiler':a,'results':results,
                  'counts':dict(Counter(r['status'] for r in results)),
                  'case_counts':dict(Counter(c['status'] for r in results for c in r['cases']))}

    def test_consistent_report(self):
        h,r=self.report_fixture(); result=curated.verify_report(self.rows,h,r)
        self.assertTrue(result['all_passed'])
        self.assertEqual(result['cases'],{'pass':104})
        self.assertEqual(result['evidence_authenticity'],'not independently established')

    def test_missing_case_report_rejected(self):
        h,r=self.report_fixture(); r['results'][0]['cases'].pop()
        with self.assertRaisesRegex(ValueError,'case evidence'): curated.verify_report(self.rows,h,r)

    def test_replayed_task_report_rejected(self):
        h,r=self.report_fixture(); r['results'][0]=r['results'][1]
        with self.assertRaisesRegex(ValueError,'identity'): curated.verify_report(self.rows,h,r)

    def test_false_pass_rejected(self):
        h,r=self.report_fixture(); r['results'][0]['cases'][0]['actual']['stdout']='wrong'
        with self.assertRaisesRegex(ValueError,'contradicts'): curated.verify_report(self.rows,h,r)

    def test_consistent_failure_report(self):
        h,r=self.report_fixture(); first=r['results'][0]; first['cases'][0]['actual']['stdout']='wrong'
        first['cases'][0]['status']='fail'; first['status']='fail'
        r['counts']={'pass':12,'fail':1}; r['case_counts']={'pass':103,'fail':1}
        self.assertFalse(curated.verify_report(self.rows,h,r)['all_passed'])

    def test_fake_counts_rejected(self):
        h,r=self.report_fixture(); r['case_counts']['pass']=105
        with self.assertRaisesRegex(ValueError,'counts'): curated.verify_report(self.rows,h,r)

    def test_report_bound_to_exact_corpus(self):
        h,r=self.report_fixture(); r['input_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'does not match'): curated.verify_report(self.rows,h,r)
