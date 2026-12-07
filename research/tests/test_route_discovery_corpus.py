from collections import deque
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import route_discovery_corpus as corpus


class RouteDiscoveryTests(unittest.TestCase):
    def test_path_oracle_agrees_with_an_independent_fifo_model(self):
        possible = list(product(range(3), repeat=2))
        for mask in range(1 << len(possible)):
            edges = [edge for bit, edge in enumerate(possible) if mask & (1 << bit)]
            if mask & 1:
                edges.reverse()
            for origin in range(3):
                graph = [[] for _ in range(6)]
                for source, target in edges:
                    graph[source].append(target)
                distance = [-1] * 6
                earlier = [-1] * 6
                distance[origin] = 0
                queue = deque([origin])
                while queue:
                    source = queue.popleft()
                    for target in graph[source]:
                        if distance[target] < 0:
                            queue.append(target)
                            distance[target] = distance[source] + 1
                            earlier[target] = source
                self.assertEqual(corpus.shortest(edges, origin), (distance, earlier))

    def test_equal_routes_use_edge_order_only_after_length(self):
        self.assertEqual(corpus.shortest([(0, 2), (0, 1), (1, 3), (2, 3)], 0)[1][3], 2)
        self.assertEqual(corpus.shortest([(0, 1), (1, 2), (2, 3), (0, 3)], 0)[1][3], 0)

    def test_candidate_is_canonical_unpromoted_and_pinned(self):
        [row], digest = corpus.check(corpus.DATA)
        self.assertEqual(digest, corpus.release.sha(corpus.DATA.read_bytes()))
        self.assertEqual(len({case['id'] for case in row['cases']}), 12)
        self.assertEqual(row['compiler'], corpus.release.PIN)
        self.assertEqual(row['validation'], {'status': 'pending'})
        self.assertEqual(row['license_status'], 'pending_review')
        self.assertEqual(row['provenance']['source_references'], [
            {'url': corpus.release.SOURCE + path, 'git_blob_sha': ref}
            for path, ref in corpus.PINNED_SOURCES.items()
        ])

    def test_gate_rejects_augmented_input(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'changed.jsonl'
            path.write_bytes(corpus.DATA.read_bytes() + b'\n')
            with self.assertRaisesRegex(ValueError, 'canonical'):
                corpus.check(path)


if __name__ == '__main__':
    unittest.main()
