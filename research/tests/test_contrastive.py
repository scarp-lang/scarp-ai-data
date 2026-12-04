import copy
from pathlib import Path
import tempfile
import unittest
from collections import Counter
from unittest.mock import Mock
import contrastive as c
import mutation_audit as m
from compatibility import BASELINE, pin

class ContrastiveTests(unittest.TestCase):
    def setUp(self):
        self.rows=c.generate()
        self.meta={'compiler':pin(BASELINE),'archive_sha256':BASELINE['linux_x64']['sha256'],'binary_sha256':'b'*64,'image':'sha256:'+'a'*64}

    def executor(self):
        results={r['reference']+'\n'+x['harness']:x['expected'] for r in self.rows for x in r['cases']}
        def run(image,args,stdin='',code=None):
            self.assertEqual(image,self.meta['image'])
            if args==['--version']:return {'exit_code':0,'stdout':'scarp '+BASELINE['version']+'\n','stderr':''}
            self.assertEqual(args,c.ARGS);self.assertEqual(stdin,'')
            if code=='print(42);\n':return {'exit_code':0,'stdout':'42\n','stderr':''}
            return copy.deepcopy(results[code])
        return Mock(side_effect=run)

    def report(self):return c.evaluate(self.rows,self.meta,self.executor())
    def test_canonical_corpus(self):
        rows,h=c.check(c.DATA);self.assertEqual(rows,self.rows);self.assertEqual(h,c.sha(c.bytes_for(rows)))
    def test_counts(self):
        self.assertEqual(len(self.rows),5);self.assertEqual(sum(len(r['cases']) for r in self.rows),50)
    def test_all_evaluation_only(self):
        self.assertTrue(all(r['split']=='evaluation_only' and r['intended_use']=='public_evaluation_candidate' and r['license_status']=='pending_review' and r['validation']=={'status':'pending'} for r in self.rows))
    def test_each_family_balanced(self):
        for r in self.rows:self.assertEqual(Counter(x['expected']['stdout'] for x in r['cases']),{'true\n':5,'false\n':5})
    def test_all_pairs_are_opposites(self):
        c.validate_structure(self.rows)
        for r in self.rows:
            groups={}
            for x in r['cases']:groups.setdefault(x['pair'],[]).append(x)
            self.assertEqual(len(groups),5)
            for pair in groups.values():
                a,b=[v['arguments'] for v in pair];self.assertEqual(sum(a[k]!=b[k] for k in a),1)
                self.assertNotEqual(pair[0]['expected'],pair[1]['expected'])
    def test_unique_programs(self):
        codes=[r['reference']+'\n'+x['harness'] for r in self.rows for x in r['cases']]
        self.assertEqual(len(set(codes)),50)
    def test_pinned_reference_metadata(self):
        for r in self.rows:
            for ref in r['provenance']['syntax_references']:
                self.assertIn(BASELINE['commit'],ref['url']);self.assertRegex(ref['git_blob'],r'^[a-f0-9]{40}$')
    def test_tampered_expected(self):
        self.rows[0]['cases'][0]['expected']['stdout']='false\n' if self.rows[0]['cases'][0]['expected']['stdout']=='true\n' else 'true\n'
        with self.assertRaisesRegex(ValueError,'oracle'):c.validate_structure(self.rows)
    def test_duplicate_source(self):
        self.rows[0]['cases'][1]['harness']=self.rows[0]['cases'][0]['harness']
        with self.assertRaisesRegex(ValueError,'duplicate source'):c.validate_structure(self.rows)
    def test_duplicate_case_id(self):
        self.rows[0]['cases'][1]['id']=self.rows[0]['cases'][0]['id']
        with self.assertRaisesRegex(ValueError,'duplicate case'):c.validate_structure(self.rows)
    def test_missing_partner(self):
        self.rows[0]['cases'].pop(0)
        with self.assertRaisesRegex(ValueError,'incomplete pair'):c.validate_structure(self.rows)
    def test_multiple_changed_inputs(self):
        r=self.rows[0];x=r['cases'][1];x['arguments']['n']='10';x['expected']=c.expected(c.ORACLES[r['id'].removeprefix('scarp-contrastive-')](c.arg_types(x['arguments'])))
        with self.assertRaisesRegex(ValueError,'exactly one'):c.validate_structure(self.rows)
    def test_unapproved_split(self):
        self.rows[0]['split']='train'
        with self.assertRaisesRegex(ValueError,'publication status'):c.validate_structure(self.rows)
    def test_canonical_byte_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'x.jsonl';p.write_bytes(c.bytes_for(self.rows)+b'\n')
            with self.assertRaisesRegex(ValueError,'noncanonical'):c.check(p)
    def test_exact_signed_truncation(self):
        for n,d,want in [(7,3,2),(-7,3,-2),(7,-3,-2),(-7,-3,2),(-1,3,0),(c.MIN_I64,1,c.MIN_I64)]:self.assertEqual(c.trunc(n,d),want)
        with self.assertRaises(ZeroDivisionError):c.trunc(1,0)
        with self.assertRaises(OverflowError):c.trunc(c.MIN_I64,-1)
    def test_no_self_certification(self):
        self.rows[0]['validation']={'status':'pass'}
        with self.assertRaisesRegex(ValueError,'publication status'):c.validate_structure(self.rows)
    def test_success_report(self):
        run=self.executor();report=c.evaluate(self.rows,self.meta,run);summary=c.verify_report(self.rows,report)
        self.assertEqual(run.call_count,52)
        self.assertEqual(summary,{'cases':{'pass':50},'pairs':{'pass':25},'records':{'pass':5},'all_passed':True})
    def test_one_failed_case_fails_pair(self):
        run=self.executor();good=run.side_effect;bad=self.rows[0]['reference']+'\n'+self.rows[0]['cases'][0]['harness']
        run.side_effect=lambda image,args,stdin='',code=None: {'exit_code':0,'stdout':'wrong\n','stderr':''} if code==bad else good(image,args,stdin,code)
        summary=c.verify_report(self.rows,c.evaluate(self.rows,self.meta,run))
        self.assertEqual(summary['pairs'],{'fail':1,'pass':24});self.assertFalse(summary['all_passed'])
    def test_infrastructure_error_fails_pair(self):
        run=self.executor();good=run.side_effect;bad=self.rows[0]['reference']+'\n'+self.rows[0]['cases'][0]['harness']
        run.side_effect=lambda image,args,stdin='',code=None: {'status':'infrastructure_error','reason':'timeout'} if code==bad else good(image,args,stdin,code)
        summary=c.verify_report(self.rows,c.evaluate(self.rows,self.meta,run));self.assertEqual(summary['pairs'],{'infrastructure_error':1,'pass':24});self.assertFalse(summary['all_passed'])
    def test_missing_result(self):
        report=self.report();report['results'].pop()
        with self.assertRaisesRegex(ValueError,'incomplete'):c.verify_report(self.rows,report)
    def test_replay_result(self):
        report=self.report();report['results'][0]=report['results'][1]
        with self.assertRaisesRegex(ValueError,'record evidence'):c.verify_report(self.rows,report)
    def test_changed_actual(self):
        report=self.report();report['results'][0]['cases'][0]['actual']['stdout']='tampered\n'
        with self.assertRaisesRegex(ValueError,'contradicts'):c.verify_report(self.rows,report)
    def test_source_digest(self):
        report=self.report();report['results'][0]['cases'][0]['source_sha256']='a'*64
        with self.assertRaisesRegex(ValueError,'case evidence'):c.verify_report(self.rows,report)
    def test_bad_pair_identity(self):
        report=self.report();report['results'][0]['cases'][0]['pair']='another-pair'
        with self.assertRaisesRegex(ValueError,'case evidence'):c.verify_report(self.rows,report)
    def test_bad_summary(self):
        report=self.report();report['summary']['pairs']={'pass':25.0}
        with self.assertRaisesRegex(ValueError,'summary'):c.verify_report(self.rows,report)
    def test_stale_corpus(self):
        report=self.report();report['corpus_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'identity'):c.verify_report(self.rows,report)
    def test_wrong_compiler(self):
        report=self.report();report['attestation']['archive_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'attestation'):c.verify_report(self.rows,report)
    def test_mock_evidence_remains_unauthenticated(self):self.assertEqual(self.report()['evidence_authenticity'],c.AUTH)
    def test_mutation_detection(self):
        result=m.audit(self.rows);self.assertEqual(result['mutants'],40);self.assertEqual(result['detected'],40);self.assertEqual(result['survivors'],0)
    def test_mutation_report_has_reproducible_detecting_cases(self):
        result=m.audit(self.rows);self.assertEqual(result,m.audit(self.rows));self.assertTrue(all(x['detecting_cases'] for x in result['results']))
    def test_eager_rhs_is_detected_by_zero_denominators(self):
        result=m.audit(self.rows)
        self.assertTrue(all(x['exception_cases'] for x in result['results'] if x['mutant']=='eager_rhs'))

if __name__=='__main__':unittest.main()
