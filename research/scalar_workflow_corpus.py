"""Unicode scalar, UTF-8, and explicit numeric text workflows on alpha.1."""

from combinatorics_corpus import dataset_cli
from raw_text_migration_corpus import ordinary
import release_corpus as release

DATA = release.ROOT / 'datasets/v008-scalar-workflows.jsonl'
MAX_BYTES = 64 * 1024
# Unicode White_Space, not Python's extra C0 separator classifications.
WHITE_SPACE = (
    '\t\n\v\f\r \u0085\u00a0\u1680'
    '\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a'
    '\u2028\u2029\u202f\u205f\u3000'
)
SOURCES = {
    'docs/scalar-text.md': '999ed2ceddff0a06ba3ee2915a10910f0b8028a4',
    'docs/text-foundations.md': '74c1b90b0b1cfdba578ed622879393d227b912a5',
}


def trimmed(text):
    return text.strip(WHITE_SPACE)


def scalar_table(text):
    offset = 0
    rows = [release.out(len(text),len(text.encode('utf-8')))]
    for scalar_index, char in enumerate(text):
        rows.append(release.out(scalar_index,offset,ord(char)))
        offset += len(char.encode('utf-8'))
    return ''.join(rows)


def trimmed_metrics(text):
    value = trimmed(text)
    return release.out(len(value),len(value.encode('utf-8'))) + release.out(value)


def optional_counter(text, fallback):
    value = trimmed(text)
    return release.out(fallback if not value else int(value, 10))


def float_roundtrip(text):
    # These fixtures are finite binary64 values with intentionally chosen
    # compact decimal output: no comparison of alternative exponent formats.
    return release.out(repr(float(text)))


def make_row(slug, title, contract, reference, cases, params, function, oracle):
    corpus = []
    for label,*args in cases:
        spelling = ', '.join(ordinary(arg) if isinstance(arg,str) else release.text(arg) for arg in args)
        corpus.append(release.case(label,dict(zip(params,args,strict=True)),
                                   f'{function}({spelling});\n',oracle(*args)))
    result = release.record('scalar-workflows-'+slug,'code_generation',title,contract,
                            'advanced',[],corpus,reference)
    result['provenance'] = {
        'kind':'original_generated','oracle':'scalar_workflow_corpus:v1',
        'source_references':[{'url':release.SOURCE+path,'git_blob_sha':sha} for path,sha in SOURCES.items()],
    }
    return result


def generate():
    return [
        make_row('byte-offset-table','Derive file-relative UTF-8 byte offsets from Unicode scalar indexing',
                 'Print scalar and byte counts followed by index, UTF-8 byte offset and code '
                 'point for each scalar. Do not treat compound emoji or combining sequences as one character.', '''
pure funcra scalar_bytes(codepoint: integer) -> integer {
    if codepoint < 128 { return 1; }
    if codepoint < 2048 { return 2; }
    if codepoint < 65536 { return 3; }
    return 4;
}
funcra show_offsets(text: string) -> unit {
    var offset = 0;
    print(text_len(text), text_bytes(text));
    repeat text_len(text) as i {
        bind codepoint = text_codepoint(text, i);
        print(i, offset, codepoint);
        offset += scalar_bytes(codepoint);
    }
}''', (
            ('scalar_offsets_empty',''), ('scalar_offsets_mixed_widths','aéक🧪z'),
            ('scalar_offsets_combining_not_precomposed','e\u0301é'),
            ('scalar_offsets_zwj_is_its_own_scalar','👩‍🔬'),
            ('scalar_offsets_utf8_width_boundaries','\u007f\u0080\u07ff\u0800\uffff\U00010000'),
            ('scalar_offsets_crlf_and_nul','A\r\n\0é'),
        ), ('text',), 'show_offsets', scalar_table),
        make_row('trim-then-report','Trim only Unicode White_Space and preserve interior contents',
                 'Print the remaining scalar and byte lengths, then the exact trimmed string. '
                 'Do not trim zero-width space or BOM and do not collapse interior whitespace.', '''
funcra show_trim(text: string) -> unit {
    bind selected = text_trim(text);
    print(text_len(selected), text_bytes(selected));
    print(selected);
}''', (
            ('scalar_trim_ideographic_and_em','\u3000Scarp\u2003'),
            ('scalar_trim_nonbreaking_space','\u00a0مرحبا\u202f'),
            ('scalar_trim_internal_spaces','\t left\u2003right \r\n'),
            ('scalar_trim_all_whitespace','\u00a0\u205f\u3000'),
            ('scalar_trim_bom_retained','\u2003\ufeffX\ufeff \t'),
            ('scalar_trim_zero_width_space_retained','\t\u200b\u200b\n'),
            ('scalar_trim_unit_separator_retained',' \u001fX\u001f '),
        ), ('text',), 'show_trim', trimmed_metrics),
        make_row('optional-counter','Trim decimal counters and distinguish absent text from integer zero',
                 'Use the supplied default only if trimming leaves no text. '
                 'Otherwise parse exact signed decimal text and print canonical decimal.', '''
funcra show_counter(text: string, fallback: integer) -> unit {
    bind selected = text_trim(text);
    if text_len(selected) == 0 { print(integer_to_text(fallback)); return; }
    print(integer_to_text(text_to_integer(selected)));
}''', (
            ('scalar_counter_absent_unicode','\u2003\u3000',-42),
            ('scalar_counter_positive_zero','\u202f+00000\n',17),
            ('scalar_counter_negative_zero','-0000',17),
            ('scalar_counter_exact_min','\u00a0-9223372036854775808',-17),
            ('scalar_counter_exact_max','+9223372036854775807  ',0),
            ('scalar_counter_plain_digits_with_padding','  +00001234\t',-19),
        ), ('text','fallback'), 'show_counter', optional_counter),
        make_row('binary64-canonical-text','Round finite numeric text as binary64 and preserve signed zero',
                 'Parse a finite binary64 value and print its canonical float text including '
                 'the float marker. The decimal number need not be exactly representable.', '''
funcra show_binary64(text: string) -> unit {
    print(float_to_text(text_to_float(text)));
}''', (
            ('scalar_binary64_signed_zero','-0000.000'),
            ('scalar_binary64_signed_underflow','-1e-400'),
            ('scalar_binary64_tie_even_down','9007199254740993'),
            ('scalar_binary64_tie_even_up','9007199254740995'),
            ('scalar_binary64_explicit_exponent','+001.25e+2'),
            ('scalar_binary64_exact_fraction','-3.125E+0'),
        ), ('text',), 'show_binary64', float_roundtrip),
    ]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES + 1)
    if not 0 < len(expected) <= MAX_BYTES or actual != expected:
        raise ValueError('scalar workflow corpus is not the canonical generated content')
    return rows, release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__,data=DATA,generate=generate,check=check))
