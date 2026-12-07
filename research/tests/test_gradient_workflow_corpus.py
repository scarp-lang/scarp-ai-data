from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import gradient_workflow_corpus as corpus


class GradientWorkflowTest(unittest.TestCase):
    def test_distinct_original_tasks_and_scenarios(self):
        tasks = corpus.generate()
        self.assertEqual(len(tasks), 4)
        self.assertEqual(sum(len(task['cases']) for task in tasks), 23)

    def test_repeated_edge_cancellation(self):
        self.assertEqual(corpus.polynomial(2, 3, -7, 4), (Fraction(-25,4), 0))
        self.assertEqual(corpus.polynomial(-3, 3, 1, 2), (0, -1))

    def test_relu_gate_preserves_negative_active_slope(self):
        self.assertEqual(corpus.sigmoid_chain(1, 1, 5), (0.25, 0))
        active, grad = corpus.sigmoid_chain(-1, 1, -0.5)
        self.assertGreater(active, 0.25)
        self.assertLess(grad, 0)

    def test_joint_fit_matches_hand_worked_exact_updates(self):
        self.assertEqual(corpus.regression((-1,0,1),0,0,(-1,1,3),0.125,1),
                         (1,Fraction(3,4),11,Fraction(35,16)))
        self.assertEqual(corpus.regression((-1,0,1),0,0,(-1,1,3),0.125,2),
                         (Fraction(3,2),Fraction(15,16),11,Fraction(131,256)))

    def test_fit_rejects_misaligned_labels(self):
        with self.assertRaises(ValueError):
            corpus.regression((1,2),1,0,(3,),0.125,0)

    def test_canonical_check_rejects_equivalent_noncanonical_suffix(self):
        rows, _ = corpus.check(corpus.DATA)
        self.assertEqual(rows, corpus.generate())
        with TemporaryDirectory() as temp:
            changed = Path(temp) / 'modified.jsonl'
            changed.write_bytes(corpus.DATA.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError, 'not canonical'):
                corpus.check(changed)


if __name__ == '__main__':
    unittest.main()
