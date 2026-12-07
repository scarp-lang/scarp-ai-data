"""Audit exact duplicate invocations among alpha.1 single-file candidates."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import stat

import release_corpus as release

BASELINE = (
    'collection-candidates', 'combinatorics', 'lexical-compatibility',
    'lifetime-control', 'modular-fibonacci', 'population-variance',
    'quadratic-symbols', 'raw-text-migration', 'signed-division', 'text-matching',
)
MAX_INPUT_BYTES = 256 * 1024
MAX_AGGREGATE_BYTES = 4 * 1024 * 1024
MAX_TEXT_BYTES = 64 * 1024
MAX_ROWS = 128
MAX_CASES = 1024
MAX_EXTRA = 16
IDENTIFIER = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,127}\Z')
DIAGNOSTIC = re.compile(r'E[0-9]{4}\Z')
COMMANDS = {'exec_exact': release.RUN_ARGS[:-1], 'verify_diagnostic': release.VERIFY_ARGS[:-1]}


def digest(value):
    return hashlib.sha256(release.canonical(value).encode('utf-8')).hexdigest()


def parse_identifier(value):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError('invalid candidate input, record or case ID')
    return value


def bounded_text(value, name, *, empty=True):
    if not isinstance(value, str) or (not empty and not value.strip()):
        raise ValueError(f'{name}: invalid text')
    if len(value.encode('utf-8')) > MAX_TEXT_BYTES:
        raise ValueError(f'{name}: text exceeds the audit size bound')
    return value


def read_canonical(path, *, limit=MAX_INPUT_BYTES):
    # Keep the audit read-only and bounded even when the input is not a corpus.
    if not 0 < limit <= MAX_INPUT_BYTES:
        raise ValueError(f'{path.name}: aggregate input budget exhausted')
    initial = path.lstat()
    if not stat.S_ISREG(initial.st_mode) or not 0 < initial.st_size <= limit:
        raise ValueError(f'{path.name}: expected a bounded regular candidate file')
    flags = (os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
             | getattr(os, 'O_NONBLOCK', 0))
    with os.fdopen(os.open(path, flags), 'rb') as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or not os.path.samestat(opened, initial):
            raise ValueError(f'{path.name}: candidate changed during open')
        content = stream.read(limit + 1)
        final = os.fstat(stream.fileno())
        if (len(content) != opened.st_size or len(content) > limit
                or final.st_size != opened.st_size or final.st_mtime_ns != opened.st_mtime_ns):
            raise ValueError(f'{path.name}: candidate changed during read')
    # Split only the canonical JSONL delimiter. A literal U+2028 in a string
    # must not be interpreted as an extra record by str.splitlines().
    lines = content.split(b'\n')
    if lines[-1] != b'' or not 1 <= len(lines) - 1 <= MAX_ROWS:
        raise ValueError(f'{path.name}: invalid candidate row count or framing')
    rows = [
        json.loads(line.decode('utf-8'), object_pairs_hook=release.no_duplicate,
                   parse_constant=release.reject_constant)
        for line in lines[:-1]
    ]
    if not all(isinstance(row, dict) for row in rows) or release.bytes_for(rows) != content:
        raise ValueError(f'{path.name}: expected canonical JSONL objects')
    return rows, release.sha(content)

def valid_coordinates(value):
    if not isinstance(value, dict) or set(value) != {'span', 'start', 'end'}:
        return False
    span = value['span']
    if (not isinstance(span, list) or len(span) != 2
            or any(type(endpoint) is not int or endpoint < 0 for endpoint in span)
            or span[0] > span[1]):
        return False
    positions = (value['start'], value['end'])
    if any(not isinstance(point, dict) or set(point) != {'line', 'column'}
           or any(type(coordinate) is not int or coordinate < 1 for coordinate in point.values())
           for point in positions):
        return False
    return tuple(positions[0][k] for k in ('line', 'column')) <= tuple(
        positions[1][k] for k in ('line', 'column'))



def expectation(value):
    if not isinstance(value, dict):
        raise ValueError('invalid expected outcome')
    mode = value.get('mode')
    if not isinstance(mode, str) or mode not in COMMANDS or type(value.get('exit_code')) is not int:
        raise ValueError('unsupported single-file case mode or exit status')
    bounded_text(value.get('stdout'), 'expected stdout')
    if mode == 'exec_exact':
        if set(value) != {'mode', 'exit_code', 'stdout', 'stderr'} or value['exit_code'] != 0:
            raise ValueError('unsupported exact execution expectation')
        bounded_text(value['stderr'], 'expected stderr')
    else:
        code = value.get('diagnostic_code')
        fields = {'mode', 'exit_code', 'stdout', 'diagnostic_code'}
        if (set(value) not in (fields, fields | {'locations'}) or value['exit_code'] != 1
                or not isinstance(code, str) or not DIAGNOSTIC.fullmatch(code)):
            raise ValueError('unsupported structured diagnostic expectation')
        if 'locations' in value:
            locations = value['locations']
            if (not isinstance(locations, dict) or set(locations) != {'primary', 'related'}
                    or not isinstance(locations['related'], list)
                    or not all(map(valid_coordinates, [locations['primary'], *locations['related']]))):
                raise ValueError('invalid diagnostic coordinates')
    return value


def invocations(corpus, rows):
    seen = set()
    for row in rows:
        record_id = parse_identifier(row.get('id'))
        if row.get('compiler') != release.PIN:
            raise ValueError(f'{corpus}/{record_id}: expected alpha.1 compiler pin')
        if (row.get('license_status') != 'pending_review'
                or row.get('validation') != {'status': 'pending'}
                or row.get('intended_use') != 'training_candidate'):
            raise ValueError(f'{corpus}/{record_id}: expected pending training candidate')
        if record_id in seen:
            raise ValueError(f'{corpus}/{record_id}: duplicate record ID')
        seen.add(record_id)
        cases = row.get('cases')
        if not isinstance(cases, list) or not cases:
            raise ValueError(f'{corpus}/{record_id}: empty or invalid case list')
        case_ids = set()
        for case in cases:
            if not isinstance(case, dict):
                raise ValueError(f'{corpus}/{record_id}: invalid case')
            case_id = parse_identifier(case.get('id'))
            locator = f'{corpus}/{record_id}/{case_id}'
            if case_id in case_ids:
                raise ValueError(f'{locator}: duplicate case ID')
            case_ids.add(case_id)
            flags = {'stdin', 'files', 'cwd', 'entry'} & case.keys()
            # Some single-file corpora use a dictionary called args solely as
            # explanatory metadata. A CLI argument vector is not supported.
            if flags or ('args' in case and not isinstance(case['args'], dict)):
                raise ValueError(f'{locator}: unsupported multi-file or input fixture')
            if 'reference' in row:
                if 'source' in case:
                    raise ValueError(f'{locator}: ambiguous reference and source')
                reference = bounded_text(row.get('reference'), locator, empty=False)
                harness = bounded_text(case.get('harness'), locator, empty=False)
                program = reference + '\n' + harness
            else:
                if 'harness' in case:
                    raise ValueError(f'{locator}: standalone source cannot carry a harness')
                program = case.get('source')
            program = bounded_text(program, locator, empty=False)
            expected = expectation(case.get('expected'))
            yield locator, program, expected


def collisions(kinds):
    output = []
    for sha, members in sorted(kinds.items()):
        if len(members) > 1:
            output.append((sha, sorted(members, key=lambda item: item[0])))
    return output


def duplicate_status(expecteds):
    # Location-free diagnostics are compatible with a location-specific
    # expectation for the same error, but two different specified locations
    # conflict with each other even if a third expectation ignores locations.
    required = {digest({k: v for k, v in expected.items() if k != 'locations'})
                for expected in expecteds}
    locations = {digest(expected['locations']) for expected in expecteds if 'locations' in expected}
    if len(required) != 1 or len(locations) > 1:
        return 'conflicting_expectations'
    if len({digest(expected) for expected in expecteds}) > 1:
        return 'compatible_diagnostic_expectations'
    return 'identical_expectations'


def audit(corpora):
    exact, line_ending = defaultdict(list), defaultdict(list)
    case_counts = Counter()
    for name, (rows, _) in sorted(corpora.items()):
        parse_identifier(name)
        for locator, program, expected in invocations(name, rows):
            case_counts[name] += 1
            if case_counts.total() > MAX_CASES:
                raise ValueError('case count exceeds audit bound')
            context = {'compiler': release.PIN, 'mode': expected['mode'],
                       'command': COMMANDS[expected['mode']], 'stdin': ''}
            exact_sha = digest({**context, 'source': program})
            normalized_sha = digest({**context, 'source': program.replace('\r\n', '\n')})
            exact[exact_sha].append((locator, expected))
            line_ending[normalized_sha].append((locator, exact_sha))
    reviewed = []
    for sha, members in collisions(exact):
        expecteds = [expected for _, expected in members]
        reviewed.append({'invocation_sha256': sha, 'mode': expecteds[0]['mode'],
                         'status': duplicate_status(expecteds),
                         'members': [{'case': locator, 'expectation_sha256': digest(expected)}
                                     for locator, expected in members]})
    advisory = [
        {'normalized_invocation_sha256': sha, 'cases': [locator for locator, _ in members]}
        for sha, members in collisions(line_ending)
        if len({exact_sha for _, exact_sha in members}) > 1
    ]
    return {
        'schema_version': 1,
        'compiler': release.PIN,
        'case_count': case_counts.total(),
        'corpora': {name: {'cases': case_counts[name], 'corpus_sha256': corpus_hash}
                    for name, (_, corpus_hash) in sorted(corpora.items())},
        'exact_duplicate_groups': reviewed,
        'line_ending_advisories': advisory,
        'duplicate_audit_passed': not reviewed,
        'compiler_execution': False,
        'license_approval': False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate', type=Path, action='append', default=[],
                        help='extra canonical alpha.1 single-file candidate JSONL (repeatable)')
    args = parser.parse_args()
    if len(args.candidate) > MAX_EXTRA:
        parser.error(f'add at most {MAX_EXTRA} explicit candidate files')
    paths = [release.ROOT / f'datasets/v008-{name}.jsonl' for name in BASELINE]
    corpora = {}
    remaining = MAX_AGGREGATE_BYTES
    for path in [*paths, *args.candidate]:
        if path.suffix != '.jsonl':
            parser.error('candidate path must have a .jsonl extension')
        name = parse_identifier(path.stem)
        if name in corpora:
            parser.error(f'duplicate candidate file label: {name}')
        rows, content_sha = read_canonical(path, limit=min(remaining, MAX_INPUT_BYTES))
        remaining -= len(release.bytes_for(rows))
        corpora[name] = (rows, content_sha)
    report = audit(corpora)
    print(release.canonical(report))
    return 0 if report['duplicate_audit_passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
