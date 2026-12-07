"""Ordered configuration overlays with explicit removal and defaults."""

from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets' / 'v008-config-overlay.jsonl'
PINNED_SOURCES = {
    'docs/typed-maps.md': 'ab9976869f39353a49e44176c67bb33bb1c4cb6a',
    'docs/typed-dynamic-lists.md': '18f98d97174dcdc90ae4cae985a805147f8be964',
}
MAX_BYTES = 64 * 1024


def oracle(initial, edits):
    """Read the latest journal entry for each key, including explicit deletions."""
    journal = list(initial)
    labels = []
    for action, key, value in edits:
        latest = next((stored for name, stored in reversed(journal) if key == name), None)
        if action == 'set':
            journal.append((key, value))
            labels.append('set-new' if latest is None else 'set-same' if latest == value else 'set-replaced')
        elif action == 'drop':
            if latest is None:
                labels.append('not-present')
            else:
                journal.append((key, None))
                labels.append('removed')
        elif latest is not None:
            labels.append('kept')
        else:
            journal.append((key, value))
            labels.append('defaulted')
    return sorted((name, value) for name, value in dict(journal).items() if value is not None), labels


def edit_literal(edits):
    if not edits:
        return '[list: <variant Edit>]'
    tags = []
    for action, key, value in edits:
        k, v = release.text(key), release.text(value)
        if action == 'drop':
            tags.append(f'new Edit::Remove({k})')
        else:
            name = 'Set' if action == 'set' else 'Default'
            tags.append(f'new Edit::{name}(({k}, {v}))')
    return '[list: ' + ', '.join(tags) + ']'


def generate():
    fixtures = (
        ('no_overlays', [('mode', 'quick')], []),
        ('empty_persists', [], [('drop', 'mode', ''), ('drop', 'mode', '')]),
        ('set_then_same_then_replace', [], [('set', 'mode', 'fast'), ('set', 'mode', 'fast'), ('set', 'mode', 'slow')]),
        ('empty_value_exists', [('mode', '')], [('default', 'mode', 'safe'), ('set', 'mode', ''), ('drop', 'mode', '')]),
        ('remove_then_default', [('mode', 'slow')], [('drop', 'mode', ''), ('default', 'mode', 'fast'), ('default', 'mode', 'safe')]),
        ('remove_then_set', [('mode', 'slow')], [('drop', 'mode', ''), ('set', 'mode', 'fast')]),
        ('default_absent_does_not_override_later_set', [], [('default', 'mode', 'safe'), ('set', 'mode', 'fast'), ('default', 'mode', 'slow')]),
        ('never_drop_unedited_key', [('region', 'in'), ('mode', 'fast')], [('drop', 'mode', ''), ('drop', 'mode', '')]),
        ('sorted_keys', [('z', '1'), ('a', '2')], [('set', '_', '3'), ('set', 'b', '4'), ('drop', 'z', '')]),
        ('valid_empty_key', [('', 'present')], [('default', '', 'absent'), ('set', '', ''), ('drop', '', ''), ('default', '', 'restored')]),
        ('unicode_exact_keys', [('é', '1'), ('é', '2'), ('नमस्ते', '3')], [('drop', 'é', ''), ('set', 'é', '4'), ('default', '🌱', '🌿')]),
        ('literal_text_not_special', [('mode', 'none')], [('default', 'mode', 'missing'), ('set', 'mode', 'removed')]),
        ('escaped_value_and_key', [('quote"', 'a\nb')], [('set', 'slash\\', 'say "hi"'), ('default', 'quote"', 'unused')]),
        ('repeated_deletion_rebuild', [], [('set', 'a', ''), ('drop', 'a', ''), ('drop', 'a', ''), ('default', 'a', ''), ('set', 'a', 'x'), ('drop', 'a', '')]),
    )
    cases = []
    for label, initial, edits in fixtures:
        visible, labels = oracle(initial, edits)
        initial_text = release.literal_map('string', 'string', initial)
        before = release.literal_map('string', 'string', sorted(initial))
        after = release.literal_map('string', 'string', visible)
        output = release.out(before) + release.out(after)
        output += release.out(release.literal_collection('list', 'string', labels))
        cases.append(release.case('config_overlay_' + label, {'initial': initial, 'edits': edits},
                     f'bind original = {initial_text};\n'
                     f'bind updated = apply_overlay(original, {edit_literal(edits)});\n'
                     'print(original);\nprint(updated[0]);\nprint(updated[1]);\n', output))
    result = release.record(
        'config-overlay-key-state', 'code_generation',
        'Apply ordered configuration edits without confusing empty values with missing keys',
        'Map string keys to string values. An edit explicitly sets, removes, or supplies a '
        'default. Report set-new, set-same, set-replaced, removed, not-present, kept, or '
        'defaulted for each edit in order. An empty key or value is allowed. Print the '
        'unchanged original map, final map, and status list.',
        'intermediate', [], cases, '''
variant Edit { Set(tuple<string, string>), Remove(string), Default(tuple<string, string>) }
pure funcra apply_overlay(original: map<string, string>, edits: list<variant Edit>)
    -> tuple<map<string, string>, list<string>> {
    var current = original;
    var statuses = [list: <string>];
    repeat list_len(edits) as index {
        match on edits[index] {
            case Set(entry) {
                bind key = entry[0];
                bind value = entry[1];
                if not map_contains(current, key) {
                    statuses = list_push(statuses, "set-new");
                    current = map_set(current, key, value);
                } elif map_get_or(current, key, "") == value {
                    statuses = list_push(statuses, "set-same");
                } else {
                    statuses = list_push(statuses, "set-replaced");
                    current = map_set(current, key, value);
                }
            }
            case Remove(key) {
                if map_contains(current, key) {
                    current = map_remove(current, key);
                    statuses = list_push(statuses, "removed");
                } else {
                    statuses = list_push(statuses, "not-present");
                }
            }
            case Default(entry) {
                bind key = entry[0];
                if map_contains(current, key) {
                    statuses = list_push(statuses, "kept");
                } else {
                    current = map_set(current, key, entry[1]);
                    statuses = list_push(statuses, "defaulted");
                }
            }
        }
    }
    return (current, statuses);
}''')
    result['provenance'] = {
        'kind': 'original_generated',
        'oracle': 'config_overlay_corpus:v1',
        'source_references': [{'url': release.SOURCE + path, 'git_blob_sha': digest}
                              for path, digest in PINNED_SOURCES.items()],
    }
    return [result]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES + 1)
    if not 0 < len(expected) <= MAX_BYTES or actual != expected:
        raise ValueError('configuration overlay corpus is not canonical')
    return rows, release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__, data=DATA, generate=generate, check=check))
