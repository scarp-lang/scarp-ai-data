from collections import Counter
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import callable_scope_corpus as corpus


class CallableScopeCorpusTests(unittest.TestCase):
    def test_named_order_changes_trace_but_not_mapping(self):
        supplied = [('amount', 3), ('rate', -2), ('fee', 1)]
        for operands in permutations(supplied):
            with self.subTest(operands=operands):
                trace = corpus.dispatch_oracle(operands).splitlines()
                self.assertEqual(trace[:-1], [label for label, _ in operands])
                self.assertEqual(trace[-1], '-5')
        self.assertEqual(corpus.dispatch_oracle([('rate', 2), ('amount', 11)]), 'rate\namount\n31\n')

    def test_dependent_defaults_apply_only_to_omitted_parameters(self):
        samples = [
            ([], (4, 6, 22)), ([('start', -3)], (-3, -1, -6)),
            ([('stride', 0)], (4, 0, 4)),
            ([('finish', 0), ('start', 12)], (12, 14, 0)),
            ([('finish', 11), ('stride', -5)], (4, -5, 11)),
        ]
        for supplied, expected in samples:
            with self.subTest(supplied=supplied):
                self.assertEqual(corpus.defaults_oracle(supplied), expected)
                self.assertEqual(corpus.defaults_oracle(reversed(supplied)), expected)

    def test_closed_form_frame_model_agrees_with_iterative_simulation(self):
        for seed in range(-5, 6):
            for increment in range(-3, 4):
                for calls in range(8):
                    current, sum_of_results = seed, 0
                    for _ in range(calls):
                        callee_local = current
                        callee_local += increment
                        sum_of_results += callee_local
                        current += 1
                    self.assertEqual(corpus.frames_oracle(seed, increment, calls),
                                     (sum_of_results, current))

    def test_repairs_distinguish_name_lookup_arguments_and_missing_return(self):
        repairs = corpus.generate()[-1]['cases']
        expected = Counter(case['expected']['diagnostic_code'] for case in repairs[::2])
        self.assertEqual(expected, {'E0010': 2, 'E0024': 1, 'E0022': 1})
        for broken, fixed in zip(repairs[::2], repairs[1::2], strict=True):
            self.assertEqual(broken['id'].removesuffix('_broken'), fixed['id'].removesuffix('_fixed'))
            self.assertNotEqual(broken['source'], fixed['source'])
            self.assertEqual(fixed['expected']['mode'], 'exec_exact')

    def test_generated_cases_are_unique_and_pinned_pending_candidates(self):
        rows, digest = corpus.check(corpus.DATA)
        cases = [case for record in rows for case in record['cases']]
        self.assertEqual(len(rows), 4)
        self.assertEqual(Counter(case['expected']['mode'] for case in cases),
                         {'exec_exact': 25, 'verify_diagnostic': 4})
        self.assertEqual(len({case['id'] for case in cases}), 29)
        self.assertEqual(len({corpus.release.program(row, case)
                              for row in rows for case in row['cases']}), 29)
        self.assertEqual(digest, corpus.release.sha(corpus.DATA.read_bytes()))
        for row in rows:
            self.assertEqual(row['compiler'], corpus.release.PIN)
            self.assertEqual(row['intended_use'], 'training_candidate')
            self.assertEqual(row['license_status'], 'pending_review')
            self.assertEqual(row['validation'], {'status': 'pending'})

    def test_changed_generated_bytes_are_rejected(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'out.jsonl'
            for bad in (b'', corpus.DATA.read_bytes() + b'\n', b'x' * (corpus.MAX_BYTES + 1)):
                path.write_bytes(bad)
                with self.assertRaisesRegex(ValueError, 'canonical'):
                    corpus.check(path)


if __name__ == '__main__':
    unittest.main()
