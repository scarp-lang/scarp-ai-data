"""Curated executable specifications, separate from the parameterized corpus.

A case is a test of a task, not an independent training example. Expected results
come from Python oracles, never from the reference program's own output. All
records are public, pending candidates, not held-out model benchmarks.
"""
import math
from pathlib import Path
from .core import LOCK, ROOT, canonical, digest, read_jsonl, write_jsonl, file_hash

DEFAULT = ROOT / 'datasets/candidates/curated.jsonl'
PIN = {k: LOCK[k] for k in ('version', 'commit')}
SOURCE = 'https://github.com/scarp-lang/scarp/blob/' + LOCK['commit'] + '/'


def integer(n):
    if type(n) is not int or not -(2**63) <= n < 2**63:
        raise ValueError('invalid integer argument')
    return str(n)


def integers(xs):
    if not isinstance(xs, list):
        raise ValueError('expected list')
    return '[list: ' + (', '.join(map(integer, xs)) if xs else '<integer>') + ']'


def floating(n):
    if type(n) not in (int, float) or not math.isfinite(n):
        raise ValueError('invalid float argument')
    return repr(float(n))


def line(*values):
    return ' '.join(str(v).lower() if type(v) is bool else str(v) for v in values) + '\n'


CASE_INPUTS = {
    'lower-bound': ('xs','target'), 'maximum-subarray': ('xs',),
    'checked-quotient': ('a','b'), 'stable-distinct': ('xs',),
    'prefix-sums': ('xs',), 'matrix-vector': ('m00','m01','m10','m11','w0','w1'),
    'scalar-gradient': ('x','b'), 'bigint-triangular': ('n',),
    'integer-histogram': ('xs',), 'stock-reservation': ('available','reserved','amount'),
    'decimal-mills': ('mills',), 'scalar-palindrome': ('text',), 'tensor-column-totals': ('values',),
    'first-index': ('xs','target'), 'longest-rise': ('xs',),
    'unicode-location': ('text','needle'), 'bigint-divmod': ('n','d'), 'decimal-ratio': ('n','d'),
}


def encode_argument(value):
    # Decimal strings preserve arbitrary precision across JSON parsers.
    if type(value) is int: return {'kind':'integer','value':str(value)}
    if type(value) is float: return {'kind':'float','value':floating(value)}
    if type(value) is str: return {'kind':'string','value':value}
    if isinstance(value,list): return {'kind':'list','value':[encode_argument(x) for x in value]}
    raise ValueError('unsupported case input')


def task(slug, title, contract, signature, reference, cases, harness, oracle, source, difficulty='intermediate'):
    result = []
    for label, args in cases:
        result.append({'id': label, 'arguments': dict(zip(CASE_INPUTS[slug],map(encode_argument,args),strict=True)), 'harness': harness(*args),
                       'expected': {'exit_code': 0, 'stdout': oracle(*args), 'stderr': ''}})
    return {'schema_version': 1, 'id': 'scarp-task-' + slug, 'title': title,
            'contract': contract, 'signature': signature, 'reference': reference.strip()+'\n',
            'difficulty': difficulty, 'intended_use': 'curated_training_candidate',
            'compiler': dict(PIN), 'provenance': {'kind':'original_generated',
                'syntax_references':[SOURCE + p for p in source], 'oracle':'scarp_data.curated:v1'},
            'license_status':'pending_review', 'validation': {'status':'pending'}, 'cases': result}


