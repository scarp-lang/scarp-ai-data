"""Generate and verify original composite combinatorics tasks for Scarp alpha.1."""
import argparse
from collections import Counter
from math import comb, factorial, perm
from pathlib import Path
import subprocess
import tempfile

from exact_evidence import inventory, replay_report
import module_corpus
import release_corpus as release

DATA = release.ROOT / 'datasets' / 'v008-combinatorics.jsonl'
MAX_CORPUS_BYTES = 64 * 1024
PINNED_SOURCES = {
    'tests/bigint_sequences_extended.rs': '3c94fdd215e295fa71c1b004645539bf1d9c278b',
    'docs/bigint.md': '75497c0a3f33bbf9690f31e18c6e78d636b4ec45',
}
MAX = 2**63 - 1


def plain_tiles(n):
    """Independent counting formula, not a copy of the F(n+1) solution."""
    return sum(comb(n - doubles, doubles) for doubles in range(n//2 + 1))


def avoids_marked(n, k, marked):
    return comb(n, k) - comb(n - marked, k)


def word_arrangements(a, b, c):
    return factorial(a+b+c) // (factorial(a)*factorial(b)*factorial(c))


def fixed_seat_choices(n, chosen, seats):
    # Independent ordered selection of the labeled seats before choosing
    # the remaining, unordered committee members.
    return perm(n, seats) * comb(n-seats, chosen-seats)


def repeat_choices(types, size):
    if types == 0:
        return int(size == 0)
    return comb(types+size-1, size)


def record(slug, title, contract, routine, parameters, examples, oracle, reference):
    result = release.record(
        'composite-' + slug, 'code_generation', title, contract, 'advanced', [], [
            release.case(
                label, dict(zip(parameters, map(str, inputs), strict=True)),
                f"print({routine}({', '.join(map(str, inputs))}));\n",
                release.out(oracle(*inputs)),
            )
            for label, *inputs in examples
        ], reference,
    )
    result['provenance'] = {
        'kind': 'original_generated', 'oracle': 'combinatorics_corpus:v1',
        'source_references': [
            {'url': release.SOURCE + path, 'git_blob_sha': git_sha}
            for path, git_sha in PINNED_SOURCES.items()
        ],
    }
    return result


def generate():
    return [
        record('domino-strip', 'Count monomer–domino tilings of a strip',
               'Count ordered tilings of a 1×n strip using 1×1 squares and 1×2 dominoes. '
               'Assume 0 <= n <= 200. The empty strip has one tiling. Return an exact BigInt.',
               'strip_tilings', ('length',),
               [('empty',0),('square',1),('domino_or_squares',2),('seven',7),
                ('far_beyond_i64',100),('maximum',200)], plain_tiles,
               '''pure funcra strip_tilings(n: integer) -> bigint {
    return bigint_fibonacci(n+1);
}'''),
        record('marked-selection', 'Count unordered selections that include a marked item',
               'Choose k distinct items from n; exactly marked of the n items carry a mark. '
               'Count selections including at least one marked item. '
               'Assume 0 <= k,marked <= n and n <= 2^63-1; supplied cases keep k <= 200. '
               'An empty selection never includes a marked item.',
               'marked_selection', ('items','selected','marked'),
               [('empty',0,0,0),('none_marked',12,3,0),('nothing_chosen',12,0,9),
                ('ordinary',10,3,2),('forced_mark',12,9,9),
                ('all_marked',20,2,20),('wide_subtraction',MAX,4,3)], avoids_marked,
               '''pure funcra marked_selection(n: integer, k: integer, marked: integer) -> bigint {
    if k > n - marked { return bigint_binomial(n,k); }
    return bigint_binomial(n,k) - bigint_binomial(n-marked,k);
}'''),
        record('multiset-words', 'Arrange a word with three repeated symbols',
               'Count distinct strings containing exactly a copies of A, b of B, and c of C. '
               'Counts are nonnegative and sum to at most 200. Repeated copies of a symbol '
               'are indistinguishable; the empty word is one arrangement.',
               'multiset_words', ('a','b','c'),
               [('empty',0,0,0),('single_symbol',9,0,0),('all_distinct',1,1,1),
                ('duplicate',2,3,1),('one_absent',0,37,3),
                ('large_balanced',60,60,60)], word_arrangements,
               '''pure funcra multiset_words(a: integer, b: integer, c: integer) -> bigint {
    return bigint_binomial(a+b+c,a) * bigint_binomial(b+c,b);
}'''),
        record('committee-seats', 'Choose a committee and fill labeled seats',
               'Choose k distinct members of n and assign s of them to different labeled seats. '
               'The remaining members are unordered. Assume 0 <= s <= k <= n <= 200. '
               'Zero seats reduce to an ordinary committee.',
               'committee_seats', ('eligible','committee','seats'),
               [('empty',0,0,0),('no_officers',13,5,0),('one_officer',13,5,1),
                ('three_labeled',7,5,3),('everyone_seated',7,5,5),
                ('choose_everyone',13,13,2),('exact_large',170,100,30)],
               fixed_seat_choices,
               '''pure funcra committee_seats(n: integer, k: integer, s: integer) -> bigint {
    return bigint_binomial(n,k) * bigint_permutation(k,s);
}'''),
        record('repeated-types', 'Count unordered allocations with repeatable types',
               'Count size-k multisets drawn from t distinct types with unlimited repeats. '
               'Assume 0 <= t,k <= 100. One empty multiset exists even with no types; '
               'otherwise no available types means zero possibilities.',
               'repeated_types', ('types','size'),
               [('empty_universe',0,0),('no_types',0,4),('one_type',1,97),
                ('empty_selection',12,0),('ordinary',4,3),('large',100,100)], repeat_choices,
               '''pure funcra repeated_types(t: integer, k: integer) -> bigint {
    if t == 0 {
        if k == 0 { return bigint_from_integer(1); }
        return bigint_from_integer(0);
    }
    return bigint_binomial(t+k-1,k);
}'''),
    ]


def check(path):
    rows = generate()
    reference = release.bytes_for(rows)
    with path.open('rb') as file:
        content = file.read(MAX_CORPUS_BYTES+1)
    if not 0 < len(reference) <= MAX_CORPUS_BYTES or reference != content:
        raise ValueError('combinatorics corpus is not the canonical generated content')
    return rows, release.sha(content)


def verify(rows, archive):
    with tempfile.TemporaryDirectory(prefix='scarp-exact-corpus-') as directory:
        root = Path(directory)
        binary, archive_digest = module_corpus.prepare_compiler(archive, root)
        program = root / 'main.srp'
        results = []
        for row in rows:
            for case in row['cases']:
                program.write_bytes(release.program(row, case).encode())
                try:
                    command = (release.VERIFY_ARGS if case['expected']['mode'] == 'verify_diagnostic'
                               else release.RUN_ARGS)
                    child = subprocess.run([str(binary), *command[:-1], str(program)],
                                           cwd=root, stdin=subprocess.DEVNULL,
                                           capture_output=True, timeout=12)
                    if child.returncode < 0:
                        raise ValueError('compiler was terminated by signal')
                    observed = {'exit_code': child.returncode,
                                'stdout': child.stdout.decode('utf-8'),
                                'stderr': child.stderr.decode('utf-8')}
                    outcome = release.match_outcome(case['expected'], observed)
                except (subprocess.TimeoutExpired, UnicodeDecodeError, ValueError) as error:
                    outcome = 'infrastructure_error'
                    observed = {'reason': type(error).__name__}
                results.append({'record':row['id'], 'case':case['id'], 'outcome':outcome,
                                'expected':case['expected'], 'observed':observed})
        return archive_digest, results


def dataset_cli(*, description, data, generate, check):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument('action', choices=('generate', 'check', 'validate', 'replay'))
    parser.add_argument('--input', type=Path, default=data)
    parser.add_argument('--archive', type=Path)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    live = args.action == 'validate'
    replay = args.action == 'replay'
    if live and (args.archive is None or args.report is None):
        parser.error('validate requires both --archive and --report')
    if replay and (args.archive is not None or args.report is None):
        parser.error('replay requires --report and does not accept --archive')
    if not (live or replay) and (args.archive is not None or args.report is not None):
        parser.error('only validate and replay accept --report; only validate accepts --archive')
    if live and (args.report.exists() or args.report.is_symlink()):
        raise FileExistsError(args.report)
    if args.action == 'generate':
        with args.input.open('xb') as file:
            file.write(release.bytes_for(generate()))
    rows, digest = check(args.input)
    if replay:
        report = replay_report(rows, digest, args.report)
        print(release.canonical(report))
        return 0 if report['all_passed'] else 1
    report = inventory(rows, digest, executed=live)
    if live:
        archive_digest, results = verify(rows, args.archive)
        counts = dict(Counter(item['outcome'] for item in results))
        report.update(archive_sha256=archive_digest, outcomes=counts,
                      all_passed=counts == {'pass':report['cases']})
        with args.report.open('x', encoding='utf-8', newline='\n') as file:
            file.write(release.canonical({**report, 'results':results})+'\n')
    print(release.canonical(report))
    return 0 if report.get('all_passed', True) else 1


def main():
    return dataset_cli(description=__doc__, data=DATA, generate=generate, check=check)


if __name__ == '__main__':
    raise SystemExit(main())
