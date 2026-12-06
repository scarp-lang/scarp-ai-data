"""Published alpha.1 lexical repair tasks, including a version boundary."""
from combinatorics_corpus import dataset_cli
import release_corpus as release


DATA = release.ROOT / 'datasets' / 'v008-lexical-compatibility.jsonl'
MAX_BYTES = 48 * 1024
SOURCES = {
    'docs/language.md': 'e7dba583c8a53845059b585c296da0e674e0fbb2',
    'tests/front_end.rs': '5093a32d5a59318445f6aef49d97d18209b86550',
    'src/lexer.rs': '9e54414d09c49b7bb22fdb40a30ad08d9bef300b',
}


def source_case(name, source, expected):
    return {'id': name, 'source': source, 'expected': expected}


def repair(name, title, contract, cases):
    row = release.record('lexical-'+name, 'diagnostic_repair', title, contract,
                         'intermediate', [], cases)
    row['provenance'] = {
        'kind': 'original_generated', 'oracle': 'lexical_compatibility_corpus:v1',
        'source_references': [{'url': release.SOURCE+path, 'git_blob_sha': sha}
                              for path, sha in SOURCES.items()],
    }
    return row


def failure_at(code, start, end, column, end_column):
    return {
        **release.failure(code),
        'locations': {
            'primary': {'span': [start, end], 'start': {'line': 1,'column': column},
                        'end': {'line': 1,'column': end_column}},
            'related': [],
        },
    }


def generate():
    ok = release.success
    return [
        repair('bom-placement', 'Move or remove a misplaced UTF-8 BOM',
               'A single leading BOM is allowed; it is not whitespace between tokens. '
               'Repair source while keeping its output unchanged.',
               [
                   source_case('misplaced', 'bind\ufeff x=7; print(x);', failure_at('E0001',4,7,5,6)),
                   source_case('double', '\ufeff\ufeffprint(7);', failure_at('E0001',3,6,2,3)),
                   source_case('at_file_start', '\ufeffbind x=7; print(x);', ok('7\n')),
                   source_case('removed', 'bind x=7; print(x);', ok('7\n')),
               ]),
        repair('comment-line-end', 'Restore code swallowed by a line comment',
               'A line comment ends at CR, LF or EOF. Move the closing brace to the '
               'next physical line rather than leaving it inside the comment.',
               [
                   source_case('swallowed_brace', 'if true { print(7); // }', failure_at('E0004',24,24,25,25)),
                   source_case('bare_cr', 'if true { print(7); // }\r}\rprint(8);', ok('7\n8\n')),
                   source_case('lf', 'if true { print(7); // }\n}\nprint(8);', ok('7\n8\n')),
                   source_case('crlf', 'if true { print(7); // }\r\n}\r\nprint(8);', ok('7\n8\n')),
               ]),
        repair('literal-slashes', 'Escape a backslash without changing its content',
               'Print the backslash, letter q and two forward slashes. Comment markers '
               'inside a quoted string are literal, but an unsupported escape is not.',
               [
                   source_case('unsupported_escape', r'print("x\q//y");', failure_at('E0003',8,10,9,11)),
                   source_case('escape_backslash', r'print("x\\q//y");', ok('x\\q//y\n')),
                   source_case('marker_text', 'print("/* 🌍 */ //");', ok('/* 🌍 */ //\n')),
               ]),
        repair('portable-block-comment', 'Rewrite a multiline comment for alpha.1',
               'Published v0.0.8-alpha.1 does not recognize block comments. Replace '
               'each comment line with // while preserving the surrounding arithmetic. '
               'This is a version-pinned repair, not a claim about later compilers.',
               [
                   source_case('alpha1_block', '/* heading\n description */\nprint(84/2);', failure_at('E0004',0,1,1,2)),
                   source_case('portable_lines', '// heading\n// description\nprint(84/2);', ok('42\n')),
                   source_case('portable_trailing', 'print(84/2); // /* ordinary text */', ok('42\n')),
               ]),
    ]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES+1)
    if not 0 < len(expected) <= MAX_BYTES or actual != expected:
        raise ValueError('lexical compatibility corpus is not the canonical generated content')
    return rows, release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__,data=DATA,generate=generate,check=check))
