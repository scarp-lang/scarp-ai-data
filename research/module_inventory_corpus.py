"""Read-only module JSON inspection cases for the published Scarp alpha.1 CLI."""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import tempfile

from evidence_bundle import read_json
import module_corpus
import release_corpus as release

DATA = release.ROOT / 'datasets/v008-module-inventory.jsonl'
MAX_BYTES = 96 * 1024
MAX_REPORT_BYTES = 512 * 1024
MAX_OUTPUT_BYTES = 64 * 1024
SOURCES = {
    'docs/module-json.md': '7fd291af5d7c82e2fd3433e0ad2efc9d4a573885',
    'docs/module-inspection.md': 'e1582a26828a792e85e44c4b37328aba684edd46',
}


def byte_span(text, part, start=0):
    offset = text.index(part, start)
    return [len(text[:offset].encode('utf-8')), len(text[:offset+len(part)].encode('utf-8'))]


def import_edge(source, specifier, alias, target):
    path = release.text(specifier)
    statement = f'import {path} as {alias};'
    offset = source.index(statement)
    return {
        'path': specifier, 'alias': alias, 'target': target,
        'span': byte_span(source, statement, offset), 'path_span': byte_span(source, path, offset),
        'alias_span': byte_span(source, alias, offset + len(f'import {path} as ')),
    }


def symbol(source, name, type_='integer', *, visibility=True):
    return {'name': name, 'public': visibility, 'span': byte_span(source, name, source.index('bind')),
            'kind': 'constant', 'type': type_}


def func_symbol(source, name, params, result='integer', *, visible=True):
    declaration = source.index('funcra ' + name)
    return {
        'name': name, 'public': visible, 'span': byte_span(source, name, declaration),
        'kind': 'function', 'pure': True, 'result': result,
        'parameters': [
            {'name': alias, 'type': shape, 'has_default': default,
             'span': byte_span(source, alias, source.index('(', declaration))}
            for alias, shape, default in params
        ],
    }


def module(module_id, path, *, imports=(), dependencies=(), dependents=(), symbols=()):
    return {'id': module_id, 'path': path, 'imports': list(imports), 'dependencies': list(dependencies),
            'dependents': list(dependents), 'symbols': list(symbols)}


def inventory(version, *modules, constants=()):
    return {'schema_version': version, 'entry': 0, 'modules': list(modules),
            'constant_dependencies': list(constants)}


def case(label, files, expected, *, entry='main.srp'):
    return {'id': label, 'entry': entry, 'files': files, 'expected': expected}


def row(slug, title, contract, cases):
    item = release.record('module-inventory-' + slug, 'cli_workflow', title,
                          contract, 'intermediate', [], cases)
    item['provenance'] = {
        'kind': 'original_generated', 'oracle': 'module_inventory_corpus:v1',
        'source_references': [{'url': release.SOURCE + path, 'git_blob_sha': sha}
                              for path, sha in SOURCES.items()],
    }
    return item


def aliases_cases():
    cases = []
    for label, first, second, lead in (
        ('inventory_two_aliased_edges', 'lib/levels.srp', './lib/levels.srp', ''),
        ('inventory_alias_spans_after_unicode', './lib/levels.srp', 'lib/levels.srp', '// 🛰 café\r\n'),
        ('inventory_same_spelling_twice', 'lib/levels.srp', 'lib/levels.srp', '// घोसी\n'),
    ):
        entry = lead + f'import "{first}" as north;\nimport "{second}" as south;\nprint(north.height);\n'
        library = '// independent fixture\npub bind height = 9;\n'
        target = 'lib/levels.srp'
        cases.append(case(label, {'main.srp': entry, target: library}, inventory(
            1, module(0, 'main.srp', imports=(import_edge(entry, first, 'north', 1),
                                           import_edge(entry, second, 'south', 1)), dependencies=(1,)),
            module(1, target, dependents=(0,), symbols=(symbol(library, 'height'),)))))
    return cases


