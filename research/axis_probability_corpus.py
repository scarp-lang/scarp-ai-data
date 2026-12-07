"""Batched tensor probability projections and likelihood derivatives in alpha.1."""

from decimal import Decimal, localcontext

from combinatorics_corpus import dataset_cli
import gradient_workflow_corpus as gradient
import release_corpus as release
import tensor_transport_corpus as transport

DATA = release.ROOT / 'datasets/v008-axis-probabilities.jsonl'
MAX_BYTES = 64 * 1024
SOURCE = {'url': release.SOURCE+'src/numeric/source_tensor.rs',
          'git_blob_sha': '3e7b47da719dbd093376ecd60fec96ed37d01029'}


def orient(grid, axis):
    return grid if axis == 1 else tuple(zip(*grid,strict=True))


def terms(group):
    """Shift exact binary64 logit values before high-precision exponentiation."""
    exact = tuple(Decimal.from_float(float(v)) for v in group)
    peak = max(exact)
    shifted = tuple(v-peak for v in exact)
    exp = tuple(v.exp() for v in shifted)
    scale = sum(exp)
    logscale = scale.ln()
    return peak+logscale, tuple(v-logscale for v in shifted), tuple(v/scale for v in exp)


def probability_model(logits, upstream, axis):
    with localcontext() as ctx:
        ctx.prec = 96
        logs, probs, dlog, dprob = [], [], [], []
        for group, weight in zip(orient(logits,axis),orient(upstream,axis),strict=True):
            _, l, p = terms(group)
            g = tuple(Decimal.from_float(float(v)) for v in weight)
            logits_dot = sum(a*b for a,b in zip(p,g,strict=True))
            logs.append(l)
            probs.append(p)
            dlog.append(tuple(v-q*sum(g) for v,q in zip(g,p,strict=True)))
            dprob.append(tuple(q*(v-logits_dot) for v,q in zip(g,p,strict=True)))
        return tuple(orient(result,axis) for result in (logs,probs,dlog,dprob))


def reduce_model(logits, upstream, axis):
    with localcontext() as ctx:
        ctx.prec = 96
        values, reverse = [], []
        for group, weight in zip(orient(logits,axis),upstream,strict=True):
            total, _, p = terms(group)
            values.append(total)
            reverse.append(tuple(v*Decimal.from_float(float(weight)) for v in p))
        return values, orient(reverse,axis)


def tensor_vector(values):
    return f'[tensor: <float, {len(values)}> ['+', '.join(map(gradient.number,values))+']]'


def assert_matrix(slot, values):
    return ' and '.join(f'close(result[{slot}][{r}][{c}], {gradient.number(v)})'
                        for r,row in enumerate(values) for c,v in enumerate(row))


LOGIT_CASES = (
    ('different_shifts',((1000,1001,1002),(-1001,-1000,-1002)),((1,3,5),(-1,2,-4))),
    ('sharp_winner',((1,0,-1000),(1000,0,-1000)),((-5,-1,3),(2,1,0))),
    ('near_uniform',((0,0,0),(1000,1000,1000)),((1,1,1),(-2,0,2))),
    ('repeated_max',((20,1,20),(-15,-15,-20)),((0,-4,7),(6,4,3))),
    ('close_values',((1e-5,0,-1e-5),(2e-5,-1e-5,0)),((-1,-2,-3),(4,5,6))),
    ('weights_cancel',((5,7,5),(-5,-7,-5)),((3,-6,3),(1,0,-1))),
)

REDUCTION_CASES = (
    ('different_channels',((2,-3,6),(4,1,-8)),(3,-2,4)),
    ('distinct_huge_channel_offsets',((1000,-1000,100),(1001,-1001,-100)),(1,2,3)),
    ('tied_and_confident',((100,100,100),(100,-100,100)),(7,-3,-2)),
    ('no_upstream',((1,2,3),(-4,-5,-6)),(0,0,0)),
    ('negative_upstream',((-5,7,-9),(-6,8,-10)),(-1,-4,-8)),
)


def axis_cases(axis):
    for label, x, g in LOGIT_CASES:
        expect = probability_model(x,g,axis)
        harness = f'bind result = projections({transport.format_tensor(x)}, {transport.format_tensor(g)});\n'
        harness += ''.join(f'print({assert_matrix(i,v)});\n' for i,v in enumerate(expect))
        yield release.case(f'axis_logits_{axis}_{label}',{'logits':x,'upstream':g},
                           harness,'true\n'*4)


def reduction_cases():
    for label,x,g in REDUCTION_CASES:
        expected, reverse = reduce_model(x,g,0)
        harness = f'bind result = reduction({transport.format_tensor(x)}, {tensor_vector(g)});\n'
        checks = ' and '.join(f'close(result[0][{i}], {gradient.number(v)})'
                              for i,v in enumerate(expected))
        harness += f'print({checks}, {assert_matrix(1,reverse)});\n'
        yield release.case('axis_partition_'+label,{'logits':x,'upstream':g},harness,'true true\n')


def row(slug,title,prompt,cases,reference):
    item = release.record('axis-probability-'+slug,'code_generation',title,prompt,'advanced',
                          [],list(cases),gradient.CLOSE+reference)
    item['provenance'] = {'kind':'original_generated','oracle':'axis_probability_corpus:v1',
                          'source_references':[SOURCE]}
    return item


def projection_ref(axis):
    typ = 'tensor<float, 2, 3>'
    return f'''
pure funcra projections(x: {typ}, g: {typ}) -> tuple<{typ},{typ},{typ},{typ}> {{
    return (tensor_logsoftmax_axis(x,{axis}),tensor_softmax_axis(x,{axis}),
            tensor_logsoftmax_axis_backward(x,{axis},g),tensor_softmax_axis_backward(x,{axis},g));
}}
'''


def generate():
    return [
        row('row-wise','Compare rowwise log-likelihood and probability sensitivities',
            'Normalize logits independently along each row. Return log-probabilities, probabilities, '
            'then the exact-order VJPs of the log-probability and probability projections for the '
            'same fixed upstream. Avoid deriving logs by taking logs of underflowed probabilities.',
            axis_cases(1),projection_ref(1)),
        row('column-wise','Normalize matching channels across batch rows',
            'For each column independently, project its two logits into log-probabilities and '
            'probabilities and return both associated VJPs in input shape. An offset in a different '
            'column must not change this column.',
            axis_cases(0),projection_ref(0)),
        row('partition','Reduce columnwise log-partitions with weighted reverse broadcast',
            'Return the vector of stable log-partitions along the leading axis and propagate each '
            'given upstream weight only within its own channel.',
            reduction_cases(),'''
pure funcra reduction(x: tensor<float, 2, 3>, g: tensor<float, 3>)
    -> tuple<tensor<float, 3>,tensor<float, 2, 3>> {
    return (tensor_logsumexp_axis(x,0),tensor_logsumexp_axis_backward(x,0,g));
}
'''),
    ]


def check(path):
    rows = generate()
    canonical = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES+1)
    if not 0 < len(canonical) <= MAX_BYTES or actual != canonical:
        raise ValueError('axis probabilities corpus is not canonical')
    return rows,release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__,data=DATA,generate=generate,check=check))
