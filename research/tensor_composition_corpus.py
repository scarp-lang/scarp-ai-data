"""Ranked tensor composition and exact finite-gradient cases for Scarp alpha.1."""

from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets/v008-tensor-composition.jsonl'
MAX_BYTES = 96 * 1024
SOURCES = {
    'docs/source-tensors.md': 'a007f162bcf4c6c124577c8dce50c8e66bd001b4',
    'docs/tensor-kernels.md': '0ffb4e08fa4417d8e4e903af0da17dad92958883',
}


def shape_text(shape):
    return 'float' + ''.join(f', {extent}' for extent in shape)


def flatten(values):
    if isinstance(values, (tuple, list)):
        for child in values:
            yield from flatten(child)
    else:
        yield values


def code_values(nested):
    if isinstance(nested, (tuple, list)):
        return '[' + ', '.join(map(code_values, nested)) + ']'
    return repr(float(nested))


def literal(shape, values):
    return f'[tensor: <{shape_text(shape)}> {code_values(values)}]'


def printed(shape, values):
    return f'tensor<{shape_text(shape)}> {code_values(tuple(flatten(values)))}'


def product(left, right):
    columns = tuple(zip(*right, strict=True))
    return tuple(tuple(sum(a * b for a, b in zip(row, column, strict=True)) for column in columns)
                 for row in left)


def transpose(matrix):
    return tuple(zip(*matrix, strict=True))


def broadcast_vjp(features, bias, upstream):
    # For transpose(features + bias), each upstream cell at [j,i]
    # contributes to feature gradient [i,j] and to bias gradient [j].
    expanded = tuple(tuple(a + b for a, b in zip(row, bias, strict=True)) for row in features)
    return transpose(expanded), transpose(upstream), tuple(sum(row) for row in upstream)


def custom_case(name, operands, text, *outputs):
    return {'id': name, 'arguments': operands, 'source': text,
            'expected': release.success(''.join(release.out(out) for out in outputs))}


def row(slug, title, contract, cases):
    record = release.record('tensor-composition-' + slug, 'code_generation', title, contract,
                            'advanced', [], cases)
    record['provenance'] = {
        'kind': 'original_generated', 'oracle': 'tensor_composition_corpus:v1',
        'source_references': [{'url': release.SOURCE + path, 'git_blob_sha': sha}
                              for path, sha in SOURCES.items()],
    }
    return record


def batched_cases():
    fixtures = [
        ('tensor_batch_weighted_columns', (((1,2,3),(4,5,6)), ((-3,1,0),(2,-1,7))),
         ((2,-1),(0,1),(-3,1))),
        ('tensor_batch_distinct_groups', (((3,1,0),(-1,2,4)), ((0,0,0),(1,1,1))),
         ((4,0),(2,0),(7,0))),
        ('tensor_batch_second_sign', (((1,0,0),(0,1,0)), ((-1,0,0),(0,-1,0))),
         ((2,4),(8,16),(32,64))),
        ('tensor_batch_accumulate_inner_axis', (((1,1,1),(1,-1,1)), ((2,1,0),(-2,0,1))),
         ((1,8),(-1,4),(1,2))),
        ('tensor_batch_rhs_does_not_mix', (((3,1,0),(-1,2,4)), ((3,1,0),(-1,2,4))),
         ((9,8),(7,6),(5,4))),
    ]
    cases = []
    for name,left,right in fixtures:
        text = (f'bind left = {literal((2,2,3),left)};\n'
                f'bind right = {literal((1,3,2),(right,))};\nprint(matmul(left, right));\n')
        expected = printed((2,2,2), tuple(product(batch,right) for batch in left))
        cases.append(custom_case(name, {'left':left,'right':right}, text, expected))
    cases.append(custom_case(
        'tensor_batch_zero_inner_axis', {'shape_left': [2,2,0], 'shape_right': [1,0,2]},
        'bind left = [tensor: <float,2,2,0> []];\n'
        'bind right = [tensor: <float,1,0,2> []];\nprint(matmul(left,right));\n',
        printed((2,2,2),(0,) * 8)))
    return cases


def reduction_cases():
    fixtures = [
        ('tensor_reduce_rows_with_negative_cotangent', ((1,2,-9),(6,7,2)), 1, (4,-2)),
        ('tensor_reduce_rows_zero_group', ((1,2,-3),(-1,-2,3)), 1, (0,7)),
        ('tensor_reduce_columns_mixed_cotangent', ((1,2,3),(4,7,-5)), 0, (0,4,-2)),
        ('tensor_reduce_columns_cancellation', ((7,-2,1),(-7,2,-1)), 0, (5,0,-2)),
        ('tensor_reduce_columns_negative_data', ((-7,-3,-6),(-8,-2,11)), 0, (-5,2,2)),
    ]
    cases = []
    for name, values, axis, upstream in fixtures:
        groups = values if axis == 1 else transpose(values)
        reduction = tuple(sum(g) for g in groups)
        gradient = (tuple((weight,) * 3 for weight in upstream) if axis == 1 else (upstream,) * 2)
        text = (f'bind source = {literal((2,3),values)};\nbind upstream = {literal((len(upstream),),upstream)};\n'
                f'print(tensor_sum_axis(source, {axis}));\nprint(tensor_sum_axis_backward(source, {axis}, upstream));\n')
        forward = printed((len(upstream),),reduction)
        cases.append(custom_case(name, {'values':values, 'axis':axis,'upstream':upstream},
                                 text, forward, printed((2,3),gradient)))
    return cases


