"""Deterministic execution-budget boundaries on published Scarp alpha.1."""

import argparse
from collections import Counter
from pathlib import Path
import tempfile

import exec_corpus
from evidence_bundle import read_json
import module_corpus
import release_corpus as release

DATA = release.ROOT / 'datasets/v008-budget-boundaries.jsonl'
MAX_CORPUS_BYTES = 64 * 1024
MAX_REPORT_BYTES = 256 * 1024
SOURCES = {
    'docs/budgets.md': '16decd98a918ab30df235624087d322d2156bc2c',
    'docs/memory-lifetimes.md': 'e4fa5451c59e07ef875d27e4c318eee4cb4cbc03',
    'docs/fixed-arrays.md': '215a6138c0449bfaf6e9c832b95d824c5bc8e1a6',
}


def case(label, flag, limit, source, *, stdout='', diagnostic=None):
    args = ['exec', '--diagnostic-format=json', flag, str(limit), '--', 'main.srp']
    return exec_corpus.case(label, {'main.srp': source + '\n'}, args,
                           stdout=stdout if diagnostic is None else '',
                           code=0 if diagnostic is None else 1,
                           stderr='empty' if diagnostic is None else 'json_code',
                           token=diagnostic or '')


def boundary(label, flag, limit, source, required, diagnostic, stdout=''):
    return case(label, flag, limit, source, stdout=stdout,
                diagnostic=None if limit >= required else diagnostic)


def row(slug, title, contract, cases, docs=('docs/budgets.md',)):
    item = release.record('budget-boundary-' + slug, 'cli_workflow', title,
                          contract, 'intermediate', [], cases)
    item['provenance'] = {
        'kind': 'original_generated',
        'oracle': 'budget_boundary_corpus:v1',
        'source_references': [{'url': release.SOURCE + source, 'git_blob_sha': SOURCES[source]}
                              for source in docs],
    }
    return item


def step_cases():
    ceilings = ((0, 2), (0, 3), (1, 5), (1, 6), (2, 8), (2, 9), (8, 27))
    return [
        boundary(f'empty_repeat_{count}_steps_{limit}', '--max-steps', limit,
                 f'repeat {count} as position {{}}', 3 + 3 * count, 'E0017')
        for count, limit in ceilings
    ]


def selected_calls():
    output = 'pure funcra amount() -> integer { return 8; } '
    predicates = [
        ('call_and_discarded', 'false and amount() == 8', 0, 0, False),
        ('call_or_discarded', 'true or amount() == 8', 0, 0, True),
        ('call_and_selected_no_budget', 'true and amount() == 8', 0, 1, True),
        ('call_and_selected_exact_budget', 'true and amount() == 8', 1, 1, True),
        ('call_or_selected_no_budget', 'false or amount() == 11', 0, 1, False),
        ('call_or_selected_exact_budget', 'false or amount() == 11', 1, 1, False),
    ]
    return [
        boundary(label, '--max-calls', limit,
                 output + f'print("start"); if {condition} {{ print("selected"); }} print("done");',
                 needed, 'E0027', 'start\nselected\ndone\n' if selected else 'start\ndone\n')
        for label, condition, limit, needed, selected in predicates
    ]


def shared_output_statements():
    program = 'write(); ewrite(); print(3);'
    skipped = 'if false { write(); ewrite(); } print(17);'
    return [
        boundary(label, '--max-prints', limit, source, required, 'E0018', stdout)
        for label, source, limit, required, stdout in (
            ('empty_writes_still_count', program, 2, 3, '3\n'),
            ('empty_writes_exact_budget', program, 3, 3, '3\n'),
            ('no_selected_output_allowance', program, 0, 3, '3\n'),
            ('unselected_writes_do_not_count', skipped, 1, 1, '17\n'),
            ('unselected_writes_cannot_skip_selected_print', skipped, 0, 1, '17\n'),
        )
    ]


def capture_cost(values):
    # Each solitary print attaches LF without another snapshot charge.
    return sum(64 + (len(value.encode('utf-8')) if isinstance(value, str) else 8) for value in values)


def captured_bytes():
    inputs = [
        ('capture_utf8_half_scalar_rejected', 65, ('é',)),
        ('capture_utf8_exact_bytes', 66, ('é',)),
        ('capture_combining_codepoints_utf8', 66, ('e\u0301',)),
        ('capture_combining_exact_bytes', 67, ('e\u0301',)),
        ('capture_shared_statements_rollback', 143, (1, 2)),
        ('capture_shared_statements_exact', 144, (1, 2)),
        ('capture_empty_string_exact_charge', 64, ('',)),
    ]
    return [
        boundary(label, '--max-capture-bytes', max_bytes,
                 ' '.join(f'print({release.text(value)});' for value in values),
                 capture_cost(values), 'E0029', ''.join(release.out(value) for value in values))
        for label, max_bytes, values in inputs
    ]


def lifetime_payload():
    factory = 'pure funcra first_value() -> integer { bind sample = [array: 7, 2]; return sample[0]; } '
    clone = ('pure funcra pick(sample: array<integer,2>) -> integer { return sample[0]; } '
             'bind pair = [array: 7, 2]; bind alias = pair; print(pick(alias)); print(pick(pair));')
    return [
        case('array_single_backing_budget_256', '--max-array-bytes', 256,
             factory + 'print(first_value());', stdout='7\n'),
        case('array_retirement_does_not_refund', '--max-array-bytes', 256,
             factory + 'print(first_value()); print(first_value());', diagnostic='E0064'),
        case('array_two_new_backings_budget_512', '--max-array-bytes', 512,
             factory + 'print(first_value()); print(first_value());', stdout='7\n7\n'),
        case('array_alias_and_argument_share_backing', '--max-array-bytes', 256, clone, stdout='7\n7\n'),
        case('array_allocation_zero_cap', '--max-array-bytes', 0, clone, diagnostic='E0064'),
    ]


