"""Differential fixtures for the published Scarp Linux x86-64 executable backend."""
import argparse
from collections import Counter
from fractions import Fraction
from pathlib import Path
import re
import stat
import subprocess
import tempfile

from compatibility import TARGET, valid_outcome
from evidence_bundle import read_json
import module_corpus
import release_corpus as release

DATA = release.ROOT / 'datasets' / 'v008-native-parity.jsonl'
SOURCE_BLOB = '07aa78ffca6180130be91bf4166f0eeb174e587d'
REFERENCE = 'docs/native-linux-executable.md'
MAX_CORPUS_BYTES = 64 * 1024
MAX_IMAGE_BYTES = 512 * 1024
MAX_REPORT_BYTES = 512 * 1024
NATIVE_OPTIONS = ['native-exe', 'linux-x86_64', '3000', '16384']


def process_status(integer):
    return integer if 0 <= integer <= 125 else 126


def fixture(name, inputs, body, expected, prefix=''):
    source = prefix + 'pure funcra main() -> integer {\n' + body + '\n}\n'
    return {
        'id': name, 'inputs': inputs, 'source': source, 'integer_result': expected,
        'interpreter_stdout': f'{expected}\n', 'native_exit_status': process_status(expected),
    }


def task(name, purpose, cases):
    return {
        'id': name, 'category': 'backend-parity', 'purpose': purpose, 'cases': cases,
        'compiler': release.PIN, 'license_status': 'pending_review',
        'validation': {'status':'pending'},
        'source_reference': {'url':release.SOURCE+REFERENCE, 'git_blob_sha':SOURCE_BLOB},
    }


def branch(value):
    return fixture(f'v_{value}', [value], f'''    bind x = {value};
    if x < 0 {{ return 7 - x; }}
    if x == 0 {{ return 1; }}
    return x + 3;''', 7-value if value<0 else 1 if value==0 else value+3)


def loop(count, stop):
    result = sum(i for i in range(min(count,stop)) if i%2)
    return fixture(f'loop_{count}_{stop}', [count,stop], f'''    var total = 0;
    repeat {count} as i {{
        if i >= {stop} {{ break; }}
        if i % 2 == 0 {{ continue; }}
        total += i;
    }}
    return total;''', result)


def nested_calls(a,b):
    f = 'pure funcra lifted(x: integer) -> integer { return x * 3 + 4; }\n'
    f += 'pure funcra shifted(x: integer, y: integer) -> integer { return lifted(x - y) + y; }\n'
    return fixture(f'args_{a}_{b}', [a,b],
                   f'    return shifted({a}, {b}) - lifted({b});', 3*(a-b)-2*b, f)


def lazy(divisor, required):
    # Division is reachable only when the denominator is nonzero.
    integer = 10 if divisor!=0 and int(Fraction(18, divisor)) > required else 3
    return fixture(f'lazy_{divisor}_{required}', [divisor,required], f'''    bind x = {divisor};
    if x != 0 and 18 / x > {required} {{ return 10; }}
    return 3;''', integer)


def snapshots(index, change):
    snapshot=(4,9,16)
    return fixture(f'array_{index}_{change}', [index,change], f'''    var last = [array: 4,9,16];
    bind saved = last;
    last = [array: {change}, {change+1}, {change+2}];
    bind i = {index};
    return last[i] - saved[i];''', change+index-snapshot[index])


