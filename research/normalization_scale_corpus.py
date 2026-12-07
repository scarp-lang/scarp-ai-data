"""Scaled tensor energy and radial adjoints on the released Scarp compiler."""

from decimal import Decimal, localcontext
from math import nextafter, ulp

import axis_probability_corpus as axisprob
from combinatorics_corpus import dataset_cli
import release_corpus as release
from tensor_transport_corpus import format_tensor

DATA = release.ROOT / 'datasets/v008-normalization-scales.jsonl'
MAX_BYTES = 64*1024
SOURCE = {'url':release.SOURCE+'tests/source_tensor_axis_ml.rs',
          'git_blob_sha':'cace070df3381f256898acaf1abe6175f4d16ad5'}
X = 'tensor<float, 2, 3>'
BOUND = '''
pure funcra within(value: float, low: float, high: float) -> boolean {
    return value >= low and value <= high;
}
'''


def dec(number):
    return Decimal.from_float(float(number))


def stats(xs, upstream, energy_seed):
    """High precision scalar formulas, not the release's scaled kernel."""
    with localcontext() as ctx:
        ctx.prec = 110
        x = tuple(map(dec,xs))
        unit_seed = tuple(map(dec,upstream))
        n = len(x)
        norm = sum(v*v for v in x).sqrt()
        if norm == 0:
            raise ValueError('direction requires nonzero axis')
        unit = tuple(v/norm for v in x)
        projection = sum(g*u for g,u in zip(unit_seed,unit,strict=True))
        direction_gradient = tuple((g-u*projection)/norm for g,u in zip(unit_seed,unit,strict=True))
        rms = norm/Decimal(n).sqrt()
        rms_gradient = tuple(dec(energy_seed)*v/(n*rms) for v in x)
    return unit,rms,direction_gradient,rms_gradient


def evaluate(matrix, seeds, energy_seeds, axis):
    result = [stats(x,g,h) for x,g,h in zip(axisprob.orient(matrix,axis),
                axisprob.orient(seeds,axis),energy_seeds,strict=True)]
    unit,rms,du,dr = zip(*result,strict=True)
    return (axisprob.orient(unit,axis),rms,axisprob.orient(du,axis),axisprob.orient(dr,axis))


def bound(expression, value, *, relative=False):
    # ULP allowance handles representable subnormal boundaries. A relative
    # interval prevents a broken all-zero kernel from passing tiny nonzero values.
    center = float(value)
    slack = max(4*ulp(center),abs(center)*3e-12)
    if not relative:
        slack = max(slack,4e-13)
    lo,hi = center-slack,center+slack
    if not -float('inf') < lo:
        lo = nextafter(-float('inf'),0)
    if not hi < float('inf'):
        hi = nextafter(float('inf'),0)
    return f'within({expression},{lo!r},{hi!r})'


def checks(slot, values, *, matrix, relative):
    if matrix:
        operands = ((f'result[{slot}][{i}][{j}]',value) for i,row in enumerate(values)
                    for j,value in enumerate(row))
    else:
        operands = ((f'result[{slot}][{i}]',value) for i,value in enumerate(values))
    return ' and '.join(bound(e,v,relative=relative) for e,v in operands)


M = float.fromhex('0x1.fffffffffffffp+1023')
T = float.fromhex('0x0.0000000000200p-1022')
SCALE = (
    ('independent_very_large_and_small_rows',((1e300,-1e300,1e300),(1e-290,2e-290,-1e-290))),
    ('maximum_finite_repeated',((M,M,M),(-M,M,-M))),
    ('visible_subnormal_direction',((T,2*T,-3*T),(4*T,-T,3*T))),
    ('max_and_tiny_in_same_axis',((M,T,-M),(T,T,-T))),
    ('all_equal_negative',((-2,-2,-2),(-5,-5,-5))),
    ('sparse_signed_axes',((0,0,8),(0,-16,0))),
)

