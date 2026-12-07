"""Verify tensor coordinate transport and weighted adjoints on Scarp alpha.1."""


from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets/v008-tensor-transport.jsonl'
MAX_BYTES = 64 * 1024
SOURCE = {'url': release.SOURCE+'src/numeric/source_tensor.rs',
          'git_blob_sha': '3e7b47da719dbd093376ecd60fec96ed37d01029'}


def flat(data):
    return [item for row in data for item in row]


def format_tensor(rows):
    h,w = len(rows),len(rows[0])
    cells = ','.join('['+','.join(repr(float(n)) for n in row)+']' for row in rows)
    return f'[tensor: <float, {h}, {w}> [{cells}]]'


def evaluate(x, weight, routing, padding):
    """Apply a sparse integer transport map and scatter each upstream term.

    Each output route is a tuple of flat source indices. Empty routes are
    constants with no gradient. Multiple source indices describe a prefix.
    """
    original = flat(x)
    accumulated = [0]*len(original)
    out = []
    for row,upstream in zip(routing,weight,strict=True):
        output_row = []
        for route,seed in zip(row,upstream,strict=True):
            output_row.append(sum(original[i] for i in route) if route else padding)
            for i in route:
                accumulated[i] += seed
        out.append(output_row)
    w = len(x[0])
    return out, [accumulated[i:i+w] for i in range(0,len(original),w)]


def padded_cyclic():
    # Pad one left constant and two right constants, then roll by -2.
    return [[(r*3+1,), (r*3+2,), (), (), (), (r*3,)] for r in range(2)]


def transposed_prefix():
    # The output signal rises along axis 0 after transposition.
    return [[tuple(r*3+j for j in range(col+1)) for r in range(2)] for col in range(3)]


def repeated_reverse():
    # Reverse each input vector then repeat each coordinate twice.
    return [[(r*3+2-k//2,) for k in range(6)] for r in range(2)]


INPUTS = (
    ('distinct', ((1,2,4),(8,16,32))),
    ('negative', ((-1,3,-5),(4,-7,9))),
    ('repeated', ((8,8,-4),(8,-4,-4))),
    ('all_zero', ((0,0,0),(0,0,0))),
    ('canceling', ((2,-2,1),(1,-1,1))),
)


def seeds(h,w):
    """Independent mixed, ramp, axis-active, and canceling fixed upstreams."""
    return [
        [[i*w+j+1 for j in range(w)] for i in range(h)],
        [[(i-j)*(-1)**(i+j) for j in range(w)] for i in range(h)],
        [[int(i==0)*(-1)**j for j in range(w)] for i in range(h)],
        [[(-1)**(i+j) for j in range(w)] for i in range(h)],
        [[int(j==w-1 or i==h-1) for j in range(w)] for i in range(h)],
    ]


def cases(slug,routes,padding):
    h,w = len(routes),len(routes[0])
    for (label,x),weight in zip(INPUTS,seeds(h,w),strict=True):
        expected,adjoint = evaluate(x,weight,routes,padding)
        xt,gt,yt,dx = map(format_tensor,(x,weight,expected,adjoint))
        harness = f'bind result = transport({xt},{gt});\nprint(result[0] == {yt}, result[1] == {dx});\n'
        yield release.case(f'transport_{slug}_{label}',{'input':x,'upstream':weight},harness,'true true\n')


def row(slug,title,prompt,routes,padding,expression):
    h,w = len(routes),len(routes[0])
    out = f'tensor<float, {h}, {w}>'
    original = 'tensor<float, 2, 3>'
    body = f"return tensor_vjp(x,{expression},upstream);"
    if slug == "padded-roll":
        body = """bind padded = tensor_pad_axis(x,1,1,2,-7.0);
    bind out = tensor_roll_axis(padded,1,-2);
    bind unrolled = tensor_roll_axis_backward(padded,1,-2,upstream);
    return (out,tensor_pad_axis_backward(x,1,1,2,unrolled));"""
    reference = f'''
pure funcra transport(x: {original}, upstream: {out}) -> tuple<{out},{original}> {{
    {body}
}}
'''
    task = release.record('tensor-transport-'+slug,'code_generation',title,prompt,'advanced',
                          [],list(cases(slug,routes,padding)),reference)
    task['provenance'] = {'kind':'original_generated','oracle':'tensor_transport_corpus:v1',
                          'source_references':[SOURCE]}
    return task


def generate():
    return [
        row('padded-roll','Roll a padded signal without attributing gradients to its constants',
            'Pad each row with one leading and two trailing -7 cells, then roll two places left. '
            'Return the padded/rolled output and scatter the fixed upstream weights to original cells.',
            padded_cyclic(),-7,'tensor_roll_axis(tensor_pad_axis(x,1,1,2,-7.0),1,-2)'),
        row('transposed-prefix','Accumulate prefix signals along the axis created by transposition',
            'Transpose the two-channel signal and accumulate each channel along output axis zero. '
            'Return all aligned prefix outputs and the exact weighted gradient in the old layout.',
            transposed_prefix(),0,'tensor_cumsum_axis(tensor_permute(x,1,0),0)'),
        row('repeat-reverse','Recover input gradients across a reversed upsampled axis',
            'Reverse each row then repeat every coordinate twice. Return the repeated output and '
            'fold each pair of weights back into its original coordinate in the input layout.',
            repeated_reverse(),0,'tensor_repeat_axis(tensor_reverse_axis(x,1),1,2)'),
    ]


def check(path):
    rows = generate()
    canonical = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES+1)
    if not 0 < len(canonical) <= MAX_BYTES or actual != canonical:
        raise ValueError('tensor transport corpus is not canonical')
    return rows,release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__,data=DATA,generate=generate,check=check))
