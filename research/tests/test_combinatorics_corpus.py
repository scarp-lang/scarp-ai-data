from itertools import combinations, permutations, product
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import combinatorics_corpus as corpus
import release_corpus as release


class CombinatoricsTests(unittest.TestCase):
    def test_exact_inventory_and_offline_pin(self):
        rows, digest = corpus.check(corpus.DATA)
        self.assertEqual(rows, corpus.generate())
        self.assertEqual(digest, release.sha(corpus.DATA.read_bytes()))
        self.assertEqual((len(rows), sum(len(row['cases']) for row in rows)), (5, 32))
        self.assertTrue(all(row['compiler'] == release.PIN for row in rows))
        self.assertTrue(all(row['validation'] == {'status':'pending'} and
                            row['license_status'] == 'pending_review' for row in rows))
        known_ids = {row['id'] for row in release.generate()}
        self.assertFalse(known_ids.intersection(row['id'] for row in rows))
        for row in rows:
            references = row['provenance']['source_references']
            self.assertEqual(len(references), len(corpus.PINNED_SOURCES))
            for reference in references:
                self.assertIn(release.PIN['commit'], reference['url'])
                self.assertRegex(reference['git_blob_sha'], r'^[0-9a-f]{40}$')

    def test_changed_text_and_noncanonical_whitespace_are_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'test.jsonl'
            good = corpus.DATA.read_bytes()
            for bad in (good+b'\n', good.replace(b'one tiling', b'no tiling'), b'', b'x'*65537):
                with self.subTest(size=len(bad)):
                    self.assertNotEqual(good,bad)
                    path.write_bytes(bad)
                    with self.assertRaisesRegex(ValueError, 'canonical generated'):
                        corpus.check(path)

    def test_small_oracles_match_direct_enumeration(self):
        for n in range(7):
            for k in range(n+1):
                picks = tuple(combinations(range(n), k))
                for marked in range(n+1):
                    matches = sum(any(item < marked for item in chosen) for chosen in picks)
                    self.assertEqual(corpus.avoids_marked(n,k,marked), matches)
                for seats in range(k+1):
                    explicit = sum(len(tuple(permutations(chosen,seats))) for chosen in picks)
                    self.assertEqual(corpus.fixed_seat_choices(n,k,seats), explicit)
        for vectors in product(range(3), repeat=3):
            a,b,c = vectors
            distinct = set(permutations('A'*a+'B'*b+'C'*c))
            self.assertEqual(corpus.word_arrangements(a,b,c), len(distinct))

    def test_zero_type_boundary_and_small_repeat_allocation(self):
        for types in range(5):
            for size in range(5):
                strings = {tuple(sorted(row)) for row in product(range(types), repeat=size)}
                self.assertEqual(corpus.repeat_choices(types,size), len(strings))
        self.assertEqual([corpus.plain_tiles(n) for n in range(6)], [1,1,2,3,5,8])
        self.assertEqual(corpus.avoids_marked(corpus.MAX,4,0), 0)

    def test_compiler_failures_are_not_counted_as_matches(self):
        record = corpus.generate()[0]
        fixture = {**record, 'cases': record['cases'][:1]}
        with patch.object(corpus.module_corpus, 'prepare_compiler', return_value=(Path('/dummy'), 'a'*64)):
            for code, stdout, stderr, status in (
                (0,b'1\n',b'','pass'),
                (0,b'1',b'','fail'),
                (0,b'1\n',b'warning','fail'),
                (2,b'',b'error','fail'),
                (-9,b'',b'','infrastructure_error'),
                (0,b'\xff',b'','infrastructure_error'),
            ):
                with self.subTest(code=code, status=status), patch.object(
                    corpus.subprocess, 'run', return_value=corpus.subprocess.CompletedProcess([],code,stdout,stderr)
                ):
                    declared, results = corpus.verify([fixture], Path('/dummy.tar.gz'))
                    self.assertEqual(declared, 'a'*64)
                    self.assertEqual([item['outcome'] for item in results], [status])

    def test_bad_archive_never_runs_sources(self):
        with tempfile.TemporaryDirectory() as root:
            archive = Path(root) / 'tampered.tar.gz'
            archive.write_bytes(b'not an approved artifact')
            with patch.object(corpus.module_corpus.platform, 'system', return_value='Linux'), \
                    patch.object(corpus.module_corpus.platform, 'machine', return_value='x86_64'), \
                    patch.object(corpus.subprocess, 'run') as run:
                with self.assertRaisesRegex(ValueError, 'checksum pin'):
                    corpus.verify(corpus.generate(), archive)
                run.assert_not_called()
