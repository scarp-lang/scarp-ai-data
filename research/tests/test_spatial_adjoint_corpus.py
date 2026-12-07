from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import spatial_adjoint_corpus as corpus


def dot(a,b):
    return sum(x*y for x,y in zip(a,b,strict=True))


class SpatialAdjointTests(unittest.TestCase):
    def test_fixed_kernel_cross_correlation_does_not_reverse_the_tap_order(self):
        self.assertEqual(corpus.convolution((1,4,7),(7,-2),(1,1,0,0)),(-1,14))

    def test_convolution_dual_dot_identity_for_forward_input_and_weight_ports(self):
        for stride,dilation,before,after in product(range(1,3),range(1,3),range(3),range(2)):
            x=(4,-2,7,1,9)
            k=(3,0,-2)
            geometry=(stride,dilation,before,after)
            forward=corpus.convolution(x,k,geometry)
            gradient=tuple(2*i-3 for i in range(len(forward)))
            dx,dk=corpus.reverse(x,k,geometry,gradient)
            self.assertEqual(dot(forward,gradient),dot(x,dx))
            self.assertEqual(dot(forward,gradient),dot(k,dk))

    def test_average_padding_denominator_applies_to_forward_and_reverse(self):
        shape,values,adj=corpus.pool(((4,8),(12,16)),(1,1),(1,0,1,0),((1,2),(4,8)))
        self.assertEqual(shape,(2,2))
        self.assertEqual(values,[1,3,4,10])
        self.assertEqual(adj,[[3.75,2.5],[3,2]])
        self.assertEqual(dot(values,(1,2,4,8)),dot((4,8,12,16),sum(adj,[])))
        zero_shape,pad_values,pad_adj=corpus.pool(((8,),),(1,1),(2,0,2,0),((4,8),(12,16)))
        self.assertEqual((zero_shape,pad_values,pad_adj),((2,2),[0,0,0,2],[[4]]))

    def test_max_gradient_picks_first_tie_and_accumulates_signed_contributions(self):
        image=((8,8,0),(8,1,8),(0,8,8))
        shape,values,back=corpus.pool(image,(1,1),(0,0,0,0),((1,2),(4,-7)),maximum=True)
        self.assertEqual(shape,(2,2))
        self.assertEqual(values,[8,8,8,8])
        self.assertEqual(back,[[1,2,0],[4,0,-7],[0,0,0]])
        self.assertEqual(sum(map(sum,back)),0)

    def test_canonical_and_pending_inventory(self):
        rows,digest=corpus.check(corpus.DATA)
        self.assertEqual(len(rows),4)
        self.assertEqual(len({case['id'] for row in rows for case in row['cases']}),20)
        self.assertEqual(len({case['source'] for row in rows for case in row['cases']}),20)
        self.assertEqual(digest,corpus.release.sha(corpus.DATA.read_bytes()))
        for row in rows:
            self.assertEqual(row['compiler'],corpus.release.PIN)
            self.assertEqual(row['license_status'],'pending_review')
            self.assertEqual(row['validation'],{'status':'pending'})
        with TemporaryDirectory() as directory:
            modified=Path(directory)/'changed.jsonl'
            modified.write_bytes(corpus.DATA.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError,'canonical'):
                corpus.check(modified)


if __name__ == '__main__':
    unittest.main()
