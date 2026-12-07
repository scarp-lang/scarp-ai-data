"""Independent high-precision checks for released log-space vector composition."""

from decimal import Decimal, localcontext

from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets/v008-logit-numerics.jsonl'
MAX_BYTES = 96 * 1024
SOURCES = {
    'docs/vectors.md': '08842f32b012dd36e1d8477210948556eea39052',
    'docs/proposals/0026-logit-loss.md': 'b5d283e5229d0eec21b92f244a97aec3fbd548e7',
    'docs/proposals/0024-bounded-log-space-kernels.md': 'b7f9fb5c3f085869739253ece5067195cce49f43',
}
CHECK = '''
pure funcra within(value: float, center: float, tolerance: float) -> boolean {
    return value >= center - tolerance and value <= center + tolerance;
}
'''


def weights(scores):
    # Model the decimal values of the actual binary64 inputs, not the
    # slightly different decimal literals that happened to encode them.
    places = tuple(Decimal.from_float(float(x)) for x in scores)
    maximum = max(places)
    differences = tuple(x-maximum for x in places)
    raw = tuple(delta.exp() if delta > -1000 else Decimal(0) for delta in differences)
    denom = sum(raw)
    return maximum, differences, tuple(x/denom for x in raw), denom.ln()


def distribution(scores, target):
    with localcontext() as context:
        context.prec = 110
        maximum,delta,_,partition = weights(scores)
        return (float(maximum + partition), float(partition-delta[target]),
                float(delta[target]-partition), tuple(float(x-partition) for x in delta))


def softmax_gradient(scores, upstream):
    with localcontext() as context:
        context.prec = 110
        _,_,probs,_ = weights(scores)
        pullback = tuple(Decimal.from_float(float(x)) for x in upstream)
        weighted_mean = sum(p*g for p,g in zip(probs,pullback,strict=True))
        return tuple(float(p*(g-weighted_mean)) for p,g in zip(probs,pullback,strict=True))


def softplus_pair(scores, upstream):
    with localcontext() as context:
        context.prec = 180
        forward = []
        reverse = []
        for item, gradient in zip(scores,upstream,strict=True):
            x,g = Decimal.from_float(float(item)),Decimal.from_float(float(gradient))
            attenuated = (-abs(x)).exp() if abs(x) < 1000 else Decimal(0)
            forward.append(float(max(x,Decimal(0)) + (1+attenuated).ln()))
            sigmoid = 1/(1+attenuated) if x >= 0 else attenuated/(1+attenuated)
            # The released API rounds the derivative before multiplying it.
            reverse.append(float(sigmoid)*float(g))
        return tuple(forward),tuple(reverse)


def vector(values):
    return '[' + ', '.join(repr(float(v)) for v in values) + ']'


def assert_near(expression, target, absolute_floor=0.0):
    if target == 0.0:
        return f'{expression} == 0.0'
    allowance = max(abs(target)*2e-13, 1e-310, absolute_floor)
    return f'within({expression}, {target!r}, {allowance!r})'


def expected_outputs(name, args, body, expected):
    harness = body + ''.join(f'print({assert_near(expr,value,floor)});\n' for expr, value, floor in expected)
    return release.case(name,args,harness,'true\n'*len(expected))


def row(slug, title, contract, cases, source):
    result = release.record('logit-numerics-'+slug,'code_generation',title,contract,
                            'advanced',[],cases,CHECK+source)
    result['provenance'] = {
        'kind':'original_generated','oracle':'logit_numerics_corpus:v1',
        'source_references':[{'url':release.SOURCE+path,'git_blob_sha':sha} for path,sha in SOURCES.items()],
    }
    return result


def partition_cases():
    examples = [
        ('logits_partition_ordinary', (0,1,-1), 1), ('logits_partition_equal_large', (1e308,1e308), 0),
        ('logits_partition_equal_very_negative', (-1e308,-1e308), 1),
        ('logits_partition_losing_target', (800,0,-800), 1),
        ('logits_partition_single_negative', (-150,), 0),
        ('logits_partition_tiny_probability', (98,-16,3), 2),
    ]
    cases=[]
    for label,scores,target in examples:
        partition,loss,logprob,values=distribution(scores,target)
        checks=[('r[0]',partition,0.0),('r[1]',loss,0.0),('r[2]',logprob,0.0)]
        # A leading log probability can round to zero in this release.
        # Non-leading cells keep the per-value relative criterion.
        checks.extend((f'r[3][{i}]',value,2e-16 if scores[i] == max(scores) else 0.0)
                      for i,value in enumerate(values))
        cases.append(expected_outputs(label,{'scores':scores,'target':target},
                                      f'bind r = report_logits({vector(scores)}, {target});\n',checks))
    return cases


