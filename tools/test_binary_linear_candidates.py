import unittest

from check_binary_linear_candidates import (candidates, canonical_basis, expected,
                                            load, row_space, table)
class BinaryLinearTests(unittest.TestCase):
    def test_inventory_and_cases(self):
        tasks, _, hashes = load()
        self.assertEqual(len(hashes), 6)
        for name in tasks:
            rows = candidates(name)
            self.assertEqual(len(rows), len(set(rows)))

    def test_every_canonical_basis_preserves_the_row_space(self):
        for matrix in range(512):
            rank, basis = canonical_basis(matrix)
            self.assertEqual(row_space(matrix), row_space(basis))
            self.assertEqual(len(row_space(matrix)), 1 << rank)
            self.assertEqual(canonical_basis(basis), (rank, basis))

    def test_rank_nullity_and_closure_on_all_matrices(self):
        for matrix in range(512):
            rank, _ = canonical_basis(matrix)
            outputs = table(matrix)
            kernel = {w for w, y in enumerate(outputs) if not y}
            self.assertEqual(len(kernel), 1 << (3 - rank))
            self.assertEqual(len(set(outputs)), 1 << rank)
            self.assertTrue(all(a ^ b in kernel for a in kernel for b in kernel))

    def test_witnesses_are_minimal_and_fibers_have_equal_cardinality(self):
        for matrix in range(512):
            outputs = table(matrix)
            kernel_size = outputs.count(0)
            for rhs in range(8):
                want = outputs.count(rhs)
                if want:
                    self.assertEqual(want, kernel_size)
                self.assertEqual(expected("solve", (matrix, rhs)),
                                 f"some {want} {outputs.index(rhs) if want else -1}")

    def test_every_nonsingular_matrix_has_two_sided_inverse(self):
        invertible = 0
        for matrix in range(512):
            result = expected("inverse", (matrix,))
            if result == "none":
                self.assertLess(len(set(table(matrix))), 8)
                continue
            invertible += 1
            inverse = int(result.split()[1])
            for vector in range(8):
                self.assertEqual(table(matrix)[table(inverse)[vector]], vector)
                self.assertEqual(table(inverse)[table(matrix)[vector]], vector)
        self.assertEqual(invertible, 7 * 6 * 4)

    def test_invalid_encoding_and_valid_inconsistency_differ(self):
        self.assertEqual(expected("solve", (0, 1)), "some 0 -1")
        for value in (-1, 512, 2 ** 63 - 1):
            self.assertEqual(expected("solve", (value, 0)), "none")
        self.assertEqual(expected("solve", (0, 8)), "none")
