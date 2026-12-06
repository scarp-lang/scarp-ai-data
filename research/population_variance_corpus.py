"""Exact-rational reference cases for v0.0.8-alpha.1 variance and tensor gradients."""
from fractions import Fraction

from combinatorics_corpus import dataset_cli
import release_corpus as release


DATA = release.ROOT / 'datasets/v008-population-variance.jsonl'
MAX_BYTES = 64*1024
SOURCES = {
    'src/numeric/tensor/axis.rs':'00e92a7577d65974415a9a2adf964d57b140d7e8',
    'tests/source_tensor_axis_ml.rs':'cace070df3381f256898acaf1abe6175f4d16ad5',
}


def exact_population(samples, upstream=1):
    """Use the pairwise identity, independent of the compiler's centered sum."""
    values = tuple(Fraction(x) for x in samples)
    n = len(values)
    if n==0:
        raise ValueError('population must be nonempty')
    variance = sum(((a-b)**2 for i,a in enumerate(values) for b in values[:i]),Fraction())/(n*n)
    gradient = tuple(2*sum(x-y for y in values)*Fraction(upstream)/(n*n) for x in values)
    return variance,gradient


def scalar(x):
    # These source fixtures originate as finite, exactly specified binary64s.
    return repr(float(x))


def vector(values):
    return '['+','.join(map(scalar,values))+']'


def assertion(expression, expected):
    # Compare the value, not the compiler's choice of shortest float spelling.
    # Zero is explicit and exact. Small nonzero targets get proportional
    # tolerance instead of a fixed floor that would admit underflow to zero.
    if not expected:
        return f'print({expression} == 0.0);\n'
    mid = float(expected)
    padding = abs(mid)*2e-12
    return f'print({expression} >= {scalar(mid-padding)} and {expression} <= {scalar(mid+padding)});\n'


def make_case(label,args,setup,checks):
    source = setup+''.join(assertion(expr,expected) for expr,expected in checks)
    return {'id':label,'args':args,'source':source,
            'expected':release.success('true\n'*len(checks))}


def record(name,title,contract,cases):
    row = release.record('population-'+name,'numeric_validation',title,contract,
                         'advanced',[],cases)
    row['provenance'] = {
        'kind':'original_generated','oracle':'population_variance_corpus:v1',
        'source_references':[{'url':release.SOURCE+path,'git_blob_sha':digest}
                             for path,digest in SOURCES.items()],
    }
    return row


def row_variance(label,rows):
    source = f'bind x: tensor<float,2,3> = [{vector(rows[0])},{vector(rows[1])}];\n'
    source += 'bind v = tensor_variance_axis(x,1);\n'
    checks = [(f'v[{index}]',exact_population(samples)[0])
              for index,samples in enumerate(rows)]
    return make_case(label,{'rows':rows},source,checks)


def column_gradient(label,cols,upstream):
    rows = tuple(zip(*cols,strict=True))
    source = ('bind x: tensor<float,3,2> = ['+','.join(map(vector,rows))+'];\n'
              'bind g: tensor<float,2> = '+vector(upstream)+';\n'
              'bind grad = tensor_variance_axis_backward(x,0,g);\n')
    checks = [(f'grad[{idx}][{col}]',value)
              for col,(samples,cotangent) in enumerate(zip(cols,upstream,strict=True))
              for idx,value in enumerate(exact_population(samples,cotangent)[1])]
    return make_case(label,{'columns':cols,'upstream':upstream},source,checks)


def autodiff(label,values):
    variance,gradient = exact_population(values)
    source = (f'bind x: tensor<float,3> = {vector(values)};\n'
              'bind result = tensor_value_grad(x, tensor_sum(tensor_variance_axis(x,0)));\n')
    checks = [('result[0]',variance),*((f'result[1][{i}]',cell) for i,cell in enumerate(gradient))]
    return make_case(label,{'values':values},source,checks)


def portable_centering(label,base,steps):
    # A power-of-two base and offsets on its own ULP lattice give exact
    # original binary64 inputs, so the oracle models stored values.
    quantum = abs(base)*2**-52
    observed = tuple(base+step*quantum for step in steps)
    variance,gradient = exact_population(observed)
    exprs = [f'{scalar(value)}-offset' for value in observed]
    source = (f'bind offset = {scalar(base)};\n'
              'bind x: tensor<float,1,2> = [['+','.join(exprs)+']];\n'
              'bind p: tensor<float,1> = [1.0];\n'
              'bind v = tensor_variance_axis(x,1);\n'
              'bind g = tensor_variance_axis_backward(x,1,p);\n')
    return make_case(label,{'samples':observed,'offset':base},source,
                     [('v[0]',variance),('g[0][0]',gradient[0]),('g[0][1]',gradient[1])])


def generate():
    return [
        record('row-groups','Compute population variance, not sample variance',
               'Take variance along the last axis of a 2x3 tensor. Use division by '
               'the extent (three), not by two. Keep the groups independent.',[
                   row_variance('constant_and_ramp',((4,4,4),(1,2,3))),
                   row_variance('signed_and_translated',((-1,0,1),(101,102,103))),
                   row_variance('permuted',((11,7,1),(1,7,11))),
                   row_variance('zeros_and_fraction',((0,0,0),(0.125,-0.25,0.125))),
                   row_variance('mixed_variability',((3,4,6),(0,3,0))),
               ]),
        record('column-vjp','Apply one cotangent per strided group',
               'Compute the variance VJP for axis 0 of a 3x2 tensor using the '
               'upstream vector. Return cells in original row-major shape.',[
                   column_gradient('opposite_scaling',((1,2,3),(4,8,12)),(3,-3)),
                   column_gradient('zero_upstream',((1,4,8),(0,3,9)),(0,2)),
                   column_gradient('constant_column',((8,8,8),(-1,0,1)),(-7,0.25)),
                   column_gradient('two_different_means',((-3,1,5),(8,4,0)),(0.5,-2)),
                   column_gradient('equal_samples_break_symmetry',((1,1,4),(2,5,5)),(1,1)),
               ]),
        record('automatic-reverse','Differentiate the population objective',
               'Apply tensor_value_grad to the scalar sum of the variance reduction. '
               'Check both the primal and individual gradient cells, not only their sum.',[
                   autodiff('asymmetric',(1,2,4)),
                   autodiff('constant',(3,3,3)),
                   autodiff('center_sample',(3,6,9)),
                   autodiff('negative',(-12,-5,-2)),
                   autodiff('fractional',(0.125,0.25,0.5)),
               ]),
        record('portable-shift','Precenter large-offset samples for alpha.1',
               'Subtract a fixed input-independent offset before taking variance. '
               'A shared translation leaves the exact variance and each input derivative unchanged. '
               'For these fixtures, the subtraction itself is exact in binary64.',[
                   portable_centering('adjacent',2.0**80,(0,1)),
                   portable_centering('reversed',2.0**96,(1,0)),
                   portable_centering('negative_offset',-2.0**100,(0,1)),
                   portable_centering('wider',2.0**280,(1,5)),
                   portable_centering('equal',2.0**420,(4,4)),
               ]),
    ]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES+1)
    if not 0<len(expected)<=MAX_BYTES or actual!=expected:
        raise ValueError('variance corpus is not the canonical generated content')
    return rows,release.sha(actual)


if __name__=='__main__':
    raise SystemExit(dataset_cli(description=__doc__,data=DATA,generate=generate,check=check))