def vjp_cases():
    fixtures = [
        ('tensor_vjp_reduce_shared_bias', ((1,2,3),(4,5,6)), (1,-2,7), ((2,4),(8,16),(32,64))),
        ('tensor_vjp_zero_bias_nonzero_gradient', ((1,2,3),(4,5,6)), (0,0,0), ((-3,7),(1,1),(0,-1))),
        ('tensor_vjp_cancelling_bias_columns', ((3,-1,4),(1,-5,9)), (2,6,-5), ((1,-1),(2,-2),(3,-3))),
        ('tensor_vjp_zero_upstream', ((9,2,1),(-1,-1,7)), (-3,-6,-9), ((0,0),(0,0),(0,0))),
        ('tensor_vjp_sparse_upstream', ((1,3,4),(7,2,6)), (-7,0,9), ((0,1),(0,0),(5,0))),
    ]
    cases = []
    for name, features,bias,upstream in fixtures:
        text = (f'bind features = {literal((2,3),features)};\nbind bias = {literal((3,),bias)};\n'
                f'bind upstream = {literal((3,2),upstream)};\n'
                'bind result = tensor_vjp((features, bias), tensor_transpose(features + bias), upstream);\n'
                'print(result[0]);\nprint(result[1][0]);\nprint(result[1][1]);\n')
        output, d_features, d_bias = broadcast_vjp(features,bias,upstream)
        cases.append(custom_case(name, {'features':features,'bias':bias,'upstream':upstream},
                                 text, printed((3,2),output),printed((2,3),d_features),printed((3,),d_bias)))
    return cases


def concat_cases():
    fixtures = [
        ('tensor_concat_cols_first_group', ((1,2),(3,4)), ((9,), (7,)), ((8,6,4),(2,-1,-7))),
        ('tensor_concat_cols_zero_in_second', ((1,-1),(6,9)), ((0,), (0,)), ((7,5,0),(-2,-3,0))),
        ('tensor_concat_cols_only_second_gradient', ((7,2),(3,6)), ((-7,), (-2,)), ((0,0,-1),(0,0,1))),
        ('tensor_concat_cols_preserve_negative', ((-4,-5),(9,6)), ((2,), (4,)), ((2,-5,3),(1,0,-2))),
    ]
    cases = []
    for name,left,right,upstream in fixtures:
        joined = tuple(a + b for a,b in zip(left,right,strict=True))
        left_back = tuple(r[:2] for r in upstream)
        right_back = tuple(r[2:] for r in upstream)
        text = (f'bind west = {literal((2,2),left)};\nbind east = {literal((2,1),right)};\n'
                f'bind upstream = {literal((2,3),upstream)};\n'
                'bind grads = tensor_concat_backward(west, east, 1, upstream);\n'
                'print(tensor_concat(west, east, 1));\nprint(grads[0]);\nprint(grads[1]);\n')
        cases.append(custom_case(name, {'left':left,'right':right,'upstream':upstream},text,
                                 printed((2,3),joined),printed((2,2),left_back),printed((2,1),right_back)))
    cases.append(custom_case(
        'tensor_concat_cols_empty_left', {'left_shape': [2,0], 'right': [[8],[-7]], 'upstream': [[3],[6]]},
        'bind west = [tensor: <float,2,0> []];\n'
        'bind east = [tensor: <float,2,1> [[8.0],[-7.0]]];\n'
        'bind upstream = [tensor: <float,2,1> [[3.0],[6.0]]];\n'
        'bind grads = tensor_concat_backward(west,east,1,upstream);\n'
        'print(tensor_concat(west,east,1));\nprint(grads[0]);\nprint(grads[1]);\n',
        printed((2,1),(8,-7)), printed((2,0),()), printed((2,1),(3,6))))
    return cases


def generate():
    return [
        row('batch-matmul-singleton', 'Broadcast a shared right operand across matrix batches',
            'Multiply the final two axes while broadcasting the shared single batch. '
            'Keep each left batch isolated and preserve the output shape.', batched_cases()),
        row('reduction-adjoint', 'Pair an axis reduction with its real reverse-axis expansion',
            'Sum over the selected axis, then expand the upstream gradient along that same '
            'axis. When input values cancel, that does not cancel gradient weight.', reduction_cases()),
        row('transpose-bias-vjp', 'Accumulate shared bias gradients after a transpose',
            'Print the transposed broadcasted sum and the vector-Jacobian product for both '
            'selected inputs. Reverse the transpose, then reduce gradient contributions to bias.',
            vjp_cases()),
        row('concat-split-adjoint', 'Split a column concatenation gradient along the original boundary',
            'Join the columns in source order, then split the upstream into the two input '
            'shapes without summing or swapping row order.', concat_cases()),
    ]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES + 1)
    if not 0 < len(expected) <= MAX_BYTES or actual != expected:
        raise ValueError('tensor composition corpus is not the canonical generated content')
    return rows, release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__, data=DATA, generate=generate, check=check))
