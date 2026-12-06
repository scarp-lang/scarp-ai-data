"""Audit five alpha.1 numeric task reference solutions on deterministic new inputs.

Property cases are runtime checks, not additional dataset or training records.
The optional live command only executes repository-authored source using the
official checksum-verified release, never user submissions.
"""
import argparse
from collections import Counter
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import platform
import stat
import subprocess
import sys
import tempfile

import release_corpus as corpus
from compatibility import ARCHIVE_MAX, TARGET, canonical, valid_outcome

ROOT = Path(__file__).resolve().parents[1]
MIN = -(1 << 63)
MAX = (1 << 63) - 1
MASK = (1 << 64) - 1
CASES_PER_TASK = 24


def signed_word(bits):
    return (bits ^ (1 << 63)) - (1 << 63)


def word(index, field):
    key = f'scarp-alpha1-properties-v1/{index}/{field}'.encode('ascii')
    return int.from_bytes(hashlib.sha256(key).digest()[:8], 'big')


def phase_case(i):
    period = (word(i, 1) % MAX) + 1
    n = signed_word(word(i, 0))
    if i % 4 == 0:
        n = MIN + i
    elif i % 4 == 1:
        n, period = MAX - i - 100 - 257, MAX
    q, remainder = divmod(n, period)
    assert n == q*period+remainder and 0 <= remainder < period
    return (n,period), f'print(phase({n}, {period}));\n', corpus.out(remainder)


def fraction_case(i):
    if i % 3 == 0:
        d = MAX - i - 100
        args = (d-1,d,d-2,d-1) if i % 2 == 0 else (d-2,d-1,d-1,d)
    elif i % 3 == 1:
        n = word(i,2) % (1 << 30) - (1 << 29)
        d = word(i,3) % (1 << 30) + 1
        scale = i+1
        args = n,d,n*scale,d*scale
    else:
        args = signed_word(word(i,0)),word(i,1)%MAX+1,signed_word(word(i,2)),word(i,3)%MAX+1
    a,b,c,d = args
    x,y = Fraction(a,b),Fraction(c,d)
    return args,f'print(fraction_order({a}, {b}, {c}, {d}));\n',corpus.out((x>y)-(x<y))


def binomial_case(i):
    n = 65 + 5*i
    k = (i * i + 3) % (n-1) + 1
    if i % 3 == 1:
        k = n//2
    elif i % 3 == 2:
        k = n-k
    a = math.comb(n,k)
    assert a == math.comb(n-1,k-1) + math.comb(n-1,k)
    return (n,k), f'print(binomial({n}, {k}));\n', corpus.out(a)


def nibble_case(i):
    bits = word(i,0)
    offset = 4 * ((i+15) % 16)
    field = word(i,1) % 16
    if i < 16:
        # Force ones that must clear at each offset, including the sign bit.
        bits |= (0xf << offset)
        field &= 7
    w = signed_word(bits)
    packed = (bits & (MASK ^ (0xf << offset))) | (field << offset)
    assert (packed >> offset) & 0xf == field
    assert (packed ^ bits) & ~(0xf << offset) == 0
    return (w,offset,field),f'print(replace_nibble({w}, {offset}, {field}));\n',corpus.out(signed_word(packed))


def gram_case(i):
    values = tuple(Fraction(word(i,k)%41 - 20,4) for k in range(6))
    x,y = values[:3],values[3:]
    if i % 4 == 0:
        y = tuple(-a for a in x)
    a = sum(v*v for v in x)
    b = sum(v*w for v,w in zip(x,y,strict=True))
    d = sum(v*v for v in y)
    assert a*d >= b*b
    tensor = f'[[{", ".join(str(float(v)) for v in x)}], [{", ".join(str(float(v)) for v in y)}]]'
    harness = (f'bind x: tensor<float, 2, 3> = {tensor};\n'
               'bind g = gram(x);\nprint(g[0][0], g[0][1], g[1][0], g[1][1]);\n')
    return tuple(str(v) for v in (*x,*y)),harness,corpus.out(*map(float,(a,b,b,d)))


PROPERTIES = {
    'euclidean-phase': phase_case, 'exact-fraction-order': fraction_case,
    'bigint-binomial': binomial_case, 'signed-word-nibble-replace': nibble_case,
    'tensor-row-gram': gram_case,
}
MUTATIONS = {
    'euclidean-phase': ('corrected_remainder_missing', '    if rem < 0 { return rem + period; }\n', ''),
    'exact-fraction-order': ('compare_truncated_quotients',
        '    bind left = bigint_from_integer(a) * bigint_from_integer(d);\n'
        '    bind right = bigint_from_integer(c) * bigint_from_integer(b);',
        '    bind left = a / b;\n    bind right = c / d;'),
    'bigint-binomial': ('divide_before_multiply',
        'value * bigint_from_integer(n - step + 1) / bigint_from_integer(step)',
        '(value / bigint_from_integer(step)) * bigint_from_integer(n - step + 1)'),
    'signed-word-nibble-replace': ('or_without_clearing', '(word & ~mask) | (field << offset)',
        'word | (field << offset)'),
    'tensor-row-gram': ('drop_off_diagonal', 'return matmul(x, tensor_transpose(x));',
        'bind g = matmul(x, tensor_transpose(x));\n'
        '    bind diag: tensor<float, 2, 2> = [[g[0][0], 0.0], [0.0, g[1][1]]];\n    return diag;'),
}


