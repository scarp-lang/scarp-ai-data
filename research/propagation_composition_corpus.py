"""Concrete Option/Result composition and question-mark diagnostics for alpha.1."""

from combinatorics_corpus import dataset_cli
import release_corpus as release
from release_diagnostics import locate

DATA = release.ROOT / 'datasets/v008-propagation-composition.jsonl'
MAX_BYTES = 64 * 1024
SOURCES = {
    'docs/option-result-propagation.md': '2fefe6a7b9b5afa205921a2a956ab1eac982e285',
    'tests/source_propagation.rs': '871589d1c7be4b6fb9e0cf3d51139c329b8e7b80',
    'docs/option-result.md': '9ec7390e3062bfc29728c37ebc041e829acf3eeb',
}


def option_value(value):
    if value is None:
        return 'new option<integer>::None()'
    return f'new option<integer>::Some({release.text(value)})'


def both_values(first, second):
    if first is None or second is None:
        return release.out('missing')
    return release.out('value', 3 * first - second)


def pipeline_trace(amount, cap):
    if amount < 0:
        return 'intake\nerror negative\n'
    if amount > cap:
        return 'intake\nlimit\nerror oversized\n'
    return f'intake\nlimit\ncommit\nready {cap - amount}\n'


def record(slug, category, title, contract, cases, reference=None):
    row = release.record('propagation-' + slug, category, title, contract,
                         'intermediate', [], cases, reference)
    row['provenance'] = {
        'kind': 'original_generated', 'oracle': 'propagation_composition_corpus:v1',
        'source_references': [{'url': release.SOURCE + path, 'git_blob_sha': sha}
                              for path, sha in SOURCES.items()],
    }
    return row


def option_cases():
    fixtures = [
        ('option_both_present', 8, 3), ('option_left_missing', None, 10),
        ('option_right_missing', 10, None), ('option_both_missing', None, None),
        ('option_present_zero', 0, 0), ('option_signed_values', -7, -12),
        ('option_distinguish_negative_result', 2, 17),
    ]
    return [
        release.case(label, {'first': a, 'second': b},
                     f'show_pair(combine({option_value(a)}, {option_value(b)}));\n',
                     both_values(a, b))
        for label, a, b in fixtures
    ]


def pipeline_cases():
    fixtures = [
        ('result_first_failure', -3, 14), ('result_excludes_second_after_first_failure', -1, -4),
        ('result_second_failure', 15, 14), ('result_exact_boundary', 14, 14),
        ('result_zero_input', 0, 17), ('result_full_success', 4, 17),
        ('result_negative_cap', 0, -1),
    ]
    return [
        release.case(label, {'amount': amount, 'capacity': cap},
                     f'show_progress(prepare({amount}, {cap}));\n', pipeline_trace(amount, cap))
        for label, amount, cap in fixtures
    ]


def payload_cases():
    fixtures = [
        ('typed_error_unicode_note', True, 0, 7, 'बंद'),
        ('typed_error_emoji_note', True, 12, -4, '🧭'),
        ('typed_error_empty_note', True, -1, 0, ''),
        ('typed_error_zero_code', True, 9, 0, 'confirmé'),
        ('typed_result_true', False, 15, 1, 'unused'),
        ('typed_result_zero', False, 0, 1, 'unused'),
        ('typed_result_negative', False, -2, 9, 'unused'),
    ]
    cases = []
    for label, fails, amount, code, note in fixtures:
        args = {'failure': fails, 'amount': amount, 'code': code, 'note': note}
        if fails:
            operand = f'::Err(new Failure {{ code: {code}, note: {release.text(note)} }})'
            expected = release.out('error', code, note)
        else:
            operand = f'::Ok({amount})'
            expected = release.out('accepted', amount > 0)
        harness = 'show_result(was_positive(new result<integer, record Failure>' + operand + '));\n'
        cases.append(release.case(label, args, harness, expected))
    return cases


