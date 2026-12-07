"""Resume, branch, and compare released optimizer checkpoints."""

from decimal import Decimal, localcontext

from combinatorics_corpus import dataset_cli
import gradient_workflow_corpus as gradient
import release_corpus as release

DATA = release.ROOT / 'datasets/v008-optimizer-checkpoints.jsonl'
MAX_BYTES = 64 * 1024
SOURCE = {'url': release.SOURCE+'docs/adam-optimizer.md',
          'git_blob_sha': '7290a6a1e7322ffaaae2872beb9bf29d71ae39ce'}
STATE = 'tuple<tensor<float, 2>,tensor<float, 2>,integer,float,float,float>'
COMMON = f'''
pure funcra agrees(w: tensor<float, 2>, state: {STATE},
                  expected: tensor<float, 2>, m: tensor<float, 2>,
                  v: tensor<float, 2>, step: integer) -> boolean {{
    return close(w[0], expected[0]) and close(w[1], expected[1])
       and close(state[0][0],m[0]) and close(state[0][1],m[1])
       and close(state[1][0],v[0]) and close(state[1][1],v[1])
       and state[2] == step and state[3] == 0.5 and state[4] == 0.75 and state[5] == 0.125;
}}
'''


def history(initial, observations):
    """Reconstruct moments as weighted history sums, rather than a recurrence."""
    with localcontext() as context:
        context.prec = 70
        b1,b2,epsilon = map(Decimal, ('0.5','0.75','0.125'))
        w = list(map(Decimal,initial))
        m = [Decimal(0)]*2
        v = m[:]
        for t, (_, rate, decay) in enumerate(observations, 1):
            rr, dd = Decimal(rate), Decimal(decay)
            for j in range(2):
                series = [Decimal(grad[j]) for grad, _, _ in observations[:t]]
                m[j] = (1-b1)*sum(g*b1**(t-1-k) for k,g in enumerate(series))
                v[j] = (1-b2)*sum(g*g*b2**(t-1-k) for k,g in enumerate(series))
                mhat = m[j]/(1-b1**t)
                vhat = v[j]/(1-b2**t)
                w[j] = w[j]*(1-rr*dd)-rr*mhat/(vhat.sqrt()+epsilon)
        return w, m, v, len(observations)


def vector(values):
    return '[tensor: <float, 2> ['+', '.join(map(gradient.number, values))+']]'


def expect(pair, checkpoint):
    w,m,v,n = checkpoint
    return f'agrees({pair}[0], {pair}[1], {vector(w)}, {vector(m)}, {vector(v)}, {n})'


def arms(label, initial, prefix, left, right, rate, decay, adamw):
    args = {'initial': initial, 'prefix': prefix, 'left': left, 'right': right, 'rate': rate, 'decay': decay}
    pre = [(g, r, 0) for g,r in prefix]
    checkpoint = history(initial, pre)
    wanted_left = history(initial, [*pre,(left,rate,decay)])
    wanted_right = history(initial, [*pre,(right,rate,decay)])
    harness = f'bind w = {vector(initial)};\nvar pair = (w, tensor_adam_init(w,0.5,0.75,0.125));\n'
    for g, r in prefix:
        harness += f'pair = tensor_adam(pair[0], {vector(g)}, pair[1], {gradient.number(r)});\n'
    token = f', {gradient.number(decay)}' if adamw else ''
    harness += f'bind branched = fork(pair[0],pair[1],{vector(left)},{vector(right)},{gradient.number(rate)}{token});\n'
    harness += f'print({expect("branched[0]", wanted_left)});\n'
    harness += f'print({expect("branched[1]", wanted_right)});\n'
    harness += f'print({expect("pair", checkpoint)});\n'
    return release.case(label,args,harness,'true\n'*3)


RESUME = (
    ('adam_fork_asymmetric_signed_history',(2,-3),(((1,4),0.0625),((-2,3),0.125)),(4,-5),(-3,2),0.0625,0),
    ('adam_fork_zero_rate_still_progresses_state',(-2,8),(((1,7),0.125),),(-2,1),(2,-1),0,0),
    ('adam_fork_same_snapshot_and_same_input',(1,2),(((2,-2),0.125),((4,-8),0.0625)),(1,0),(1,0),0.125,0),
    ('adam_fork_opposite_first_gradients',(-2,3),(),(-1,1),(1,-1),0.25,0),
    ('adam_fork_zero_gradient_does_not_reset_momentum',(1,-2),(((8,-4),0),), (0,0),(-8,4),0.125,0),
    ('adam_fork_alternating_signal_after_three_steps',(4,0.25),(((2,1),0.125),((-2,-1),0.125),((0,2),0.0625)),(2,0),(0,-2),0.125,0),
)

DECAY = (
    ('adamw_idle_features_decay_independently',(4,-2),(),(0,0),(1,0),0.125,0.5),
    ('adamw_resume_retains_adam_moments',(3,-1),(((2,-4),0.0625),((-1,-2),0.125)),(2,0),(0,2),0.125,0.125),
    ('adamw_decay_zero_preserves_plain_action',(-9,7),(((3,-7),0.125),),(-4,1),(0,0),0.25,0),
    ('adamw_zero_rate_retains_weights_not_old_step',(0.5,2),(((8,-4),0.0625),),(0,0),(-1,8),0,0.5),
    ('adamw_decay_does_not_pollute_moment_cells',(0,4),(),(2,-2),(0,0),0.125,0.25),
    ('adamw_decay_mixed_signs_before_update',(-8,4),(((1,4),0.0625),),(0,-4),(-2,0),0.25,0.5),
)


def row(suffix,title,prompt,examples,adamw):
    operation = 'tensor_adamw' if adamw else 'tensor_adam'
    decay_arg = ', decay: float' if adamw else ''
    use_decay = ', decay' if adamw else ''
    update = f'tuple<tensor<float, 2>,{STATE}>'
    reference = f'''
pure funcra fork(w: tensor<float, 2>, saved: {STATE}, left: tensor<float, 2>,
                 right: tensor<float, 2>, rate: float{decay_arg}) -> tuple<{update},{update}> {{
    return ({operation}(w,left,saved,rate{use_decay}),{operation}(w,right,saved,rate{use_decay}));
}}
'''
    item = release.record('optimizer-checkpoint-'+suffix,'code_generation',title,prompt,'advanced',
                          [],[arms(*example,adamw) for example in examples],gradient.CLOSE+COMMON+reference)
    item['provenance'] = {'kind':'original_generated','oracle':'optimizer_checkpoint_corpus:v1',
                          'source_references':[SOURCE]}
    return item


def generate():
    return [
        row('resume-fork','Branch two independent Adam runs from the same saved checkpoint',
            'Return separate updates for two candidate gradient vectors. Both start from the same '
            'weights and saved checkpoint, retaining its historical bias correction. Return both '
            'new checkpoints without modifying or reinitializing the incoming state.',RESUME,False),
        row('decoupled-fork','Switch saved Adam state to decoupled AdamW updates',
            'Reuse the earlier moments and configuration for two independent AdamW continuations. '
            'Apply weight decay to weights separately; do not add decay into the gradient history. '
            'Return each updated weight tensor and checkpoint in input order.',DECAY,True),
    ]


def check(path):
    rows = generate()
    canonical = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES+1)
    if not 0 < len(canonical) <= MAX_BYTES or actual != canonical:
        raise ValueError('optimizer checkpoint corpus is not canonical')
    return rows, release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__,data=DATA,generate=generate,check=check))
