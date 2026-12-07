from collections import Counter
from copy import deepcopy
from pathlib import Path
import json
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import candidate_duplicates as audit


def row(name, cases, **fields):
    return {'id': name, 'compiler': audit.release.PIN, 'license_status': 'pending_review',
            'validation': {'status': 'pending'}, 'intended_use': 'training_candidate',
            'cases': cases, **fields}


def fixture(name, source, expected=None):
    return {'id': name, 'source': source,
            'expected': expected if expected is not None else audit.release.success('1\n')}


def group(*rows):
    return list(rows), audit.release.sha(audit.release.bytes_for(rows))


def pinned_location(column=1):
    return {'primary': {'span': [0, 1], 'start': {'column': column, 'line': 1},
                        'end': {'column': column + 1, 'line': 1}}, 'related': []}


class CandidateDuplicateTests(unittest.TestCase):
    def test_same_invocation_differs_in_id_but_reports_candidates(self):
        source = 'print(1);\n'
        records = {'one': group(row('r1', [fixture('a', source)])),
                   'two': group(row('r2', [fixture('b', source)]))}
        result = audit.audit(records)
        self.assertFalse(result['duplicate_audit_passed'])
        match, = result['exact_duplicate_groups']
        self.assertEqual(match['status'], 'identical_expectations')
        self.assertEqual([item['case'] for item in match['members']], ['one/r1/a', 'two/r2/b'])
        self.assertEqual(audit.audit(dict(reversed(records.items()))), result)
        self.assertNotIn(source, audit.release.canonical(result))
        self.assertFalse(result['compiler_execution'])
        self.assertFalse(result['license_approval'])

    def test_different_verifier_mode_is_not_duplicate(self):
        source = 'print(1);\n'
        first = fixture('exec', source)
        second = fixture('verify', source, audit.release.failure('E0015'))
        result = audit.audit({'one': group(row('r', [first, second]))})
        self.assertTrue(result['duplicate_audit_passed'])

    def test_same_source_and_mode_with_different_outputs_conflicts(self):
        source = 'print(1);\n'
        first = fixture('a', source)
        second = fixture('b', source, audit.release.success('1'))
        match, = audit.audit({'x': group(row('r', [first, second]))})['exact_duplicate_groups']
        self.assertEqual(match['status'], 'conflicting_expectations')

    def test_diagnostic_optional_locations_compatible_until_both_disagree(self):
        source = 'bind x: integer = "bad";\n'
        plain = audit.release.failure('E0015')
        with_location = {**plain, 'locations': pinned_location()}
        same = group(row('r', [fixture('a', source, plain), fixture('b', source, with_location)]))
        match, = audit.audit({'x': same})['exact_duplicate_groups']
        self.assertEqual(match['status'], 'compatible_diagnostic_expectations')
        disagree = {**plain, 'locations': pinned_location(3)}
        conflict = group(*same[0], row('r2', [fixture('c', source, disagree)]))
        match, = audit.audit({'x': conflict})['exact_duplicate_groups']
        self.assertEqual(match['status'], 'conflicting_expectations')

    def test_reference_plus_harness_is_same_as_independent_complete_source(self):
        reference = 'pure funcra one() -> integer { return 1; }\n'
        harness = 'print(one());\n'
        standalone = fixture('joined', reference + '\n' + harness)
        split = {'id': 'split', 'harness': harness, 'expected': standalone['expected']}
        result = audit.audit({'x': group(row('one', [standalone]), row('two', [split], reference=reference))})
        self.assertEqual(len(result['exact_duplicate_groups']), 1)

    def test_crlf_is_advisory_and_other_source_bytes_remain_distinct(self):
        cases = [fixture('a', 'print(1);\r\n'), fixture('b', 'print(1);\n'),
                 fixture('c', ' print(1);\n'), fixture('d', 'print(1);')]
        result = audit.audit({'x': group(row('r', cases))})
        self.assertEqual(result['exact_duplicate_groups'], [])
        advisory, = result['line_ending_advisories']
        self.assertEqual(advisory['cases'], ['x/r/a', 'x/r/b'])

    def test_invalid_or_out_of_scope_fixtures_do_not_silently_disappear(self):
        fixture_inputs = (
            {'stdin': '1'}, {'files': {'main.srp': 'print(1);'}}, {'args': ['exec']},
            {'expected': {**audit.release.failure('E0015'), 'exit_code': True}},
            {'expected': {**audit.release.failure('E0015'), 'locations': pinned_location(0)}},
        )
        for fields in fixture_inputs:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                case = {**fixture('a', 'print(1);'), **fields}
                audit.audit({'x': group(row('r', [case]))})
        clean = row('r', [fixture('a', 'print(1);')])
        for modified in ({'license_status': 'approved'}, {'compiler': {'version': 'wrong'}}):
            with self.subTest(modified=modified), self.assertRaises(ValueError):
                audit.audit({'x': group({**deepcopy(clean), **modified})})

    def test_reader_is_byte_bounded_and_accepts_unicode_jsonl_strings(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'input.jsonl'
            rows, checksum = group(row('unicode', [fixture('a', 'print("a\u2028b");')]))
            content = audit.release.bytes_for(rows)
            path.write_bytes(content)
            self.assertEqual(audit.read_canonical(path), (rows, checksum))
            for malformed in (b'x' * (audit.MAX_INPUT_BYTES + 1), b'{}',
                              b'{"id":"a","id":"b"}\n', b'{ }\n'):
                with self.subTest(malformed=malformed[:32]), self.assertRaises(ValueError):
                    path.write_bytes(malformed)
                    audit.read_canonical(path)

    def test_cli_returns_failure_for_duplicate_fixture_and_leaves_it_unchanged(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'candidate-collision-fixture.jsonl'
            source = 'print("duplicate audit test only");\n'
            rows, _ = group(row('one', [fixture('a', source)]), row('two', [fixture('b', source)]))
            payload = audit.release.bytes_for(rows)
            path.write_bytes(payload)
            proc = subprocess.run([sys.executable, audit.__file__, '--candidate', path],
                                  capture_output=True, text=True, timeout=12)
            self.assertEqual(proc.returncode, 1, proc.stderr)
            report = json.loads(proc.stdout)
            self.assertEqual(Counter(g['status'] for g in report['exact_duplicate_groups']),
                             {'identical_expectations': 1})
            self.assertEqual(path.read_bytes(), payload)


    def test_cli_accepts_more_than_512_cases_but_rejects_beyond_1024(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'candidate-audit-limit-fixture.jsonl'
            for extra, expected in ((220, 0), (703, 1)):
                cases = [fixture(f'limit-{i}', f'print("candidate limit fixture {i}");\n')
                         for i in range(extra)]
                payload = audit.release.bytes_for([row('limit-fixture', cases)])
                path.write_bytes(payload)
                proc = subprocess.run([sys.executable, audit.__file__, '--candidate', path],
                                      capture_output=True, text=True, timeout=12)
                self.assertEqual(proc.returncode, expected, proc.stderr)
                self.assertEqual(path.read_bytes(), payload)
                if expected == 0:
                    report = json.loads(proc.stdout)
                    self.assertEqual(report['case_count'], 543)
                    self.assertTrue(report['duplicate_audit_passed'])
                else:
                    self.assertIn('case count exceeds audit bound', proc.stderr)

    def test_reader_honors_a_smaller_remaining_aggregate_byte_budget(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'candidate-budget-fixture.jsonl'
            payload = audit.release.bytes_for([row('r1', [fixture('a', 'print(1);')])])
            path.write_bytes(payload)
            self.assertEqual(audit.read_canonical(path, limit=len(payload))[1], audit.release.sha(payload))
            with self.assertRaisesRegex(ValueError, 'bounded regular'):
                audit.read_canonical(path, limit=len(payload) - 1)
            with self.assertRaisesRegex(ValueError, 'aggregate input budget exhausted'):
                audit.read_canonical(path, limit=0)


if __name__ == '__main__':
    unittest.main()
