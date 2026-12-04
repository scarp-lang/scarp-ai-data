import copy
import tempfile
import unittest
from pathlib import Path
from scarp_data.core import LOCK, file_hash, write_jsonl, identity
from scarp_data.generate import generate
from scarp_data.snapshot import build, verify_snapshot, review_template, read_object, write_object
from scarp_data.export import export_training
from scarp_data.core import read_jsonl

class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name); self.records = generate()
        self.candidate = self.root/'candidate.jsonl'; write_jsonl(self.candidate,self.records)
        self.report = self.root/'report.json'; self.review = self.root/'review.json'; self.out = self.root/'v1'
        h = file_hash(self.candidate)
        # Synthetic evidence is used only for testing publication logic; never distributed as real evidence.
        self.evidence = {'schema_version':1,'input_sha256':h,'compiler':{'compiler':{k:LOCK[k] for k in ('version','commit')},'archive_sha256':LOCK['linux_x64']['sha256'],'binary_sha256':'b'*64,'image':'sha256:'+'a'*64},'counts':{'pass':len(self.records)},'results':[{'id':r['id'],'status':'pass','expected':r['expected'],'actual':r['expected']} for r in self.records]}
        self.approval = {'schema_version':1,'input_sha256':h,'reviewer':'test fixture','records':{r['id']:{'approved':True,'license':'Apache-2.0'} for r in self.records}}
        self.save()
    def save(self):
        write_object(self.report,self.evidence); write_object(self.review,self.approval)
    def build(self, rev='v1', output=None):
        return build(self.candidate,self.report,self.review,rev,output or self.out)
    def reject(self):
        self.save()
        with self.assertRaises(ValueError): self.build()
        self.assertFalse(self.out.exists())
    def test_template_is_unapproved(self):
        p=self.root/'template.json'; review_template(self.candidate,p); review=read_object(p)
        self.assertEqual(review['input_sha256'],file_hash(self.candidate)); self.assertTrue(all(x=={'approved':False,'license':None} for x in review['records'].values()))
        with self.assertRaises(FileExistsError): review_template(self.candidate,p)
    def test_complete_snapshot(self):
        m=self.build(); self.assertEqual(m,verify_snapshot(self.out)); self.assertEqual(m['records'],len(self.records)); self.assertEqual(m['licenses'],{'Apache-2.0':len(self.records)})
    def test_deterministic_snapshot(self):
        a=self.build(); b=self.build(output=self.root/'other'); self.assertEqual(a,b)
        self.assertEqual(file_hash(self.out/'manifest.json'),file_hash(self.root/'other/manifest.json'))
    def test_no_overwrite(self):
        self.build()
        with self.assertRaises(FileExistsError): self.build()
    def test_alpha_revision_rejected(self):
        with self.assertRaises(ValueError): self.build('v0.0.1-alpha.1')
    def test_failed_execution_rejected(self):
        self.evidence['results'][0]['status']='fail'; self.reject()
    def test_wrong_output_rejected(self):
        self.evidence['results'][0]['actual']={'exit_code':0,'stdout':'incorrect','stderr':''}; self.reject()
    def test_missing_result_rejected(self):
        self.evidence['results'].pop(); self.reject()
    def test_duplicate_result_rejected(self):
        self.evidence['results'][1]=self.evidence['results'][0]; self.reject()
    def test_wrong_binary_digest_rejected(self):
        self.evidence['compiler']['binary_sha256']='wrong'; self.reject()
    def test_wrong_compiler_commit_rejected(self):
        self.evidence['compiler']['compiler']['commit']='0'*40; self.reject()
    def test_stale_evidence_rejected(self):
        self.evidence['input_sha256']='0'*64; self.reject()
    def test_review_required(self):
        self.approval['reviewer']=' '; self.reject()
    def test_license_required(self):
        self.approval['records'][self.records[0]['id']]['license']=None; self.reject()
    def test_unapproved_record(self):
        self.approval['records'][self.records[0]['id']]['approved']=False; self.reject()
    def test_missing_review(self):
        del self.approval['records'][self.records[0]['id']]; self.reject()
    def test_tampered_export_rejected(self):
        self.build(); p=self.out/'data/train.jsonl'; p.write_bytes(p.read_bytes()+b'\n')
        with self.assertRaises(ValueError): verify_snapshot(self.out)
    def test_noncanonical_candidate_rejected(self):
        self.candidate.write_bytes(self.candidate.read_bytes()+b"\n")
        with self.assertRaisesRegex(ValueError,"canonical JSONL"): self.build()
    def test_self_consistent_forged_manifest_rejected(self):
        self.build()
        # Change a candidate field not included in its ID, update the file hash,
        # and verify that original candidate-byte binding still rejects it.
        from scarp_data.core import read_jsonl
        p=self.out/"data/train.jsonl"; rows=read_jsonl(p)
        rows[0]["difficulty"]="advanced" if rows[0]["difficulty"]!="advanced" else "beginner"
        write_jsonl(p,rows)
        mp=self.out/"manifest.json"; m=read_object(mp)
        m["files"]["data/train.jsonl"]["sha256"]=file_hash(p); write_object(mp,m)
        with self.assertRaisesRegex(ValueError,"candidate digest"): verify_snapshot(self.out)
    def test_training_export_excludes_held_out(self):
        self.build(); dest=self.root/"sft"; m=export_training(self.out,dest)
        rows=read_jsonl(dest/"train.jsonl"); expected={r["id"] for r in self.records if r["split"]=="train"}
        self.assertEqual({r["id"] for r in rows},expected)
        self.assertEqual(m["records"],len(expected))
        self.assertTrue(all(r["messages"][0]["role"]=="user" and r["messages"][1]["role"]=="assistant" for r in rows))
    def test_training_export_refuses_tamper(self):
        self.build(); p=self.out/"data/test.jsonl"; p.write_bytes(p.read_bytes()+b"\n")
        with self.assertRaises(ValueError): export_training(self.out,self.root/"sft")
        self.assertFalse((self.root/"sft").exists())
    def test_training_export_refuses_overwrite(self):
        self.build(); dest=self.root/"sft"; export_training(self.out,dest)
        with self.assertRaises(FileExistsError): export_training(self.out,dest)
    def test_training_export_reproducible(self):
        self.build(); a=export_training(self.out,self.root/"a"); b=export_training(self.out,self.root/"b"); self.assertEqual(a,b)
    def test_id_is_independent_of_compiler_and_expected(self):
        r=copy.deepcopy(self.records[0]); r['compiler']['version']='future'; r['expected']['stdout']='corrected'; self.assertEqual(identity(r),self.records[0]['id'])

    def test_snapshot_unlisted_payload_rejected_before_export(self):
        self.build()
        (self.out / 'extra.jsonl').write_text('unreviewed', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'unexpected snapshot file'):
            verify_snapshot(self.out)
        with self.assertRaises(ValueError):
            export_training(self.out, self.root / 'sft')
        self.assertFalse((self.root / 'sft').exists())

    def test_snapshot_boolean_manifest_schema_rejected(self):
        self.build()
        p = self.out / 'manifest.json'; m = read_object(p)
        m['schema_version'] = True; write_object(p, m)
        with self.assertRaisesRegex(ValueError, 'manifest fields or schema'):
            verify_snapshot(self.out)

    def test_snapshot_boolean_evidence_schema_rejected(self):
        self.evidence['schema_version'] = True; self.reject()

    def test_snapshot_boolean_review_schema_rejected(self):
        self.approval['schema_version'] = True; self.reject()

    def test_snapshot_float_report_count_rejected(self):
        self.evidence['counts']['pass'] = float(len(self.records)); self.reject()

    def test_snapshot_malformed_result_rejected(self):
        self.evidence['results'][0] = None; self.reject()

    def test_snapshot_linked_data_directory_rejected(self):
        self.build()
        source = self.out / 'data'; target = self.root / 'external-data'
        source.rename(target)
        try:
            source.symlink_to(target, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f'links unavailable: {exc}')
        with self.assertRaisesRegex(ValueError, 'linked snapshot path'):
            verify_snapshot(self.out)

if __name__=='__main__': unittest.main()
