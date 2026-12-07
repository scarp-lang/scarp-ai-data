"""Canonical map projection and lookup evaluation candidates for Scarp alpha.1."""

from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets/v008-map-projection.jsonl'
MAX_BYTES = 64 * 1024
SOURCES = {
    'docs/typed-maps.md': 'ab9976869f39353a49e44176c67bb33bb1c4cb6a',
    'tests/source_map_operations.rs': '97cf2d19aeb79e5b5164ec3a9ac497c5ddc5a958',
    'tests/source_typed_maps.rs': 'a236d983d107770122227ed86787723374f3a057',
}


def project(entries, key):
    ordered = sorted(entries, key=lambda pair: key(pair[0]))
    return release.out(len(ordered)) + ''.join(release.out(k, v) for k, v in ordered)


def snapshot(entries, key, value, remove):
    original = dict(entries)
    revised = {**original, key: value}
    revised.pop(remove, None)
    by_key = lambda item: item
    return project(original.items(), by_key) + project(revised.items(), by_key)


def fallback_trace(entries, key, fallback):
    present = key in entries
    result = entries[key] if present else fallback
    eager = release.out('fallback', fallback) + release.out('eager', result)
    lazy = ('' if present else release.out('fallback', fallback)) + release.out('lazy', result)
    return eager + lazy


def literal(key_type, value_type, entries):
    return release.literal_map(key_type, value_type, entries)


def make_row(slug, title, instructions, reference, cases):
    row = release.record('map-projection-' + slug, 'code_generation', title, instructions,
                         'intermediate', [], cases, reference)
    row['provenance'] = {
        'kind': 'original_generated',
        'oracle': 'map_projection_corpus:v1',
        'source_references': [{'url': release.SOURCE + path, 'git_blob_sha': sha}
                              for path, sha in SOURCES.items()],
    }
    return row


def text_cases():
    examples = [
        ('map_text_empty', []),
        ('map_text_insertion_scrambled', [('zinc', 38), ('amber', 4), ('moss', -11)]),
        ('map_text_distinct_prefix', [('aba', 2), ('', -2), ('ab', 1), ('a', 0)]),
        ('map_text_unicode_order', [('🛰', 12), ('é', 7), ('A', -5), ('ब', 19), ('e', 0)]),
        ('map_text_no_normalization', [('é', 15), ('e\u0301', 16), ('E', -6), ('e', 2)]),
        ('map_text_matching_values', [('Zulu', 5), ('Alpha', 5), ('alpha', 5)]),
        ('map_text_non_ascii_prefixes', [('éx', 9), ('éa', 3), ('é', 2), ('ê', 1)]),
    ]
    return [
        release.case(name, {'entries': pairs}, f'show_text({literal("string", "integer", pairs)});\n',
                     project(pairs, lambda key: key.encode('utf-8')))
        for name, pairs in examples
    ]


def boolean_cases():
    examples = [
        ('map_boolean_empty', []),
        ('map_boolean_true_only', [(True, 17)]),
        ('map_boolean_false_only', [(False, -6)]),
        ('map_boolean_reverse_input', [(True, 991), (False, -5)]),
        ('map_boolean_match_input_order', [(False, 30), (True, 7)]),
        ('map_boolean_equal_values', [(True, 0), (False, 0)]),
    ]
    return [
        release.case(name, {'entries': pairs}, f'show_boolean({literal("boolean", "integer", pairs)});\n',
                     project(pairs, int))
        for name, pairs in examples
    ]


def snapshot_cases():
    examples = [
        ('map_snapshot_change_existing', [(7, 9), (-4, 8), (2, 1)], -4, 17, 7),
        ('map_snapshot_insert_then_remove_same', [(3, 90)], -5, 21, -5),
        ('map_snapshot_remove_missing', [(5, 0), (-2, 2)], 12, 7, 9),
        ('map_snapshot_unchanged_old_empty', [], -3, 10, 2),
        ('map_snapshot_remove_last', [(3, 100)], 3, -1, 3),
        ('map_snapshot_numeric_not_text', [(10, 99), (-1, -99), (2, 66)], 0, 7, -1),
        ('map_snapshot_two_identical_values', [(5, 10), (1, 10)], 5, 11, 1),
    ]
    return [
        release.case(name, {'entries': pairs, 'key': key, 'value': value, 'remove': remove},
                     f'show_snapshots({literal("integer", "integer", pairs)}, {key}, {value}, {remove});\n',
                     snapshot(pairs, key, value, remove))
        for name, pairs, key, value, remove in examples
    ]


