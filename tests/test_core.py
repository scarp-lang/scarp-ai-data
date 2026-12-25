import copy
import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scarp_data.core import check, check_all, canonical, identity, split_for, read_jsonl, write_jsonl, LOCK, shape, make
from scarp_data.generate import generate
from scarp_data.runner import extract_binary, run
from scarp_data.__main__ import validate

class CoreTests(unittest.TestCase):
    def setUp(self): self.records=generate(); self.record=self.records[0]
    def test_deterministic(self): self.assertEqual(self.records,generate())
    def test_distinct(self): self.assertEqual(len(self.records),len({r['id'] for r in self.records})); check_all(self.records)
    def test_all_splits(self): self.assertEqual({r['split'] for r in self.records},{'train','validation','test'})
    def test_related_splits(self):
        for a,b in [('grouping','precedence'),('negative_division','integer_division'),('comparison_true','comparison'),('skip_loop','sum_loop'),('string_equality','string_literal'),('array_decimal','decimal_sum')]:
            self.assertEqual(split_for(a),split_for(b))
    def test_duplicate(self):
        with self.assertRaises(ValueError): check_all([self.record,self.record])
    def test_duplicate_program_new_prompt(self):
        other=copy.deepcopy(self.record); other['prompt']+=' Please.'; other['id']=identity(other)
        with self.assertRaises(ValueError): check_all([self.record,other])
    def test_tamper(self):
        other=copy.deepcopy(self.record); other['code']+='\nprint(4);'
        with self.assertRaises(ValueError): check(other)
    def test_wrong_pin(self):
        other=copy.deepcopy(self.record); other['compiler']['version']='0.0.8'
        with self.assertRaises(ValueError): check(other)
    def test_self_certification(self):
        other=copy.deepcopy(self.record); other['validation']={'status':'pass'}
        with self.assertRaises(ValueError): check(other)
    def test_non_string(self):
        other=copy.deepcopy(self.record); other['code']=None
        with self.assertRaises(ValueError): check(other)
    def test_bool_exit(self):
        other=copy.deepcopy(self.record); other['expected']['exit_code']=False
        with self.assertRaises(ValueError): check(other)
    def test_wrong_split(self):
        other=copy.deepcopy(self.record); other['split']='other'
        with self.assertRaises(ValueError): check(other)
    def test_unknown_field(self):
        other=copy.deepcopy(self.record); other['unexpected']=True
        with self.assertRaises(ValueError): check(other)
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'data.jsonl'; write_jsonl(p,self.records); self.assertEqual(read_jsonl(p),self.records)
    def test_duplicate_json_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'data.jsonl'; p.write_text('{"id":1,"id":2}\n')
            with self.assertRaises(ValueError): read_jsonl(p)
    def test_literal_mask_and_comment(self):
        self.assertEqual(shape('print(12); // comment'),shape('print(49);'))
        self.assertNotEqual(shape('print(12);'),shape('print(1.2d);'))
    def test_cross_split_template_rejected(self):
        families = ['precedence','comparison','sum_loop']
        a,b = next((a,b) for a in families for b in families if split_for(a)!=split_for(b))
        with self.assertRaisesRegex(ValueError,'cross-split'):
            check_all([make(a,'first','print(9);','9\n'),make(b,'second','print(13);','13\n')])
    def test_no_verified_records(self): self.assertTrue(all(r['validation']=={'status':'pending'} for r in self.records))

class RunnerTests(unittest.TestCase):
    def archive(self, root, files):
        p=root/'test.tar.gz'
        with tarfile.open(p,'w:gz') as tf:
            for name,content in files:
                i=tarfile.TarInfo(name); i.size=len(content); tf.addfile(i,io.BytesIO(content))
        return p
    def test_extract_only_selected_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); a=self.archive(root,[('pkg/scarp',b'test'),('../other',b'bad')]); extract_binary(a,root/'scarp'); self.assertEqual((root/'scarp').read_bytes(),b'test'); self.assertFalse((root/'other').exists())
    def test_ambiguous_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); a=self.archive(root,[('a/scarp',b'a'),('b/scarp',b'b')]);
            with self.assertRaises(ValueError): extract_binary(a,root/'scarp')
    def test_unpinned_image_rejected(self):
        with self.assertRaises(ValueError): run('latest',[])
    def attestation(self): return {'compiler':{k:LOCK[k] for k in ('version','commit')},'archive_sha256':LOCK['linux_x64']['sha256'],'image':'sha256:'+'a'*64}
    def version(self): return {'exit_code':0,'stdout':'scarp '+LOCK['version']+'\n','stderr':''}
    @patch('scarp_data.__main__.run')
    def test_validation_success(self,mock):
        record=generate()[0]; mock.side_effect=[self.version(),{'exit_code':0,'stdout':'42\n','stderr':''},record['expected']]; self.assertEqual(list(validate([record],self.attestation()))[0]['status'],'pass')
    @patch('scarp_data.__main__.run')
    def test_validation_mismatch(self,mock):
        record=generate()[0]; mock.side_effect=[self.version(),{'exit_code':0,'stdout':'42\n','stderr':''},{'exit_code':0,'stdout':'wrong','stderr':''}]; self.assertEqual(list(validate([record],self.attestation()))[0]['status'],'fail')
    @patch('scarp_data.__main__.run')
    def test_validation_infrastructure_error(self,mock):
        record=generate()[0]; mock.side_effect=[self.version(),{'exit_code':0,'stdout':'42\n','stderr':''},{'status':'infrastructure_error','reason':'timeout'}]; self.assertEqual(list(validate([record],self.attestation()))[0]['status'],'infrastructure_error')
    @patch('scarp_data.__main__.run')
    def test_version_prefix_not_accepted(self,mock):
        mock.return_value={'exit_code':0,'stdout':'scarp '+LOCK['version']+'0','stderr':''}
        with self.assertRaises(ValueError): list(validate(generate()[:1],self.attestation()))
    @patch('scarp_data.__main__.run')
    def test_bad_attestation(self,mock):
        a=self.attestation(); a['archive_sha256']='bad'
        with self.assertRaises(ValueError): list(validate(generate()[:1],a))
        mock.assert_not_called()

if __name__=='__main__': unittest.main()
