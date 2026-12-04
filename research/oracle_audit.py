"""Independently recompute expected outputs from seed prompts and curated arguments.

This does not interpret Scarp, prove that harnesses implement their contracts,
check licenses, or authenticate compiler execution. Unknown prompt formats are
reported as unsupported, never as passes. No remote writes or dependencies.
"""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from decimal import Decimal, localcontext
from itertools import accumulate
import hashlib
import json
import math
from pathlib import Path
import re
from compatibility import canonical, BASELINE
from release_corpus import no_duplicate, reject_constant

PIN={k:BASELINE[k] for k in ('version','commit')}
I=r'(-?\d+)'
D=r'(\d+\.\d+)'
MAX_BYTES=64*1024*1024


def match(pattern,prompt,convert=int):
    m=re.fullmatch(pattern,prompt)
    if not m:raise ValueError('unrecognized prompt contract')
    if any(len(v)>128 for v in m.groups()):raise ValueError('argument exceeds audit bound')
    return tuple(convert(v) for v in m.groups())


def line(*values):return ' '.join(str(v).lower() if type(v) is bool else str(v) for v in values)+'\n'

def decimal_text(value):
    return format(value,'f').rstrip('0').rstrip('.') if value.as_tuple().exponent<0 else format(value,'f')


def trunc(a,b):
    if b==0:raise ValueError('invalid zero denominator')
    return (abs(a)//abs(b))*(-1 if (a<0)!=(b<0) else 1)


def bounded(n,maximum=10000):
    if not 0<=n<=maximum:raise ValueError('argument exceeds audit bound')
    return n


def fibonacci(n):
    # Fast-doubling identity, independent of the candidate's linear loop.
    bounded(n)
    def pair(k):
        if k==0:return 0,1
        a,b=pair(k//2);c=a*(2*b-a);d=a*a+b*b
        return (d,c+d) if k%2 else (c,d)
    return pair(n)[0]


def prime(n):
    bounded(max(n,0),10**12)
    if n<2:return False
    if n==2:return True
    return n%2==1 and all(n%d for d in range(3,math.isqrt(n)+1,2))


# Exact prompt contracts, independent of generator functions and Scarp sources.
SEED={
    'array_decimal':(rf'Create a two-element decimal array containing {D} and {D}; print its first element\.',Decimal,lambda a,b:decimal_text(a)),
    'array_dot':(rf'Compute the dot product of the integer arrays \[{I}, {I}, {I}\] and \[{I}, {I}, {I}\]\.',int,lambda a,b,c,x,y,z:sum(x*y for x,y in zip((a,b,c),(x,y,z)))),
    'bigint_add':(rf'Add large integers {I} and {I} without fixed-width overflow\.',int,lambda a,b:a+b),
    'bigint_multiply':(rf'Multiply large integers {I} and {I} exactly\.',int,lambda a,b:a*b),
    'binary_popcount':(rf'Count the set bits of nonnegative integer {I} using division\.',int,lambda n:bounded(n,2**63-1).bit_count()),
    'comparison':(rf'Print whether {I} is at least {I}\.',int,lambda a,b:a>=b),
    'comparison_true':(rf'Print whether {I} exceeds {I}\.',int,lambda a,b:a>b),
    'decimal_sum':(rf'Print the exact decimal sum of {D} and {D}\.',Decimal,lambda a,b:decimal_text(a+b)),
    'digit_reverse':(rf'Reverse the digits of {I} as an integer\.',int,lambda n:int(str(bounded(n,2**63-1))[::-1])),
    'digit_sum':(rf'Sum the decimal digits of {I} without converting to text\.',int,lambda n:sum(map(int,str(bounded(n,2**63-1))))),
    'euclid':(rf'Find gcd\({I}, {I}\) using Euclid’s remainder algorithm\.',int,math.gcd),
    'factorial_loop':(rf'Compute {I}! using iteration, including the zero case\.',int,lambda n:math.factorial(bounded(n,1000))),
    'fibonacci_loop':(rf'Return Fibonacci number F\({I}\), with F\(0\)=0 and F\(1\)=1\.',int,fibonacci),
    'generic_integer':(rf'Implement a generic identity function and use it for {I}\+{I}\.',int,lambda a,b:a+b),
    'grouping':(rf'Print the product of the sum of {I} and {I} with {I}\.',int,lambda a,b,c:(a+b)*c),
    'integer_division':(rf'Print the integer quotient of {I} divided by {I}\.',int,trunc),
    'integer_power':(rf'Compute {I} raised to nonnegative power {I} using multiplication\.',int,lambda a,b:pow(a,bounded(b,1000))),
    'integer_sqrt':(rf'Calculate the floor square root of {I} by incrementing a candidate\.',int,math.isqrt),
    'list_middle':(rf'Construct a typed integer list of {I}, {I}, {I} and print the middle value\.',int,lambda a,b,c:b),
    'map_order_equality':(rf'Compare two maps with values {I} and {I} inserted in opposite order\.',int,lambda a,b:dict([('north',a),('south',b)])==dict([('south',b),('north',a)])),
    'maximum_three':(rf'Return the largest of {I}, {I}, and {I}\.',int,max),
    'mutable_accumulation':(rf'Initialize a mutable value to {I}, increase it by {I}, and print it\.',int,lambda a,b:a+b),
    'negative_division':(rf'Print the integer quotient of negative {I} divided by {I}\.',int,lambda a,b:trunc(-a,b)),
    'precedence':(rf'Print {I} plus {I} times {I}, using normal operator precedence\.',int,lambda a,b,c:a+b*c),
    'prime_trial':(rf'Test whether {I} is prime using trial division\.',int,prime),
    'record_inventory':(rf'Use a record with stock, incoming and outgoing fields to compute {I}\+{I}-{I}\.',int,lambda a,b,c:a+b-c),
    'repeat_squares':(rf'Use repeat to sum the squares of indices from zero to {I}\.',int,lambda n:bounded(n)*(n+1)*(2*n+1)//6),
    'short_circuit':(rf'Print false using a conjunction that must skip division of {I} by zero\.',int,lambda _:False),
    'sign_classification':(rf'Return -1, 0, or 1 according to the sign of {I}\.',int,lambda n:(n>0)-(n<0)),
    'skip_loop':(rf'Use a while loop to sum the integers 1 through {I}, skipping {I}\.',int,lambda n,k:bounded(n)*(n+1)//2-(k if 1<=k<=n else 0)),
    'string_equality':(r'Compare the string (\w+) with itself and print the Boolean result\.',str,lambda s:s==s),
    'string_literal':(r'Print the word (\w+)\.',str,lambda s:s),
    'sum_loop':(rf'Use a while loop to print the sum of integers from 1 to {I}\.',int,lambda n:bounded(n)*(n+1)//2),
    'tuple_weighted':(rf'Store {I}, {I}, {I} in a tuple and calculate first \+ twice second \+ three times third\.',int,lambda a,b,c:a+2*b+3*c),
    'typed_function':(rf'Define a pure decimal function that adds {I} to its input, then print its result for 0\.5\.',int,lambda n:decimal_text(Decimal(n)+Decimal('0.5'))),
    'variant_quantity':(rf'Classify quantity {I} as missing \(0\) or present \(the positive quantity\), then print its numeric payload\.',int,lambda n:max(0,n)),
}


def seed_oracle(record):
    pattern,convert,oracle=SEED[record['family']]
    with localcontext() as ctx:
        ctx.prec=260  # exact addition for the bounded decimal text inputs
        return line(oracle(*match(pattern,record['prompt'],convert)))


def decode(obj,depth=0):
    if depth>8 or not isinstance(obj,dict) or set(obj)!={'kind','value'}:raise ValueError('invalid typed argument')
    k,v=obj['kind'],obj['value']
    if k=='integer' and isinstance(v,str) and re.fullmatch(r'0|-?[1-9]\d*',v) and len(v)<=128:return int(v)
    if k=='float' and isinstance(v,str) and len(v)<=128:
        f=float(v)
        if math.isfinite(f):return f
    if k=='string' and isinstance(v,str) and len(v)<=4096:return v
    if k=='list' and isinstance(v,list) and len(v)<=1024:return [decode(x,depth+1) for x in v]
    raise ValueError('unsupported typed argument')


def cents(n,d):
    if d<=0:raise ValueError('positive denominator required')
    # Exact integer rounding; no Decimal context or floating point is used.
    q,r=divmod(abs(n)*100,d)
    if r*2>d or (r*2==d and q%2):q+=1
    return ('-' if n<0 and q else '')+f'{q//100}.{q%100:02d}'


def max_subarray(xs):
    if not xs:return line('none')
    total=best=xs[0]
    for v in xs[1:]:
        total=max(v,total+v);best=max(best,total)
    return line('some',best)


def longest_rise(xs):
    if not xs:return 0
    current=best=1
    for a,b in zip(xs,xs[1:]):
        current=current+1 if a<b else 1;best=max(best,current)
    return best


def histogram(xs):
    return line(len(set(xs)))+''.join(line(sum(1 for y in xs if y==x)) for x in xs)+line(False)


def prefix(xs):return line(len(xs)+1)+line(0)+''.join(line(v) for v in accumulate(xs))


def distinct(xs):
    first=[x for i,x in enumerate(xs) if xs.index(x)==i]
    return line(len(first))+''.join(line(x) for x in first)


def checked_quotient(a,b):
    if b==0:return line('error','zero')
    if a==-(2**63) and b==-1:return line('error','overflow')
    return line('ok',trunc(a,b))


def stock(available,reserved,amount):
    result=line('error','invalid') if amount<=0 else line('error','insufficient') if amount>available else line('ok',available-amount,reserved+amount)
    return result+line(available,reserved)


def substring(text,needle):
    for i in range(len(text)+1):
        if text[i:i+len(needle)]==needle:return i
    return -1


def first_index(xs,target):
    for i,x in enumerate(xs):
        if x==target:return line('some',i)
    return line('none')


CURATED={
    'bigint-triangular':lambda n:line(n*(n+1)//2),
    'checked-quotient':checked_quotient,
    'decimal-mills':lambda mills:line(cents(mills,1000)),
    'integer-histogram':histogram,
    'lower-bound':lambda xs,target:line(sum(x<target for x in xs)),
    'matrix-vector':lambda m00,m01,m10,m11,w0,w1:line(float(m00*w0+m01*w1),float(m10*w0+m11*w1)),
    'maximum-subarray':max_subarray,
    'prefix-sums':prefix,
    'scalar-gradient':lambda x,b:line(float(x*(x+b)),float(x+x+b)),
    'scalar-palindrome':lambda text:line(all(x==text[-i-1] for i,x in enumerate(text))),
    'stable-distinct':distinct,
    'stock-reservation':stock,
    'tensor-column-totals':lambda values:line(*(float(values[i]+values[i+3]) for i in range(3))),
    'first-index':first_index,
    'longest-rise':lambda xs:line(longest_rise(xs)),
    'unicode-location':lambda text,needle:line(substring(text,needle)),
    'bigint-divmod':lambda n,d:line(n//d,n-(n//d)*d),
    'decimal-ratio':lambda n,d:line(cents(n,d)),
}


def curated_oracle(record,case):
    return CURATED[record['id'].removeprefix('scarp-task-')](**{k:decode(v) for k,v in case['arguments'].items()})


def read_rows(path):
    path=Path(path)
    if path.stat().st_size>MAX_BYTES:raise ValueError('corpus exceeds audit size bound')
    data=path.read_bytes()
    if len(data)>MAX_BYTES:raise ValueError('corpus exceeds audit size bound')
    # JSONL uses LF, not every Unicode line separator inside JSON strings.
    lines=data.decode('utf-8').split('\n')
    if lines[-1]=='':lines.pop()
    rows=[json.loads(s,object_pairs_hook=no_duplicate,parse_constant=reject_constant) for s in lines]
    if not rows or any(not isinstance(r,dict) for r in rows) or len({r['id'] for r in rows})!=len(rows):raise ValueError('empty or duplicate corpus records')
    return rows,hashlib.sha256(data).hexdigest()


def audit(seed=(),curated=()):
    results=[];outputs=defaultdict(list)
    def examine(r,case,oracle,category,group):
        id=r['id']+('/'+case['id'] if category=='curated' else '')
        record={'id':id,'category':category,'group':group}
        try:
            if r['compiler']!=PIN:raise ValueError('unsupported compiler pin')
            recomputed={'exit_code':0,'stdout':oracle(),'stderr':''}
            expected=case['expected']
            status='match' if canonical(expected)==canonical(recomputed) else 'mismatch'
            record.update(status=status,expected=expected,recomputed=recomputed)
        except (KeyError,ValueError,TypeError,OverflowError,ZeroDivisionError) as exc:
            record.update(status='unsupported',reason=str(exc))
        results.append(record)
    for r in seed:
        examine(r,r,lambda:seed_oracle(r),'seed',r['family'])
        outputs[(r['family'],r['split'])].append(r['expected']['stdout'])
    for r in curated:
        if not r['cases'] or len({c['id'] for c in r['cases']})!=len(r['cases']):raise ValueError('empty or duplicate curated cases')
        for c in r['cases']:examine(r,c,lambda:curated_oracle(r,c),'curated',r['id'])
    if not results:raise ValueError('empty audit')
    counts=Counter(r['status'] for r in results)
    constant=[{'family':family,'split':split,'records':len(v),'stdout':v[0]} for (family,split),v in sorted(outputs.items()) if len(v)>1 and len(set(v))==1]
    return {'schema_version':1,'method':'independent prompt and argument oracle; no compiler execution',
            'records':{'seed':len(seed),'curated':len(curated)},'counts':dict(counts),'all_matched':counts=={'match':len(results)},
            'constant_output_families':constant,'results':results}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--repo',type=Path);p.add_argument('--seed',type=Path);p.add_argument('--curated',type=Path);p.add_argument('--report',type=Path);a=p.parse_args()
    if a.repo:
        if a.seed or a.curated:p.error('use --repo or explicit corpus paths')
        a.seed=a.repo/'datasets/candidates/seed.jsonl';a.curated=a.repo/'datasets/candidates/curated.jsonl'
    if not(a.seed or a.curated):p.error('provide a repository or corpus paths')
    seed,sh=read_rows(a.seed) if a.seed else ([],None);curated,ch=read_rows(a.curated) if a.curated else ([],None)
    report={'input_sha256':{'seed':sh,'curated':ch},**audit(seed,curated)}
    if a.report:
        a.report.parent.mkdir(parents=True,exist_ok=True)
        with a.report.open('xb') as f:f.write((canonical(report)+'\n').encode())
    print(canonical({k:v for k,v in report.items() if k!='results'}))
    return 0 if report['all_matched'] else 1

if __name__=='__main__':raise SystemExit(main())
