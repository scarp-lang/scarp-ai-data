"""Signed rebasing, fixed-format counters, and radix-domain joins for Scarp."""

from combinatorics_corpus import dataset_cli
import release_corpus as release

DATA = release.ROOT / 'datasets/v008-radix-workflows.jsonl'
MAX_BYTES = 64 * 1024
ALPHABET = '0123456789abcdefghijklmnopqrstuvwxyz'
SOURCES = {
    'docs/bigint.md': '75497c0a3f33bbf9690f31e18c6e78d636b4ec45',
    'tests/bigint_radix.rs': '1ec6580b3c8c687d1ddbadf458643e6af12ad255',
}


def format_base(number, base):
    if not 2 <= base <= len(ALPHABET):
        raise ValueError('invalid radix')
    n = abs(number)
    digits = []
    while n:
        n, digit = divmod(n, base)
        digits.append(ALPHABET[digit])
    return ('-' if number < 0 else '') + (''.join(reversed(digits)) or '0')


def padding_oracle(text, source_radix, target_radix, width):
    value = int(text, source_radix)
    return ('-' if value < 0 else '') + format_base(abs(value), target_radix).zfill(width)


def remainder_oracle(text, original, modulus, target):
    return format_base(int(text, original) % modulus, target)


def join_oracle(upper, lower, base, display):
    value = int(upper, base) * base**len(lower) + int(lower, base)
    return format_base(value, display)


def make_row(slug, title, contract, reference, fixtures, params, function, oracle):
    cases = []
    for label, *arguments in fixtures:
        args = ', '.join(map(release.text, arguments))
        source = f'print({function}({args}));\n'
        cases.append(release.case(label, dict(zip(params, arguments, strict=True)),
                                  source, release.out(oracle(*arguments))))
    row = release.record('radix-workflows-' + slug,'code_generation',title,contract,
                         'advanced',[],cases,reference)
    row['provenance'] = {
        'kind':'original_generated','oracle':'radix_workflow_corpus:v1',
        'source_references':[{'url':release.SOURCE+path,'git_blob_sha':sha} for path,sha in SOURCES.items()],
    }
    return row


def generate():
    return [
        make_row('canonical-rebase','Translate a large signed integer between radices',
                 'Preserve exact value and sign. Emit lowercase digits, drop redundant padding, '
                 'and canonicalize positive and negative zero to one zero.', '''
pure funcra rebase(text: string, input_base: integer, output_base: integer) -> string {
    return bigint_to_radix(bigint_from_radix(text, input_base), output_base);
}''', (
            ('radix_rebase_mixed_hex_sign', '-000aBCdef', 16, 7),
            ('radix_rebase_negative_zero', '-00000000', 36, 2),
            ('radix_rebase_binary_beyond_u128', '+1' + '0'*130 + '1', 2, 36),
            ('radix_rebase_case_normalized_base_36', '+000ZZzz', 36, 36),
            ('radix_rebase_all_maximal_decimal_digits', '9'*62, 10, 2),
            ('radix_rebase_middle_zeros_survive', '10200101', 3, 5),
        ), ('text','source','target'), 'rebase', lambda text, source, target:format_base(int(text, source), target)),
        make_row('pad-magnitude','Pad a base-coded magnitude without padding before its sign',
                 'Emit at least width digits in the target radix, without truncation. '
                 'Any minus sign goes before the padded magnitude and does not count toward width.', '''
pure funcra pad_radix(text: string, input_base: integer, output_base: integer, width: integer) -> string {
    bind value = bigint_from_radix(text, input_base);
    bind encoded = bigint_to_radix(bigint_abs(value), output_base);
    var result_text = encoded;
    if text_len(encoded) < width {
        repeat width - text_len(encoded) as i { result_text = text_concat("0", result_text); }
    }
    if value < bigint_from_integer(0) { return text_concat("-", result_text); }
    return result_text;
}''', (
            ('radix_pad_negative_before_sign', '-11', 2, 16, 7),
            ('radix_pad_zero_less_than_width', '-000', 5, 36, 6),
            ('radix_pad_exact_width', '1F',16, 2,5),
            ('radix_pad_zero_minimum_width', '0', 10, 8, 0),
            ('radix_pad_longer_not_truncated', '-98765432101234567890',10,16,3),
            ('radix_pad_non_power_of_two_base', '+3210',4,7,9),
        ), ('text','source','target','width'), 'pad_radix', padding_oracle),
        make_row('normalized-token-bucket','Compute a normalized bucket from signed radix text',
                 'Return the nonnegative residue modulo a supplied positive machine integer in '
                 'the target radix. The sign of the source number must not produce a negative bucket.', '''
pure funcra token_bucket(text: string, input_base: integer, modulus: integer, output_base: integer) -> string {
    bind m = bigint_from_integer(modulus);
    bind remainder = bigint_from_radix(text, input_base) % m;
    if remainder < bigint_from_integer(0) { return bigint_to_radix(remainder + m, output_base); }
    return bigint_to_radix(remainder, output_base);
}''', (
            ('radix_bucket_negative_wrap','-1',16,97,16),
            ('radix_bucket_exact_multiple','-100',16,256,7),
            ('radix_bucket_large_token','ZZ0Z'*18,36,10007,13),
            ('radix_bucket_ordinary_positive','0001011011',2,31,8),
            ('radix_bucket_modulus_one','-'+'f'*47,16,1,36),
            ('radix_bucket_legacy_integer_limit','-'+('Z'*27),36,9223372036854775807,16),
        ), ('text','source','modulus','target'), 'token_bucket', remainder_oracle),
        make_row('signed-uppercase-chunk','Combine a signed high chunk with a fixed-width low chunk',
                 'The low chunk is unsigned and its leading zeros define its width. '
                 'Compute high times base to that width plus low, not string concatenation '
                 'with a sign, and emit canonical text in the display radix.', '''
pure funcra join_chunks(upper: string, lower: string, radix: integer, output_base: integer) -> string {
    bind high = bigint_from_radix(upper, radix);
    bind low = bigint_from_radix(lower, radix);
    bind scale_up = bigint_pow(bigint_from_integer(radix), text_len(lower));
    return bigint_to_radix(high * scale_up + low, output_base);
}''', (
            ('radix_join_negative_high','-01','002',16,16),
            ('radix_join_positive_preserves_low_width','+10','00011',2,16),
            ('radix_join_zero_high','0','000Z1',36,10),
            ('radix_join_minus_one_high_max_low','-1','ZZZZZ',36,2),
            ('radix_join_high_far_beyond_machine','AB'*20,'000F000F',16,5),
            ('radix_join_nonbinary','-12','00012',5,11),
        ), ('upper','lower','base','display'), 'join_chunks', join_oracle),
    ]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as stream:
        actual = stream.read(MAX_BYTES + 1)
    if not 0 < len(expected) <= MAX_BYTES or actual != expected:
        raise ValueError('radix workflow corpus is not the canonical generated content')
    return rows, release.sha(actual)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__, data=DATA, generate=generate, check=check))
