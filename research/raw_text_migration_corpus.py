"""Version-pinned literal byte preservation and raw-fence migration cases."""
from combinatorics_corpus import dataset_cli
import release_corpus as release
from release_diagnostics import locate


DATA = release.ROOT / 'datasets/v008-raw-text-migration.jsonl'
MAX_BYTES = 48*1024
SOURCES = {
    'docs/language.md':'e7dba583c8a53845059b585c296da0e674e0fbb2',
    'src/lexer.rs':'9e54414d09c49b7bb22fdb40a30ad08d9bef300b',
    'tests/unicode_string_escapes.rs':'aeaa78bd908fb3bd6961a956a57cad023672f396',
}
PAYLOAD = '{"city":"घोसी","path":"C:\\work"}'
LEGACY_RAW = r'C:\new\work\u{41}'
ESCAPES = {'\\':'\\\\','"':'\\"','\r':'\\r','\n':'\\n','\t':'\\t'}


def ordinary(body):
    # Iteration by Python Unicode scalars yields an independent portable
    # source literal. No Scarp lexer or Python JSON escapes are reused.
    text = []
    for char in body:
        if char in ESCAPES:
            text.append(ESCAPES[char])
        elif ord(char)<32 or 0x7f<=ord(char)<0xa0:
            text.append(f'\\u{{{ord(char):x}}}')
        else:
            text.append(char)
    return '"'+''.join(text)+'"'


def print_text(literal):
    return f'print({literal});\n'


def show(id_,literal,body):
    return {'id':id_,'source':print_text(literal),'expected':release.success(body+'\n')}


def error(id_, template, code):
    source, locations = locate(template)
    return {'id':id_,'source':source,'expected':{**release.failure(code),'locations':locations}}


def task(id_,title,contract,cases):
    row = release.record('raw-text-'+id_,'diagnostic_repair',title,contract,
                         'intermediate',[],cases)
    row['provenance'] = {
        'kind':'original_generated','oracle':'raw_text_migration_corpus:v1',
        'source_references':[{'url':release.SOURCE+path,'git_blob_sha':sha}
                             for path,sha in SOURCES.items()],
    }
    return row


def generate():
    raw_windows = r'C:\new\work\q'
    lines = 'first\r\nsecond \"same\"\rthird\n'
    combining = 'e\u0301|é|भारत|🌍'
    control = '\x00\x08\x0c\x1f\t'
    return [
        task('path-escapes','Preserve a path without interpreting escape sequences',
             'Print the literal backslashes in the path. A raw path with no double quote can use '
             'r"..."; an ordinary string must escape each literal backslash.',[
                 error('invalid_unescaped_path',r'print("C:\new«p:\w»ork\q");','E0003'),
                 show('double_backslashes',ordinary(raw_windows),raw_windows),
                 show('legacy_raw_spelling',f'r"{raw_windows}"',raw_windows),
                 show('raw_unicode_escape_text',f'r"{LEGACY_RAW}"',LEGACY_RAW),
             ]),
        task('mixed-line-endings','Choose a string form for exact mixed line endings',
             'Preserve CRLF, lone CR and LF. The two source spellings must produce exactly '
             'the same bytes, including the script print call’s final LF.',[
                 show('escaped_lines',ordinary(lines),lines),
                 show('triple_lines','"""'+lines+'"""',lines),
                 error('raw_single_line_cannot_span_crlf','print(«p:r"first»\r\nsecond");','E0002'),
                 show('literal_comment_markers',ordinary('/* not syntax */ // ; { }'),'/* not syntax */ // ; { }'),
             ]),
        task('upgrade-boundary','Rewrite a fenced raw literal for published alpha.1',
             'The published alpha.1 lexer rejects the first hash of an r#" opener. '
             'Replace it with an ordinary escaped string that preserves all content. '
             'The same fenced input may be accepted by a separately identified development compiler.',[
                 error('fenced_before_upgrade','// 🧪 café\r\nprint(r«p:#»"'+PAYLOAD+'"#);','E0001'),
                 show('escaped_payload',ordinary(PAYLOAD),PAYLOAD),
                 show('quoted_hash_text',ordinary('one "# two "## three'),'one "# two "## three'),
             ]),
        task('byte-equivalence','Keep Unicode composition and control bytes exact',
             'Equivalent scalar spellings preserve character order, composed vs. decomposed forms, '
             'and control bytes. The output is a byte sequence, not a visual comparison.',[
                 show('literal_unicode',ordinary(combining),combining),
                 show('scalar_spellings',r'"e\u{301}|\u{e9}|\u{092d}\u{093e}\u{0930}\u{0924}|\u{1f30d}"',combining),
                 show('control_bytes',ordinary(control),control),
                 show('empty',ordinary(''),''),
             ]),
    ]


def check(path):
    rows=generate()
    expected=release.bytes_for(rows)
    with path.open('rb') as stream:
        actual=stream.read(MAX_BYTES+1)
    if not 0<len(expected)<=MAX_BYTES or actual!=expected:
        raise ValueError('raw text migration corpus is not the canonical generated content')
    return rows,release.sha(actual)


if __name__=='__main__':
    raise SystemExit(dataset_cli(description=__doc__,data=DATA,generate=generate,check=check))
