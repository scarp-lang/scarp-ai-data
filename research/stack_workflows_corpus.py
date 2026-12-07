"""Delimiters and undo history using immutable stacks in released Scarp."""

from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets' / 'v008-stack-workflows.jsonl'
MAX_BYTES = 64 * 1024
PINNED_SOURCES = {
    'docs/typed-dynamic-lists.md': '18f98d97174dcdc90ae4cae985a805147f8be964',
    'docs/tuples.md': '4d1bc4041af80cc3f83e9b5e2bc2edecb5886746',
}
CLOSE = {'(': ')', '[': ']', '{': '}'}


def brackets_oracle(tokens):
    """Recursive grammar recognizer, independent of iterative stack removal."""
    def body(index, expected):
        while index < len(tokens):
            token = tokens[index]
            if token in CLOSE:
                index, error = body(index + 1, CLOSE[token])
                if error:
                    return index, error
                continue
            if token in CLOSE.values():
                if expected is None:
                    return index, ('unexpected', index, 'none')
                if token != expected:
                    return index, ('mismatch', index, expected)
                return index + 1, None
            index += 1
        if expected is not None:
            return index, ('unclosed', index, expected)
        return index, None

    return body(0, None)[1] or ('ok', -1, 'none')


def undo_oracle(initial, commands):
    """Keep an edit log and reconstruct each state instead of storing snapshots."""
    def replay(edits):
        result = list(initial)
        for operation, value in edits:
            if operation == 0:
                result.append(value)
            else:
                result.pop()
        return result

    chosen = []
    missing_pop = missing_undo = 0
    for operation, value in commands:
        if operation == 0:
            chosen.append((operation, value))
        elif operation == 1:
            if replay(chosen):
                chosen.append((operation, value))
            else:
                missing_pop += 1
        elif chosen:
            chosen.pop()
        else:
            missing_undo += 1
    return replay(chosen), missing_pop, missing_undo


def commands_text(commands):
    if not commands:
        return '[list: <tuple<integer, integer>>]'
    return '[list: ' + ', '.join(f'({code}, {value})' for code, value in commands) + ']'


def row(slug, title, description, cases, reference):
    result = release.record('stack-workflows-' + slug, 'code_generation', title,
                            description, 'intermediate', [], cases, reference)
    result['provenance'] = {
        'kind': 'original_generated',
        'oracle': 'stack_workflows_corpus:v1',
        'source_references': [{'url': release.SOURCE + path, 'git_blob_sha': digest}
                              for path, digest in PINNED_SOURCES.items()],
    }
    return result


def delimiter_cases():
    fixtures = (
        ('empty', []),
        ('text_only', ['नमस्ते', '🌿', '()']),
        ('strict_pairs', ['(', '[', 'text', ']', '{', '}', ')']),
        ('adjacent_pairs', ['(', ')', '[', ']', '{', '}']),
        ('wrong_first_closer', [']', '[']),
        ('early_non_ascii_leader', ['नमस्ते', '}']),
        ('crossing', ['(', '[', ')', ']']),
        ('deep_wrong_type', ['{', '[', '(', 'a', ']', ')', '}', ']']),
        ('one_unclosed', ['(', '[', ']']),
        ('several_unclosed', ['(', '{', '[', 'payload']),
        ('extra_after_closed', ['(', ')', ')']),
        ('text_after_unclosed', ['[', 'ordinary', 'text']),
        ('ignore_empty_tokens', ['', '(', '', ')', '']),
    )
    return [
        release.case('stack_delimiter_' + label, {'tokens': tokens},
                     f'print(delimiters({release.literal_collection("list", "string", tokens)}));\n',
                     release.out('(' + ', '.join(map(release.text, brackets_oracle(tokens))) + ')'))
        for label, tokens in fixtures
    ]


