"""Generate and validate the exact alpha.1 multi-file module candidate corpus."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path, PurePosixPath
import platform
import re
import stat
import subprocess
import sys
import tempfile

from compatibility import ARCHIVE_MAX, TARGET, canonical, digest_bytes, pin, valid_outcome
from evidence_bundle import read_json
import module_corpus_specs as specs
import release_corpus as release

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'research/datasets/v008-module-boundaries.jsonl'
PART = re.compile(r'[a-z0-9][a-z0-9_-]*\Z')
FILE = re.compile(r'[a-z0-9][a-z0-9_-]*\.srp\Z')
MAX_FILES = 8
MAX_FILE_BYTES = 8192
MAX_CASE_BYTES = 32768
MAX_DATA_BYTES = 256 * 1024
MAX_REPORT_BYTES = 512 * 1024
RUNNER = 'native Linux x86-64; reviewed bundled fixtures only'


def case_path(path):
    # Canonical, portable fixture paths only, with no "." aliases or host
    # filename hazards. Scarp import spellings are independent of these keys.
    if not isinstance(path,str):
        raise ValueError('fixture path must be a string')
    parts = path.split('/')
    reserved = {'con','prn','aux','nul',*(f'com{i}' for i in range(1,10)),*(f'lpt{i}' for i in range(1,10))}
    if (len(path)>96 or len(parts)>4 or not FILE.fullmatch(parts[-1])
            or any(not PART.fullmatch(p) for p in parts[:-1])
            or any(p.split('.')[0] in reserved for p in parts)):
        raise ValueError(f'non-portable fixture path: {path!r}')
    return PurePosixPath(*parts)


def validate_case(case):
    files = case['files']
    if not isinstance(files,dict) or not 1<=len(files)<=MAX_FILES:
        raise ValueError('fixture file count outside bounds')
    entry = case_path(case['entry'])
    if len(entry.parts)!=1 or str(entry) not in files:
        raise ValueError('expected an entry file at the fixture root')
    total = 0
    for name, text in files.items():
        case_path(name)
        if not isinstance(text,str) or not text.strip() or '\x00' in text:
            raise ValueError('invalid fixture source')
        size = len(text.encode('utf-8'))
        if size>MAX_FILE_BYTES:
            raise ValueError('fixture source exceeds size bound')
        total += size
    if total>MAX_CASE_BYTES:
        raise ValueError('fixture total exceeds size bound')
    expected = case['expected']
    mode = expected['mode']
    if mode=='exec_exact':
        if set(expected)!={'mode','exit_code','stdout','stderr'} or expected['exit_code']!=0:
            raise ValueError('invalid success expectation')
        valid_outcome({k:expected[k] for k in ('exit_code','stdout','stderr')},allow_infrastructure=False)
    elif mode in {'verify_diagnostic', 'exec_diagnostic'}:
        fields = {'mode','exit_code','stdout','diagnostic_code','primary_source'}
        if mode == 'exec_diagnostic':
            fields.add('related_sources')
            trace = expected.get('related_sources')
            if (not isinstance(trace, list) or len(trace)>MAX_FILES*2
                    or any(not isinstance(owner,str) or owner not in files for owner in trace)):
                raise ValueError('invalid expected runtime call locations')
        if (set(expected)!=fields
                or type(expected['exit_code']) is not int or expected['exit_code']!=1 or expected['stdout']!=''
                or not isinstance(expected['diagnostic_code'],str)
                or not re.fullmatch(r'E[0-9]{4}',expected['diagnostic_code'])
                or expected['primary_source'] not in files):
            raise ValueError('invalid diagnostic expectation')
    else:
        raise ValueError('unknown fixture expectation mode')


def check(path, generate=specs.generate):
    with path.open('rb') as stream:
        data = stream.read(MAX_DATA_BYTES+1)
    rows = generate()
    golden = bytes_for(rows)
    if data!=golden:
        raise ValueError('module corpus is not its canonical generated content')
    seen = set()
    graphs = set()
    for row in rows:
        if (row['id'] in seen or row['compiler']!=pin(TARGET)
                or row['validation']!={'status':'pending'} or row['license_status']!='pending_review'):
            raise ValueError('invalid or duplicate module record')
        seen.add(row['id'])
        case_ids = set()
        for case in row['cases']:
            validate_case(case)
            graph = canonical([case['entry'],case['files']])
            if case['id'] in case_ids or graph in graphs:
                raise ValueError('duplicate case identifier or source graph')
            case_ids.add(case['id'])
            graphs.add(graph)
    return rows,digest_bytes(data)


def bytes_for(rows):
    payload = ''.join(canonical(row)+'\n' for row in rows).encode()
    if not 0<len(payload)<=MAX_DATA_BYTES:
        raise ValueError('module corpus bytes outside bounds')
    return payload


def owned_location(location, root):
    if not isinstance(location,dict) or not isinstance(location.get('path'),str):
        return None
    absolute = Path(location['path'])
    if not absolute.is_absolute():
        absolute = root/absolute
    # A matching basename is not enough: the complete location must remain
    # inside the canonical fixture root.
    try:
        return absolute.resolve().relative_to(root.resolve()).as_posix()
    except (ValueError, OSError, RuntimeError):
        return None


def owner_from_diagnostic(stderr, root):
    diagnostic = release.decoded_diagnostic(stderr)
    if diagnostic is None:
        return None,None
    return diagnostic['code'],owned_location(diagnostic.get('primary'),root)


def runtime_related_sources(stderr, root):
    diagnostic = release.decoded_diagnostic(stderr)
    related = diagnostic.get('related') if diagnostic is not None else None
    if not isinstance(related,list) or len(related)>MAX_FILES*2:
        return None
    return [owned_location(note.get('location') if isinstance(note,dict) else None,root)
            for note in related]


def observe(case, root, execute):
    validate_case(case)
    for name,text in case['files'].items():
        path = root/case_path(name)
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('xb') as stream:
            stream.write(text.encode('utf-8'))
    expected = case['expected']
    entry = str(root/case_path(case['entry']))
    mode = expected['mode']
    if mode == 'exec_diagnostic':
        command = [*release.RUN_ARGS[:-2], '--diagnostic-format=json', '--', entry]
    else:
        flags = release.RUN_ARGS if mode == 'exec_exact' else release.VERIFY_ARGS
        command = [*flags[:-1], entry]
    actual = valid_outcome(execute(command,root))
    if 'status' in actual:
        return 'infrastructure_error',actual
    if expected['mode']=='exec_exact':
        return release.match_outcome(expected,actual), actual
    code,owner = owner_from_diagnostic(actual['stderr'],root)
    result = {'exit_code':actual['exit_code'],'stdout':actual['stdout'],
              'diagnostic_code':code,'primary_source':owner}
    if mode == 'exec_diagnostic':
        result['related_sources'] = runtime_related_sources(actual['stderr'],root)
    return replay_status(case,result),result


def graph_digest(case):
    return digest_bytes(canonical([case['entry'], case['files']]).encode())


def evaluate(rows, execute):
    results = []
    for row in rows:
        for case in row['cases']:
            with tempfile.TemporaryDirectory(prefix='scarp-module-case-') as directory:
                status, observed = observe(case,Path(directory),execute)
            results.append({'record':row['id'],'case':case['id'],'status':status,
                            'source_graph_sha256':graph_digest(case),
                            'expected':case['expected'],'observed':observed})
    return results


def prepare_compiler(archive, directory):
    if platform.system()!='Linux' or platform.machine() not in ('x86_64','AMD64'):
        raise ValueError('live module checks require native Linux x86-64')
    if not stat.S_ISREG(archive.lstat().st_mode):
        raise ValueError('expected a regular release archive file')
    with archive.open('rb') as stream:
        payload = stream.read(ARCHIVE_MAX+1)
    archive_sha256 = hashlib.sha256(payload).hexdigest()
    if not 0<len(payload)<=ARCHIVE_MAX or archive_sha256!=TARGET['linux_x64']['sha256']:
        raise ValueError('release archive does not match checksum pin')
    verified = directory/'verified.tar.gz'
    verified.write_bytes(payload)
    binary = directory/'scarp'
    sys.path.insert(0,str(ROOT))
    from scarp_data.runner import extract_binary

    extract_binary(verified,binary)
    version = subprocess.check_output([str(binary),'--version'],stderr=subprocess.PIPE,timeout=10)
    if version!=f"scarp {TARGET['version']}\n".encode():
        raise ValueError('compiler CLI version does not match pin')
    return binary,archive_sha256


def live(rows, archive):
    with tempfile.TemporaryDirectory(prefix='scarp-module-compiler-') as directory:
        binary,digest = prepare_compiler(archive,Path(directory))

        def execute(args, root):
            try:
                result = subprocess.run([str(binary),*args],cwd=root,stdin=subprocess.DEVNULL,
                                        capture_output=True,timeout=12)
                if result.returncode<0:
                    return {'status':'infrastructure_error','reason':'compiler terminated by signal'}
                return {'exit_code':result.returncode,'stdout':result.stdout.decode('utf-8'),
                        'stderr':result.stderr.decode('utf-8')}
            except subprocess.TimeoutExpired:
                return {'status':'infrastructure_error','reason':'compiler timeout'}
            except UnicodeDecodeError:
                return {'status':'infrastructure_error','reason':'compiler invalid UTF-8 output'}

        return {'archive_sha256':digest,'compiler':pin(TARGET),'results':evaluate(rows,execute),
                'runner':RUNNER}


def inventory(rows, digest):
    return {'records': len(rows), 'cases': sum(len(row['cases']) for row in rows),
            'sha256': digest, 'compiler_execution': False, 'license_approval': False}


def replay_status(case, observed):
    """Derive a verdict from the saved observation, never its saved status."""
    if not isinstance(observed, dict):
        raise ValueError('observation must be an object')
    expected = case['expected']
    if 'status' in observed or expected['mode'] == 'exec_exact':
        actual = valid_outcome(observed)
        if 'status' in actual:
            return 'infrastructure_error'
        return release.match_outcome(expected, actual)
    code = observed.get('diagnostic_code')
    owner = observed.get('primary_source')
    fields = {'exit_code', 'stdout', 'diagnostic_code', 'primary_source'}
    if expected['mode'] == 'exec_diagnostic':
        fields.add('related_sources')
        trace = observed.get('related_sources')
        if trace is not None and (not isinstance(trace,list) or len(trace)>MAX_FILES*2
                or any(source is not None and (not isinstance(source,str) or len(source)>4096)
                       for source in trace)):
            raise ValueError('invalid normalized runtime call locations')
    if (set(observed) != fields
            or (code is not None and (not isinstance(code, str) or not re.fullmatch(r'E[0-9]{4}', code)))
            or (owner is not None and (not isinstance(owner, str) or len(owner) > 4096))):
        raise ValueError('invalid normalized diagnostic observation')
    valid_outcome({'exit_code': observed['exit_code'], 'stdout': observed['stdout'], 'stderr': ''},
                  allow_infrastructure=False)
    return 'pass' if canonical({**observed, 'mode': expected['mode']}) == canonical(expected) else 'fail'


def replay(rows, digest, report):
    """Validate saved evidence against the canonical corpus without running Scarp."""
    expected = {
        **inventory(rows, digest), 'compiler_execution': True, 'compiler': pin(TARGET),
        'archive_sha256': TARGET['linux_x64']['sha256'], 'runner': RUNNER,
    }
    results = report.get('results')
    supplied = {key: value for key, value in report.items() if key not in {'results', 'outcomes', 'all_passed'}}
    if canonical(supplied) != canonical(expected):
        raise ValueError('module report provenance or inventory does not match the pinned corpus')
    if not isinstance(results, list) or len(results) != expected['cases']:
        raise ValueError('module report has a missing or extra case')
    counts = Counter()
    definitions = ((row['id'], case) for row in rows for case in row['cases'])
    for (record_id, case), result in zip(definitions, results):
        definition = {'record': record_id, 'case': case['id'],
                      'source_graph_sha256': graph_digest(case), 'expected': case['expected']}
        if not isinstance(result, dict) or canonical({
            key: value for key, value in result.items() if key not in {'observed', 'status'}
        }) != canonical(definition):
            raise ValueError(f'module report definition does not match {record_id}/{case["id"]}')
        status = replay_status(case, result.get('observed'))
        if result.get('status') != status:
            raise ValueError(f'module report verdict does not match {record_id}/{case["id"]}')
        counts[status] += 1
    all_passed = counts == {'pass': expected['cases']}
    if canonical({'outcomes': report.get('outcomes'), 'all_passed': report.get('all_passed')}) != canonical({
        'outcomes': dict(counts), 'all_passed': all_passed
    }):
        raise ValueError('module report summary does not match replayed outcomes')
    return {**inventory(rows, digest), 'outcomes': dict(counts), 'all_passed': all_passed,
            'evidence_authenticity': 'not independently established'}



def main(*, description=__doc__, data=DATA, generate=specs.generate):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument('command',choices=('generate','check','validate','replay'))
    parser.add_argument('--input',type=Path,default=data)
    parser.add_argument('--archive',type=Path)
    parser.add_argument('--report',type=Path)
    args = parser.parse_args()
    if args.command=='generate':
        with args.input.open('xb') as stream:
            stream.write(bytes_for(generate()))
    rows,digest = check(args.input,generate)
    summary = inventory(rows, digest)
    if args.command == 'replay':
        if args.report is None or args.archive is not None:
            parser.error('replay requires --report and does not accept --archive')
        saved, report_digest = read_json(args.report, MAX_REPORT_BYTES)
        replayed = replay(rows, digest, saved)
        print(canonical({**replayed, 'report_sha256': report_digest}))
        return 0 if replayed['all_passed'] else 1
    if args.command != 'validate':
        print(canonical(summary))
        return 0
    if args.archive is None or args.report is None:
        parser.error('validate requires --archive and --report')
    if args.report.exists() or args.report.is_symlink():
        raise FileExistsError(args.report)
    results = live(rows,args.archive)
    counts = dict(Counter(row['status'] for row in results['results']))
    all_passed = counts=={'pass':summary['cases']}
    report = {**summary,**results,'compiler_execution':True,'all_passed':all_passed,'outcomes':counts}
    with args.report.open('xb') as stream:
        stream.write((canonical(report)+'\n').encode())
    print(canonical({k:v for k,v in report.items() if k!='results'}))
    return 0 if all_passed else 1


if __name__=='__main__':
    raise SystemExit(main())
