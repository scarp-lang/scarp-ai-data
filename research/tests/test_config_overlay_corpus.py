from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import config_overlay_corpus as corpus


class ConfigurationOverlayTests(unittest.TestCase):
    def test_journal_matches_mutable_dictionary_for_small_edit_sequences(self):
        alphabet = tuple(product(('set', 'drop', 'default'), ('', 'x'), ('', 'v')))
        for initial in ([], [('x', '')], [('x', 'old'), ('', 'exact')]):
            for edits in product(alphabet, repeat=3):
                state, trace = dict(initial), []
                for action, key, value in edits:
                    if action == 'drop':
                        absent = key not in state
                        state.pop(key, None)
                        trace.append('not-present' if absent else 'removed')
                    elif action == 'default':
                        absent = key not in state
                        state.setdefault(key, value)
                        trace.append('defaulted' if absent else 'kept')
                    else:
                        trace.append('set-new' if key not in state else
                                     'set-same' if value == state[key] else 'set-replaced')
                        state[key] = value
                self.assertEqual(corpus.oracle(initial, edits), (sorted(state.items()), trace))

    def test_no_normalization_or_sentinel_collision(self):
        original = [('é', ''), ('é', 'none')]
        self.assertEqual(corpus.oracle(original, [('default', 'é', 'sentinel'), ('drop', 'é', ''),
                                                  ('default', 'é', '')]),
                         ([('é', ''), ('é', '')], ['kept', 'removed', 'defaulted']))
        self.assertEqual(original, [('é', ''), ('é', 'none')])

    def test_candidate_is_canonical_unpromoted_and_pinned(self):
        [row], digest = corpus.check(corpus.DATA)
        self.assertEqual(digest, corpus.release.sha(corpus.DATA.read_bytes()))
        self.assertEqual(len({case['id'] for case in row['cases']}), 14)
        self.assertEqual(row['compiler'], corpus.release.PIN)
        self.assertEqual(row['validation'], {'status': 'pending'})
        self.assertEqual(row['license_status'], 'pending_review')
        self.assertEqual(row['provenance']['source_references'], [
            {'url': corpus.release.SOURCE + path, 'git_blob_sha': ref}
            for path, ref in corpus.PINNED_SOURCES.items()
        ])

    def test_gate_rejects_additional_lines_and_oversized_input(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'input.jsonl'
            for data in (corpus.DATA.read_bytes() + b'\n', b'x' * (corpus.MAX_BYTES + 1)):
                path.write_bytes(data)
                with self.assertRaisesRegex(ValueError, 'canonical'):
                    corpus.check(path)


if __name__ == '__main__':
    unittest.main()
