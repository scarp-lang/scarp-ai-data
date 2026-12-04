"""Public, non-training contrastive evaluation candidates for the historical pin.

A pair differs in one declared input, and its two independent oracle answers
must be opposite. No compiler validation or license approval is fabricated.
"""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from compatibility import BASELINE, canonical, build_image, attest, valid_outcome

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'datasets' / 'contrastive-baseline.jsonl'
PIN = {k: BASELINE[k] for k in ('version','commit')}
REFS = {
    'tests/booleans.rs': '5ab9bb264fac39aea0c9d6524325b724a33f67cf',
    'tests/source_typed_maps.rs': 'a236d983d107770122227ed86787723374f3a057',
    'tests/text_comparison_budget.rs': '60840e42971427e6bc58672a84b9b029d289f44e',
    'examples/booleans.srp': 'a013c92f92419514a795bd822de6327b75e0338d',
}
ARGS = ['exec','--max-steps','100000','--','/input.srp']
AUTH = 'not independently established'
MIN_I64, MAX_I64 = -(2**63), 2**63 - 1


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def text(value):
    if type(value) is bool:
        return str(value).lower()
    if type(value) is int and MIN_I64 <= value <= MAX_I64:
        return str(value)
    if isinstance(value,str):
        return json.dumps(value,ensure_ascii=False)
    raise ValueError('unsupported literal')


def int_arg(value):
    # Store exact integer arguments as decimal strings, not JSON floats.
    return str(value)


def map_literal(entries):
    return '[map: '+(', '.join(text(k)+': '+text(v) for k,v in entries) if entries else '<string, integer>')+']'


def arg_types(a):
    # The canonical record encodes integers as strings, including extrema.
    return {k: int(v) if k in ('a','b','n','d','limit') else v for k,v in a.items()}


def expected(value):
    if type(value) is not bool:
        raise ValueError('oracle must return a Boolean')
    return {'exit_code':0,'stdout':str(value).lower()+'\n','stderr':''}


