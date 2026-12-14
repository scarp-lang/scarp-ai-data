"""Independent checks of curated task oracles and test coverage (not Scarp execution)."""
import json
import unittest
from pathlib import Path
from scarp_data import curated


def decode(argument):
    kind, value = argument['kind'], argument['value']
    if kind == 'integer': return int(value)
    if kind == 'float': return float(value)
    if kind == 'string': return value
    if kind == 'list': return [decode(v) for v in value]
    raise AssertionError(kind)


class DomainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tasks = {r['id'].removeprefix('scarp-task-'):r for r in curated.generate()}

    def cases(self, name):
        for case in self.tasks[name]['cases']:
            yield case['id'], {k:decode(v) for k,v in case['arguments'].items()}, case['expected']['stdout']

    def test_histogram_counts_against_direct_scan(self):
        for label, args, output in self.cases('integer-histogram'):
            xs = args['xs']; lines = output.splitlines()
            with self.subTest(label=label):
                self.assertEqual(int(lines[0]),len(set(xs)))
                self.assertEqual(list(map(int,lines[1:-1])),[sum(x==y for y in xs) for x in xs])
                self.assertEqual(lines[-1],'false')

    def test_histogram_permutation_invariant(self):
        cases = {label:(args['xs'],output.splitlines()) for label,args,output in self.cases('integer-histogram')}
        a,b=cases['mixed'],cases['reordered']
        self.assertEqual(dict(zip(a[0],a[1][1:-1])),dict(zip(b[0],b[1][1:-1])))

    def test_stock_conservation_and_original(self):
        for label, args, output in self.cases('stock-reservation'):
            a,r,n=(args[k] for k in ('available','reserved','amount')); result,original=output.splitlines()
            with self.subTest(label=label):
                self.assertEqual(original,f'{a} {r}')
                if 0<n<=a:
                    status,aa,rr=result.split(); aa,rr=int(aa),int(rr)
                    self.assertEqual(status,'ok');self.assertEqual(aa+rr,a+r)
                    self.assertEqual(a-aa,n);self.assertEqual(rr-r,n)
                else:
                    self.assertEqual(result,'error invalid' if n<=0 else 'error insufficient')

    def test_decimal_oracle_against_integer_rounding(self):
        # Integer quotient/remainder oracle independent of Decimal.quantize.
        for label,args,output in self.cases('decimal-mills'):
            n=args['mills']; cents,rem=divmod(abs(n),10)
            if rem>5 or (rem==5 and cents%2): cents+=1
            whole,frac=divmod(cents,100)
            sign='-' if n<0 and cents else ''
            with self.subTest(label=label):self.assertEqual(output,f'{sign}{whole}.{frac:02d}\n')

    def test_palindrome_contract_explicit_unicode_cases(self):
        expected={'empty':True,'single':True,'ascii':True,'case_sensitive':False,'unicode':True,
                  'combining':False,'decomposed_symmetric':True,'spacing':True,'nonpalindrome':False,'escaped':True}
        for label,args,output in self.cases('scalar-palindrome'):
            with self.subTest(label=label):
                self.assertEqual(output, str(expected[label]).lower()+'\n')
                self.assertEqual(expected[label], all(x==y for x,y in zip(args['text'],reversed(args['text']))))

    def test_string_argument_round_trip(self):
        task=self.tasks['scalar-palindrome']
        for case in task['cases']:
            raw=case['arguments']['text']
            self.assertEqual(raw['kind'],'string')
            self.assertEqual(json.loads(json.dumps(raw,ensure_ascii=False)),raw)
            literal=case['harness'].removeprefix('print(scalar_palindrome(').removesuffix('));\n')
            self.assertEqual(json.loads(literal),raw['value'])

    def test_tensor_axis_zero_vs_axis_one(self):
        for label,args,output in self.cases('tensor-column-totals'):
            m=args['values']; actual=list(map(float,output.split()))
            with self.subTest(label=label):
                self.assertEqual(len(actual),3)
                self.assertEqual(actual,[a+b for a,b in zip(m[:3],m[3:])])
                self.assertEqual(sum(actual),sum(m))

    def test_new_tasks_each_have_distinct_cases_and_pending_status(self):
        for name in ('integer-histogram','stock-reservation','decimal-mills','scalar-palindrome','tensor-column-totals'):
            task=self.tasks[name]
            self.assertGreaterEqual(len(task['cases']),6)
            self.assertEqual(len({curated.canonical(c['arguments']) for c in task['cases']}),len(task['cases']))
            self.assertEqual(task['validation'],{'status':'pending'})
            self.assertEqual(task['license_status'],'pending_review')

    def test_string_schema_disallows_non_string_payloads(self):
        schema=json.loads((curated.ROOT/'schemas/curated-task.schema.json').read_text())
        branch=next(x for x in schema['$defs']['argument']['oneOf'] if x['properties']['kind']['const']=='string')
        self.assertEqual(branch['properties']['value']['type'],'string')
        self.assertFalse(branch['additionalProperties'])
