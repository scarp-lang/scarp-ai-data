"""Source-selected gradients and immutable SGD workflows on Scarp alpha.1."""

import math
from fractions import Fraction

from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets/v008-gradient-workflows.jsonl'
MAX_BYTES = 64 * 1024
SOURCE = {'url': release.SOURCE + 'docs/source-tensors.md',
          'git_blob_sha': 'a007f162bcf4c6c124577c8dce50c8e66bd001b4'}
CLOSE = '''
pure funcra close(actual: float, expected: float) -> boolean {
    return actual >= expected - 2e-12 and actual <= expected + 2e-12;
}
'''


def polynomial(x, a, b, d):
    """Differentiate the simplified polynomial; denominator is fixed."""
    x, a, b, d = map(Fraction, (x, a, b, d))
    return ((x*x + (a+b)*x+a*b)/d, (2*x+a+b)/d)


def sigmoid_chain(x, center, slope):
    """Use tanh for an independent logistic evaluation."""
    pre = (x-center)*slope
    activated = (1 + math.tanh(max(0, pre)/2))/2
    p = slope if pre > 0 else 0
    return activated**2, 2*p*activated**2*(1-activated)


def regression(x, coefficient, intercept, target, rate, rounds):
    """Closed-form vector gradients, without an autodiff or tensor library."""
    x = tuple(map(Fraction, x))
    target = tuple(map(Fraction, target))
    c, b, rate = map(Fraction, (coefficient, intercept, rate))
    costs = []
    for _ in range(rounds + 1):
        residual = tuple(c*v+b-y for v, y in zip(x, target, strict=True))
        costs.append(sum(r*r for r in residual))
        if len(costs) <= rounds:
            c -= 2*rate*sum(v*r for v, r in zip(x, residual, strict=True))
            b -= 2*rate*sum(residual)
    return c, b, costs[0], costs[-1]


def number(n):
    return repr(float(n))


def pair_harness(call, expected):
    return f'bind result = {call};\n' + ''.join(
        f'print(close(result[{i}], {number(value)}));\n'
        for i, value in enumerate(expected))


def scalar_cases(matrix, routine, oracle):
    return [
        release.case(label, args, pair_harness(
            routine + '(' + ', '.join(map(number, args)) + ')', oracle(*args)), 'true\ntrue\n')
        for label, *args in matrix
    ]


def fit_cases():
    variants = (
        ('gradient_fit_single_update', (-1,0,1), 0, 0, (-1,1,3), 0.125, 1),
        ('gradient_fit_reduces_objective_twice', (-1,0,1), 0, 0, (-1,1,3), 0.125, 2),
        ('gradient_fit_noncentered_couples_weight_bias', (1,2,3), 0.25, -1, (1,3,4), 0.03125, 3),
        ('gradient_fit_zero_rounds', (-2,0,2), -1, 3, (3,3,3), 0.125, 0),
        ('gradient_fit_exact_solution_stays_put', (-1,1,2), 2, -1, (-3,1,3), 0.0625, 4),
        ('gradient_fit_zero_rate_preserves_initial', (1,1,1), 1.5, -2, (0,1,2), 0, 4),
    )
    for label, x, c, b, y, rate, steps in variants:
        args = {'x': x, 'weight': c, 'bias': b, 'targets': y, 'rate': rate, 'rounds': steps}
        expected = regression(x, c, b, y, rate, steps)
        args_ = (tensor3(x), number(c), number(b), tensor3(y), number(rate), str(steps))
        yield release.case(label, args, pair_harness('fit(' + ', '.join(args_) + ')', expected), 'true\n'*4)


def tensor3(values):
    return '[tensor: <float, 3> [' + ', '.join(map(number, values)) + ']]'


def fixed_seed_cases():
    for label, x, fixed, multiplier in (
        ('gradient_seed_negative_upstream', (2, -3, 1), (-1, 2, 4), -2),
        ('gradient_seed_reorder_future_binding', (0, 2, -1), (3, -4, 2), 1),
        ('gradient_seed_disconnect_all_zero', (4, 3, -2), (0, 0, 0), 2),
        ('gradient_seed_keep_nonzero_forward', (4, -3, 0), (1, 1, 2), 0),
        ('gradient_seed_unsigned_products_signed_weights', (-0.5, 0.5, 4), (8, -6, -1), 0.25),
    ):
        seed = [multiplier*(v+k) for v,k in zip(x,fixed,strict=True)]
        values = [v*v+k for v,k in zip(x,fixed,strict=True)]
        gradient = [2*v*s for v,s in zip(x,seed,strict=True)]
        expected = (values, (0,0,0), gradient)
        call = f'selected({tensor3(x)}, {tensor3(fixed)}, {number(multiplier)})'
        values_ = ', '.join(map(tensor3, expected))
        harness = f'bind result = {call};\nprint(result == ({values_}));\n'
        yield release.case(label, {'x': x, 'fixed': fixed, 'multiplier': multiplier}, harness, 'true\n')


