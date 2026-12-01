import argparse
import json
from collections import Counter
from pathlib import Path
from .core import ROOT, LOCK, canonical, check_all, read_jsonl, write_jsonl, file_hash
from .generate import generate
from .audit import audit
from .export import export_training
from .runner import build_image, run, verify_compiler
from . import curated
from .snapshot import build, review_template, verify_snapshot, read_object

DEFAULT = ROOT/'datasets/candidates/seed.jsonl'

def write_json(path,obj):
    path = Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    temp = path.with_suffix(path.suffix+'.tmp'); temp.write_bytes((canonical(obj)+'\n').encode()); temp.replace(path)

def summary(records):
    return {'records':len(records),'families':len({r['family'] for r in records}),
            'splits':dict(Counter(r['split'] for r in records)), 'validation':dict(Counter(r['validation']['status'] for r in records))}

def validate(records, attestation):
    image = verify_compiler(attestation, run)
    for r in records:
        actual = run(image,['exec','/input.srp','--max-steps','100000'],r['stdin'],r['code'])
        status = 'pass' if canonical(actual) == canonical(r['expected']) else ('infrastructure_error' if actual.get('status') == 'infrastructure_error' else 'fail')
        yield {'id':r['id'],'status':status,'actual':actual,'expected':r['expected']}

def main():
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest='command',required=True)
    g=sub.add_parser('generate'); g.add_argument('--output',type=Path,default=DEFAULT)
    c=sub.add_parser('check'); c.add_argument('--input',type=Path,default=DEFAULT)
    a=sub.add_parser('audit'); a.add_argument('--input',type=Path,default=DEFAULT)
    v=sub.add_parser('validate'); v.add_argument('--input',type=Path,default=DEFAULT); v.add_argument('--report',type=Path,default=ROOT/'reports/validation.json'); v.add_argument('--base',default='ubuntu:24.04')
    t=sub.add_parser('review-template'); t.add_argument('--input',type=Path,default=DEFAULT); t.add_argument('--output',type=Path,required=True)
    b=sub.add_parser('snapshot'); b.add_argument('--input',type=Path,default=DEFAULT); b.add_argument('--report',type=Path,required=True); b.add_argument('--review',type=Path,required=True); b.add_argument('--revision',required=True); b.add_argument('--output',type=Path,required=True)
    z=sub.add_parser('verify-snapshot'); z.add_argument('path',type=Path)
    e=sub.add_parser('export-training'); e.add_argument('snapshot',type=Path); e.add_argument('--output',type=Path,required=True)
    cg=sub.add_parser('generate-curated'); cg.add_argument('--output',type=Path,default=curated.DEFAULT)
    cc=sub.add_parser('check-curated'); cc.add_argument('--input',type=Path,default=curated.DEFAULT)
    cv=sub.add_parser('validate-curated'); cv.add_argument('--input',type=Path,default=curated.DEFAULT); cv.add_argument('--report',type=Path,default=ROOT/'reports/curated-validation.json'); cv.add_argument('--base',default='ubuntu:24.04')
    cr=sub.add_parser('verify-curated-report'); cr.add_argument('--input',type=Path,default=curated.DEFAULT); cr.add_argument('--report',type=Path,required=True)
    args=p.parse_args()
    if args.command=='verify-curated-report':
        rows,input_hash=curated.read(args.input)
        result=curated.verify_report(rows,input_hash,read_object(args.report)); print(canonical(result)); return 0 if result['all_passed'] else 1
    if args.command=='generate-curated':
        rows=curated.check(curated.generate()); write_jsonl(args.output,rows); print(canonical(curated.summary(rows))); return 0
    if args.command in ('check-curated','validate-curated'):
        rows,input_hash=curated.read(args.input)
        if args.command=='check-curated': print(canonical(curated.summary(rows))); return 0
        attestation=build_image(args.base)
        results=curated.validate(rows,attestation)
        if file_hash(args.input)!=input_hash: raise ValueError('curated corpus changed during validation')
        counts=dict(Counter(r['status'] for r in results))
        case_counts=dict(Counter(c['status'] for r in results for c in r['cases']))
        report={'schema_version':1,'input_sha256':input_hash,'compiler':attestation,'counts':counts,'case_counts':case_counts,'results':results}
        checked=curated.verify_report(rows,input_hash,report)
        write_json(args.report,report)
        print(canonical(checked)); return 0 if checked['all_passed'] else 1
    if args.command=='export-training': print(canonical(export_training(args.snapshot,args.output))); return 0
    if args.command=='review-template': review_template(args.input,args.output); return 0
    if args.command=='snapshot': print(canonical(build(args.input,args.report,args.review,args.revision,args.output))); return 0
    if args.command=='verify-snapshot': print(canonical(verify_snapshot(args.path))); return 0
    if args.command=='generate':
        records=generate(); write_jsonl(args.output,records); print(canonical(summary(records))); return 0
    input_hash=file_hash(args.input)
    records=check_all(read_jsonl(args.input))
    if input_hash != file_hash(args.input): raise ValueError('candidate file changed during read')
    if not records: raise ValueError('empty dataset')
    if args.command=='check': print(canonical(summary(records))); return 0
    if args.command=='audit': print(canonical(audit(records))); return 0
    attestation=build_image(args.base)
    results=list(validate(records,attestation)); counts=dict(Counter(r['status'] for r in results))
    if input_hash != file_hash(args.input): raise ValueError('candidate file changed during validation')
    write_json(args.report,{'schema_version':1,'input_sha256':input_hash,'compiler':attestation,'counts':counts,'results':results})
    print(canonical(counts)); return 0 if counts=={'pass':len(records)} else 1

if __name__=='__main__': raise SystemExit(main())
