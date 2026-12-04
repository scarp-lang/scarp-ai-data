"""Compare two published Scarp releases on the same immutable candidate corpus.

No publication, metadata migration or remote writes. Docker is required only
for live execution; the comparison and reporting logic is independently testable.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import urllib.request

REPO = 'https://github.com/scarp-lang/scarp'
REVIEWED_HEAD = '4e82b2c2afefc98372b2b713215324a77ce96474'


def release(version, commit, checksum):
    tag = 'v' + version
    filename = f'scarp-{version}-x86_64-unknown-linux-gnu.tar.gz'
    return {'version': version, 'commit': commit, 'tag': tag,
            'release_url': f'{REPO}/releases/tag/{tag}',
            'linux_x64': {'url': f'{REPO}/releases/download/{tag}/{filename}',
                          'sha256': checksum}}


BASELINE = release('0.0.7-alpha.5', 'e36ad4164244742bdfea65465783e274686dacda',
                   '7132863023b7eeb9ac4d8a519e9d7a7f749bd09bfd1b2b3241859d9b6595e6d4')
TARGET = release('0.0.8-alpha.1', '1fb543716cdac3ecf99d271a071c3129cfc6ab86',
                 '9d13fa9c2393d477d8d0dc6093ef9ecc6255402f74486a201ebf3b87f3b16661')
HEX = re.compile(r'[0-9a-f]{64}\Z')
IMAGE = re.compile(r'sha256:[0-9a-f]{64}\Z')
MAX_TEXT = 65536
ARCHIVE_MAX = 32 * 1024 * 1024


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha_file(path):
    return digest_bytes(Path(path).read_bytes())


def valid_outcome(obj, *, allow_infrastructure=True):
    if not isinstance(obj, dict):
        raise ValueError('outcome must be a dictionary')
    if allow_infrastructure and set(obj) == {'status', 'reason'}:
        if (obj['status'] == 'infrastructure_error' and isinstance(obj['reason'], str)
                and obj['reason'].strip() and len(obj['reason'].encode('utf-8')) <= MAX_TEXT):
            return obj
    if (set(obj) != {'exit_code','stdout','stderr'} or type(obj['exit_code']) is not int
            or not 0 <= obj['exit_code'] <= 255
            or any(not isinstance(obj[k], str) or len(obj[k].encode('utf-8')) > MAX_TEXT
                   for k in ('stdout','stderr'))):
        raise ValueError('malformed execution outcome')
    return obj


def pin(lock):
    return {k: lock[k] for k in ('version','commit')}


def build_cases(seed, curated):
    """Convert existing records to cases without changing their source metadata."""
    cases = []
    for row in seed:
        if row['compiler'] != pin(BASELINE):
            raise ValueError('unexpected seed compiler pin')
        cases.append({'id':'seed/' + row['id'], 'group':'seed', 'split':row['split'],
                      'code':row['code'], 'stdin':row['stdin'], 'expected':row['expected']})
    for row in curated:
        if row['compiler'] != pin(BASELINE):
            raise ValueError('unexpected curated compiler pin')
        for case in row['cases']:
            cases.append({'id':'curated/' + row['id'] + '/' + case['id'], 'group':'curated',
                          'split':None, 'code':row['reference']+'\n'+case['harness'],
                          'stdin':'', 'expected':case['expected']})
    ids = set()
    for case in cases:
        if case['id'] in ids:
            raise ValueError('duplicate case ID: '+case['id'])
        ids.add(case['id'])
        valid_outcome(case['expected'],allow_infrastructure=False)
        for k in ('code','stdin'):
            if not isinstance(case[k],str) or len(case[k].encode('utf-8')) > MAX_TEXT:
                raise ValueError('invalid source or input')
        if not case['code'].strip():
            raise ValueError('empty case source')
    if not cases:
        raise ValueError('empty compatibility corpus')
    return sorted(cases,key=lambda c:c['id'])


def validate_attestation(lock, metadata):
    """Check identity metadata, not the authenticity of a claimed execution."""
    if (not isinstance(metadata,dict) or metadata.get('compiler') != pin(lock)
            or metadata.get('archive_sha256') != lock['linux_x64']['sha256']
            or not isinstance(metadata.get('image'),str) or not IMAGE.fullmatch(metadata['image'])
            or not isinstance(metadata.get('binary_sha256'),str) or not HEX.fullmatch(metadata['binary_sha256'])):
        raise ValueError('invalid compiler attestation')
    if 'base' in metadata and (not isinstance(metadata['base'],str)
            or not re.fullmatch(r'ubuntu:24\.04|ubuntu@sha256:[0-9a-f]{64}',metadata['base'])):
        raise ValueError('invalid compiler base image')
    return metadata['image']


def attest(lock, metadata, execute, args):
    image = validate_attestation(lock, metadata)
    version = valid_outcome(execute(image,['--version']))
    token = re.escape(lock['version'])
    if (version.get('exit_code') != 0 or version.get('stderr') != ''
            or not re.search(r'(?<![\w.\-])'+token+r'(?![\w.\-])',version.get('stdout',''))):
        raise ValueError('compiler version preflight failed: '+lock['version'])
    smoke = valid_outcome(execute(image,args,'','print(42);\n'))
    if smoke != {'exit_code':0,'stdout':'42\n','stderr':''}:
        raise ValueError('compiler smoke preflight failed: '+lock['version'])


def classify(expected, old, new):
    valid_outcome(expected,allow_infrastructure=False)
    valid_outcome(old); valid_outcome(new)
    if 'status' in old or 'status' in new:
        return 'infrastructure_error'
    if canonical(old) != canonical(expected):
        return 'baseline_mismatch_target_matches' if canonical(new)==canonical(expected) else 'baseline_mismatch'
    if canonical(new) != canonical(expected):
        return 'target_mismatch'
    return 'compatible'


def compare(cases, baseline, target, execute, args):
    if baseline.get('image') == target.get('image'):
        raise ValueError('baseline and target must use distinct images')
    attest(BASELINE,baseline,execute,args)
    attest(TARGET,target,execute,args)
    results = []
    for case in cases:
        old = execute(baseline['image'],args,case['stdin'],case['code'])
        new = execute(target['image'],args,case['stdin'],case['code'])
        status = classify(case['expected'],old,new)
        results.append({'id':case['id'], 'group':case['group'], 'split':case['split'],
                        'case_sha256':digest_bytes(canonical(case).encode('utf-8')),
                        'status':status,'expected':case['expected'],'baseline':old,'target':new})
    counts = dict(Counter(x['status'] for x in results))
    return {'counts':counts,'all_compatible':bool(results) and counts=={'compatible':len(results)},
            'results':results,'evidence_authenticity':'requires trusted execution and maintainer review'}


INVENTORY_FIELDS = {'schema_version','repository_head','repository_worktree_status',
                    'candidate_sha256','source_file_sha256','case_inventory_sha256',
                    'case_counts','baseline_release','target_release'}
EXECUTION_FIELDS = {'baseline_attestation','target_attestation','counts',
                    'all_compatible','results','evidence_authenticity'}
AUTH = 'requires trusted execution and maintainer review'


def case_inventory(cases):
    if not cases or len({c['id'] for c in cases})!=len(cases):
        raise ValueError('empty or duplicate case inventory')
    if cases!=sorted(cases,key=lambda c:c['id']):
        raise ValueError('case inventory must be in canonical order')
    return digest_bytes(canonical(cases).encode('utf-8')),dict(Counter(c['group'] for c in cases))


def validate_inventory(inventory,cases):
    if (not isinstance(inventory,dict) or set(inventory)!=INVENTORY_FIELDS
            or type(inventory['schema_version']) is not int or inventory['schema_version']!=1
            or not isinstance(inventory['repository_head'],str) or not re.fullmatch(r'[0-9a-f]{40}',inventory['repository_head'])
            or not isinstance(inventory['repository_worktree_status'],str)
            or inventory['baseline_release']!=BASELINE or inventory['target_release']!=TARGET):
        raise ValueError('invalid independent inventory metadata')
    hashes=inventory['candidate_sha256'];sources=inventory['source_file_sha256']
    if not isinstance(hashes,dict) or set(hashes)!={'seed','curated'}:
        raise ValueError('invalid candidate digests')
    if not isinstance(sources,dict) or 'config/compiler.json' not in sources or not any(k.startswith('scarp_data/') for k in sources):
        raise ValueError('missing source digests')
    for key in sources:
        if key!='config/compiler.json' and not re.fullmatch(r'scarp_data/[A-Za-z_][A-Za-z_0-9]*\.py',key):
            raise ValueError('unexpected source digest path')
    if any(not isinstance(v,str) or not HEX.fullmatch(v) for v in [*hashes.values(),*sources.values()]):
        raise ValueError('invalid inventory digest')
    digest,counts=case_inventory(cases)
    if inventory['case_inventory_sha256']!=digest or canonical(inventory['case_counts'])!=canonical(counts):
        raise ValueError('independent inventory does not match cases')


def verify_report(cases,inventory,report):
    """Recompute all saved evidence against independently read checkout data.

    A consistent report can still be fabricated: this function does not prove
    that a compiler was executed. Never treat it as publication authorization.
    """
    validate_inventory(inventory,cases)
    if not isinstance(report,dict):raise ValueError('report must be an object')
    status=report.get('status')
    fields=INVENTORY_FIELDS|{'status','compiler_execution'}
    if status=='executed':fields|=EXECUTION_FIELDS
    elif status!='inventory_only':raise ValueError('unknown report status')
    if set(report)!=fields or canonical({k:report[k] for k in INVENTORY_FIELDS})!=canonical(inventory):
        raise ValueError('report does not match independent checkout inventory')
    if status=='inventory_only':
        if report['compiler_execution'] is not False:raise ValueError('inventory cannot claim execution')
        return {'status':'inventory_only','case_counts':inventory['case_counts'],'compiler_execution':False,
                'evidence_authenticity':'not independently established'}
    if report['compiler_execution'] is not True or report['evidence_authenticity']!=AUTH:
        raise ValueError('invalid execution or authenticity claim')
    old_image=validate_attestation(BASELINE,report['baseline_attestation'])
    new_image=validate_attestation(TARGET,report['target_attestation'])
    if old_image==new_image:raise ValueError('baseline and target images must differ')
    results=report['results']
    if not isinstance(results,list) or len(results)!=len(cases):raise ValueError('missing or extra case evidence')
    counts=Counter()
    result_fields={'id','group','split','case_sha256','status','expected','baseline','target'}
    for case,outcome in zip(cases,results,strict=True):
        if not isinstance(outcome,dict) or set(outcome)!=result_fields:
            raise ValueError('malformed case evidence')
        if (any(outcome[k]!=case[k] for k in ('id','group','split'))
                or outcome['case_sha256']!=digest_bytes(canonical(case).encode('utf-8'))
                or canonical(outcome['expected'])!=canonical(case['expected'])):
            raise ValueError('case evidence identity or expectation mismatch')
        actual=classify(case['expected'],outcome['baseline'],outcome['target'])
        if outcome['status']!=actual:raise ValueError('case status contradicts observed outcomes')
        counts[actual]+=1
    compatible=counts=={'compatible':len(cases)}
    if canonical(report['counts'])!=canonical(dict(counts)) or report['all_compatible'] is not compatible:
        raise ValueError('report summary contradicts case evidence')
    return {'status':'executed','case_counts':inventory['case_counts'],'counts':dict(counts),
            'all_compatible':compatible,'compiler_execution_claimed':True,
            'evidence_authenticity':'not independently established'}


def read_report(path):
    def unique(pairs):
        result={}
        for k,v in pairs:
            if k in result:raise ValueError('duplicate report JSON key')
            result[k]=v
        return result
    def reject_constant(value):raise ValueError('non-finite report JSON constant')
    return json.loads(Path(path).read_text(encoding='utf-8'),object_pairs_hook=unique,parse_constant=reject_constant)


def build_image(lock, base, extract_binary):
    """Download the pinned official Linux archive and build a disposable image.

    Uses the existing repository's bounded executable extraction and execution
    primitives. No repository configuration is modified.
    """
    if not re.fullmatch(r'ubuntu:24\.04|ubuntu@sha256:[0-9a-f]{64}',base):
        raise ValueError('unsupported base image')
    asset = lock['linux_x64']
    with tempfile.TemporaryDirectory(prefix='scarp-compat-') as name:
        tmp=Path(name); archive=tmp/'compiler.tar.gz'; size=0; h=hashlib.sha256()
        with urllib.request.urlopen(asset['url'],timeout=30) as src, archive.open('wb') as dst:
            while True:
                block=src.read(65536)
                if not block: break
                size+=len(block)
                if size>ARCHIVE_MAX: raise ValueError('archive exceeds size limit')
                h.update(block); dst.write(block)
        if h.hexdigest()!=asset['sha256']:
            raise ValueError('compiler archive digest mismatch')
        binary=tmp/'scarp'; extract_binary(archive,binary); archive.unlink()
        binary_hash=sha_file(binary)
        (tmp/'Dockerfile').write_text(f'FROM {base}\nCOPY --chmod=755 scarp /usr/local/bin/scarp\nUSER 65534:65534\nWORKDIR /tmp\nENTRYPOINT ["/usr/local/bin/scarp"]\n',encoding='utf-8')
        iid=tmp/'iid'
        subprocess.run(['docker','build','--platform','linux/amd64','--iidfile',str(iid),str(tmp)],check=True,timeout=300)
        image=iid.read_text().strip()
        if not IMAGE.fullmatch(image): raise ValueError('invalid built image ID')
        return {'image':image,'archive_sha256':h.hexdigest(),'binary_sha256':binary_hash,
                'base':base,'compiler':pin(lock)}


def git(repo,*args):
    return subprocess.check_output(['git',*args],cwd=repo,text=True).strip()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repo',type=Path)
    parser.add_argument('--report',type=Path,required=True)
    parser.add_argument('--base',default='ubuntu:24.04')
    parser.add_argument('--expected-head',default=REVIEWED_HEAD,help='explicit reviewed descendant commit SHA (default: original PR head)')
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--inventory-only',action='store_true',help='check corpus and write inventory, without Docker')
    mode.add_argument('--verify-report',action='store_true',help='verify an existing report against this checkout, without Docker')
    ns=parser.parse_args(); root=ns.repo.resolve(); output=ns.report.resolve()
    if ns.report.is_symlink():raise ValueError('linked report path')
    if not ns.verify_report and output.exists(): raise FileExistsError(output)
    head=git(root,'rev-parse','HEAD')
    if not re.fullmatch(r'[0-9a-f]{40}',ns.expected_head) or head!=ns.expected_head:
        raise ValueError('Use the exact explicitly reviewed head; do not compare an unreviewed checkout')
    if head!=REVIEWED_HEAD:
        subprocess.run(['git','merge-base','--is-ancestor',REVIEWED_HEAD,head],cwd=root,check=True)
    sys.path.insert(0,str(root))
    from scarp_data import curated, runner
    from scarp_data.core import LOCK
    from scarp_data.snapshot import read_candidate
    if LOCK!=BASELINE: raise ValueError('repository baseline lock has changed')
    paths={'seed':root/'datasets/candidates/seed.jsonl','curated':root/'datasets/candidates/curated.jsonl'}
    seed,seed_hash=read_candidate(paths['seed']); tasks,task_hash=curated.read(paths['curated'])
    hashes={'seed':seed_hash,'curated':task_hash}
    cases=build_cases(seed,tasks)
    dirty=git(root,'status','--porcelain')
    sources = sorted((root/'scarp_data').glob('*.py')) + [root/'config/compiler.json']
    source_hashes = {p.relative_to(root).as_posix():sha_file(p) for p in sources}
    case_hash,case_counts=case_inventory(cases)
    inventory={'schema_version':1,'repository_head':head,'repository_worktree_status':dirty,
            'candidate_sha256':hashes,'source_file_sha256':source_hashes,'case_inventory_sha256':case_hash,
            'case_counts':case_counts,'baseline_release':BASELINE,'target_release':TARGET}
    validate_inventory(inventory,cases)
    report=dict(inventory)
    if ns.verify_report:
        report=read_report(output)
    elif ns.inventory_only:
        report.update({'status':'inventory_only','compiler_execution':False})
    else:
        old=build_image(BASELINE,ns.base,runner.extract_binary)
        new=build_image(TARGET,ns.base,runner.extract_binary)
        report.update({'status':'executed','compiler_execution':True,'baseline_attestation':old,'target_attestation':new})
        report.update(compare(cases,old,new,runner.run,runner.source_arguments()))
    verified=verify_report(cases,inventory,report)
    current_sources = sorted((root/'scarp_data').glob('*.py')) + [root/'config/compiler.json']
    if ({p.relative_to(root).as_posix():sha_file(p) for p in current_sources} != source_hashes
            or any(sha_file(paths[k])!=v for k,v in hashes.items())
            or git(root,'rev-parse','HEAD')!=head or git(root,'status','--porcelain')!=dirty):
        raise ValueError('checkout or corpus changed during comparison')
    if ns.verify_report:
        print(canonical(verified))
        return 0 if verified['status']=='inventory_only' or verified['all_compatible'] else 1
    output.parent.mkdir(parents=True,exist_ok=True)
    # Exclusive creation prevents replacing an earlier report.
    with output.open('x',encoding='utf-8',newline='\n') as stream:
        stream.write(canonical(report)+'\n')
    print(canonical({k:v for k,v in report.items() if k not in ('results','repository_worktree_status')}))
    return 0 if ns.inventory_only or report['all_compatible'] else 1


if __name__=='__main__':
    raise SystemExit(main())