def prepare(rows):
    by_id = {r['id']:r for r in rows}
    planned = []
    for slug, factory in sorted(PROPERTIES.items()):
        record = by_id['scarp-v008-'+slug]
        reference = record['reference']
        mutant, old, new = MUTATIONS[slug]
        if reference.count(old)!=1:
            raise ValueError(f'{slug}: reviewed mutation target changed')
        broken = reference.replace(old,new)
        visible_programs = {corpus.program(record,case) for case in record['cases']}
        arguments = set()
        for index in range(CASES_PER_TASK):
            args, harness, expected = factory(index)
            source = reference+'\n'+harness
            if args in arguments or source in visible_programs or len(source.encode())>corpus.MAX_BYTES:
                raise ValueError(f'{slug}: duplicate or oversized property case')
            arguments.add(args)
            planned.append({'task':slug,'index':index,'arguments':args,'source':source,
                            'mutant':mutant,'mutated_source':broken+'\n'+harness,
                            'expected':corpus.success(expected)})
    return planned


def audit(planned, execute):
    passed = Counter()
    failures = []
    witnesses = {}
    for case in planned:
        slug, index = case['task'], case['index']
        outcome = execute(case['source'])
        if corpus.match_outcome(case['expected'], outcome) == 'pass':
            passed[slug] += 1
        else:
            failures.append({'task':slug,'index':index,'actual':outcome})
        if slug in witnesses:
            continue
        alternative = valid_outcome(execute(case['mutated_source']))
        if (alternative.get('exit_code')==0 and alternative.get('stderr')==''
                and alternative.get('stdout')!=case['expected']['stdout']):
            witnesses[slug] = {'case_index':index,'mutation':case['mutant']}
    missed = sorted(set(PROPERTIES)-witnesses.keys())
    return {'passed':dict(passed),'failures':failures,'mutation_witnesses':witnesses,
            'missed_mutations':missed,'all_passed':not failures and not missed}


def checked_archive(path, tmp):
    if platform.system() != 'Linux' or platform.machine() not in ('x86_64','AMD64'):
        raise ValueError('live checks require native Linux x86-64')
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError('use a regular release archive file')
    destination = tmp / 'compiler.tar.gz'
    digest = hashlib.sha256()
    size = 0
    with path.open('rb') as source, destination.open('xb') as copy:
        while block := source.read(65536):
            size += len(block)
            if size > ARCHIVE_MAX:
                raise ValueError('release archive exceeds bound')
            digest.update(block)
            copy.write(block)
    if digest.hexdigest()!=TARGET['linux_x64']['sha256']:
        raise ValueError('actual archive digest differs from official compiler pin')
    sys.path.insert(0,str(ROOT))
    from scarp_data.runner import extract_binary

    executable = tmp / 'scarp'
    extract_binary(destination,executable)
    version = subprocess.run([str(executable),'--version'],capture_output=True,timeout=10)
    if version.returncode!=0 or version.stderr or version.stdout!=f"scarp {TARGET['version']}\n".encode():
        raise ValueError('release binary version check failed')
    return executable


def live(path, planned):
    with tempfile.TemporaryDirectory(prefix='scarp-numeric-properties-') as directory:
        tmp = Path(directory)
        exe = checked_archive(path, tmp)
        source = tmp / 'input.srp'

        def execute(program):
            source.write_bytes(program.encode('utf-8'))
            try:
                outcome = subprocess.run([str(exe),*corpus.RUN_ARGS[:-1],str(source)],
                                         stdin=subprocess.DEVNULL,capture_output=True,cwd=tmp,timeout=10)
                if outcome.returncode < 0:
                    return {'status':'infrastructure_error','reason':'compiler terminated by a signal'}
                return {'exit_code':outcome.returncode,'stdout':outcome.stdout.decode('utf-8'),
                        'stderr':outcome.stderr.decode('utf-8')}
            except subprocess.TimeoutExpired:
                return {'status':'infrastructure_error','reason':'compiler timeout'}
            except UnicodeDecodeError:
                return {'status':'infrastructure_error','reason':'non-UTF-8 compiler output'}

        return audit(planned, execute)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, help='official alpha.1 Linux archive; omit for offline inventory')
    args = parser.parse_args()
    rows, corpus_hash = corpus.check(corpus.DATA)
    planned = prepare(rows)
    inventory = {'property_cases':len(planned),'source_corpus_sha256':corpus_hash,
                 'property_spec_sha256':corpus.sha(canonical(planned).encode()),'dataset_records_added':0}
    if args.archive is None:
        print(json.dumps({**inventory,'compiler_execution':False},sort_keys=True))
        return 0
    report = live(args.archive,planned)
    print(json.dumps({**inventory,'compiler_execution':True,'compiler':corpus.PIN,**report},sort_keys=True))
    return 0 if report['all_passed'] else 1


if __name__=='__main__':
    raise SystemExit(main())
