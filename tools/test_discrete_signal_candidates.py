import unittest

from check_discrete_signal_candidates import backwards, candidates, expected, load, samples, transform

def payload(name, args):
    tag, *fields = expected(name, args).split()
    assert tag == "some"
    return tuple(map(int, fields))

class DiscreteSignalTests(unittest.TestCase):
    def test_inventory_and_unique_native_replay(self):
        tasks, _, hashes = load()
        self.assertEqual(len(tasks), 4)
        self.assertEqual(len(hashes), 6)
        for name in tasks:
            self.assertEqual(len(candidates(name)), len(set(candidates(name))))

    def test_transform_is_complete_bijection_onto_declared_image(self):
        self.assertEqual(len(backwards()), 4096)
        for word in range(4096):
            self.assertEqual(payload("inverse", transform(samples(word))), (word,))

    def test_integer_haar_parseval_identity(self):
        for word in range(4096):
            signal = samples(word)
            s, d, a, b = transform(signal)
            self.assertEqual(s*s + d*d + 2*a*a + 2*b*b, 4*sum(x*x for x in signal))

    def test_convolution_commutes_and_preserves_total(self):
        zero = 1755
        impulse = 1756
        for a, b in candidates("convolution"):
            if not 0 <= a < 4096 or not 0 <= b < 4096:
                continue
            result = payload("convolution", (a, b))
            self.assertEqual(result, payload("convolution", (b, a)))
            self.assertEqual(sum(result), sum(samples(a)) * sum(samples(b)))
            self.assertEqual(payload("convolution", (a, zero)), (0, 0, 0, 0))
            self.assertEqual(payload("convolution", (a, impulse)), samples(a))

    def test_circular_alignment_minimum_and_ties(self):
        for a, b in candidates("alignment"):
            if not 0 <= a < 4096 or not 0 <= b < 4096:
                continue
            cost, count, first = payload("alignment", (a, b))
            reverse_cost, reverse_count, _ = payload("alignment", (b, a))
            self.assertEqual((cost, count), (reverse_cost, reverse_count))
            self.assertTrue(0 <= first < 4 and 1 <= count <= 4)
        self.assertEqual(payload("alignment", (1756, 1763)), (0, 1, 1))
        self.assertEqual(payload("alignment", (0, 4095)), (196, 4, 0))

    def test_inverse_rejects_wrong_parity_range_and_noncanonical_huge_input(self):
        for args in ((1, 0, 0, 0), (0, 0, 1, 0), (16, 14, 0, 0), (0, 0, 2**63-1, 0)):
            self.assertEqual(expected("inverse", args), "none")