def shifted_cases():
    examples = [
        ('logits_shift_large_positive', (0,-1,-3), 2**40, 2),
        ('logits_shift_large_negative', (0,-1,-3), -(2**40), 0),
        ('logits_shift_tied_maxima', (2,-2,2,1), 6400, 2),
        ('logits_shift_no_offset', (-5,0,1), 0, 2),
        ('logits_shift_constant_distribution', (3,3,3), -850, 1),
        ('logits_shift_signed_singleton', (-22,), 768, 0),
    ]
    cases=[]
    for label,scores,shift,target in examples:
        _,loss,logprob,logs=distribution(scores,target)
        added=tuple(x+shift for x in scores)
        checks=[('r[0]',loss,0.0),('r[1]',logprob,0.0)]
        checks.extend((f'r[2][{i}]',value,0.0) for i,value in enumerate(logs))
        cases.append(expected_outputs(label,{'scores':scores,'offset':shift,'target':target},
                                      f'bind r = shifted_report({vector(added)}, {target});\n',checks))
    return cases


def degenerate_leading(scores, i):
    maximum = max(scores)
    return scores[i] == maximum and maximum - min(scores) >= 40


def gradient_cases():
    examples = [
        ('logits_vjp_uniform_balanced', (8,8,8,8), (1,2,3,4)),
        ('logits_vjp_constant_upstream', (1000,999,998), (1e308,1e308,1e308)),
        ('logits_vjp_almost_one_hot', (0,-40,-75), (1,-1,2)),
        ('logits_vjp_cancellation', (-3,0,1), (-15,0,15)),
        ('logits_vjp_two_large_equal_scores', (1e308,1e308), (-1,1)),
        ('logits_vjp_ordinary_signed', (-8,-7,-5,-9), (7,2,-6,-11)),
    ]
    cases=[]
    for label,scores,upstream in examples:
        target=softmax_gradient(scores,upstream)
        if len(set(upstream)) == 1:
            target=(0.0,)*len(upstream)
        # At the dominant cell, upstream subtraction can lose a correction
        # smaller than one rounding unit. Remaining tails must match relatively.
        checks=[(f'r[{i}]',value,2e-16 if degenerate_leading(scores,i) else 0.0)
                for i,value in enumerate(target)]
        cases.append(expected_outputs(label,{'scores':scores,'upstream':upstream},
                                      f'bind r = vector_pullback({vector(scores)}, {vector(upstream)});\n',checks))
    return cases


def activation_cases():
    examples = [
        ('logits_softplus_saturated_positive', (80,3,1), (1,2,0)),
        ('logits_softplus_small_negative_tails', (-40,-60,-80), (-2,1,3)),
        ('logits_softplus_at_zero', (0,-0.0), (1,-2)),
        ('logits_softplus_positive_and_negative', (70,-70), (7,-7)),
        ('logits_softplus_underflow_and_positive', (-800,800), (1,1)),
        ('logits_softplus_negative_upstream', (-2,-6,-11), (-1,-1,-1)),
    ]
    cases=[]
    for label,scores,upstream in examples:
        a,b=softplus_pair(scores,upstream)
        checks=[(f'r[0][{i}]',v,0.0) for i,v in enumerate(a)] + [(f'r[1][{i}]',v,0.0) for i,v in enumerate(b)]
        cases.append(expected_outputs(label,{'preactivation':scores,'upstream':upstream},
                                      f'bind r = activation_pullback({vector(scores)}, {vector(upstream)});\n',checks))
    return cases


def generate():
    return [
        row('log-partition-duality','Link partition, negative log likelihood and all normalized log scores',
            'Return log partition, target categorical loss, target log probability and full logsoftmax. '
            'An enormous shared score does not erase the finite class uncertainty.',partition_cases(),'''
pure funcra report_logits(scores: vector, target: integer) -> tuple<float,float,float,vector> {
    return (logsumexp(scores), crossentropy(scores,target), logprob(scores,target), logsoftmax(scores));
}'''),
        row('common-offset','Preserve categorical loss and normalized log scores after a common offset',
            'Compute target loss, target log probability and all normalized log scores directly '
            'from translated logits. A common representable offset does not change the answers.',
            shifted_cases(),'''
pure funcra shifted_report(scores: vector, target: integer) -> tuple<float,float,vector> {
    return (crossentropy(scores,target), logprob(scores,target), logsoftmax(scores));
}'''),
        row('softmax-vector-pullback','Compute the softmax VJP with signed upstream values',
            'Return the gradient against the original logits. Constant upstream values have '
            'zero gradient; saturated logits must retain nonzero tails when representable.',
            gradient_cases(),'''
pure funcra vector_pullback(scores: vector, upstream: vector) -> vector {
    return softmax_backward(scores,upstream);
}'''),
        row('softplus-finite-tail','Differentiate the softplus activation using the original preactivation',
            'Return both stable softplus and backward values. Include signed upstream weights and '
            'distinguish a representable small derivative from one outside the finite exponent range.',
            activation_cases(),'''
pure funcra activation_pullback(preactivation: vector, upstream: vector) -> tuple<vector,vector> {
    return (softplus(preactivation),softplus_backward(preactivation,upstream));
}'''),
    ]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES+1)
    if not 0 < len(expected) <= MAX_BYTES or actual != expected:
        raise ValueError('logit numerics corpus is not the canonical generated content')
    return rows,release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__,data=DATA,generate=generate,check=check))
