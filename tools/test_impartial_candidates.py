import itertools
import unittest

from check_impartial_candidates import candidates, expected, grundy, load, moves, winning

class ImpartialGamesTests(unittest.TestCase):
    def test_manifest_and_candidate_uniqueness(self):
        entries, _, hashes = load()
        self.assertEqual(len(hashes), 6)
        for name in entries:
            rows = candidates(name)
            self.assertEqual(len(rows), len(set(rows)))

    def test_exhaustive_removal_graph_and_order(self):
        for name in ("nim", "misere", "subtraction"):
            for heaps in itertools.product(range(9), repeat=3):
                tag, count, heap, remaining = expected(name, heaps).split()
                self.assertEqual(tag, "some")
                winning_moves = [move for move, state in moves(name, heaps)
                                 if not winning(name, state)]
                self.assertEqual(int(count), len(winning_moves))
                self.assertEqual((int(heap), int(remaining)), min(winning_moves, default=(-1, -1)))
                permuted = tuple(reversed(heaps))
                self.assertEqual(count, expected(name, permuted).split()[1])

    def test_known_terminal_and_last_move_difference(self):
        self.assertFalse(winning("nim", (0, 0, 0)))
        self.assertTrue(winning("misere", (0, 0, 0)))
        self.assertEqual(expected("nim", (1, 0, 0)), "some 1 0 0")
        self.assertEqual(expected("misere", (1, 0, 0)), "some 0 -1 -1")
        self.assertEqual(expected("misere", (2, 0, 0)), "some 1 0 1")

    def test_subtraction_grundy_mex_and_sum(self):
        self.assertEqual([grundy(n) for n in range(9)], [0, 1, 0, 1, 2, 3, 2, 0, 1])
        for a, b, c in itertools.product(range(9), repeat=3):
            self.assertEqual(winning("subtraction", (a, b, c)), (grundy(a) ^ grundy(b) ^ grundy(c)) != 0)

    def test_invalid_heaps_reject_without_conversion(self):
        for name in ("nim", "misere", "subtraction"):
            for i in range(3):
                for bad in (-1, 9, 2 ** 63 - 1):
                    args = [0, 0, 0]
                    args[i] = bad
                    self.assertEqual(expected(name, args), "none")
        self.assertEqual(expected("grundy", (-1,)), "none")