def trunc(n,d):
    if d == 0:
        raise ZeroDivisionError('zero denominator')
    if n == MIN_I64 and d == -1:
        raise OverflowError('signed division overflow')
    return (-1 if (n<0)!=(d<0) else 1)*(abs(n)//abs(d))


def compare(a):
    return a['a']>=a['b'] if a['inclusive'] else a['a']>a['b']


def string_equal(a):
    return a['left']==a['right']


def map_equal(a):
    return dict(a['left'])==dict(a['right'])


def guarded_and(a):
    return a['d']!=0 and trunc(a['n'],a['d'])>=a['limit']


def guarded_or(a):
    return a['d']==0 or trunc(a['n'],a['d'])<a['limit']


ORACLES = {'integer-threshold':compare,'string-equality':string_equal,
           'map-equality':map_equal,'guarded-and':guarded_and,'guarded-or':guarded_or}


def row(slug,title,contract,reference,refs,pairs,harness):
    cases=[]
    for label, left, right in pairs:
        for side,a in (('a',left),('b',right)):
            value=ORACLES[slug](arg_types(a))
            cases.append({'id':label+'-'+side,'pair':label,'arguments':a,
                          'harness':harness(a),'expected':expected(value)})
    return {'schema_version':1,'id':'scarp-contrastive-'+slug,'title':title,
            'contract':contract,'compiler':dict(PIN),'reference':reference.strip()+'\n',
            'intended_use':'public_evaluation_candidate','split':'evaluation_only',
            'provenance':{'kind':'original_generated','oracle':'contrastive:v1',
                          'syntax_references':[{'url':'https://github.com/scarp-lang/scarp/blob/'+PIN['commit']+'/'+p,'git_blob':REFS[p]} for p in refs]},
            'validation':{'status':'pending'},'license_status':'pending_review','cases':cases}


def generate():
    def ca(a,b,inclusive):return {'a':int_arg(a),'b':int_arg(b),'inclusive':inclusive}
    def sa(left,right):return {'left':left,'right':right}
    def ma(left,right):return {'left':[[k,int_arg(v)] for k,v in left], 'right':[[k,int_arg(v)] for k,v in right]}
    def da(n,d,limit):return {'n':int_arg(n),'d':int_arg(d),'limit':int_arg(limit)}
    def margs(a):
        return ', '.join(map_literal([(k,int(v)) for k,v in a[key]]) for key in ('left','right'))
    tasks=[]
    tasks.append(row('integer-threshold','Signed comparison with inclusive or exclusive bounds',
        'Return a >= b when inclusive is true and a > b otherwise. Use the full signed 64-bit domain; do not subtract operands to compare them.',
        '''pure funcra passes(a: integer, b: integer, inclusive: boolean) -> boolean {
    if inclusive { return a >= b; }
    return a > b;
}''',['tests/booleans.rs'],[
        ('equality-mode',ca(7,7,True),ca(7,7,False)),
        ('signed-cross-zero',ca(-1,0,True),ca(-1,-2,True)),
        ('maximum-edge',ca(MAX_I64,MAX_I64,False),ca(MAX_I64,MAX_I64-1,False)),
        ('minimum-edge',ca(MIN_I64,MIN_I64,True),ca(MIN_I64,MIN_I64+1,True)),
        ('opposite-extremes',ca(MAX_I64,MIN_I64,False),ca(MIN_I64,MIN_I64,False)),
    ],lambda a:f'print(passes({a["a"]}, {a["b"]}, {text(a["inclusive"])}));\n'))
    tasks.append(row('string-equality','Exact Unicode scalar sequence equality',
        'Return true only for exactly equal strings. Do not normalize, case-fold, trim, compare lengths alone, or treat an empty value as missing.',
        'pure funcra same_text(a: string, b: string) -> boolean { return a == b; }',
        ['tests/booleans.rs','tests/text_comparison_budget.rs'],[
        ('case',sa('Scarp','Scarp'),sa('Scarp','scarp')),
        ('normalization',sa('é','e\u0301'),sa('é','é')),
        ('spacing',sa(' a ',' a '),sa(' a ','a')),
        ('empty',sa('','x'),sa('','')),
        ('emoji',sa('🌍x','🌍x'),sa('🌍x','🌍y')),
    ],lambda a:f'print(same_text({text(a["left"])}, {text(a["right"])}));\n'))
    tasks.append(row('map-equality','Persistent map equality independent of insertion order',
        'Return true exactly when both string-to-integer maps contain the same keys and corresponding values. Order of the supplied literals does not matter.',
        'pure funcra same_map(a: map<string, integer>, b: map<string, integer>) -> boolean { return a == b; }',
        ['tests/source_typed_maps.rs'],[
        ('value',ma([('a',0),('b',2)],[('b',2),('a',0)]),ma([('a',0),('b',2)],[('b',2),('a',1)])),
        ('key',ma([('x',8),('y',9)],[('z',9),('x',8)]),ma([('x',8),('y',9)],[('y',9),('x',8)])),
        ('extra',ma([('a',1)],[('a',1)]),ma([('a',1)],[('a',1),('b',0)])),
        ('empty',ma([], [('a',0)]),ma([],[])),
        ('swapped-values',ma([('a',1),('b',2)],[('b',2),('a',1)]),ma([('a',1),('b',2)],[('b',1),('a',2)])),
    ],lambda a:f'print(same_map({margs(a)}));\n'))
    tasks.append(row('guarded-and','Short-circuit conjunction with a guarded quotient',
        'Return false for a zero denominator without performing division. Otherwise compare the signed quotient, truncated toward zero, with the inclusive threshold. Inputs exclude MIN_I64 / -1.',
        '''pure funcra accepted(n: integer, d: integer, limit: integer) -> boolean {
    return d != 0 and n / d >= limit;
}''',['tests/booleans.rs','examples/booleans.srp'],[
        ('zero-guard',da(9,0,3),da(9,3,3)),
        ('threshold',da(7,3,2),da(7,3,3)),
        ('negative-rounding',da(-7,3,-2),da(-7,3,-1)),
        ('negative-divisor',da(8,-2,-3),da(8,-2,-4)),
        ('zero-numerator',da(0,1,0),da(0,0,0)),
    ],lambda a:f'print(accepted({a["n"]}, {a["d"]}, {a["limit"]}));\n'))
    tasks.append(row('guarded-or','Short-circuit disjunction with a missing denominator',
        'Return true if the denominator is zero, without dividing. Otherwise return whether the signed quotient, truncated toward zero, is strictly below the threshold. Inputs exclude MIN_I64 / -1.',
        '''pure funcra permitted(n: integer, d: integer, limit: integer) -> boolean {
    return d == 0 or n / d < limit;
}''',['tests/booleans.rs','examples/booleans.srp'],[
        ('zero-guard',da(12,0,2),da(12,3,2)),
        ('threshold',da(7,3,2),da(7,3,3)),
        ('negative-rounding',da(-7,3,-1),da(-7,3,-2)),
        ('negative-divisor',da(8,-2,-4),da(8,-2,-3)),
        ('zero-numerator',da(0,0,0),da(0,1,0)),
    ],lambda a:f'print(permitted({a["n"]}, {a["d"]}, {a["limit"]}));\n'))
    return sorted(tasks,key=lambda r:r['id'])


def bytes_for(rows):
    return ''.join(canonical(r)+'\n' for r in rows).encode('utf-8')


def validate_structure(rows):
    if not rows or len({r['id'] for r in rows})!=len(rows):
        raise ValueError('empty or duplicate records')
    sources=set()
    for r in rows:
        slug=r['id'].removeprefix('scarp-contrastive-')
        if slug not in ORACLES or r['compiler']!=PIN or r['split']!='evaluation_only' or r['intended_use']!='public_evaluation_candidate' or r['validation']!={'status':'pending'} or r['license_status']!='pending_review':
            raise ValueError('invalid candidate identity or publication status')
        pairs={}; case_ids=set()
        for c in r['cases']:
            if c['id'] in case_ids:raise ValueError('duplicate case ID')
            case_ids.add(c['id']); src=r['reference']+'\n'+c['harness']
            if src in sources:raise ValueError('duplicate source program')
            sources.add(src)
            if c['expected']!=expected(ORACLES[slug](arg_types(c['arguments']))):
                raise ValueError('independent oracle mismatch')
            pairs.setdefault(c['pair'],[]).append(c)
        if len(pairs)<5:raise ValueError('inadequate contrast coverage')
        for name,items in pairs.items():
            if len(items)!=2 or {i['id'] for i in items}!={name+'-a',name+'-b'}:
                raise ValueError('incomplete pair')
            a,b=(i['arguments'] for i in items)
            if a.keys()!=b.keys() or sum(a[k]!=b[k] for k in a)!=1:
                raise ValueError('pair must change exactly one argument')
            if {i['expected']['stdout'] for i in items}!={'true\n','false\n'}:
                raise ValueError('pair must have opposite Boolean outcomes')
    return rows


def check(path):
    data=Path(path).read_bytes(); rows=validate_structure(generate())
    if data!=bytes_for(rows):raise ValueError('noncanonical contrastive corpus')
    return rows,sha(data)


def evaluate(rows,attestation,execute):
    validate_structure(rows)
    attest(BASELINE,attestation,execute,ARGS)
    results=[]
    for r in rows:
        outcomes=[]
        for c in r['cases']:
            source=r['reference']+'\n'+c['harness']; actual=valid_outcome(execute(attestation['image'],ARGS,'',source))
            status='infrastructure_error' if 'status' in actual else 'pass' if canonical(actual)==canonical(c['expected']) else 'fail'
            outcomes.append({'id':c['id'],'pair':c['pair'],'source_sha256':sha(source.encode()),'expected':c['expected'],'actual':actual,'status':status})
        results.append({'id':r['id'],'record_sha256':sha(canonical(r).encode()),'cases':outcomes})
    return {'schema_version':1,'compiler':BASELINE,'attestation':attestation,'corpus_sha256':sha(bytes_for(rows)),
            'results':results,'summary':summarize(results),'evidence_authenticity':AUTH}


def summarize(results):
    cases=Counter(); pairs=Counter(); records=Counter()
    for r in results:
        group={}
        for c in r['cases']:
            cases[c['status']]+=1;group.setdefault(c['pair'],[]).append(c['status'])
        statuses=[]
        for v in group.values():
            st='infrastructure_error' if 'infrastructure_error' in v else 'pass' if v==['pass','pass'] else 'fail'
            pairs[st]+=1;statuses.append(st)
        records['pass' if statuses and all(s=='pass' for s in statuses) else 'fail']+=1
    return {'cases':dict(cases),'pairs':dict(pairs),'records':dict(records),'all_passed':bool(results) and records=={'pass':len(results)}}


def verify_report(rows,report):
    validate_structure(rows)
    if set(report)!={'schema_version','compiler','attestation','corpus_sha256','results','summary','evidence_authenticity'} or type(report['schema_version']) is not int or report['schema_version']!=1 or report['compiler']!=BASELINE or report['corpus_sha256']!=sha(bytes_for(rows)) or report['evidence_authenticity']!=AUTH:
        raise ValueError('invalid report identity')
    from compatibility import HEX, IMAGE
    a=report['attestation']
    if not isinstance(a,dict) or a.get('compiler')!=PIN or a.get('archive_sha256')!=BASELINE['linux_x64']['sha256'] or not isinstance(a.get('binary_sha256'),str) or not HEX.fullmatch(a['binary_sha256']) or not isinstance(a.get('image'),str) or not IMAGE.fullmatch(a['image']):
        raise ValueError('invalid compiler attestation')
    results=report['results']
    if not isinstance(results,list) or len(results)!=len(rows):raise ValueError('incomplete report')
    for r,out in zip(rows,results,strict=True):
        if not isinstance(out,dict) or set(out)!={'id','record_sha256','cases'} or out['id']!=r['id'] or out['record_sha256']!=sha(canonical(r).encode()) or not isinstance(out['cases'],list) or len(out['cases'])!=len(r['cases']):raise ValueError('record evidence mismatch')
        for c,oc in zip(r['cases'],out['cases'],strict=True):
            if not isinstance(oc,dict) or set(oc)!={'id','pair','source_sha256','expected','actual','status'} or oc['id']!=c['id'] or oc['pair']!=c['pair'] or oc['source_sha256']!=sha((r['reference']+'\n'+c['harness']).encode()) or canonical(oc['expected'])!=canonical(c['expected']):raise ValueError('case evidence mismatch')
            actual=valid_outcome(oc['actual']); status='infrastructure_error' if 'status' in actual else 'pass' if canonical(actual)==canonical(c['expected']) else 'fail'
            if oc['status']!=status:raise ValueError('status contradicts outcome')
    summary=summarize(results)
    if canonical(summary)!=canonical(report['summary']):raise ValueError('report summary mismatch')
    return summary


def main():
    import sys
    from release_corpus import no_duplicate,reject_constant
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('generate','check','validate','verify-report'));p.add_argument('--input',type=Path,default=DATA);p.add_argument('--report',type=Path);p.add_argument('--repo',type=Path);p.add_argument('--base',default='ubuntu:24.04');a=p.parse_args()
    if a.command=='generate':
        data=bytes_for(validate_structure(generate()));a.input.parent.mkdir(parents=True,exist_ok=True)
        if a.input.exists():
            if a.input.read_bytes()!=data:raise FileExistsError(a.input)
        else:
            with a.input.open('xb') as f:f.write(data)
    rows,digest=check(a.input)
    if a.command in ('generate','check'):
        print(canonical({'records':len(rows),'cases':sum(len(r['cases']) for r in rows),'pairs':sum(len(r['cases'])//2 for r in rows),'compiler_verified_records':0,'license_approved_records':0,'intended_use':'public_evaluation_candidate','sha256':digest}));return 0
    if not a.report:p.error('--report required')
    if a.command=='verify-report':
        summary=verify_report(rows,json.loads(a.report.read_text(encoding='utf-8'),object_pairs_hook=no_duplicate,parse_constant=reject_constant));print(canonical(summary));return 0 if summary['all_passed'] else 1
    if not a.repo:p.error('--repo required')
    if a.report.exists() or a.report.is_symlink():raise FileExistsError(a.report)
    sys.path.insert(0,str(a.repo.resolve()))
    from scarp_data import runner
    from scarp_data.core import LOCK
    if LOCK!=BASELINE:raise ValueError('baseline runner lock mismatch')
    result=evaluate(rows,build_image(BASELINE,a.base,runner.extract_binary),runner.run)
    summary=verify_report(rows,result)
    if sha(a.input.read_bytes())!=digest:raise ValueError('corpus changed during execution')
    a.report.parent.mkdir(parents=True,exist_ok=True)
    with a.report.open('xb') as f:f.write((canonical(result)+'\n').encode())
    print(canonical(summary));return 0 if summary['all_passed'] else 1

if __name__=='__main__':raise SystemExit(main())
