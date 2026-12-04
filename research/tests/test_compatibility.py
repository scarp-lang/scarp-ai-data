import copy
import unittest
from unittest.mock import Mock
from compatibility import BASELINE,TARGET,build_cases,canonical,classify,compare,pin,valid_outcome

OK={'exit_code':0,'stdout':'42\n','stderr':''}
BAD={'exit_code':1,'stdout':'','stderr':'error\n'}
INFRA={'status':'infrastructure_error','reason':'timeout'}
ARGS=['exec','--max-steps','100000','--','/input.srp']


def meta(lock, ch):
    return {'compiler':pin(lock),'archive_sha256':lock['linux_x64']['sha256'],
            'image':'sha256:'+ch*64,'binary_sha256':ch*64}


def seed():
    return {'id':'s1','compiler':pin(BASELINE),'split':'train','code':'print(42);\n','stdin':'','expected':copy.deepcopy(OK)}


def task():
    return {'id':'t1','compiler':pin(BASELINE),'reference':'pure funcra f() -> integer { return 42; }\n',
            'cases':[{'id':'c1','harness':'print(f());\n','expected':copy.deepcopy(OK)}]}


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.old=meta(BASELINE,'a'); self.new=meta(TARGET,'b')
        self.cases=build_cases([seed()],[task()])

    def executor(self,old=OK,new=OK):
        def run(image,args,stdin='',code=None):
            if args==['--version']:
                return {'exit_code':0,'stdout':'scarp '+(BASELINE if image==self.old['image'] else TARGET)['version']+'\n','stderr':''}
            if code=='print(42);\n': return copy.deepcopy(OK)
            return copy.deepcopy(old if image==self.old['image'] else new)
        return Mock(side_effect=run)

    def test_distinct_versions(self): self.assertNotEqual(BASELINE['commit'],TARGET['commit'])
    def test_compatible(self): self.assertEqual(classify(OK,OK,OK),'compatible')
    def test_regression(self): self.assertEqual(classify(OK,OK,BAD),'target_mismatch')
    def test_baseline_wrong(self): self.assertEqual(classify(OK,BAD,BAD),'baseline_mismatch')
    def test_baseline_wrong_target_right(self): self.assertEqual(classify(OK,BAD,OK),'baseline_mismatch_target_matches')
    def test_infrastructure_either_version(self):
        self.assertEqual(classify(OK,INFRA,OK),'infrastructure_error')
        self.assertEqual(classify(OK,OK,INFRA),'infrastructure_error')
    def test_strict_exit_type(self):
        for value in (False,0.0,'0',-1,256):
            with self.subTest(value=value),self.assertRaises(ValueError): valid_outcome(dict(OK,exit_code=value))
    def test_extra_outcome_field(self):
        with self.assertRaises(ValueError): valid_outcome(dict(OK,unknown=True))
    def test_infrastructure_cannot_be_expectation(self):
        with self.assertRaises(ValueError): classify(INFRA,INFRA,INFRA)
    def test_empty_reason(self):
        with self.assertRaises(ValueError): valid_outcome({'status':'infrastructure_error','reason':' '})
    def test_duplicate_seed(self):
        with self.assertRaisesRegex(ValueError,'duplicate'): build_cases([seed(),seed()],[])
    def test_wrong_pin(self):
        s=seed();s['compiler']=pin(TARGET)
        with self.assertRaisesRegex(ValueError,'pin'): build_cases([s],[])
    def test_empty_cases(self):
        with self.assertRaisesRegex(ValueError,'empty'): build_cases([],[])
    def test_sort_order_deterministic(self):
        s=seed();other=dict(s,id='s2')
        self.assertEqual(build_cases([s,other],[task()]),build_cases([other,s],[task()]))
    def test_seed_and_curated_id_namespaces(self):
        self.assertEqual([x['id'] for x in self.cases],['curated/t1/c1','seed/s1'])
        self.assertIsNone(self.cases[0]['split']);self.assertEqual(self.cases[1]['split'],'train')
    def test_complete_execution(self):
        execute=self.executor(); result=compare(self.cases,self.old,self.new,execute,ARGS)
        self.assertTrue(result['all_compatible']);self.assertEqual(result['counts'],{'compatible':2})
        self.assertEqual(execute.call_count,8)
        self.assertTrue(all(len(r['case_sha256'])==64 for r in result['results']))
    def test_target_mismatch_not_compatible(self):
        result=compare(self.cases,self.old,self.new,self.executor(new=BAD),ARGS)
        self.assertFalse(result['all_compatible']);self.assertEqual(result['counts'],{'target_mismatch':1,'compatible':1})
    def test_infrastructure_not_compatible(self):
        result=compare(self.cases,self.old,self.new,self.executor(new=INFRA),ARGS)
        self.assertFalse(result['all_compatible']);self.assertEqual(result['counts']['infrastructure_error'],1)
    def test_same_image_rejected(self):
        self.new['image']=self.old['image'];execute=self.executor()
        with self.assertRaisesRegex(ValueError,'distinct'): compare(self.cases,self.old,self.new,execute,ARGS)
        execute.assert_not_called()
    def test_bad_target_checksum_rejected(self):
        self.new['archive_sha256']='0'*64;execute=self.executor()
        with self.assertRaisesRegex(ValueError,'attestation'): compare(self.cases,self.old,self.new,execute,ARGS)
        self.assertEqual(execute.call_count,2)
    def test_version_prefix_rejected(self):
        execute=Mock(return_value={'exit_code':0,'stdout':'scarp '+BASELINE['version']+'0\n','stderr':''})
        with self.assertRaisesRegex(ValueError,'version'): compare(self.cases,self.old,self.new,execute,ARGS)
        self.assertEqual(execute.call_count,1)
    def test_smoke_failure_stops_cases(self):
        execute=Mock(side_effect=[{'exit_code':0,'stdout':'scarp '+BASELINE['version']+'\n','stderr':''},BAD])
        with self.assertRaisesRegex(ValueError,'smoke'): compare(self.cases,self.old,self.new,execute,ARGS)
        self.assertEqual(execute.call_count,2)
    def test_reproducible_report(self):
        a=compare(self.cases,self.old,self.new,self.executor(),ARGS)
        b=compare(self.cases,self.old,self.new,self.executor(),ARGS)
        self.assertEqual(canonical(a),canonical(b))


