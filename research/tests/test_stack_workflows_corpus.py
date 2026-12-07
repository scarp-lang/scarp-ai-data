from itertools import product
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

import stack_workflows_corpus as corpus


class StackWorkflowsCorpusTests(unittest.TestCase):
    def test_delimiter_success_matches_pair_reduction_independently(self):
        for size in range(6):
            for tokens in product(('(', ')', '[', ']', '{', '}', 'text'), repeat=size):
                remaining = ''.join(t for t in tokens if len(t) == 1)
                previous = None
                while previous != remaining:
                    previous = remaining
                    remaining = re.sub(r'\(\)|\[\]|\{\}', '', remaining)
                self.assertEqual(corpus.brackets_oracle(tokens)[0] == 'ok', remaining == '')

    def test_delimiter_exact_error_locations_and_expected_symbols(self):
        self.assertEqual(corpus.brackets_oracle(['(', '[', 'x', ')']), ('mismatch', 3, ']'))
        self.assertEqual(corpus.brackets_oracle(['🌿', '}']), ('unexpected', 1, 'none'))
        self.assertEqual(corpus.brackets_oracle(['x', '(', '[']), ('unclosed', 3, ']'))
        self.assertEqual(corpus.brackets_oracle(['()', '']), ('ok', -1, 'none'))

    def test_edit_log_oracle_agrees_with_independent_snapshot_transitions(self):
        commands = ((0, 2), (0, -3), (1, 99), (2, 100))
        for initial in ([], [1], [-1, 1]):
            for seq in product(commands, repeat=5):
                states = [tuple(initial)]
                absent_pop = absent_undo = 0
                for operation, value in seq:
                    if operation == 0:
                        states.append((*states[-1], value))
                    elif operation == 1 and states[-1]:
                        states.append(states[-1][:-1])
                    elif operation == 1:
                        absent_pop += 1
                    elif len(states) > 1:
                        states.pop()
                    else:
                        absent_undo += 1
                self.assertEqual(corpus.undo_oracle(initial, seq),
                                 (list(states[-1]), absent_pop, absent_undo))

    def test_canonical_unpromoted_inventory_and_provenance(self):
        rows, digest = corpus.check(corpus.DATA)
        self.assertEqual(digest, corpus.release.sha(corpus.DATA.read_bytes()))
        self.assertEqual([len(row['cases']) for row in rows], [13, 11])
        self.assertEqual(len({case['id'] for row in rows for case in row['cases']}), 24)
        for row in rows:
            self.assertEqual(row['compiler'], corpus.release.PIN)
            self.assertEqual(row['validation'], {'status': 'pending'})
            self.assertEqual(row['license_status'], 'pending_review')
            self.assertEqual(row['provenance']['source_references'], [
                {'url': corpus.release.SOURCE + path, 'git_blob_sha': ref}
                for path, ref in corpus.PINNED_SOURCES.items()
            ])

    def test_gate_rejects_truncation_extra_lines_and_oversized_input(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'input.jsonl'
            expected = corpus.DATA.read_bytes()
            for changed in (expected[:-1], expected + b'\n', b'x' * (corpus.MAX_BYTES + 1)):
                path.write_bytes(changed)
                with self.assertRaisesRegex(ValueError, 'canonical'):
                    corpus.check(path)


if __name__ == '__main__':
    unittest.main()
