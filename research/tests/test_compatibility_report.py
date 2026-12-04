import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from compatibility import (BASELINE,TARGET,REVIEWED_HEAD,build_cases,case_inventory,compare,verify_report,read_report,pin)

OK={'exit_code':0,'stdout':'42\n','stderr':''}
BAD={'exit_code':0,'stdout':'wrong\n','stderr':''}
INFRA={'status':'infrastructure_error','reason':'timeout'}
ARGS=['exec','--max-steps','100000','--','/input.srp']

def meta(lock,ch):
    return {'compiler':pin(lock),'archive_sha256':lock['linux_x64']['sha256'],
            'image':'sha256:'+ch*64,'binary_sha256':ch*64,'base':'ubuntu:24.04'}

class CompatibilityReportTests(unittest.TestCase):
    def setUp(self):
        seed=[{'id':'s1','compiler':pin(BASELINE),'split':'train','code':'print(6 * 7);\n','stdin':'','expected':copy.deepcopy(OK)}]
        curated=[{'id':'t1','compiler':pin(BASELINE),'reference':'pure funcra f() -> integer { return 42; }\n','cases':[{'id':'c1','harness':'print(f());\n','expected':copy.deepcopy(OK)}]}]
        self.cases=build_cases(seed,curated)
        self.old=meta(BASELINE,'a');self.new=meta(TARGET,'b')
        digest,counts=case_inventory(self.cases)
        self.inventory={'schema_version':1,'repository_head':REVIEWED_HEAD,'repository_worktree_status':'',
                        'candidate_sha256':{'seed':'1'*64,'curated':'2'*64},
                        'source_file_sha256':{'scarp_data/core.py':'3'*64,'config/compiler.json':'4'*64},
                        'case_inventory_sha256':digest,'case_counts':counts,'baseline_release':BASELINE,'target_release':TARGET}

    def executor(self,old=OK,new=OK):
        def run(image,args,stdin='',code=None):
            if args==['--version']:return {'exit_code':0,'stdout':'scarp '+(BASELINE if image==self.old['image'] else TARGET)['version']+'\n','stderr':''}
            if code=='print(42);\n':return copy.deepcopy(OK)
            return copy.deepcopy(old if image==self.old['image'] else new)
        return Mock(side_effect=run)
    def report(self,old=OK,new=OK):
        return copy.deepcopy({**self.inventory,'status':'executed','compiler_execution':True,
                'baseline_attestation':self.old,'target_attestation':self.new,
                **compare(self.cases,self.old,self.new,self.executor(old,new),ARGS)})
    def inventory_report(self):return copy.deepcopy({**self.inventory,'status':'inventory_only','compiler_execution':False})
    def verify(self,r):return verify_report(self.cases,self.inventory,r)
    def test_valid_inventory(self):
        result=self.verify(self.inventory_report());self.assertFalse(result['compiler_execution']);self.assertEqual(result['status'],'inventory_only')
    def test_valid_execution(self):
        result=self.verify(self.report());self.assertTrue(result['all_compatible']);self.assertEqual(result['counts'],{'compatible':2});self.assertEqual(result['evidence_authenticity'],'not independently established')
    def test_target_regressions(self):
        result=self.verify(self.report(new=BAD));self.assertFalse(result['all_compatible']);self.assertEqual(result['counts'],{'target_mismatch':2})
    def test_baseline_mismatch(self):
        result=self.verify(self.report(old=BAD));self.assertEqual(result['counts'],{'baseline_mismatch_target_matches':2});self.assertFalse(result['all_compatible'])
    def test_infrastructure_error(self):
        result=self.verify(self.report(new=INFRA));self.assertEqual(result['counts'],{'infrastructure_error':2});self.assertFalse(result['all_compatible'])
    def test_stale_candidate(self):
        r=self.report();r['candidate_sha256']['curated']='0'*64
        with self.assertRaisesRegex(ValueError,'independent checkout'):self.verify(r)
    def test_changed_source(self):
        r=self.report();r['source_file_sha256']['scarp_data/core.py']='0'*64
        with self.assertRaisesRegex(ValueError,'independent checkout'):self.verify(r)
    def test_changed_worktree(self):
        r=self.report();r['repository_worktree_status']=' M scarp_data/core.py'
        with self.assertRaisesRegex(ValueError,'independent checkout'):self.verify(r)
    def test_changed_head(self):
        r=self.report();r['repository_head']='0'*40
        with self.assertRaisesRegex(ValueError,'independent checkout'):self.verify(r)
    def test_replayed_case(self):
        r=self.report();r['results'][0]=r['results'][1]
        with self.assertRaisesRegex(ValueError,'case evidence identity'):self.verify(r)
    def test_missing_case(self):
        r=self.report();r['results'].pop()
        with self.assertRaisesRegex(ValueError,'case evidence'):self.verify(r)
    def test_swapped_case_order(self):
        r=self.report();r['results'].reverse()
        with self.assertRaisesRegex(ValueError,'case evidence identity'):self.verify(r)
    def test_changed_expected(self):
        r=self.report();r['results'][0]['expected']=BAD
        with self.assertRaisesRegex(ValueError,'expectation'):self.verify(r)
    def test_case_hash(self):
        r=self.report();r['results'][0]['case_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'identity'):self.verify(r)
    def test_false_pass(self):
        r=self.report();r['results'][0]['target']=BAD
        with self.assertRaisesRegex(ValueError,'contradicts'):self.verify(r)
    def test_wrong_summary_count(self):
        r=self.report();r['counts']['compatible']=3
        with self.assertRaisesRegex(ValueError,'summary'):self.verify(r)
    def test_float_summary_count(self):
        r=self.report();r['counts']['compatible']=2.0
        with self.assertRaisesRegex(ValueError,'summary'):self.verify(r)
    def test_integer_as_boolean(self):
        r=self.report();r['all_compatible']=1
        with self.assertRaisesRegex(ValueError,'summary'):self.verify(r)
    def test_wrong_version(self):
        r=self.report();r['target_attestation']['compiler']=pin(BASELINE)
        with self.assertRaisesRegex(ValueError,'attestation'):self.verify(r)
    def test_same_image(self):
        r=self.report();r['target_attestation']['image']=r['baseline_attestation']['image']
        with self.assertRaisesRegex(ValueError,'must differ'):self.verify(r)
    def test_invalid_base(self):
        r=self.report();r['target_attestation']['base']='ubuntu:latest'
        with self.assertRaisesRegex(ValueError,'base image'):self.verify(r)
    def test_inventory_cannot_claim_execution(self):
        r=self.inventory_report();r['compiler_execution']=True
        with self.assertRaisesRegex(ValueError,'cannot claim'):self.verify(r)
    def test_no_invented_authenticity(self):
        r=self.report();r['evidence_authenticity']='verified'
        with self.assertRaisesRegex(ValueError,'authenticity'):self.verify(r)
    def test_invalid_independent_inventory(self):
        self.inventory['source_file_sha256']['../../a.py']='0'*64
        with self.assertRaisesRegex(ValueError,'unexpected source'):self.verify(self.inventory_report())
    def test_missing_independent_digest(self):
        del self.inventory['candidate_sha256']['seed']
        with self.assertRaisesRegex(ValueError,'candidate digests'):self.verify(self.inventory_report())
    def test_inventory_bound_to_cases(self):
        self.cases[0]['code']+='\nprint(1);'
        with self.assertRaisesRegex(ValueError,'does not match cases'):self.verify(self.inventory_report())
    def test_duplicate_inventory_case(self):
        self.cases.append(self.cases[0])
        with self.assertRaisesRegex(ValueError,'duplicate'):self.verify(self.inventory_report())
    def test_report_parser_rejects_duplicate_keys_and_nan(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'report.json'
            for bad in ('{"x":1,"x":2}','{"x":NaN}','{"x":Infinity}'):
                with self.subTest(bad=bad),self.assertRaises(ValueError):
                    p.write_text(bad,encoding='utf-8');read_report(p)

if __name__=='__main__':unittest.main()
