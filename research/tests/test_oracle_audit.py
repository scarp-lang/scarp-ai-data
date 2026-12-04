import copy
import math
import tempfile
import unittest
from pathlib import Path
import oracle_audit as a
from compatibility import BASELINE, pin, canonical

EXAMPLES = {
'array_decimal':('Create a two-element decimal array containing 0.6 and 0.9; print its first element.','0.6'),
'array_dot':('Compute the dot product of the integer arrays [-3, 5, 9] and [2, 3, 4].','45'),
'bigint_add':('Add large integers 999999999999999999999999999999 and 1 without fixed-width overflow.','1000000000000000000000000000000'),
'bigint_multiply':('Multiply large integers 10000000000000000000007 and 8 exactly.','80000000000000000000056'),
'binary_popcount':('Count the set bits of nonnegative integer 31 using division.','5'),
'comparison':('Print whether 8 is at least 81.','false'),
'comparison_true':('Print whether 81 exceeds 8.','true'),
'decimal_sum':('Print the exact decimal sum of 0.5 and 0.5.','1'),
'digit_reverse':('Reverse the digits of 120 as an integer.','21'),
'digit_sum':('Sum the decimal digits of 909 without converting to text.','18'),
'euclid':('Find gcd(144, 96) using Euclid’s remainder algorithm.','48'),
'factorial_loop':('Compute 11! using iteration, including the zero case.','39916800'),
'fibonacci_loop':('Return Fibonacci number F(13), with F(0)=0 and F(1)=1.','233'),
'generic_integer':('Implement a generic identity function and use it for -5+2.','-3'),
'grouping':('Print the product of the sum of 3 and 5 with 7.','56'),
'integer_division':('Print the integer quotient of 17 divided by 5.','3'),
'integer_power':('Compute 2 raised to nonnegative power 0 using multiplication.','1'),
'integer_sqrt':('Calculate the floor square root of 82 by incrementing a candidate.','9'),
'list_middle':('Construct a typed integer list of 4, 4, 4 and print the middle value.','4'),
'map_order_equality':('Compare two maps with values -5 and 2 inserted in opposite order.','true'),
'maximum_three':('Return the largest of -4, -2, and -5.','-2'),
'mutable_accumulation':('Initialize a mutable value to 25, increase it by 4, and print it.','29'),
'negative_division':('Print the integer quotient of negative 39 divided by 7.','-5'),
'precedence':('Print 12 plus 5 times 3, using normal operator precedence.','27'),
'prime_trial':('Test whether 49 is prime using trial division.','false'),
'record_inventory':('Use a record with stock, incoming and outgoing fields to compute -3+5-9.','-7'),
'repeat_squares':('Use repeat to sum the squares of indices from zero to 14.','1015'),
'short_circuit':('Print false using a conjunction that must skip division of 55 by zero.','false'),
'sign_classification':('Return -1, 0, or 1 according to the sign of -9.','-1'),
'skip_loop':('Use a while loop to sum the integers 1 through 5, skipping 2.','13'),
'string_equality':('Compare the string compiler with itself and print the Boolean result.','true'),
'string_literal':('Print the word compiler.','compiler'),
'sum_loop':('Use a while loop to print the sum of integers from 1 to 7.','28'),
 'tuple_weighted':('Store 4, 4, 4 in a tuple and calculate first + twice second + three times third.','24'),
 'typed_function':('Define a pure decimal function that adds 4 to its input, then print its result for 0.5.','4.5'),
 'variant_quantity':('Classify quantity -3 as missing (0) or present (the positive quantity), then print its numeric payload.','0'),
}

def seed(family,prompt,stdout,id='id'):
    return {'id':id,'family':family,'prompt':prompt,'split':'train','compiler':pin(BASELINE),'expected':{'exit_code':0,'stdout':stdout+'\n','stderr':''}}

def previous_batch():
    root=Path(__file__).resolve().parents[1]
    preview=root/'batches/scarp-ai-data-batch/candidates-preview.jsonl'
    if preview.is_file():return a.read_rows(preview)[0]
    rows,_=a.read_rows(root.parent/'datasets/candidates/curated.jsonl')
    ids={'scarp-task-'+slug for slug in ('first-index','longest-rise','unicode-location','bigint-divmod','decimal-ratio')}
    return [r for r in rows if r['id'] in ids]