def generate():
    return [
        task('scalar-branch', 'Different possible successor arms share source code but not values.',
             [branch(value) for value in [-5,-1,0,1,9,122,123]]),
        task('repeat-control', 'Native counted loops retain locals across continue and break.',
             [loop(n,s) for n,s in [(0,3),(1,1),(7,7),(9,3),(9,0),(14,10),(18,25)]]),
        task('direct-call-order', 'Keep arithmetic operand ordering across direct native calls.',
             [nested_calls(a,b) for a,b in [(0,0),(4,2),(9,1),(12,4),(30,0),(-1,3),(60,5)]]),
        task('short-circuit', 'Do not evaluate unreachable integer division when divisor is zero.',
             [lazy(d,q) for d,q in [(0,2),(1,5),(2,9),(3,5),(-3,0),(7,3),(8,1)]]),
        task('array-snapshot', 'A fixed-array snapshot survives replacement of a logical local.',
             [snapshots(i,v) for i,v in [(0,16),(1,17),(2,18),(0,0),(1,6),(2,13),(2,150)]]),
        task('status-boundary', 'The native executable status convention is not a truncated print.',
             [fixture(f'status_{v}',[v],f'    return {v};',v)
              for v in [-1000000,-1,0,1,124,125,126,127,256]]),
    ]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as file:
        content = file.read(MAX_CORPUS_BYTES+1)
    if not 0 < len(expected) <= MAX_CORPUS_BYTES or content != expected:
        raise ValueError('native parity corpus is not the canonical generated content')
    return rows,release.sha(content)


def valid_executable(path):
    try:
        info=path.lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(info.st_mode) or not 64 <= info.st_size <= MAX_IMAGE_BYTES:
        return False
    with path.open('rb') as image:
        header=image.read(20)
    return (header[:6] == b'\x7fELF\x02\x01' and header[16:20] == b'\x02\x00\x3e\x00')


def capture(args, root):
    result=subprocess.run(args,cwd=root,stdin=subprocess.DEVNULL,capture_output=True,timeout=10)
    return {'exit_code':result.returncode,'stdout':result.stdout.decode('utf-8'),
            'stderr':result.stderr.decode('utf-8')}


def evaluate_case(binary, case, root):
    source = root/'standalone.srp'
    wrapped = root/'wrapped.srp'
    program = root/'probe.elf'
    source.write_bytes(case['source'].encode())
    wrapped.write_bytes((case['source']+'print(main());\n').encode())
    interpreter=capture([str(binary),'exec','--',str(wrapped)],root)
    emission=capture([str(binary),*NATIVE_OPTIONS,str(source),'-o',str(program)],root)
    result={'interpreter':interpreter,'emission':emission,'native':None}
    if emission != QUIET_SUCCESS or not valid_executable(program):
        return 'fail',result
    native=capture([str(program)],root)
    result['native']=native
    return observed_verdict(case, result), result


QUIET_SUCCESS = {'exit_code': 0, 'stdout': '', 'stderr': ''}


def observed_verdict(case, observed):
    wanted_interpreter = {**QUIET_SUCCESS, 'stdout': case['interpreter_stdout']}
    wanted_native = {**QUIET_SUCCESS, 'exit_code': case['native_exit_status']}
    return 'pass' if (
        observed['interpreter'] == wanted_interpreter
        and observed['emission'] == QUIET_SUCCESS
        and observed['native'] == wanted_native
    ) else 'fail'


def evidence_case(record, case):
    return {
        'record': record, 'case': case['id'],
        'expected': {'stdout': case['interpreter_stdout'], 'exit_status': case['native_exit_status']},
    }


def evaluate(binary, rows):
    results=[]
    for row in rows:
        for case in row['cases']:
            with tempfile.TemporaryDirectory(prefix='scarp-native-case-') as folder:
                try:
                    outcome,observed=evaluate_case(binary,case,Path(folder))
                except (OSError, subprocess.TimeoutExpired, UnicodeDecodeError) as error:
                    outcome,observed='infrastructure_error',{'reason':type(error).__name__}
            results.append({**evidence_case(row['id'], case), 'outcome': outcome,
                            'observed': observed})
    return results


def inventory(rows, digest, *, executed):
    return {
        'records': len(rows), 'cases': sum(len(row['cases']) for row in rows),
        'compiler': release.PIN, 'corpus_sha256': digest,
        'compiler_execution': executed, 'license_approval': False,
    }


