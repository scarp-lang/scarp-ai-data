import copy
import unittest
from compatibility import BASELINE,TARGET,pin
import corpus_gate as gate
import release_corpus,contrastive


def pending(id_,compiler=BASELINE):
    return {'id':id_,'compiler':pin(compiler),'validation':{'status':'pending'},'license_status':'pending_review'}


class GateTests(unittest.TestCase):
    def setUp(self):
        self.seed=[dict(pending('seed-a'),split='train',code='print(1);',stdin=''),dict(pending('seed-b'),split='test',code='print(2);',stdin='')]
        self.curated=[dict(pending('curated-a'),intended_use='curated_training_candidate',reference='pure funcra f() -> integer { return 3; }\n',cases=[{'id':'a','harness':'print(f());'}])]
        self.release=release_corpus.generate();self.evaluation=contrastive.generate()
    def run_gate(self):return gate.audit(self.seed,self.curated,self.release,self.evaluation)
    def test_inventory(self):
        r=self.run_gate();self.assertTrue(r['isolation_passed']);self.assertEqual(r['record_count'],21);self.assertEqual(r['case_count'],109);self.assertFalse(r['compiler_execution']);self.assertFalse(r['license_approval'])
    def test_lexical_overlap_advisory(self):
        r=self.run_gate();self.assertEqual(len(r['lexical_overlap']),1);self.assertEqual(r['exact_overlap'],[])
    def test_exact_overlap_fails(self):
        self.seed[1]['code']='\r\nprint(1);\r\n';r=self.run_gate();self.assertFalse(r['isolation_passed']);self.assertEqual(len(r['exact_overlap']),1)
    def test_same_code_different_input_advisory(self):
        self.seed[1].update(code='print(1);',stdin='x\n');r=self.run_gate();self.assertTrue(r['isolation_passed']);self.assertEqual(len(r['source_overlap']),1)
    def test_cross_corpus_exact_overlap(self):
        row=self.evaluation[0];self.seed[0]['code']=row['reference']+'\n'+row['cases'][0]['harness'];self.assertFalse(self.run_gate()['isolation_passed'])
    def test_duplicate_record_id_across_groups(self):
        self.curated[0]['id']=self.seed[0]['id'];self.assertRaisesRegex(ValueError,'record ID',self.run_gate)
    def test_duplicate_case_id(self):
        self.curated[0]['cases']*=2;self.assertRaisesRegex(ValueError,'case ID',self.run_gate)
    def test_empty_case_list(self):
        self.curated[0]['cases']=[];self.assertRaisesRegex(ValueError,'empty case',self.run_gate)
    def test_wrong_release(self):
        self.release[0]['compiler']=pin(BASELINE);self.assertRaisesRegex(ValueError,'pin mismatch',self.run_gate)
    def test_evaluation_relabel(self):
        self.evaluation[0]['split']='train';self.assertRaisesRegex(ValueError,'boundary changed',self.run_gate)
    def test_candidate_cannot_self_certify(self):
        self.seed[0]['validation']={'status':'pass'};self.assertRaisesRegex(ValueError,'self-certify',self.run_gate)
    def test_license_requires_review(self):
        self.release[0]['license_status']='approved';self.assertRaisesRegex(ValueError,'self-certify',self.run_gate)
    def test_invalid_seed_split(self):
        self.seed[0]['split']='public';self.assertRaisesRegex(ValueError,'seed split',self.run_gate)
    def test_research_cannot_claim_other_split(self):
        self.release[0]['split']='test';self.assertRaisesRegex(ValueError,'boundary changed',self.run_gate)
    def test_empty_corpus(self):
        self.seed=[];self.assertRaisesRegex(ValueError,'empty corpus',self.run_gate)
    def test_fingerprint_masks_literals_and_comments(self):
        self.assertEqual(gate.lexical('print(12); // note'),gate.lexical('print(99);'));self.assertNotEqual(gate.lexical('print(12);'),gate.lexical('print(1.2d);'))
    def test_deterministic_inventory_order(self):
        a=self.run_gate();self.seed.reverse();self.release.reverse();self.assertEqual(a,self.run_gate())
    def test_size_bound(self):
        self.seed[0]['code']='x'*65537;self.assertRaisesRegex(ValueError,'exceeds bound',self.run_gate)