def generate():
    return [
        row('work-counter', 'Check exact work boundaries for empty counted loops',
            'The published alpha.1 lowering counts an empty repeat as 3 + 3*n steps. '
            'One step below fails; exact allowance is sufficient.', step_cases()),
        row('selected-call-counter', 'Charge only selected short-circuit calls',
            'Zero calls is sufficient only when the call is skipped. Selected failure discards '
            'earlier buffered stdout even if a literal print preceded that call.', selected_calls()),
        row('selected-output-statements', 'Count selected output statements even when empty',
            'Empty writes to stdout and stderr still share the selected print quota, but '
            'writes in an untaken branch do not count.', shared_output_statements()),
        row('capture-bytes', 'Meter UTF-8 bytes and preserve output atomicity',
            'A print charges 64 plus string UTF-8 bytes or 72 for an integer. The capture cap '
            'spans all selected statements and failure discards earlier output.', captured_bytes()),
        row('array-retirement-ledger', 'Separate retired arrays from cumulative allocation',
            'One 256-byte allowance covers the published Linux layout of one test backing. '
            'Two freshly allocated arrays need more; retired payload is not refunded. '
            'Copying an alias and binding it as an argument do not allocate another backing.',
            lifetime_payload(), ('docs/fixed-arrays.md', 'docs/memory-lifetimes.md')),
    ]


def checked(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_CORPUS_BYTES + 1)
    if not 0 < len(expected) <= MAX_CORPUS_BYTES or actual != expected:
        raise ValueError('budget boundary corpus is not the canonical generated content')
    return rows, release.sha(actual)


def report_header(rows, digest, archive_sha):
    return {'schema_version': 1, 'compiler': release.PIN, 'archive_sha256': archive_sha,
            'corpus_sha256': digest, 'records': len(rows),
            'cases': sum(len(row['cases']) for row in rows),
            'compiler_execution': True, 'license_approval': False}


def summarize(results):
    outcomes = Counter('pass' if result['pass'] else 'fail' for result in results)
    return {'outcomes': dict(outcomes), 'all_passed': bool(results) and outcomes == {'pass': len(results)}}


def replay(rows, digest, report):
    canonical = release.canonical
    header = report_header(rows, digest, release.TARGET['linux_x64']['sha256'])
    fields = set(header) | {'results', 'outcomes', 'all_passed'}
    if set(report) != fields or canonical({key: report[key] for key in header}) != canonical(header):
        raise ValueError('budget report identity differs from pinned catalogue or compiler archive')
    definitions = [(row['id'], case) for row in rows for case in row['cases']]
    results = report['results']
    if not isinstance(results, list) or len(results) != len(definitions):
        raise ValueError('budget report case count mismatch')
    for (name, expected), result in zip(definitions, results, strict=True):
        if (not isinstance(result, dict) or set(result) != {'record', 'case', 'expected', 'observed', 'pass'}
                or result['record'] != name or result['case'] != expected['id']
                or canonical(result['expected']) != canonical(expected['expected'])):
            raise ValueError('budget report case differs from catalogue')
        release.valid_outcome(result['observed'], allow_infrastructure=False)
        if result['pass'] is not exec_corpus.matches(expected['expected'], result['observed']):
            raise ValueError(f'budget report verdict disagrees with observation: {result["case"]}')
    summary = summarize(results)
    if canonical({key: report[key] for key in summary}) != canonical(summary):
        raise ValueError('budget report summary disagrees with replay')
    return {**header, **summary, 'compiler_execution': False,
            'evidence_authenticity': 'not independently established'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('generate', 'check', 'validate', 'replay'))
    parser.add_argument('--input', type=Path, default=DATA)
    parser.add_argument('--archive', type=Path)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    if args.command == 'validate':
        if args.archive is None or args.report is None:
            parser.error('validate requires --archive and --report')
    elif args.command == 'replay':
        if args.archive is not None or args.report is None:
            parser.error('replay requires --report and does not accept --archive')
    elif args.archive is not None or args.report is not None:
        parser.error('check/generate do not accept --archive or --report')
    if args.command == 'generate':
        with args.input.open('xb') as stream:
            stream.write(release.bytes_for(generate()))
    rows, digest = checked(args.input)
    if args.command == 'validate':
        if args.report.exists() or args.report.is_symlink():
            raise FileExistsError(args.report)
        with tempfile.TemporaryDirectory(prefix='scarp-budget-compiler-') as work:
            binary, archive_sha = module_corpus.prepare_compiler(args.archive, Path(work))
            results = exec_corpus.collect(rows, binary)
        header = report_header(rows, digest, archive_sha)
        output = {**header, **summarize(results)}
        with args.report.open('xb') as stream:
            stream.write((release.canonical({**output, 'results': results}) + '\n').encode('utf-8'))
    elif args.command == 'replay':
        saved, report_sha = read_json(args.report, MAX_REPORT_BYTES)
        output = {**replay(rows, digest, saved), 'report_sha256': report_sha}
    else:
        output = {**report_header(rows, digest, None), 'compiler_execution': False}
    print(release.canonical(output))
    return 0 if output.get('all_passed', True) else 1


if __name__ == '__main__':
    raise SystemExit(main())