def fallback_cases():
    examples = [
        ('map_fallback_found_value', [('dock', 14), ('gate', 0)], 'dock', -1),
        ('map_fallback_found_zero', [('dock', 14), ('gate', 0)], 'gate', 7),
        ('map_fallback_found_negative', [('dock', -7)], 'dock', 10),
        ('map_fallback_missing', [('dock', -7)], 'yard', 23),
        ('map_fallback_empty', [], 'dock', 8),
        ('map_fallback_found_equals_fallback', [('dock', 11)], 'dock', 11),
        ('map_fallback_empty_key_is_present', [('', -19)], '', -1),
    ]
    return [
        release.case(name, {'entries': pairs, 'key': key, 'fallback': fallback},
                     f'compare_lookup({literal("string", "integer", pairs)}, {release.text(key)}, {fallback});\n',
                     fallback_trace(dict(pairs), key, fallback))
        for name, pairs, key, fallback in examples
    ]


def generate():
    return [
        make_row('utf8-key-value-alignment', 'Print canonical string keys and their matching values',
                 'Print the map size followed by a key and its matching value on each line. '
                 'Sort keys by UTF-8 bytes, not insertion order, case folding or Unicode normalization.',
                 '''
funcra show_text(items: map<string,integer>) -> unit {
    bind keys = map_keys(items);
    bind values = map_values(items);
    print(map_len(items));
    repeat map_len(items) as i { print(keys[i], values[i]); }
}''', text_cases()),
        make_row('boolean-key-value-alignment', 'Project false-before-true without losing matching values',
                 'Print the map size and each pair in canonical false-before-true order. '
                 'Do not invent absent entries or drop entries with a zero value.',
                 '''
funcra show_boolean(items: map<boolean,integer>) -> unit {
    bind keys = map_keys(items);
    bind values = map_values(items);
    print(map_len(items));
    repeat map_len(items) as i { print(keys[i], values[i]); }
}''', boolean_cases()),
        make_row('saved-projection-snapshots', 'Preserve paired projections captured before map changes',
                 'Capture keys and values before updating and removing entries. Print the '
                 'saved original projections, then print fresh projections from the revised map. '
                 'Use signed numeric key order, not text order.',
                 '''
funcra show_snapshots(items: map<integer,integer>, key: integer, value: integer, removed: integer) -> unit {
    var working = items;
    bind old_keys = map_keys(working);
    bind old_values = map_values(working);
    bind old_count = map_len(working);
    working = map_set(working, key, value);
    working = map_remove(working, removed);
    bind keys = map_keys(working);
    bind values = map_values(working);
    print(old_count);
    repeat old_count as i { print(old_keys[i], old_values[i]); }
    print(map_len(working));
    repeat map_len(working) as i { print(keys[i], values[i]); }
}''', snapshot_cases()),
        make_row('lookup-fallback-evaluation', 'Distinguish eager lookup arguments from a lazy fallback',
                 'Report the side effect from the eager fallback even if a key is present, '
                 'then demonstrate lazy control flow that runs its fallback only for an absent key. '
                 'A present zero value, empty key, or value equal to the fallback is still present.',
                 '''
funcra note_fallback(value: integer) -> integer {
    print("fallback", value);
    return value;
}
funcra compare_lookup(items: map<string,integer>, key: string, fallback: integer) -> unit {
    bind eager = map_get_or(items, key, note_fallback(fallback));
    print("eager", eager);
    if map_contains(items, key) { print("lazy", map_get_or(items, key, 0)); }
    else { print("lazy", note_fallback(fallback)); }
}''', fallback_cases()),
    ]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES + 1)
    if not 0 < len(expected) <= MAX_BYTES or actual != expected:
        raise ValueError('map projection corpus is not the canonical generated content')
    return rows, release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__, data=DATA, generate=generate, check=check))