def diagnostic_cases():
    fixtures = [
        ('question_after_multibyte_argument',
         'pure funcra relay() -> option<integer> {\n'
         '    bind value = new result<integer,string>::Err("बंद🌍")«p:?»;\n'
         '    return new option<integer>::Some(value);\n}\n',
         'pure funcra relay() -> option<integer> {\n'
         '    bind value = new option<integer>::None()?;\n'
         '    return new option<integer>::Some(value);\n}\n'
         'print(relay());\n', 'new option<integer>::None()\n'),
        ('question_after_crlf_combining_comment',
         '// cafe\u0301 🧪\r\n'
         'pure funcra relay() -> result<integer,string> {\r\n'
         '    bind value = new option<integer>::Some(6)«p:?»;\r\n'
         '    return new result<integer,string>::Ok(value);\r\n}\r\n',
         '// cafe\u0301 🧪\r\n'
         'pure funcra relay() -> result<integer,string> {\r\n'
         '    bind value = new result<integer,string>::Ok(6)?;\r\n'
         '    return new result<integer,string>::Ok(value);\r\n}\r\n'
         'print(relay());\r\n', 'new result<integer, string>::Ok(6)\n'),
        ('question_mark_cannot_change_error_type',
         'pure funcra relay() -> result<integer,boolean> {\n'
         '    bind value = new result<integer,string>::Err("警告")«p:?»;\n'
         '    return new result<integer,boolean>::Ok(value);\n}\n',
         'pure funcra relay() -> result<integer,string> {\n'
         '    bind value = new result<integer,string>::Err("警告")?;\n'
         '    return new result<integer,string>::Ok(value);\n}\n'
         'print(relay());\n', 'new result<integer, string>::Err("警告")\n'),
    ]
    result = []
    for name, marked, fixed, stdout in fixtures:
        broken, positions = locate(marked.replace("funcra relay", "funcra «r:relay»", 1))
        result.extend((
            {'id': name + '_broken', 'source': broken,
             'expected': {**release.failure('E0021'), 'locations': positions}},
            {'id': name + '_fixed', 'source': fixed, 'expected': release.success(stdout)},
        ))
    return result


def generate():
    return [
        record('option-two-inputs', 'code_generation', 'Combine two present option payloads without guessing',
               'Return an absent result if either input is absent, including when the other input '
               'is zero. Otherwise return three times the first input minus the second.',
               option_cases(), '''
pure funcra combine(input: option<integer>, other: option<integer>) -> option<integer> {
    bind first: integer = input?;
    bind second: integer = other?;
    return new option<integer>::Some(3 * first - second);
}
funcra show_pair(result_value: option<integer>) -> unit {
    match on result_value {
        case Some(value) { print("value", value); }
        case None { print("missing"); }
    }
}'''),
        record('result-first-failure', 'code_generation', 'Stop a submitting pipeline at the first failed stage',
               'Always run intake, then check capacity only for nonnegative inputs. Commit only '
               'on success. Trace executed stages in order and preserve the first error.',
               pipeline_cases(), '''
funcra intake(amount: integer) -> result<integer,string> {
    print("intake");
    if amount < 0 { return new result<integer,string>::Err("negative"); }
    return new result<integer,string>::Ok(amount);
}
funcra enforce(amount: integer, cap: integer) -> result<integer,string> {
    print("limit");
    if amount > cap { return new result<integer,string>::Err("oversized"); }
    return new result<integer,string>::Ok(cap - amount);
}
funcra prepare(amount: integer, cap: integer) -> result<integer,string> {
    bind checked = intake(amount)?;
    bind remaining = enforce(checked, cap)?;
    print("commit");
    return new result<integer,string>::Ok(remaining);
}
funcra show_progress(state: result<integer,string>) -> unit {
    match on state {
        case Err(reason) { print("error", reason); }
        case Ok(remaining) { print("ready", remaining); }
    }
}'''),
        record('preserve-nominal-error', 'code_generation', 'Change the success type without changing a structured error',
               'Convert a successful integer to the Boolean answer to “is it positive?”. Forward '
               'the unchanged record error, including zero and signed codes and arbitrary notes.',
               payload_cases(), '''
record Failure { code: integer, note: string }
pure funcra was_positive(input: result<integer,record Failure>) -> result<boolean,record Failure> {
    bind amount = input?;
    return new result<boolean,record Failure>::Ok(amount > 0);
}
funcra show_result(value: result<boolean,record Failure>) -> unit {
    match on value {
        case Ok(flag) { print("accepted", flag); }
        case Err({code: code, note: note}) { print("error", code, note); }
    }
}'''),
        record('question-mark-spans', 'diagnostic_repair', 'Repair propagation family and error-type mismatches',
               'Keep the exact wrapper and concrete error types compatible. The static diagnostic '
               'selects the question mark, including after Unicode content and CRLF lines.',
               diagnostic_cases()),
    ]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES + 1)
    if not 0 < len(expected) <= MAX_BYTES or expected != actual:
        raise ValueError('propagation composition corpus is not the canonical generated content')
    return rows, release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__, data=DATA, generate=generate, check=check))