def row(slug, title, prompt, cases, source):
    task = release.record('gradient-workflow-'+slug, 'code_generation', title, prompt,
                          'advanced', [], list(cases), CLOSE+source)
    task['provenance'] = {'kind': 'original_generated', 'oracle': 'gradient_workflow_corpus:v1',
                          'source_references': [SOURCE]}
    return task


def generate():
    return [
        row('repeated-product', 'Differentiate a quotient with two paths from one binding',
            'Return both the loss (x+a)*(x+b)/d and its derivative with respect to x alone. '
            'The divisor is nonzero, and offsets and divisor are held constant.',
            scalar_cases((
                ('gradient_product_unsigned', 3, 2, 1, 2),
                ('gradient_product_canceling_edges', 2, 3, -7, 4),
                ('gradient_product_one_forward_edge_zero', -3, 3, 1, 2),
                ('gradient_product_signed_divisor', -1, 0, 3, -2),
                ('gradient_product_fractional_leaf', 0.5, -0.25, 1.25, 0.5),
                ('gradient_product_zero_leaf_nonzero_gradient', 0, 1, 6, 8),
            ), 'loss_gradient', polynomial), '''
pure funcra loss_gradient(x: float, a: float, b: float, d: float) -> tuple<float,float> {
    return value_grad(x, ((x+a)*(x+b))/d);
}
'''),
        row('activation-chain', 'Differentiate squared sigmoid after a clipped affine feature',
            'Return the value and input derivative of sigmoid(relu((x-center)*slope)) squared. '
            'Use the released zero derivative at the ReLU boundary.',
            scalar_cases((
                ('gradient_chain_active', 2, 1, 1),
                ('gradient_chain_clamped', -1, 2, 3),
                ('gradient_chain_relu_zero', 1, 1, 5),
                ('gradient_chain_negative_slope_active', -1, 1, -0.5),
                ('gradient_chain_flat_slope', 2, -1, 0),
                ('gradient_chain_numerical_saturation', 200, 0, 1),
            ), 'activated_gradient', sigmoid_chain), '''
pure funcra activated_gradient(x: float, center: float, slope: float) -> tuple<float,float> {
    return value_grad(x, scalar_square(scalar_sigmoid(scalar_relu((x-center)*slope))));
}
'''),
        row('fixed-seed', 'Keep derived VJP weights frozen and return disconnected gradients in order',
            'Return the forward tensor x²+fixed and gradients for (unconnected,x), in that order, '
            'using captured upstream weights (x+fixed)*multiplier. The fixed values are not selected.',
            fixed_seed_cases(), '''
pure funcra selected(x: tensor<float, 3>, fixed: tensor<float, 3>, multiplier: float)
    -> tuple<tensor<float, 3>, tensor<float, 3>, tensor<float, 3>> {
    bind unconnected: tensor<float, 3> = [17.0, 11.0, -9.0];
    bind expanded = [tensor: <float> multiplier];
    bind upstream = (x+fixed)*expanded;
    bind (forward, (unused_grad, grad)) = tensor_vjp((unconnected,x), tensor_square(x)+fixed, upstream);
    return (forward, unused_grad, grad);
}
'''),
        row('linear-fit', 'Use joint gradients for immutable weight and bias updates',
            'Train a one-feature affine model against a three-cell labeled batch with unnormalized '
            'squared loss. Update weight and bias from the same gradient evaluation each round. '
            'Return final scalars, initial loss, and recomputed final loss.',
            fit_cases(), '''
pure funcra fit(x: tensor<float, 3>, weight: float, bias: float, y: tensor<float, 3>,
                 rate: float, rounds: integer) -> tuple<float,float,float,float> {
    var w = [tensor: <float> weight];
    var b = [tensor: <float> bias];
    bind initial = tensor_sum(tensor_square(w*x+b-y));
    var step = 0;
    while step < rounds {
        bind (loss, (dw, db)) = tensor_value_grad((w,b), tensor_sum(tensor_square(w*x+b-y)));
        w = tensor_sgd(w,dw,rate);
        b = tensor_sgd(b,db,rate);
        step = step + 1;
    }
    bind final_loss = tensor_sum(tensor_square(w*x+b-y));
    return (tensor_item(w), tensor_item(b), initial, final_loss);
}
'''),
    ]


def check(path):
    rows = generate()
    canonical = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES+1)
    if not 0 < len(canonical) <= MAX_BYTES or actual != canonical:
        raise ValueError('gradient workflow corpus is not canonical')
    return rows, release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__, data=DATA, generate=generate, check=check))