class BuildTests(unittest.TestCase):
    def test_pinned_download_and_image_build(self):
        import io, hashlib
        from pathlib import Path
        from unittest.mock import patch
        from compatibility import build_image
        raw=b'fake archive for unit test only'
        lock=copy.deepcopy(BASELINE); lock['linux_x64']['sha256']=hashlib.sha256(raw).hexdigest()
        def extract(src,dst):
            self.assertEqual(src.read_bytes(),raw); dst.write_bytes(b'fake compiler')
        def docker(cmd,**kwargs):
            self.assertEqual(cmd[:4],['docker','build','--platform','linux/amd64'])
            self.assertTrue(kwargs['check']); self.assertEqual(kwargs['timeout'],300)
            root=Path(cmd[-1]); self.assertFalse((root/'compiler.tar.gz').exists())
            self.assertIn('USER 65534:65534',(root/'Dockerfile').read_text())
            self.assertEqual((root/'scarp').read_bytes(),b'fake compiler')
            Path(cmd[cmd.index('--iidfile')+1]).write_text('sha256:'+'b'*64)
        with patch('compatibility.urllib.request.urlopen',return_value=io.BytesIO(raw)) as url,patch('compatibility.subprocess.run',side_effect=docker):
            result=build_image(lock,'ubuntu:24.04',extract)
        url.assert_called_once_with(lock['linux_x64']['url'],timeout=30)
        self.assertEqual(result['archive_sha256'],lock['linux_x64']['sha256'])
        self.assertEqual(result['binary_sha256'],hashlib.sha256(b'fake compiler').hexdigest())
        self.assertEqual(result['image'],'sha256:'+'b'*64)
    def test_corrupt_archive_not_extracted_or_built(self):
        import io
        from unittest.mock import patch
        from compatibility import build_image
        extract=Mock()
        with patch('compatibility.urllib.request.urlopen',return_value=io.BytesIO(b'bad')),patch('compatibility.subprocess.run') as docker:
            with self.assertRaisesRegex(ValueError,'digest'): build_image(BASELINE,'ubuntu:24.04',extract)
        extract.assert_not_called();docker.assert_not_called()
    def test_archive_size_bound(self):
        import io
        from unittest.mock import patch
        from compatibility import build_image
        with patch('compatibility.ARCHIVE_MAX',3),patch('compatibility.urllib.request.urlopen',return_value=io.BytesIO(b'large')),patch('compatibility.subprocess.run') as docker:
            with self.assertRaisesRegex(ValueError,'size'): build_image(BASELINE,'ubuntu:24.04',Mock())
        docker.assert_not_called()
    def test_bad_base_rejected_before_network(self):
        from unittest.mock import patch
        from compatibility import build_image
        with patch('compatibility.urllib.request.urlopen') as url:
            with self.assertRaisesRegex(ValueError,'base'): build_image(BASELINE,'unknown:latest',Mock())
        url.assert_not_called()

if __name__=="__main__": unittest.main()
