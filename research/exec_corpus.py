"""Exact CLI routing and redirected-input tasks for published Scarp alpha.1."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import tempfile

import module_corpus as shared
import release_corpus as release


DATA = release.ROOT / 'datasets/v008-exec-routing.jsonl'
SOURCE = 'docs/reference/cli.md'
MAX_DATA = 48 * 1024
MAIN = 'print(11);'
SRC = 'print(13);'
PAYLOAD = 'print(input_integer("N: ") * 2);'
MANIFEST = ('project "demo" { version: "0.1.0" entry: "code.srp" '
            'type: "application" dependencies {} }')
SPECIAL_NAMES = {'--interactive', '--diagnostic-format=json'}


def case(id_, files, args, *, stdout='', code=0, stderr='empty', token='', stdin='', cwd='.'):
    return {'id':id_, 'files':files, 'args':args, 'stdin':stdin, 'cwd':cwd,
            'expected':{'exit_code':code, 'stdout':stdout, 'stderr':stderr, 'token':token}}


def record(id_, title, contract, cases):
    row = release.record('exec-'+id_,'cli_workflow',title,contract,'intermediate',[SOURCE],cases)
    row['provenance']['oracle'] = 'exec_corpus:v1'
    return row


def generate():
    project = {'project/scarp.project':MANIFEST, 'project/code.srp':PAYLOAD,
               'project/data.txt':'99\r\n', 'data.txt':'21\r\n'}
    return [
        record('entry-precedence','Select only a supported default entrypoint',
               'A manifest wins over src/main.srp and main.srp. Without one, src/main.srp '
               'wins over main.srp. A parent project does not supply an implicit child target.', [
                   case('manifest_first',{'scarp.project':MANIFEST,'code.srp':'print(17);',
                        'src/main.srp':SRC,'main.srp':MAIN},['exec'],stdout='17\n'),
                   case('src_then_root',{'src/main.srp':SRC,'main.srp':MAIN},
                        ['exec','--max-steps','10000'],stdout='13\n'),
                   case('root_only',{'main.srp':MAIN},['exec','--'],stdout='11\n'),
                   case('child_does_not_inherit',{'scarp.project':MANIFEST,'code.srp':MAIN,
                        'child/custom.srp':SRC},['exec'],cwd='child',
                        code=2,stderr='text',token='no Scarp entrypoint found'),
               ]),
        record('operand-boundary','Keep flag-shaped filenames opaque',
               'After --, exactly one operand is allowed. Its spelling does not set an option or '
               'change the diagnostic output format.', [
                   case('interactive_filename',{'--interactive':MAIN},['exec','--','--interactive'],stdout='11\n'),
                   case('json_filename',{'--diagnostic-format=json':SRC},
                        ['exec','--','--diagnostic-format=json'],stdout='13\n'),
                   case('missing_json_filename',{},['exec','--','--diagnostic-format=json'],
                        code=1,stderr='text',token='error[E0038]'),
                   case('extra_operand',{'main.srp':MAIN},['exec','--','main.srp','extra'],
                        code=2,stderr='text',token='expected a command and a file path'),
               ]),
        record('input-route','Resolve redirected input independently of the project entry',
               'Explicit input-file paths are relative to the CLI working directory. The CR and LF '
               'both count toward the raw line limit; a visible prompt survives an input error.', [
                   case('redirected_file',project,['exec','--input-file','data.txt','--max-input-line-bytes','4','project'],
                        stdin='7\n',stdout='N: 42\n'),
                   case('redirected_stdin',project,['exec','project'],stdin='7\n',stdout='N: 14\n'),
                   case('raw_line_quota',project,['exec','--input-file','data.txt','--max-input-line-bytes','3','project'],
                        code=1,stderr='text',token='quota',stdout='N: '),
               ]),
        record('failure-routes','Distinguish usage, manifest, and source failures',
               'An invalid manifest never reroutes execution to a loose source file. Usage errors '
               'are detectable independently of program diagnostics. On published alpha.1, an '
               'explicit manifest-free directory surfaces a source loader error; later builds may '
               'improve this error without executing an unintended fallback.', [
                   case('malformed_manifest',{'scarp.project':'invalid','src/main.srp':SRC},
                        ['exec','--diagnostic-format=json'],code=1,stderr='json_message',token='scarp.project:1:1: expected'),
                   case('missing_budget_operand',{'scarp.project':'invalid','main.srp':MAIN},
                        ['exec','--diagnostic-format=json','--max-steps'],code=2,
                        stderr='json_message',token='expected a decimal execution limit'),
                   case('manifest_free_directory',{'project/main.srp':SRC,'main.srp':MAIN},
                        ['exec','--diagnostic-format=json','project'],code=1,
                        stderr='json_code',token='E0038'),
               ]),
    ]


def path_for(label):
    if not isinstance(label,str) or len(label)>100:
        raise ValueError('invalid fixture label')
    if label in SPECIAL_NAMES:
        return PurePosixPath(label)
    parts = label.split('/')
    if len(parts)>3 or any(not re.fullmatch(r'[a-z][a-z0-9_-]*(\.[a-z]+)?', part)
                            for part in parts):
        raise ValueError(f'noncanonical fixture path: {label!r}')
    return PurePosixPath(label)


def checked(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_DATA+1)
    if not 0<len(expected)<=MAX_DATA or actual!=expected:
        raise ValueError('CLI corpus must exactly match the bounded generated fixtures')
    return rows, release.sha(actual)


def matches(expected, result):
    if (expected['exit_code'], expected['stdout']) != (result['exit_code'], result['stdout']):
        return False
    mode, token, stderr = expected['stderr'], expected['token'], result['stderr']
    if mode=='empty':
        return stderr==''
    if mode=='text':
        return not stderr.lstrip().startswith(('{','[')) and token in stderr
    if mode=='json_code':
        diagnostic = release.decoded_diagnostic(stderr)
        return diagnostic is not None and diagnostic['code']==token
    if mode!='json_message':
        raise ValueError(f'unknown verifier {mode!r}')
    try:
        value = json.loads(stderr, object_pairs_hook=release.no_duplicate,
                           parse_constant=release.reject_constant)
    except ValueError:
        return False
    return (isinstance(value,dict) and type(value.get('schema_version')) is int
            and value['schema_version']==1 and value.get('severity')=='error'
            and 'code' in value and value['code'] is None
            and isinstance(value.get('message'),str) and token in value['message'])


def collect(rows, binary, *, local=False):
    observations = []
    for row in rows:
        for fixture in row['cases']:
            with tempfile.TemporaryDirectory(prefix='scarp-exec-fixture-') as work:
                root = Path(work)
                for label, payload in fixture['files'].items():
                    path = root/path_for(label)
                    path.parent.mkdir(parents=True,exist_ok=True)
                    with path.open('xb') as stream:
                        stream.write(payload.encode('utf-8'))
                cwd = root if fixture['cwd']=='.' else root/path_for(fixture['cwd'])
                result = subprocess.run([str(binary),*fixture['args']], cwd=cwd,
                                        input=fixture['stdin'].encode('utf-8'),
                                        capture_output=True, timeout=10, check=False)
                outcome = {'exit_code':result.returncode,
                           'stdout':result.stdout.decode('utf-8'),
                           'stderr':result.stderr.decode('utf-8').replace(str(root),'<fixture>')}
            if result.returncode<0:
                raise ValueError(f"compiler terminated by signal: {fixture['id']}")
            expected = fixture['expected']
            if local and fixture['id']=='manifest_free_directory':
                expected = {**expected,'stderr':'json_message','token':'could not open scarp.project or Scarp.project'}
            observations.append({'record':row['id'],'case':fixture['id'],'expected':expected,
                                 'observed':outcome,'pass':matches(expected,outcome)})
    return observations


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=('generate','check','validate'))
    parser.add_argument('--input',type=Path,default=DATA)
    compiler = parser.add_mutually_exclusive_group()
    compiler.add_argument('--archive',type=Path)
    compiler.add_argument('--local-binary',type=Path)
    parser.add_argument('--report',type=Path)
    args = parser.parse_args()
    validate = args.command=='validate'
    if validate != bool((args.archive or args.local_binary) and args.report) or (
        not validate and any((args.archive,args.local_binary,args.report))
    ):
        parser.error('validate requires --report and exactly one compiler source')
    if args.command=='generate':
        with args.input.open('xb') as stream:
            stream.write(release.bytes_for(generate()))
    rows,digest = checked(args.input)
    summary = {'sha256':digest,'records':len(rows),
               'cases':sum(len(row['cases']) for row in rows),
               'license_approval':False, 'compiler_execution':validate}
    if validate:
        if args.report.exists() or args.report.is_symlink():
            raise FileExistsError(args.report)
        with tempfile.TemporaryDirectory(prefix='scarp-exec-compiler-') as work:
            if args.local_binary:
                binary = args.local_binary.resolve(strict=True)
                with binary.open('rb') as stream:
                    digest_state = hashlib.sha256()
                    for chunk in iter(lambda: stream.read(65536), b''):
                        digest_state.update(chunk)
                provenance = {'local_binary_sha256':digest_state.hexdigest()}
            else:
                binary,archive_digest = shared.prepare_compiler(args.archive,Path(work))
                provenance = {'archive_sha256':archive_digest,'compiler':release.PIN}
            observations = collect(rows,binary,local=bool(args.local_binary))
        counts = Counter('pass' if item['pass'] else 'fail' for item in observations)
        summary.update(provenance,outcomes=dict(counts),all_passed=counts=={'pass':summary['cases']})
        with args.report.open('x',encoding='utf-8') as stream:
            stream.write(release.canonical({**summary,'results':observations})+'\n')
    print(release.canonical(summary))
    return 0 if summary.get('all_passed',True) else 1


if __name__=='__main__':
    raise SystemExit(main())