def undo_cases():
    lo, hi = -(2**63), 2**63-1
    fixtures = (
        ('no_operations', [7], []),
        ('empty_undo', [], [(2, 4)]),
        ('empty_pop', [], [(1, hi)]),
        ('push_then_rewind', [], [(0, 8), (2, 0)]),
        ('rewind_pop_of_saved', [2, 3], [(1, lo), (2, hi)]),
        ('multiple_rewinds', [], [(0, 1), (0, 2), (1, 0), (2, 0), (2, 0)]),
        ('failure_does_not_record', [], [(0, 5), (1, 0), (1, 99), (2, 0)]),
        ('no_history_past_initial', [9, 8], [(2, 0), (1, 0), (2, 0), (2, 1)]),
        ('signed_survive', [lo], [(0, hi), (1, 0), (2, 0)]),
        ('duplicate_entries', [3, 3], [(0, 3), (1, 0), (2, 0)]),
        ('new_branch_after_undo', [4], [(0, 5), (2, 0), (0, 6), (2, 0)]),
    )
    records = []
    for label, initial, commands in fixtures:
        saved = release.literal_collection('list', 'integer', initial)
        final, missed_pop, missed_undo = undo_oracle(initial, commands)
        final_text = release.literal_collection('list', 'integer', final)
        records.append(release.case('stack_undo_' + label, {'initial': initial, 'commands': commands},
            f'bind original = {saved};\n'
            f'bind result = undo_history(original, {commands_text(commands)});\n'
            'print(original);\nprint(result[0]);\nprint(result[1], result[2]);\n',
            release.out(saved) + release.out(final_text) + release.out(missed_pop, missed_undo)))
    return records


def generate():
    return [
        row('delimiters', 'Find the first delimiter mismatch in a token sequence',
            'Treat exact tokens (, [, { and their closers as delimiters; ignore every other '
            'token, counting its position. Return (status, zero-based index, expected closer). '
            'An unexpected closer has no expectation; a mismatch reports the immediately '
            'expected closer; unclosed reports input length and the innermost expected closer. '
            'Success returns (ok, -1, none).', delimiter_cases(), '''
pure funcra delimiters(tokens: list<string>) -> tuple<string, integer, string> {
    var stack = [list: <string>];
    repeat list_len(tokens) as i {
        bind token = tokens[i];
        if token == "(" { stack = list_push(stack, ")"); }
        elif token == "[" { stack = list_push(stack, "]"); }
        elif token == "{" { stack = list_push(stack, "}"); }
        elif token == ")" or token == "]" or token == "}" {
            bind height = list_len(stack);
            if height == 0 { return ("unexpected", i, "none"); }
            bind last = height - 1;
            bind wanted = stack[last];
            if token != wanted { return ("mismatch", i, wanted); }
            stack = list_remove(stack, last);
        }
    }
    bind height = list_len(stack);
    if height > 0 { return ("unclosed", list_len(tokens), stack[height - 1]); }
    return ("ok", -1, "none");
}'''),
        row('undo-history', 'Undo successful stack edits while retaining the initial value',
            'For (opcode, payload) commands, 0 appends the payload, 1 removes the top and '
            '2 reverses the latest still-active successful append or removal. Bad pops and '
            'undos are counted and do not change history. Print the original list, final '
            'list, and missed pop/undo counts. Only append uses payload.', undo_cases(), '''
pure funcra undo_history(
    original: list<integer>, commands: list<tuple<integer, integer>>
) -> tuple<list<integer>, integer, integer> {
    var current = original;
    var history = [list: <list<integer>>];
    var misses_pop = 0;
    var misses_undo = 0;
    repeat list_len(commands) as i {
        bind action = commands[i];
        if action[0] == 0 {
            history = list_push(history, current);
            current = list_push(current, action[1]);
        } elif action[0] == 1 {
            if list_len(current) == 0 { misses_pop += 1; }
            else {
                history = list_push(history, current);
                current = list_remove(current, list_len(current) - 1);
            }
        } else {
            bind depth = list_len(history);
            if depth == 0 { misses_undo += 1; }
            else {
                current = history[depth - 1];
                history = list_remove(history, depth - 1);
            }
        }
    }
    return (current, misses_pop, misses_undo);
}'''),
    ]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES + 1)
    if not 0 < len(expected) <= MAX_BYTES or actual != expected:
        raise ValueError('stack workflows corpus is not canonical')
    return rows, release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__, data=DATA, generate=generate, check=check))
