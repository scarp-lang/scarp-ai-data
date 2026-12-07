"""Contract completion and buffered output cases for published Scarp alpha.1."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from budget_boundary_corpus import report_header, summarize
from evidence_bundle import read_json
import exec_corpus
import module_corpus
import release_corpus as release
from release_diagnostics import MARKER, locate

DATA = release.ROOT / 'datasets/v008-contract-completion.jsonl'
MAX_BYTES = 64 * 1024
MAX_REPORT_BYTES = 256 * 1024
SOURCES = {
    'docs/functions.md': 'f018dcadd89cf0a560afa63b5a305544dc6a0df2',
    'tests/functions.rs': '27e2d7c0660e8dac8fdd1602f74428e4c9b17500',
    'docs/memory-lifetimes.md': 'e4fa5451c59e07ef875d27e4c318eee4cb4cbc03',
}
COMMAND = ['exec', '--diagnostic-format=json', '--', 'main.srp']


def fixture(label, marked, function, phase, *output):
    if phase is None:
        source = MARKER.sub(lambda token: token[2], marked)
        return exec_corpus.case(label, {'main.srp': source}, COMMAND[:],
                                stdout=''.join(release.out(line) for line in output))
    # Only the failing clause has a primary annotation. A single call site
    # is related, and offsets derive from the bytes of the unmarked fixture.
    source, positions = locate(marked)
    case = exec_corpus.case(label, {'main.srp': source}, COMMAND[:],
                            code=1, stderr='json_code', token='E0026')
    case['expected'].update(contract=f'{phase} contract failed in funcra {function}', locations=positions)
    return case


def annotated_clause(key, text, phase):
    return f'«p:{text}»' if key == phase else text


def shifted_cases():
    cases = []
    for label, start, change in (
        ('contract_needs_before_body', -1, 3), ('contract_needs_wins_over_ensures', -1, -9),
        ('contract_ensures_after_body', 4, -2), ('contract_result_minimum', 0, 0),
        ('contract_result_nominal', 7, 2), ('contract_result_large_drop', 13, -19),
    ):
        phase = 'needs' if start < 0 else ('ensures' if change < 0 else None)
        needs = annotated_clause('needs', 'needs start >= 0;', phase)
        ensures = annotated_clause('ensures', 'ensures result >= start;', phase)
        source = (f'funcra move_up(start: integer, delta: integer) -> integer {needs} {ensures} {{\n'
                  '    print("body"); return start + delta;\n}\nprint("queued");\n'
                  + ('eprint("not committed");\n' if phase else '')
                  + f'print(«r:move_up({start}, {change})»);\n')
        cases.append(fixture(label, source,'move_up',phase,'queued','body',start+change))
    return cases


def shadow_cases():
    cases = []
    for label, start, delta, undo in (
        ('contract_shadow_returns_original', 5, 7, True), ('contract_shadow_negative', -2, -3, True),
        ('contract_shadow_changed_scope_fails', 8, 4, False), ('contract_shadow_zero_change', 4, 0, False),
        ('contract_shadow_negative_delta_fails', -1, -5, False),
    ):
        phase = None if undo or delta == 0 else 'ensures'
        clause = annotated_clause('ensures','ensures result == source_value;',phase)
        # Unicode and CRLF exercise exact related spans on a runtime diagnostic.
        marked = ('// tested: घोसी e\u0301 🌍\r\n'
                 f'pure funcra recover(source_value: integer, delta: integer, undo: boolean) -> integer {clause} {{\r\n'
                 '    var source_value = source_value + delta;\r\n'
                 '    if undo { return source_value - delta; }\r\n'
                 '    return source_value;\r\n}\r\n'
                 f'print(«r:recover({start}, {delta}, {str(undo).lower()})»);\r\n')
        cases.append(fixture(label,marked,'recover',phase,start if undo else start+delta))
    return cases


def unit_cases():
    cases = []
    for label, amount, early in (
        ('contract_unit_early_success',0,True), ('contract_unit_fallthrough_success',17,False),
        ('contract_unit_early_failure',-3,True), ('contract_unit_fallthrough_failure',-3,False),
        ('contract_unit_early_positive',5,True),
    ):
        phase = 'ensures' if amount < 0 else None
        clause = annotated_clause('ensures','ensures amount >= 0;',phase)
        program = (f'funcra visit(amount: integer, exit_now: boolean) -> unit {clause} {{\n'
                   '    print("entered");\n    if exit_now { return; }\n    print("continued");\n}\n'
                   f'print("entry");\n«r:visit({amount}, {str(early).lower()})»;\nprint("done");\n')
        output = ('entry','entered','done') if early else ('entry','entered','continued','done')
        cases.append(fixture(label,program,'visit',phase,*output))
    return cases


def aggregate_cases():
    cases = []
    for label, first, last, replacement, preserved in (
        ('contract_saved_array_survives_update',5,9,99,True),
        ('contract_saved_array_preserves_sign',0,-19,2,True),
        ('contract_bad_alias_changes_visible_array',0,-19,2,False),
        ('contract_return_new_backing_with_same_values',2,5,5,False),
        ('contract_return_new_values_fails',7,-10,0,False),
        ('contract_saved_array_same_zero_payload',0,0,7,True),
    ):
        phase = None if preserved or replacement == last else 'ensures'
        clause = annotated_clause('ensures','ensures result[0] == first and result[1] == last;',phase)
        marked = (f'pure funcra snapshot(first: integer, last: integer, latest: integer, saved: boolean) '
                  f'-> array<integer,2> {clause} {{\n'
                  '    var working = [array: first, last];\n    bind before = working;\n'
                  '    working = array_set(working, 1, latest);\n'
                  '    if saved { return before; }\n    return working;\n}\n'
                  f'bind answer = «r:snapshot({first}, {last}, {replacement}, {str(preserved).lower()})»;\n'
                  'print(answer[0], answer[1]);\n')
        cases.append(fixture(label,marked,'snapshot',phase,f'{first} {last if preserved else replacement}'))
    return cases


def generate():
    raw = [
        ('clause-order','Distinguish a failed entry condition from a failed completion condition',
         'Preconditions win at entry. A failed precondition or postcondition discards pending output from both streams.',
         shifted_cases()),
        ('original-parameters','Evaluate a postcondition against the original parameter binding',
         'A body-local shadow must not replace the parameter observed by a postcondition, even on an early return.',
         shadow_cases()),
        ('unit-completion','Check unit postconditions for both bare return and fallthrough',
         'Explicit unit return and natural completion check the same postconditions. Check the exact selected output and failures.',
         unit_cases()),
        ('returned-array-snapshot','Check the exact returned array at completion',
         'A previously captured immutable array still holds its original elements after replacing a different backing. '
         'The contract checks the returned value, not object identity.',aggregate_cases()),
    ]
    rows = []
    for slug, title, contract, cases in raw:
        row = release.record('contract-completion-' + slug,'cli_workflow',title,contract,
                             'advanced',[],cases)
        row['provenance'] = {
            'kind':'original_generated','oracle':'contract_completion_corpus:v1',
            'source_references':[{'url':release.SOURCE+path,'git_blob_sha':blob} for path,blob in SOURCES.items()],
        }
        rows.append(row)
    return rows


def checked(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as stream:
        supplied = stream.read(MAX_BYTES + 1)
    if not 0 < len(expected) <= MAX_BYTES or supplied != expected:
        raise ValueError('contract corpus is not the canonical generated content')
    return rows, release.sha(supplied)


def matches(wanted, observed):
    release.valid_outcome(observed, allow_infrastructure=False)
    if not exec_corpus.matches(wanted, observed):
        return False
    if 'contract' not in wanted:
        return True
    diagnostic = release.decoded_diagnostic(observed['stderr'])
    return (diagnostic['message'] == wanted['contract']
            and release.match_locations(wanted['locations'], diagnostic))


def replay(rows, digest, report):
    canonical = release.canonical
    required = report_header(rows,digest,release.TARGET['linux_x64']['sha256'])
    if set(report) != set(required) | {'results','outcomes','all_passed'} or canonical(
            {key:report[key] for key in required}) != canonical(required):
        raise ValueError('contract evidence identity mismatch')
    ordered = [(row['id'],case) for row in rows for case in row['cases']]
    results = report['results']
    if not isinstance(results,list) or len(results) != len(ordered):
        raise ValueError('contract evidence case count mismatch')
    for (name,wanted), result in zip(ordered,results,strict=True):
        if (not isinstance(result,dict) or set(result) != {'record','case','expected','observed','pass'}
                or result['record'] != name or result['case'] != wanted['id']
                or canonical(result['expected']) != canonical(wanted['expected'])):
            raise ValueError('contract evidence case identity mismatch')
        if result['pass'] is not matches(wanted['expected'],result['observed']):
            raise ValueError('contract evidence verdict does not match observation')
    verdicts = summarize(results)
    if canonical({k:report[k] for k in verdicts}) != canonical(verdicts):
        raise ValueError('contract evidence summary does not match results')
    return {**required,**verdicts,'compiler_execution':False,
            'evidence_authenticity':'not independently established'}


def validate(rows, digest, archive):
    with TemporaryDirectory(prefix='scarp-contract-compiler-') as directory:
        binary, archive_sha = module_corpus.prepare_compiler(archive,Path(directory))
        results = run(rows,binary)
    return {**report_header(rows,digest,archive_sha),**summarize(results),'results':results}


def run(rows, binary):
    results = exec_corpus.collect(rows,binary)
    for result in results:
        result['pass'] = matches(result['expected'],result['observed'])
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('generate','check','validate','replay'))
    parser.add_argument('--input',type=Path,default=DATA)
    parser.add_argument('--archive',type=Path)
    parser.add_argument('--report',type=Path)
    args = parser.parse_args()
    if args.action == 'validate':
        if not args.archive or not args.report:
            parser.error('validate requires --archive and --report')
    elif args.action == 'replay':
        if args.archive or not args.report:
            parser.error('replay requires --report and no archive')
    elif args.archive or args.report:
        parser.error('check/generate do not accept --archive or --report')
    if args.action == 'generate':
        with args.input.open('xb') as stream:
            stream.write(release.bytes_for(generate()))
    rows,digest = checked(args.input)
    if args.action == 'validate':
        if args.report.exists() or args.report.is_symlink():
            raise FileExistsError(args.report)
        live = validate(rows,digest,args.archive)
        with args.report.open('xb') as stream:
            stream.write((release.canonical(live)+'\n').encode('utf-8'))
        output = {key:value for key,value in live.items() if key != 'results'}
    elif args.action == 'replay':
        saved,report_sha = read_json(args.report,MAX_REPORT_BYTES)
        output = {**replay(rows,digest,saved),'report_sha256':report_sha}
    else:
        output = {**report_header(rows,digest,None),'compiler_execution':False}
    print(release.canonical(output))
    return 0 if output.get('all_passed',True) else 1


if __name__ == '__main__':
    raise SystemExit(main())
