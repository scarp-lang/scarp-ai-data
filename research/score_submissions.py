"""Score user-supplied Scarp functions against published alpha.1 task cases.

This checks visible executable specifications, not correctness on unseen
inputs, model quality, or license/promotion readiness.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import stat
import sys

import release_corpus as corpus
from compatibility import TARGET, attest, build_image, canonical, valid_outcome

ROOT = Path(__file__).resolve().parents[1]
MAX_SUBMISSION_BYTES = 256 * 1024
MAX_SOURCE_BYTES = 32 * 1024


def scoreable(rows):
    tasks = {}
    for row in rows:
        if row['category'] != 'code_generation':
            continue
        if row['id'] in tasks:
            raise ValueError('duplicate scoreable task')
        if 'reference' not in row or not row['cases'] or any(
                c['expected']['mode'] != 'exec_exact' or not c.get('harness') for c in row['cases']):
            raise ValueError(f"{row['id']}: missing executable specification")
        tasks[row['id']] = row
    if not tasks:
        raise ValueError('no scoreable release tasks')
    return tasks


def read_submissions(path, tasks):
    with path.open('rb') as stream:
        data = stream.read(MAX_SUBMISSION_BYTES + 1)
    if not 0 < len(data) <= MAX_SUBMISSION_BYTES:
        raise ValueError('submission size outside bounds')
    submissions = {}
    lines = data.decode('utf-8').split('\n')
    if lines[-1] == '':
        lines.pop()
    if len(lines) > len(tasks):
        raise ValueError('more submissions than scoreable tasks')
    for number, line in enumerate(lines, 1):
        row = json.loads(line, object_pairs_hook=corpus.no_duplicate, parse_constant=corpus.reject_constant)
        if not isinstance(row, dict) or set(row) != {'task_id','source'}:
            raise ValueError(f'line {number}: expected exactly task_id and source')
        task_id, source = row['task_id'], row['source']
        if not isinstance(task_id, str) or task_id not in tasks:
            raise ValueError(f'line {number}: unknown or non-scoreable task')
        if task_id in submissions:
            raise ValueError(f'line {number}: duplicate task submission')
        if (not isinstance(source, str) or not source.strip() or '\x00' in source
                or len(source.encode('utf-8')) > MAX_SOURCE_BYTES):
            raise ValueError(f'line {number}: invalid source')
        submissions[task_id] = source
    return submissions, hashlib.sha256(data).hexdigest()


def plan_cases(submissions, tasks):
    """Bind exact candidate bytes to each trusted, independently-oracled harness."""
    planned = {}
    for task_id, source in sorted(submissions.items()):
        cases = []
        for case in tasks[task_id]['cases']:
            program = source + '\n\n' + case['harness']
            if len(program.encode('utf-8')) > corpus.MAX_BYTES:
                raise ValueError(f'{task_id}: assembled program exceeds size bound')
            valid_outcome({k:case['expected'][k] for k in ('exit_code','stdout','stderr')},
                          allow_infrastructure=False)
            cases.append((case, program))
        planned[task_id] = cases
    if not planned:
        raise ValueError('no submissions')
    return planned


def evaluate(planned, submissions, compiler, execute):
    attest(TARGET, compiler, execute, corpus.RUN_ARGS)
    counted = Counter()
    results = []
    for task_id, cases in planned.items():
        outcomes = []
        for case, program in cases:
            actual = execute(compiler['image'], corpus.RUN_ARGS, '', program)
            status = corpus.match_outcome(case['expected'], actual)
            outcomes.append({'case_id':case['id'], 'program_sha256':corpus.sha(program.encode('utf-8')),
                             'expected':case['expected'], 'actual':actual, 'status':status})
            counted[status] += 1
        verdict = ('infrastructure_error' if any(c['status']=='infrastructure_error' for c in outcomes)
                   else 'fail' if any(c['status']=='fail' for c in outcomes) else 'pass')
        results.append({'task_id':task_id, 'source_sha256':corpus.sha(submissions[task_id].encode('utf-8')),
                        'status':verdict, 'cases':outcomes})
    return {
        'results': results,
        'summary': {'submissions':dict(Counter(r['status'] for r in results)),
                    'cases':dict(counted), 'all_submitted_passed':bool(results) and all(r['status']=='pass' for r in results)},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('submissions', type=Path)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--base', default='ubuntu:24.04')
    parser.add_argument('--require-all', action='store_true',
                        help='Fail before execution unless every scoreable task has a submission')
    args = parser.parse_args()
    if args.report.exists() or args.report.is_symlink():
        raise FileExistsError(args.report)
    if not stat.S_ISREG(args.submissions.lstat().st_mode):
        raise ValueError('use a regular JSONL submission file')
    rows, corpus_hash = corpus.check(corpus.DATA)
    tasks = scoreable(rows)
    submissions, submission_hash = read_submissions(args.submissions, tasks)
    omitted = sorted(tasks.keys() - submissions.keys())
    if args.require_all and omitted:
        raise ValueError(f'missing submissions: {", ".join(omitted)}')
    planned = plan_cases(submissions, tasks)
    # Input preflight is complete before downloading or running a compiler.
    sys.path.insert(0, str(ROOT))
    from scarp_data import runner

    compiler = build_image(TARGET, args.base, runner.extract_binary)
    scored = evaluate(planned, submissions, compiler, runner.run)
    report = {
        'schema_version': 1, 'compiler_release': TARGET, 'compiler_attestation': compiler,
        'corpus_sha256': corpus_hash, 'submissions_sha256': submission_hash,
        'not_submitted': omitted, **scored,
        'scope': 'visible executable specifications only',
        'evidence_authenticity': 'requires trusted execution',
        'license_approval': False,
    }
    with args.report.open('xb') as stream:
        stream.write((canonical(report)+'\n').encode('utf-8'))
    print(canonical({'summary':scored['summary'],'not_submitted':omitted,'scope':report['scope']}))
    return 0 if scored['summary']['all_submitted_passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