REGULAR = (
    ('parallel_projection_disappears',((1,2,2),(2,-3,6)),((2,4,4),(-4,6,-12)),(2,-1,3)),
    ('orthogonal_projection_stays',((3,4,0),(-5,0,12)),((4,-3,-2),(12,3,5)),(1,2,3)),
    ('one_sided_upstream',((1,0,2),(0,3,-7)),((1,0,0),(0,-2,0)),(0,-7,0)),
    ('mixed_scales',((2e-110,-3e-110,4e-110),(-1e110,9e110,2e110)),
                      ((0.5,-4,-5),(3,6,7)),(1,0,2)),
    ('column_aligned_signed',((1,-1,2),(-1,1,4)),((1,2,3),(4,5,6)),(1,-2,3)),
    ('distributed_zero_gradient',((1,1,1),(4,4,-4)),((0,0,0),(0,0,0)),(0,0,0)),
)


def forward_cases(axis):
    for label,data in SCALE:
        if axis == 0 and any(a==b==0 for a,b in zip(*data,strict=True)):
            continue
        dim = 3 if axis==0 else 2
        exp = evaluate(data,((0,0,0),(0,0,0)),(0,)*dim,axis)
        select = (checks(0,exp[0],matrix=True,relative=False),checks(1,exp[1],matrix=False,relative=True))
        harness = f'bind result = energies({format_tensor(data)});\nprint({select[0]}, {select[1]});\n'
        yield release.case(f'axis_scale_{axis}_{label}',{'input':data},harness,'true true\n')


def adjoint_cases(axis):
    dim = 3 if axis==0 else 2
    for label,data,seed,energy_seed in REGULAR:
        energy_seed = energy_seed[:dim]
        exp = evaluate(data,seed,energy_seed,axis)
        es = axisprob.tensor_vector(energy_seed)
        harness = f'bind result = pullbacks({format_tensor(data)}, {format_tensor(seed)}, {es});\n'
        select = (checks(0,exp[2],matrix=True,relative=(axis==1 and label=="mixed_scales")),checks(1,exp[3],matrix=True,relative=False))
        harness += f'print({select[0]}, {select[1]});\n'
        args = {'input': data,'direction_upstream': seed,'energy_upstream': energy_seed}
        yield release.case(f'axis_adjoint_{axis}_{label}',args,harness,'true true\n')


def row(slug,title,prompt,cases,reference):
    item = release.record('normalization-scale-'+slug,'code_generation',title,prompt,
                          'advanced',[],list(cases),BOUND+reference)
    item['provenance'] = {'kind':'original_generated','oracle':'normalization_scale_corpus:v1',
                          'source_references':[SOURCE]}
    return item


def generate():
    tasks = []
    for axis,description in ((0,'column'),(1,'row')):
        dim = 3 if axis==0 else 2
        norm = f'tensor<float, {dim}>'
        tasks.append(row(f'{description}-scale',f'Recover unit directions and RMS for each {description}',
                    f'Return L2-normalized directions and root mean square along each {description}, '
                    'including disparate, near-maximum, and subnormal source values. Do not square raw floats.',
                    forward_cases(axis),f'''
pure funcra energies(x: {X}) -> tuple<{X},{norm}> {{
    return (tensor_normalize_axis(x,{axis}),tensor_rms_axis(x,{axis}));
}}
'''))
        tasks.append(row(f'{description}-adjoints',f'Compare radial RMS and tangential direction pullbacks by {description}',
                    f'Return the L2-normalization and RMS adjoints for two fixed upstream weights along each {description}. '
                    'Direction gradients remove the radial component; RMS gradients follow it, in the original input shape.',
                    adjoint_cases(axis),f'''
pure funcra pullbacks(x: {X}, direction: {X}, energy: {norm}) -> tuple<{X},{X}> {{
    return (tensor_normalize_axis_backward(x,{axis},direction),tensor_rms_axis_backward(x,{axis},energy));
}}
'''))
    return tasks


def check(path):
    rows = generate()
    canonical = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES+1)
    if not 0<len(canonical)<=MAX_BYTES or actual!=canonical:
        raise ValueError('normalization scales corpus is not canonical')
    return rows,release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__,data=DATA,generate=generate,check=check))
