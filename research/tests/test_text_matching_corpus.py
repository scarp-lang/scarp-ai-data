import itertools
from pathlib import Path
import tempfile
import unittest

import text_matching_corpus as corpus


class TextMatchingCorpusTests(unittest.TestCase):
    def test_scalar_model_agrees_with_python_on_short_equivalence_classes(self):
        words=[''.join(word) for n in range(4)
               for word in itertools.product(('a','🌍','\u0301'),repeat=n)]
        for text,pattern in itertools.product(words,repeat=2):
            with self.subTest(text=text,pattern=pattern):
                self.assertEqual(corpus.summary(text,pattern),
                                 (text.find(pattern),text.rfind(pattern),text.count(pattern)))
                if pattern:
                    self.assertEqual(corpus.replace(text,pattern,'!🌍'),text.replace(pattern,'!🌍'))

    def test_reverse_overlaps_while_count_does_not(self):
        self.assertEqual(corpus.summary('🌍🌍🌍','🌍🌍'),(0,1,1))
        self.assertEqual(corpus.selected('aaaaa','aa'),[0,2])
        self.assertEqual(corpus.replace('aaaaa','aa','aa!'),'aa!aa!a')

    def test_empty_and_normalization_are_deliberate(self):
        self.assertEqual(corpus.summary('é','e\u0301'),(-1,-1,0))
        self.assertEqual(corpus.summary('e\u0301',''),(0,2,3))
        self.assertEqual(corpus.summary('',''),(0,0,1))
        with self.assertRaises(ValueError):
            corpus.replace('some string','','x')

    def test_release_case_inventory_remains_pending(self):
        rows,_=corpus.check(corpus.DATA)
        self.assertEqual(len(rows),4)
        self.assertEqual(len({case['id'] for row in rows for case in row['cases']}),24)
        for row in rows:
            self.assertEqual(row['compiler'],corpus.release.PIN)
            self.assertEqual(row['license_status'],'pending_review')
            self.assertEqual(row['validation'],{'status':'pending'})

    def test_gate_rejects_byte_changes_in_reviewed_fixtures(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'edited.jsonl'
            path.write_bytes(corpus.DATA.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError,'canonical'):
                corpus.check(path)


if __name__=='__main__':
    unittest.main()
