import unittest

from check_word_structure_candidates import candidates, expected, load, packed, safe, unpack

def payload(name, args):
    tag, *values = expected(name, args).split()
    assert tag == "some"
    return tuple(map(int, values))

class WordStructureTests(unittest.TestCase):
    def test_inventory_and_unique_finite_replay(self):
        tasks, sources, hashes = load()
        self.assertEqual(set(tasks), {"borders", "occurrences", "period", "rotation"})
        self.assertEqual(len(hashes), 6)
        self.assertTrue(all(source for source in sources.values()))
        for name in tasks:
            rows = candidates(name)
            self.assertEqual(len(rows), len(set(rows)))
            self.assertTrue(all(safe(name, row) for row in rows))

    def test_word_encoding_roundtrips_all_lengths(self):
        for length in range(6):
            for word in range(3 ** length):
                decoded = unpack(word, length)
                self.assertEqual(len(decoded), length)
                self.assertEqual(packed(decoded), word)

    def test_longest_border_is_complement_of_least_period(self):
        for word, length in candidates("borders"):
            if unpack(word, length) is not None:
                mask, = payload("borders", (word, length))
                period, = payload("period", (word, length))
                self.assertEqual(max(0, mask.bit_length() - 1) + period, length)

    def test_minimal_rotation_is_an_orbit_canonicalizer(self):
        for word, length in candidates("rotation"):
            source = unpack(word, length)
            if source is None or not length:
                continue
            offset, encoded = payload("rotation", (word, length))
            canonical = unpack(encoded, length)
            self.assertEqual(source[offset:] + source[:offset], canonical)
            self.assertEqual(payload("rotation", (encoded, length)), (0, encoded))
            for i in range(length):
                shifted = packed(source[i:] + source[:i])
                self.assertEqual(payload("rotation", (shifted, length))[1], encoded)
            self.assertTrue(all(source[j:] + source[:j] != canonical for j in range(offset)))

    def test_every_boundary_matches_empty_pattern(self):
        for word, length in candidates("period"):
            if unpack(word, length) is not None:
                self.assertEqual(payload("occurrences", (word, length, 0, 0)),
                                 ((1 << (length + 1)) - 1,))

    def test_overlaps_and_explicit_length(self):
        self.assertEqual(payload("occurrences", (0, 5, 0, 2)), (15,))
        self.assertEqual(payload("occurrences", (0, 3, 0, 4)), (0,))
        self.assertEqual(payload("rotation", (10, 4)), (1, 30))
        self.assertEqual(payload("rotation", (0, 0)), (0, 0))

    def test_noncanonical_arguments_do_not_wrap(self):
        for length in range(6):
            for name in ("rotation", "period", "borders"):
                self.assertEqual(expected(name, (3 ** length, length)), "none")
        self.assertEqual(expected("occurrences", (0, 2, 0, -1)), "none")
        self.assertEqual(expected("occurrences", (-1, 2, 0, 0)), "none")