def replay_verdict(case, observed):
    if not isinstance(observed, dict):
        raise ValueError('native observation must be an object')
    if set(observed) == {'reason'}:
        reason = observed['reason']
        if not isinstance(reason, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,79}', reason):
            raise ValueError('invalid native infrastructure reason')
        return 'infrastructure_error'
    if set(observed) != {'interpreter', 'emission', 'native'}:
        raise ValueError('native observation must include interpreter, emission and native phases')
    for stage, result in observed.items():
        if stage == 'native' and result is None:
            continue
        # A POSIX subprocess may be killed by a signal, encoded as a negative
        # code. This is an observed failure, not a passing native exit status.
        code = result.get('exit_code') if isinstance(result, dict) else None
        if type(code) is not int or not -127 <= code <= 255:
            raise ValueError(f'invalid native process exit code in {stage}')
        valid_outcome({**result, 'exit_code': abs(code)}, allow_infrastructure=False)
    if observed['native'] is not None and observed['emission'] != QUIET_SUCCESS:
        raise ValueError('native process observation requires quiet successful emission')
    return observed_verdict(case, observed)


def replay(rows, digest, report):
    """Check the exact pinned case ledger without running any compiler or image."""
    expected = {**inventory(rows, digest, executed=True),
                'archive_sha256': TARGET['linux_x64']['sha256']}
    metadata = {k: v for k, v in report.items() if k not in {'results', 'outcomes', 'all_passed'}}
    if release.canonical(metadata) != release.canonical(expected):
        raise ValueError('native report provenance or inventory does not match the pinned corpus')
    results = report.get('results')
    if not isinstance(results, list) or len(results) != expected['cases']:
        raise ValueError('native report has a missing or extra case')
    definitions = ((row['id'], case) for row in rows for case in row['cases'])
    counts = Counter()
    for (record, case), result in zip(definitions, results):
        label = f'{record}/{case["id"]}'
        if not isinstance(result, dict) or release.canonical({
            k: v for k, v in result.items() if k not in {'outcome', 'observed'}
        }) != release.canonical(evidence_case(record, case)):
            raise ValueError(f'native report definition does not match {label}')
        verdict = replay_verdict(case, result.get('observed'))
        if result.get('outcome') != verdict:
            raise ValueError(f'native report verdict does not match {label}')
        counts[verdict] += 1
    summary = {'outcomes': dict(counts), 'all_passed': counts == {'pass': expected['cases']}}
    supplied = {k: report.get(k) for k in summary}
    if release.canonical(supplied) != release.canonical(summary):
        raise ValueError('native report summary does not match replayed outcomes')
    return {
        **inventory(rows, digest, executed=False), **summary,
        'evidence_authenticity': 'not independently established',
    }


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('generate','check','validate','replay'))
    parser.add_argument('--input',type=Path,default=DATA)
    parser.add_argument('--archive',type=Path)
    parser.add_argument('--report',type=Path)
    args=parser.parse_args()
    live=args.action=='validate'
    if live and (args.archive is None or args.report is None):
        parser.error('validate requires --archive and --report')
    replaying = args.action == 'replay'
    if replaying and (args.report is None or args.archive is not None):
        parser.error('replay requires --report and does not accept --archive')
    if not (live or replaying) and (args.archive is not None or args.report is not None):
        parser.error('check and generate do not accept --archive or --report')
    if live and (args.report.exists() or args.report.is_symlink()):
        raise FileExistsError(args.report)
    if args.action=='generate':
        with args.input.open('xb') as file:
            file.write(release.bytes_for(generate()))
    rows,digest=check(args.input)
    if replaying:
        saved, report_digest = read_json(args.report, MAX_REPORT_BYTES)
        summary = replay(rows, digest, saved)
        print(release.canonical({**summary, 'report_sha256': report_digest}))
        return 0 if summary['all_passed'] else 1
    report = inventory(rows, digest, executed=live)
    if live:
        with tempfile.TemporaryDirectory(prefix='scarp-pinned-compiler-') as folder:
            binary,archive_digest=module_corpus.prepare_compiler(args.archive,Path(folder))
            results=evaluate(binary,rows)
        counts=dict(Counter(item['outcome'] for item in results))
        report.update(archive_sha256=archive_digest,outcomes=counts,all_passed=counts=={'pass':report['cases']})
        with args.report.open('x',encoding='utf-8',newline='\n') as file:
            file.write(release.canonical({**report,'results':results})+'\n')
    print(release.canonical(report))
    return 0 if report.get('all_passed',True) else 1


if __name__=='__main__':
    raise SystemExit(main())