def signatures_cases():
    cases = []
    specs = [
        ('inventory_scalar_signature', 1, 'integer', 'integer', '3'),
        ('inventory_tuple_signature', 2, 'tuple<integer,string>', 'tuple<integer, string>', None),
        ('inventory_array_signature', 3, 'array<integer,2>', 'array<integer, 2>', None),
        ('inventory_nested_signature', 3, 'tuple<array<integer,2>,string>',
         'tuple<array<integer, 2>, string>', None),
    ]
    for name, version, raw_type, type_, default in specs:
        starter = '// बड़ी 🧪 metadata\n'
        parameter = f'payload: {raw_type}' + (f' = {default}' if default is not None else '')
        source = starter + f'pure funcra sample({parameter}) -> integer {{ return 1; }}\n'
        entry = 'import "probe.srp" as probe;\nbind data = 13;\n'
        cases.append(case(name, {'main.srp': entry, 'probe.srp': source}, inventory(
            version, module(0, 'main.srp', imports=(import_edge(entry, 'probe.srp', 'probe', 1),),
                            dependencies=(1,)), module(1, 'probe.srp', dependents=(0,),
            symbols=(func_symbol(source, 'sample', [('payload', type_, default is not None)], visible=False),)))))
    return cases


def runtime_cases():
    return [
        case('inventory_does_not_divide', {'main.srp':'print(1/0);\n'}, inventory(1, module(0,'main.srp'))),
        case('inventory_does_not_loop', {'main.srp':'while true {}\n'}, inventory(1, module(0,'main.srp'))),
        case('inventory_does_not_print', {'main.srp':'print("sentinel");\n'}, inventory(1, module(0,'main.srp'))),
        case('inventory_supports_dash_entry', {'-entry.srp':'print(7);\n'},
             inventory(1, module(0, '-entry.srp')), entry='-entry.srp'),
    ]


def static_cases():
    library = {'probe.srp': 'bind shadow = 7;\n'}
    entry = 'import "probe.srp" as probe;\n'
    return [
        case('inventory_rejects_private_access', {'main.srp': entry + 'print(probe.shadow);\n', **library},
             {'diagnostic_code': 'E0041', 'primary_source': 'main.srp'}),
        case('inventory_rejects_invalid_imported_definition',
             {'main.srp': entry, 'probe.srp': 'pure funcra hidden() -> integer { bind n: integer = true; return n; }\n'},
             {'diagnostic_code': 'E0015', 'primary_source': 'probe.srp'}),
        case('inventory_rejects_missing_source', {'main.srp': entry},
             {'diagnostic_code': 'E0038', 'primary_source': 'main.srp'}),
    ]


def generate():
    return [
        row('canonical-aliases', 'Preserve alias edges and deduplicate canonical source dependencies',
            'Inspect alias and path spans even after multibyte prefix text. Retain original '
            'specifier spellings, but use one dependency ID for equal canonical paths.', aliases_cases()),
        row('signature-schema', 'Select a schema from serialized private signature shapes',
            'A private function still participates in schema selection. Keep canonical type '
            'strings, parameter byte spans and default presence without exposing values or locals.', signatures_cases()),
        row('never-execute', 'Inspect files without evaluating their runtime statements',
            'A dividing expression, a nonterminating loop and an output statement can be '
            'inspected without evaluating them. Handle a dash-shaped file name after --.', runtime_cases()),
        row('static-errors', 'Reject invalid sources without emitting a partial inventory',
            'Inspection still performs static loading, typing and visibility checks. '
            'Preserve the diagnostic code and source owner, including failures in imported files.', static_cases()),
    ]


def check(path):
    rows = generate()
    generated = release.bytes_for(rows)
    with path.open('rb') as stream:
        supplied = stream.read(MAX_BYTES + 1)
    if not 0 < len(generated) <= MAX_BYTES or supplied != generated:
        raise ValueError('module inventory corpus is not the canonical generated content')
    return rows, release.sha(supplied)


def parse_document(text):
    out = json.loads(text, object_pairs_hook=release.no_duplicate, parse_constant=release.reject_constant)
    if not isinstance(out, dict):
        raise ValueError('module CLI did not produce a JSON object')
    return out


def normalize_observation(code, stdout, stderr, files):
    if code == 0 and not stderr:
        document = parse_document(stdout)
        for entry in document['modules']:
            path = entry['path']
            if path not in files:
                raise ValueError('module inventory names a path outside its fixture')
            entry['path'] = files[path]
        return {'exit_code': code, 'inventory': document}
    if code == 1 and not stdout:
        diag = release.decoded_diagnostic(stderr)
        primary = diag.get('primary') if diag else None
        path = primary.get('path') if isinstance(primary, dict) else None
        if isinstance(path, str) and path in files:
            return {'exit_code': 1, 'diagnostic_code': diag['code'], 'primary_source': files[path]}
    return {'exit_code': code, 'stdout': stdout, 'stderr': stderr}