def generate():
    rows = []
    sig = 'pure funcra lower_bound(xs: list<integer>, target: integer) -> integer'
    rows.append(task('lower-bound', 'Lower bound in a sorted list',
        'Given a nondecreasing list of at most 64 integers, return the first zero-based index with value >= target, or the list length if no such index exists. Use binary search; do not change the list. Empty lists are permitted.', sig, sig + ''' {
    var lo = 0;
    var hi = list_len(xs);
    while lo < hi {
        bind mid = lo + (hi - lo) / 2;
        if xs[mid] < target { lo = mid + 1; }
        else { hi = mid; }
    }
    return lo;
}''', [('empty',[[],0]),('singleton_hit',[[4],4]),('singleton_after',[[4],5]),
        ('before',[[-8,-3,0],-9]),('duplicates',[[1,2,2,2,9],2]),('gap',[[1,3,8],4]),
        ('last',[[0,7,9],9]),('after',[[0,7,9],10]),('all_equal',[[5,5,5,5],5])],
        lambda xs,t: f'print(lower_bound({integers(xs)}, {integer(t)}));\n',
        lambda xs,t: line(next((i for i,x in enumerate(xs) if x>=t),len(xs))),
        ['tests/source_list_operations.rs','examples/loops.srp']))

    sig = 'pure funcra best_sum(xs: list<integer>) -> option<integer>'
    def best(xs):
        return 'none\n' if not xs else line('some',max(sum(xs[i:j]) for i in range(len(xs)) for j in range(i+1,len(xs)+1)))
    rows.append(task('maximum-subarray','Maximum nonempty contiguous sum',
        'For at most 64 integers in [-1000000,1000000], return Some(maximum sum of a nonempty contiguous subarray). Return None for an empty list. Do not return zero merely because every element is negative. Use a linear scan.',sig,sig+''' {
    if list_len(xs) == 0 { return new option<integer>::None(); }
    var current = xs[0];
    var best = current;
    var i = 1;
    while i < list_len(xs) {
        bind x = xs[i];
        if current + x < x { current = x; }
        else { current += x; }
        if current > best { best = current; }
        i += 1;
    }
    return new option<integer>::Some(best);
}''',[('empty',[[]]),('negative',[[-7,-2,-8]]),('single',[[-5]]),('zero',[[0,0]]),
        ('middle',[[-2,3,-1,5,-8]]),('whole',[[1,2,3]]),('reset',[[4,-10,6,1]]),('tie',[[2,-2,2]]),('large',[[1000000]*64])],
        lambda xs: f'bind answer = best_sum({integers(xs)});\nmatch on answer {{ case None {{ print("none"); }} case Some(v) {{ print("some", v); }} }}\n',
        best,['tests/source_option_result.rs','tests/source_list_operations.rs'],'advanced'))

    sig = 'pure funcra checked_quotient(a: integer, b: integer) -> result<integer, string>'
    def quotient(a,b):
        if b==0: return line('error','zero')
        if a==-(2**63) and b==-1: return line('error','overflow')
        return line('ok',(-1 if (a<0)!=(b<0) else 1)*(abs(a)//abs(b)))
    rows.append(task('checked-quotient','Typed division with explicit failure',
        'Return Ok(a / b) truncated toward zero. For divisor zero return Err("zero"). For minimum signed 64-bit integer divided by -1 return Err("overflow"). All other signed 64-bit inputs are valid.',sig,sig+''' {
    if b == 0 { return new result<integer, string>::Err("zero"); }
    if a == -9223372036854775808 and b == -1 {
        return new result<integer, string>::Err("overflow");
    }
    return new result<integer, string>::Ok(a / b);
}''',[('zero_divisor',[8,0]),('overflow',[-2**63,-1]),('min_safe',[-2**63,1]),
        ('positive',[7,3]),('negative_numerator',[-7,3]),('negative_denominator',[7,-3]),
        ('both_negative',[-7,-3]),('small_negative',[-1,3]),('zero_numerator',[0,-9]),('max',[2**63-1,2])],
        lambda a,b: f'bind answer = checked_quotient({integer(a)}, {integer(b)});\nmatch on answer {{ case Ok(v) {{ print("ok", v); }} case Err(reason) {{ print("error", reason); }} }}\n',
        quotient,['tests/source_option_result.rs','examples/arithmetic.srp'],'advanced'))

    sig = 'pure funcra unique_in_order(xs: list<integer>) -> list<integer>'
    def distinct(xs):
        result=list(dict.fromkeys(xs)); return line(len(result))+''.join(line(x) for x in result)
    rows.append(task('stable-distinct','Stable deduplication of an immutable list',
        'Return a new list containing each integer once in first-occurrence order. Preserve the original list. Input length is at most 32; an empty input returns an empty list.',sig,sig+''' {
    var out: list<integer> = [list: <integer>];
    var i = 0;
    while i < list_len(xs) {
        bind item = xs[i];
        var seen = false;
        var j = 0;
        while j < list_len(out) {
            if out[j] == item { seen = true; break; }
            j += 1;
        }
        if not seen { out = list_push(out, item); }
        i += 1;
    }
    return out;
}''',[('empty',[[]]),('single',[[5]]),('repeat',[[5,5,5]]),('interleaved',[[3,1,3,2,1]]),
        ('negative',[[-1,0,-1,1,0]]),('already_unique',[[4,3,2,1]]),('extreme',[[-2**63,2**63-1,-2**63]])],
        lambda xs: f'bind original = {integers(xs)};\nbind answer = unique_in_order(original);\nassert(original == {integers(xs)});\nprint(list_len(answer));\nvar pos = 0;\nwhile pos < list_len(answer) {{ print(answer[pos]); pos += 1; }}\n',
        distinct,['tests/source_list_operations.rs','examples/assertions.srp']))

    sig = 'pure funcra prefix(xs: list<integer>) -> list<integer>'
    def prefix(xs):
        return line(len(xs)+1)+''.join(line(sum(xs[:i])) for i in range(len(xs)+1))
    rows.append(task('prefix-sums','Prefix sums with an initial zero',
        'For a list of at most 32 integers in [-1000000,1000000], return a list of length n+1 with output[0]=0 and output[i]=sum of the first i inputs. Preserve order and leave the input unchanged.',sig,sig+''' {
    var result = [list: 0];
    var total = 0;
    var i = 0;
    while i < list_len(xs) {
        total += xs[i];
        result = list_push(result, total);
        i += 1;
    }
    return result;
}''',[('empty',[[]]),('single',[[8]]),('negative',[[-3,-4]]),('cancel',[[4,-4,5,-5]]),
        ('zero',[[0,0,0]]),('mixed',[[2,7,-3,1]]),('large',[[1000000]*32])],
        lambda xs: f'bind answer = prefix({integers(xs)});\nprint(list_len(answer));\nvar pos = 0;\nwhile pos < list_len(answer) {{ print(answer[pos]); pos += 1; }}\n',
        prefix,['tests/source_list_operations.rs']))

    sig = 'pure funcra weighted_total(xs: tensor<float, 2, 2>, weights: tensor<float, 2, 1>) -> tensor<float, 2, 1>'
    def matrix(a,b,c,d,x,y):
        return line(float(a*x+b*y),float(c*x+d*y))
    def matrix_harness(a,b,c,d,x,y):
        a,b,c,d,x,y=map(floating,(a,b,c,d,x,y))
        return f'bind m: tensor<float, 2, 2> = [[{a}, {b}], [{c}, {d}]];\nbind w: tensor<float, 2, 1> = [[{x}], [{y}]];\nbind answer = weighted_total(m, w);\nprint(answer[0][0], answer[1][0]);\n'
    rows.append(task('matrix-vector','Two-feature linear inference',
        'Multiply the 2x2 float feature matrix by a 2x1 weight tensor using matmul. Return the 2x1 result, without bias or activation. The test inputs are exactly representable small binary fractions.',sig,sig+''' {
    return matmul(xs, weights);
}''',[('identity',[1,0,0,1,2,3]),('zero',[0,0,0,0,2,3]),('mixed',[2,3,4,5,2,-1]),
        ('fraction',[.5,.25,2,4,2,.5]),('negative',[-1,-2,3,4,1,2]),('zero_weight',[2,3,4,5,0,0])],
        matrix_harness,matrix,['tests/source_tensors.rs','examples/tensor_learning.srp'],'advanced'))

    sig = 'pure funcra polynomial_gradient(x: float, b: float) -> tuple<float, float>'
    def gradient(x,b): return line(float(x*x+b*x),float(2*x+b))
    rows.append(task('scalar-gradient','Differentiate a quadratic expression',
        'Return the pair (value, derivative with respect to x) of f(x)=x*x+b*x, holding b constant. Use the compiler automatic differentiation operation value_grad. Inputs are small exact binary fractions.',sig,sig+''' {
    return value_grad(x, scalar_square(x) + x * b);
}''',[('zero',[0,0]),('linear_at_zero',[0,3]),('positive',[3,2]),('negative',[-2,1]),
        ('fraction',[.5,.25]),('stationary',[2,-4]),('negative_b',[3,-2])],
        lambda x,b: f'bind answer = polynomial_gradient({floating(x)}, {floating(b)});\nprint(answer[0], answer[1]);\n',
        gradient,['examples/tensor_learning.srp','tests/scalar_autodiff.rs'],'advanced'))

    sig = 'pure funcra triangular(n: bigint) -> bigint'
    rows.append(task('bigint-triangular','Exact triangular number beyond 64 bits',
        'Given a nonnegative BigInt n (up to 10^40), return n(n+1)/2 using exact arbitrary-precision arithmetic. Do not convert to a fixed-width integer or float.',sig,sig+''' {
    bind one = bigint_from_integer(1);
    bind two = bigint_from_integer(2);
    return (n * (n + one)) / two;
}''',[('zero',[0]),('one',[1]),('even',[20]),('odd',[21]),('beyond_i64',[2**63]),
        ('large',[10**40]),('large_odd',[10**30+1])],
        lambda n: f'print(triangular(bigint("{n}")));\n',lambda n: line(n*(n+1)//2),
        ['examples/bigint_arithmetic.srp'],'advanced'))
    from .curated_domains import generate as generate_domains
    rows.extend(generate_domains())
    from .curated_dec04 import generate as generate_dec04
    rows.extend(generate_dec04())
    return sorted(rows, key=lambda r:r['id'])


def check(records):
    """Recompute every specification and oracle output from the checked-in source.

    Deliberate contract changes require editing generator and regenerating JSONL.
    This is integrity validation, not proof of the Scarp reference implementation.
    """
    expected = generate()
    if canonical(records) != canonical(expected):
        raise ValueError('curated corpus differs from canonical task specifications')
    ids=set()
    for row in records:
        if row['id'] in ids or len(row['cases']) < 5:
            raise ValueError('duplicate task or inadequate test count')
        ids.add(row['id'])
        case_ids = {c['id'] for c in row['cases']}
        args = {canonical(c['arguments']) for c in row['cases']}
        if len(case_ids)!=len(row['cases']) or len(args)!=len(row['cases']):
            raise ValueError('duplicate case in '+row['id'])
        if any(not c['harness'].strip() for c in row['cases']):
            raise ValueError('empty harness')
    return records


def summary(rows):
    return {'tasks':len(rows),'cases':sum(len(r['cases']) for r in rows),
            'compiler_verified_tasks':0,'status':'pending','intended_use':'curated_training_candidate'}


def validate(rows, attestation, execute=None):
    """Run each reference/case independently; fail closed on infrastructure errors."""
    from .runner import run
    from .runner import verify_compiler, source_arguments
    execute = execute or run
    check(rows)
    image = verify_compiler(attestation, execute)
    results=[]
    for row in rows:
        cases=[]
        for case in row['cases']:
            actual = execute(image,source_arguments(), '',
                             row['reference']+'\n'+case['harness'])
            status = ('pass' if canonical(actual)==canonical(case['expected']) else
                      'infrastructure_error' if actual.get('status')=='infrastructure_error' else 'fail')
            cases.append({'id':case['id'],'status':status,'actual':actual,'expected':case['expected']})
        results.append({'id':row['id'],'task_sha256':digest(canonical(row)),
                        'status':'pass' if all(c['status']=='pass' for c in cases) else 'fail', 'cases':cases})
    return results


def read(path):
    before=file_hash(path); rows=check(read_jsonl(path))
    if file_hash(path)!=before: raise ValueError('curated corpus changed during read')
    if before != digest(''.join(canonical(r)+'\n' for r in rows)):
        raise ValueError('curated corpus is not canonical JSONL')
    return rows,before


def verify_report(rows, input_hash, report):
    """Validate evidence consistency, not the authenticity of an external report.

    A trusted CI run and maintainer review are still required before publication.
    """
    from collections import Counter
    from .core import HEX
    from .runner import IMAGE
    check(rows)
    if input_hash != digest(''.join(canonical(r)+'\n' for r in rows)):
        raise ValueError('curated input digest mismatch')
    if (not isinstance(report,dict) or type(report.get('schema_version')) is not int
            or report['schema_version']!=1 or report.get('input_sha256')!=input_hash):
        raise ValueError('curated report does not match corpus')
    a=report.get('compiler',{})
    if (not isinstance(a,dict) or a.get('compiler')!=PIN
            or a.get('archive_sha256')!=LOCK['linux_x64']['sha256']
            or not HEX.fullmatch(str(a.get('binary_sha256','')))
            or not IMAGE.fullmatch(str(a.get('image','')))):
        raise ValueError('invalid compiler evidence')
    results=report.get('results')
    if not isinstance(results,list) or len(results)!=len(rows):
        raise ValueError('missing or extra task evidence')
    task_counts=Counter(); case_counts=Counter()
    for row,result in zip(rows,results,strict=True):
        if (not isinstance(result,dict) or result.get('id')!=row['id']
                or result.get('task_sha256')!=digest(canonical(row))):
            raise ValueError('task evidence identity mismatch')
        cases=result.get('cases')
        if not isinstance(cases,list) or len(cases)!=len(row['cases']):
            raise ValueError('missing or extra case evidence')
        statuses=[]
        for case,outcome in zip(row['cases'],cases,strict=True):
            if (not isinstance(outcome,dict) or outcome.get('id')!=case['id']
                    or canonical(outcome.get('expected'))!=canonical(case['expected'])):
                raise ValueError('case evidence identity or expectation mismatch')
            actual=outcome.get('actual')
            if not isinstance(actual,dict): raise ValueError('invalid actual outcome')
            if actual.get('status')=='infrastructure_error':
                if set(actual)!={'status','reason'} or not isinstance(actual['reason'],str) or not actual['reason']:
                    raise ValueError('invalid infrastructure error')
                status='infrastructure_error'
            else:
                if (set(actual)!={'exit_code','stdout','stderr'} or type(actual['exit_code']) is not int
                        or not 0<=actual['exit_code']<=255 or any(not isinstance(actual[k],str) for k in ('stdout','stderr'))):
                    raise ValueError('invalid compiler outcome')
                status='pass' if canonical(actual)==canonical(case['expected']) else 'fail'
            if outcome.get('status')!=status: raise ValueError('case status contradicts actual outcome')
            statuses.append(status);case_counts[status]+=1
        status='pass' if all(x=='pass' for x in statuses) else 'fail'
        if result.get('status')!=status: raise ValueError('task status contradicts case outcomes')
        task_counts[status]+=1
    if canonical(report.get('counts'))!=canonical(dict(task_counts)) or canonical(report.get('case_counts'))!=canonical(dict(case_counts)):
        raise ValueError('report counts do not match outcomes')
    return {'tasks':dict(task_counts),'cases':dict(case_counts),'all_passed':task_counts=={'pass':len(rows)},
            'evidence_authenticity':'not independently established'}
