"""Deterministic semantic shortcut screening, not compiled mutation testing."""
from collections import Counter
import argparse
import json
import unicodedata
from pathlib import Path
from contrastive import check, DATA, arg_types, trunc, canonical, expected


def signed64(n):
    return ((n+2**63)%(2**64))-2**63


def compare_mutants():
    return {
        'always_strict':lambda a:a['a']>a['b'],
        'always_inclusive':lambda a:a['a']>=a['b'],
        'unsigned_order':lambda a:(a['a']%(2**64)>=a['b']%(2**64) if a['inclusive'] else a['a']%(2**64)>a['b']%(2**64)),
        'overflowing_subtraction':lambda a:signed64(a['a']-a['b'])>=0 if a['inclusive'] else signed64(a['a']-a['b'])>0,
        'reversed_order':lambda a:a['b']>=a['a'] if a['inclusive'] else a['b']>a['a'],
        'equality_only':lambda a:a['a']==a['b'],
    }


def text_mutants():
    return {
        'casefold':lambda a:a['left'].casefold()==a['right'].casefold(),
        'normalize_nfc':lambda a:unicodedata.normalize('NFC',a['left'])==unicodedata.normalize('NFC',a['right']),
        'trim':lambda a:a['left'].strip()==a['right'].strip(),
        'length_only':lambda a:len(a['left'])==len(a['right']),
        'empty_means_missing':lambda a:bool(a['left']) and bool(a['right']) and a['left']==a['right'],
        'first_scalar_only':lambda a:a['left'][:1]==a['right'][:1],
    }


def map_mutants():
    return {
        'insertion_order_sensitive':lambda a:a['left']==a['right'],
        'keys_only':lambda a:set(dict(a['left']))==set(dict(a['right'])),
        'values_only':lambda a:Counter(dict(a['left']).values())==Counter(dict(a['right']).values()),
        'one_way_subset':lambda a:all(dict(a['right']).get(k)==v for k,v in a['left']),
        'length_only':lambda a:len(a['left'])==len(a['right']),
        'empty_means_missing':lambda a:bool(a['left']) and bool(a['right']) and dict(a['left'])==dict(a['right']),
    }


def guard_mutants(conjunction):
    def predicate(q,l):return q>=l if conjunction else q<l
    def eager(a):
        # Evaluate the RHS before checking the guard, raising on zero.
        rhs=predicate(trunc(a['n'],a['d']),a['limit'])
        return (a['d']!=0 and rhs) if conjunction else (a['d']==0 or rhs)
    def floor_division(a):
        if a['d']==0:return not conjunction
        return predicate(a['n']//a['d'],a['limit'])
    def inverted_boundary(a):
        if a['d']==0:return not conjunction
        q=trunc(a['n'],a['d']);return q>a['limit'] if conjunction else q<=a['limit']
    def ignore_sign(a):
        if a['d']==0:return not conjunction
        return predicate(abs(a['n'])//abs(a['d']),a['limit'])
    return {
        'eager_rhs':eager,
        'floor_instead_of_truncation':floor_division,
        'wrong_threshold_boundary':inverted_boundary,
        'ignore_sign':ignore_sign,
        'guard_only':lambda a:(a['d']!=0 if conjunction else a['d']==0),
        'zero_denominator_wrong_answer':lambda a:conjunction if a['d']==0 else predicate(trunc(a['n'],a['d']),a['limit']),
    }


MUTANTS={'integer-threshold':compare_mutants(),'string-equality':text_mutants(),
         'map-equality':map_mutants(),'guarded-and':guard_mutants(True),'guarded-or':guard_mutants(False)}


def audit(rows):
    report=[]
    for r in rows:
        slug=r['id'].removeprefix('scarp-contrastive-')
        funcs={'always_true':lambda _:True,'always_false':lambda _:False,**MUTANTS[slug]}
        for name,fn in sorted(funcs.items()):
            killed=[]; errors=[]
            for c in r['cases']:
                try:
                    actual=expected(fn(arg_types(c['arguments'])))
                    if actual!=c['expected']:killed.append(c['id'])
                except (ZeroDivisionError,OverflowError):
                    killed.append(c['id']);errors.append(c['id'])
            report.append({'record':r['id'],'mutant':name,'killed':bool(killed),'detecting_cases':killed,'exception_cases':errors})
    return {'schema_version':1,'method':'Python semantic shortcut simulation; not compiled Scarp mutants',
            'mutants':len(report),'detected':sum(x['killed'] for x in report),'survivors':sum(not x['killed'] for x in report),'results':report}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--input',type=Path,default=DATA);p.add_argument('--report',type=Path);a=p.parse_args()
    rows,h=check(a.input); result={'corpus_sha256':h,**audit(rows)}
    if a.report:
        a.report.parent.mkdir(parents=True,exist_ok=True)
        with a.report.open('xb') as stream:stream.write((canonical(result)+'\n').encode())
    print(canonical({k:v for k,v in result.items() if k!='results'}))
    if result['survivors']:print(canonical([x for x in result['results'] if not x['killed']]))
    return 1 if result['survivors'] else 0

if __name__=='__main__':raise SystemExit(main())