def execute(rows, binary):
    results = []
    for row_ in rows:
        for fixture in row_['cases']:
            with tempfile.TemporaryDirectory(prefix='scarp-module-inventory-') as directory:
                root = Path(directory).resolve()
                sources = {}
                for label, text in fixture['files'].items():
                    name = Path('-entry.srp') if label == '-entry.srp' else module_corpus.case_path(label)
                    path = root / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with path.open('xb') as stream:
                        stream.write(text.encode('utf-8'))
                    sources[str(path)] = label
                    sources[label] = label
                result = subprocess.run([str(binary), 'modules', '--json', '--diagnostic-format=json',
                                         '--', fixture['entry']], cwd=root, stdin=subprocess.DEVNULL,
                                        capture_output=True, timeout=10, check=False)
                if result.returncode < 0 or max(len(result.stdout), len(result.stderr)) > MAX_OUTPUT_BYTES:
                    raise ValueError('module CLI exceeded runner limits')
                observed = normalize_observation(result.returncode, result.stdout.decode('utf-8'),
                                                 result.stderr.decode('utf-8'), sources)
            expected = fixture['expected']
            results.append({'record': row_['id'], 'case': fixture['id'], 'expected': expected,
                            'observed': observed, 'pass': matches(expected, observed)})
    return results


def matches(expected, observed):
    if 'diagnostic_code' in expected:
        projected = {'exit_code': 1, **expected}
    else:
        projected = {'exit_code': 0, 'inventory': expected}
    return release.canonical(projected) == release.canonical(observed)


def header(rows, digest, archive):
    return {'schema_version': 1, 'corpus_sha256': digest, 'archive_sha256': archive,
            'compiler': release.PIN, 'records': len(rows), 'cases': sum(len(r['cases']) for r in rows),
            'compiler_execution': True, 'license_approval': False}


def summary(results):
    counts = Counter('pass' if entry['pass'] else 'fail' for entry in results)
    return {'outcomes': dict(counts), 'all_passed': bool(results) and counts == {'pass': len(results)}}


def replay(rows, digest, report):
    canonical = release.canonical
    identity = header(rows, digest, release.TARGET['linux_x64']['sha256'])
    fields = set(identity) | {'results', 'all_passed', 'outcomes'}
    if set(report) != fields or canonical({key: report[key] for key in identity}) != canonical(identity):
        raise ValueError('module inventory evidence identity mismatch')
    definitions = [(r['id'], case_) for r in rows for case_ in r['cases']]
    observed = report['results']
    if not isinstance(observed, list) or len(definitions) != len(observed):
        raise ValueError('module inventory evidence case count mismatch')
    for (name, case_), result in zip(definitions, observed, strict=True):
        if (not isinstance(result, dict) or set(result) != {'record', 'case', 'expected', 'observed', 'pass'}
                or result['record'] != name or result['case'] != case_['id']
                or canonical(result['expected']) != canonical(case_['expected'])):
            raise ValueError('module inventory evidence case identity mismatch')
        if result['pass'] is not matches(case_['expected'], result['observed']):
            raise ValueError('module inventory verdict does not match the observation')
    final = summary(observed)
    if canonical({key: report[key] for key in final}) != canonical(final):
        raise ValueError('module inventory evidence summary mismatch')
    return {**identity, **final, 'compiler_execution': False,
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
            parser.error('replay needs --report and does not accept --archive')
    elif args.report or args.archive:
        parser.error('generate/check do not accept --archive or --report')
    if args.command == 'generate':
        with args.input.open('xb') as stream:
            stream.write(release.bytes_for(generate()))
    rows, digest = check(args.input)
    if args.command == 'validate':
        if args.report.exists() or args.report.is_symlink():
            raise FileExistsError(args.report)
        with tempfile.TemporaryDirectory(prefix='scarp-inventory-compiler-') as directory:
            binary, archive_sha = module_corpus.prepare_compiler(args.archive, Path(directory))
            results = execute(rows, binary)
        output = {**header(rows, digest, archive_sha), **summary(results)}
        with args.report.open('xb') as stream:
            stream.write((release.canonical({**output, 'results': results}) + '\n').encode('utf-8'))
    elif args.command == 'replay':
        saved, report_sha = read_json(args.report, MAX_REPORT_BYTES)
        output = {**replay(rows, digest, saved), 'report_sha256': report_sha}
    else:
        output = {**header(rows, digest, None), 'compiler_execution': False}
    print(release.canonical(output))
    return 0 if output.get('all_passed', True) else 1


if __name__ == '__main__':
    raise SystemExit(main())