class OracleAuditTests(unittest.TestCase):
    def test_all_seed_family_contracts(self):
        self.assertEqual(set(EXAMPLES),set(a.SEED));self.assertEqual(len(a.SEED),36)
        for family,(prompt,want) in EXAMPLES.items():
            with self.subTest(family=family):self.assertEqual(a.seed_oracle(seed(family,prompt,want)),want+'\n')
    def test_all_seed_family_audit(self):
        result=a.audit([seed(f,p,w,id=f) for f,(p,w) in EXAMPLES.items()]);self.assertEqual(result['counts'],{'match':36})
    def test_bad_output(self):
        r=seed('integer_division','Print the integer quotient of 17 divided by 5.','4');self.assertEqual(a.audit([r])['counts'],{'mismatch':1})
    def test_unsupported_prompt(self):
        r=seed('integer_division','different prompt 17 5','3');self.assertEqual(a.audit([r])['counts'],{'unsupported':1})
    def test_unknown_family(self):
        r=seed('future','hello','3');self.assertEqual(a.audit([r])['counts'],{'unsupported':1})
    def test_false_exit_type_rejected(self):
        r=seed('integer_division','Print the integer quotient of 17 divided by 5.','3');r['expected']['exit_code']=False
        self.assertEqual(a.audit([r])['counts'],{'mismatch':1})
    def test_unsupported_pin(self):
        r=seed('integer_division','Print the integer quotient of 17 divided by 5.','3');r['compiler']['version']='other';self.assertEqual(a.audit([r])['counts'],{'unsupported':1})
    def test_constant_family_detection(self):
        r=seed('comparison','Print whether 1 is at least 2.','false','a');s=seed('comparison','Print whether 2 is at least 3.','false','b')
        result=a.audit([r,s]);self.assertEqual(result['constant_output_families'],[{'family':'comparison','split':'train','records':2,'stdout':'false\n'}])
    def test_mixed_family_not_flagged(self):
        r=seed('comparison','Print whether 1 is at least 2.','false','a');s=seed('comparison','Print whether 2 is at least 1.','true','b');self.assertFalse(a.audit([r,s])['constant_output_families'])
    def test_signed_division(self):
        self.assertEqual(a.trunc(-7,3),-2);self.assertEqual(a.trunc(7,-3),-2);self.assertEqual(a.trunc(-7,-3),2)
    def test_integer_rounding(self):
        for n,d,out in [(1,8,'0.12'),(3,8,'0.38'),(-5,1000,'0.00'),(-3,8,'-0.38'),(2,3,'0.67'),(9995,1000,'10.00'),(10**40,1,str(10**40)+'.00')]:
            with self.subTest(n=n,d=d):self.assertEqual(a.cents(n,d),out)
    def test_large_decimal_no_context_truncation(self):
        value='99999999999999999999999999999999999999999999.9'
        r=seed('decimal_sum',f'Print the exact decimal sum of {value} and 0.1.',str(10**44))
        self.assertEqual(a.audit([r])['counts'],{'match':1})
    def test_bigint_exact_decode(self):self.assertEqual(a.decode({'kind':'integer','value':str(10**40)}),10**40)
    def test_reject_inexact_or_ambiguous_decode(self):
        for x in [{'kind':'integer','value':1.0},{'kind':'integer','value':'01'},{'kind':'integer','value':'-0'},{'kind':'float','value':'nan'},{'kind':'list','value':{}},{'kind':'integer','value':'1','extra':True}]:
            with self.subTest(x=x),self.assertRaises(ValueError):a.decode(x)
    def test_unicode_scalar_location(self):
        self.assertEqual(a.substring('aé🌍b','🌍'),2);self.assertEqual(a.substring('e\u0301','é'),-1);self.assertEqual(a.substring('',''),0)
    def test_existing_curated_oracles(self):
        cases=[('bigint-triangular',{'n':10**40},str(10**40*(10**40+1)//2)+'\n'),('checked-quotient',{'a':-2**63,'b':-1},'error overflow\n'),('decimal-mills',{'mills':1235},'1.24\n'),('integer-histogram',{'xs':[3,1,3]},'2\n2\n1\n2\nfalse\n'),('lower-bound',{'xs':[1,2,2,3],'target':2},'1\n'),('matrix-vector',dict(m00=1,m01=0,m10=0,m11=1,w0=2,w1=3),'2.0 3.0\n'),('maximum-subarray',{'xs':[-7,-2,-8]},'some -2\n'),('prefix-sums',{'xs':[4,-4]},'3\n0\n4\n0\n'),('scalar-gradient',{'x':0.5,'b':0.25},'0.375 1.25\n'),('scalar-palindrome',{'text':'a\u0301'},'false\n'),('stable-distinct',{'xs':[3,1,3,2]},'3\n3\n1\n2\n'),('stock-reservation',dict(available=4,reserved=6,amount=4),'ok 0 10\n4 6\n'),('tensor-column-totals',{'values':[1,2,3,4,5,6]},'5.0 7.0 9.0\n')]
        for slug,args,want in cases:
            with self.subTest(slug=slug):self.assertEqual(a.CURATED[slug](**args),want)
    def test_previous_new_curated_preview(self):
        rows=previous_batch();result=a.audit([],rows)
        self.assertEqual(result['counts'],{'match':40});self.assertEqual(result['records'],{'seed':0,'curated':5})
    def test_mutated_curated_expected_rejected(self):
        rows=previous_batch();rows[0]['cases'][0]['expected']['stdout']='bad\n';result=a.audit([],rows)
        self.assertEqual(result['counts'],{'mismatch':1,'match':39});self.assertFalse(result['all_matched'])
    def test_reject_duplicate_json_keys(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'data.jsonl';p.write_text('{"id":"a","id":"b"}\n')
            with self.assertRaises(ValueError):a.read_rows(p)
    def test_reject_nonfinite_json(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'data.jsonl';p.write_text('{"id":"a","value":NaN}\n')
            with self.assertRaises(ValueError):a.read_rows(p)
    def test_lf_not_unicode_line_separator(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'data.jsonl';r={'id':'a','value':'line\u2028separator'};p.write_bytes((canonical(r)+'\n').encode());self.assertEqual(a.read_rows(p)[0],[r])
    def test_empty_audit_rejected(self):
        with self.assertRaisesRegex(ValueError,'empty'):a.audit()

if __name__=='__main__':unittest.main()
