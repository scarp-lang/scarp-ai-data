"""Replay existing single-file candidate reports without running a compiler."""

from collections import Counter

from evidence_bundle import read_json
import release_corpus as release

MAX_REPORT_BYTES = 512 * 1024
# These are the specific exception names mapped by the historical local runner.
INFRASTRUCTURE_REASONS = frozenset(('TimeoutExpired', 'UnicodeDecodeError', 'ValueError'))


def inventory(rows, digest, *, executed):
    return {
        'records': len(rows),
        'cases': sum(len(row['cases']) for row in rows),
        'compiler': release.PIN,
        'corpus_sha256': digest,
        'compiler_execution': executed,
        'license_approval': False,
    }


def result_status(expected, observed):
    if isinstance(observed, dict) and set(observed) == {'reason'}:
        if type(observed['reason']) is not str or observed['reason'] not in INFRASTRUCTURE_REASONS:
            raise ValueError('invalid local infrastructure error')
        return 'infrastructure_error'
    # A local report records runner failures as reason-only objects. Do not
    # accept the Docker/isolated runner's separate status/reason representation.
    if not isinstance(observed, dict) or set(observed) != {'exit_code', 'stdout', 'stderr'}:
        raise ValueError('invalid local compiler observation')
    return release.match_outcome(expected, observed)


def verify_report(rows, digest, report):
    """Check the historical report schema, then derive every verdict anew."""
    if not rows or digest != release.sha(release.bytes_for(rows)):
        raise ValueError('canonical corpus digest mismatch')
    expected_summary = inventory(rows, digest, executed=True)
    expected_header = {
        **expected_summary,
        'archive_sha256': release.TARGET['linux_x64']['sha256'],
    }
    if not isinstance(report, dict):
        raise ValueError('report must be an object')
    supplied_header = {
        key: value for key, value in report.items() if key not in {'results', 'outcomes', 'all_passed'}
    }
    if release.canonical(supplied_header) != release.canonical(expected_header):
        raise ValueError('report identity does not match the pinned corpus and archive')
    definitions = [(row['id'], case) for row in rows for case in row['cases']]
    results = report.get('results')
    if not definitions or not isinstance(results, list) or len(results) != len(definitions):
        raise ValueError('report has missing or extra case results')
    counts = Counter()
    for (record_id, case), result in zip(definitions, results, strict=True):
        case_id = case['id']
        location = f'{record_id}/{case_id}'
        if not isinstance(result, dict) or set(result) != {
                'record', 'case', 'expected', 'observed', 'outcome'}:
            raise ValueError(f'invalid result object: {location}')
        if (result['record'] != record_id or result['case'] != case_id
                or release.canonical(result['expected']) != release.canonical(case['expected'])):
            raise ValueError(f'report contradicts the canonical case: {location}')
        try:
            status = result_status(case['expected'], result['observed'])
        except (ValueError, UnicodeError) as error:
            raise ValueError(f'invalid observed result: {location}') from error
        if result['outcome'] != status:
            raise ValueError(f'recorded verdict disagrees with the observed result: {location}')
        counts[status] += 1
    replayed = {
        'outcomes': dict(counts),
        'all_passed': counts == {'pass': len(definitions)},
    }
    if release.canonical({
        'outcomes': report.get('outcomes'), 'all_passed': report.get('all_passed'),
    }) != release.canonical(replayed):
        raise ValueError('report summary disagrees with replayed outcomes')
    return {
        **expected_header, **replayed,
        'compiler_execution': False,
        'evidence_authenticity': 'not independently established',
    }


def replay_report(rows, digest, report_path):
    report, report_sha = read_json(report_path, MAX_REPORT_BYTES)
    return {**verify_report(rows, digest, report), 'report_sha256': report_sha}
