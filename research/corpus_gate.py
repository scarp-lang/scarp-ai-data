"""Cross-corpus inventory and isolation gate. No compiler or publication action.

Exact program/input duplicates across training and evaluation fail. A lexical
screen is advisory: it masks literals, ignores comments and whitespace, and is
not a Scarp parser or semantic equivalence test. Public evaluation data is not
an independent secret benchmark. All candidates must still await validation and
licensing review.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
from pathlib import Path
import re
from compatibility import BASELINE, TARGET, pin, canonical
from oracle_audit import read_rows
import contrastive
import release_corpus

TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|[0-9]+(?:\.[0-9]+)?[dD]?|[A-Za-z_][A-Za-z_0-9]*|[^\s]')


def sha(value):
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


def lexical(source):
    tokens=[]
    for m in TOKEN.finditer(source):
        t=m.group()
        if t.startswith('//'):continue
        if t.startswith('"'):t='<string>'
        elif t[0].isdigit():t='<decimal>' if t.endswith(('d','D')) else '<number>'
        tokens.append(t)
    return sha(tokens)


def audit(seed, curated, release, evaluation):
    groups={'seed':seed,'curated':curated,'release':release,'contrastive':evaluation}
    ids=set(); inventory=[]
    for group, rows in groups.items():
        if not rows:raise ValueError('empty corpus: '+group)
        for r in rows:
            id_=r['id']
            if not isinstance(id_,str) or not id_ or id_ in ids:raise ValueError('duplicate or invalid record ID: '+str(id_))
            ids.add(id_)
            if r.get('validation')!={'status':'pending'} or r.get('license_status')!='pending_review':
                raise ValueError('candidate cannot self-certify: '+id_)
            if r.get('compiler')!=pin(TARGET if group=='release' else BASELINE):raise ValueError('compiler pin mismatch: '+id_)
            if group=='seed':
                split=r.get('split')
                if split not in ('train','validation','test'):raise ValueError('invalid seed split: '+id_)
                partition='training' if split=='train' else 'evaluation'
                cases=[(id_,r['code'],r['stdin'])]
            else:
                if group=='contrastive':
                    if r.get('split')!='evaluation_only' or r.get('intended_use')!='public_evaluation_candidate':raise ValueError('evaluation-only boundary changed: '+id_)
                    partition='evaluation'
                else:
                    expected='training_candidate' if group=='release' else 'curated_training_candidate'
                    if r.get('intended_use')!=expected or r.get('split') not in (None,'train'):raise ValueError('training candidate boundary changed: '+id_)
                    partition='training'
                cases=[]; seen=set()
                for c in r['cases']:
                    cid=c['id']
                    if not isinstance(cid,str) or not cid or cid in seen:raise ValueError('duplicate or invalid case ID: '+id_)
                    seen.add(cid)
                    code=release_corpus.program(r,c) if group=='release' else r['reference']+'\n'+c['harness']
                    cases.append((id_+'/'+cid,code,''))
                if not cases:raise ValueError('empty case list: '+id_)
            for cid,code,stdin in cases:
                if not isinstance(code,str) or not code.strip() or not isinstance(stdin,str):raise ValueError('invalid source or stdin: '+cid)
                if len(code.encode('utf-8'))>65536 or len(stdin.encode('utf-8'))>65536:raise ValueError('source or stdin exceeds bound: '+cid)
                code=code.replace('\r\n','\n').strip()
                inventory.append({'id':cid,'group':group,'partition':partition,
                                  'program_input_sha256':sha([code,stdin]),'program_sha256':sha(code),'lexical_sha256':lexical(code)})
    def overlaps(key):
        index=defaultdict(lambda:defaultdict(list))
        for row in inventory:index[row[key]][row['partition']].append(row['id'])
        return [{'sha256':h,'training':sorted(v['training']),'evaluation':sorted(v['evaluation'])}
                for h,v in sorted(index.items()) if set(v)=={'training','evaluation'}]
    exact=overlaps('program_input_sha256'); source=overlaps('program_sha256'); shapes=overlaps('lexical_sha256')
    return {'schema_version':1,'method':'cross-partition exact normalized source/input and conservative lexical screening; not semantic independence',
            'records':{k:len(v) for k,v in groups.items()},'cases':dict(sorted(Counter(x['group'] for x in inventory).items())),
            'partitions':dict(sorted(Counter(x['partition'] for x in inventory).items())),
            'record_count':len(ids),'case_count':len(inventory),'inventory_sha256':sha(sorted(inventory,key=lambda x:(x['group'],x['id']))),
            'exact_overlap':exact,'source_overlap':source,'lexical_overlap':shapes,'isolation_passed':not exact,
            'compiler_execution':False,'license_approval':False}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--repo',type=Path,required=True);p.add_argument('--report',type=Path);a=p.parse_args()
    seed,sh=read_rows(a.repo/'datasets/candidates/seed.jsonl');curated,ch=read_rows(a.repo/'datasets/candidates/curated.jsonl')
    release,rh=release_corpus.check(release_corpus.DATA);evaluation,eh=contrastive.check(contrastive.DATA)
    report={'input_sha256':{'seed':sh,'curated':ch,'release':rh,'contrastive':eh},**audit(seed,curated,release,evaluation)}
    if a.report:
        with a.report.open('xb') as f:f.write((canonical(report)+'\n').encode('utf-8'))
    print(canonical(report));return 0 if report['isolation_passed'] else 1

if __name__=='__main__':raise SystemExit(main())
