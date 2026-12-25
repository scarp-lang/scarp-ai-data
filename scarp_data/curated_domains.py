"""Five independently specified tasks for persistent data and exact computation."""
from collections import Counter
from decimal import Decimal, ROUND_HALF_EVEN
import json


def generate():
    from .curated import task, integers, integer, floating, line
    rows = []
    sig = 'pure funcra histogram(xs: list<integer>) -> map<integer, integer>'
    def histogram_harness(xs):
        # Query every input element plus an absent key, and verify cardinality.
        return (f'bind xs = {integers(xs)};\nbind counts = histogram(xs);\n'
                'print(map_len(counts));\nvar i = 0;\n'
                'while i < list_len(xs) { print(map_get_or(counts, xs[i], 0)); i += 1; }\n'
                'print(map_contains(counts, 101));\n')
    def histogram_oracle(xs):
        counts = Counter(xs)
        return line(len(counts)) + ''.join(line(counts[x]) for x in xs) + line(False)
    rows.append(task('integer-histogram', 'Count occurrences with a persistent map',
        'Given up to 64 integers in [-100,100], return a map whose keys are exactly the distinct input values and whose values are their positive occurrence counts. Empty input returns an empty map. Use persistent map updates; do not modify the input.', sig, sig+''' {
    var counts: map<integer, integer> = [map: <integer, integer>];
    var i = 0;
    while i < list_len(xs) {
        bind key = xs[i];
        counts = map_set(counts, key, map_get_or(counts, key, 0) + 1);
        i += 1;
    }
    return counts;
}''', [('empty',[[]]),('single',[[0]]),('same',[[7]*64]),('mixed',[[3,-1,3,0,-1,3]]),
       ('distinct',[[-100,0,100]]),('alternating',[[1,2]*10]),('reordered',[[3,3,-1,3,-1,0]])],
        histogram_harness, histogram_oracle,['tests/source_map_operations.rs','tests/source_list_operations.rs']))

    sig = 'pure funcra reserve(stock: record Stock, amount: integer) -> result<record Stock, string>'
    def reserve_harness(available, reserved, amount):
        return (f'bind original = new Stock {{ available: {integer(available)}, reserved: {integer(reserved)} }};\n'
                f'bind answer = reserve(original, {integer(amount)});\n'
                'match on answer { case Ok(s) { print("ok", s->available, s->reserved); } case Err(e) { print("error", e); } }\n'
                'print(original->available, original->reserved);\n')
    def reserve_oracle(available,reserved,amount):
        if amount <= 0: result = line('error','invalid')
        elif amount > available: result = line('error','insufficient')
        else: result = line('ok',available-amount,reserved+amount)
        return result+line(available,reserved)
    rows.append(task('stock-reservation','Atomic inventory reservation with typed results',
        'Stock has nonnegative available and reserved counts, each at most 1000000. A positive amount no greater than available moves that amount from available to reserved in a new record. Return Err("invalid") for zero or negative amount, Err("insufficient") if stock is too low. Do not modify the original stock. The sum of counts must be conserved on success.',sig,'''record Stock { available: integer, reserved: integer }
'''+sig+''' {
    if amount <= 0 { return new result<record Stock, string>::Err("invalid"); }
    if amount > stock->available { return new result<record Stock, string>::Err("insufficient"); }
    return new result<record Stock, string>::Ok(new Stock {
        available: stock->available - amount,
        reserved: stock->reserved + amount,
    });
}''',[('ordinary',[12,3,4]),('all',[4,6,4]),('empty',[0,2,1]),('zero',[9,1,0]),
       ('negative',[9,1,-2]),('too_many',[2,0,3]),('large',[1000000,1000000,1000000]),('invalid_empty',[0,0,0])],
       reserve_harness,reserve_oracle,['tests/source_records.rs','tests/source_option_result.rs'],'advanced'))

    sig = 'pure funcra format_mills(mills: integer) -> string'
    def mills_oracle(n):
        amount=(Decimal(n)/Decimal(1000)).quantize(Decimal('0.01'),rounding=ROUND_HALF_EVEN)
        return line(format(abs(amount) if amount.is_zero() else amount,'.2f'))
    rows.append(task('decimal-mills','Exact half-even currency-style formatting',
        'Given an integer amount in thousandths of a unit, between -1000000000 and 1000000000, return its base-ten representation rounded to two places using ties-to-even. Always display two fractional digits, including zero. Never use binary floating-point. A value rounded to zero is displayed as 0.00, not -0.00.',sig,sig+''' {
    bind amount = decimal_from_integer(mills) / decimal("1000");
    return decimal_format(amount, 2, "half_even");
}''',[('zero',[0]),('exact',[1200]),('even_tie',[1225]),('odd_tie',[1235]),('negative_even',[-1225]),
       ('negative_odd',[-1235]),('negative_zero',[-5]),('carry',[9995]),('below_tie',[994]),('above_tie',[996]),('large',[1000000000])],
       lambda n:f'print(format_mills({integer(n)}));\n',mills_oracle,['tests/decimal_language.rs']))

    sig = 'pure funcra scalar_palindrome(text: string) -> boolean'
    def scarp_string(text):
        # JSON escapes for quote/backslash/newline are accepted by Scarp; raw Unicode avoids UTF-16 surrogates.
        return json.dumps(text,ensure_ascii=False)
    rows.append(task('scalar-palindrome','Unicode scalar palindrome',
        'Return true exactly when the Unicode scalar sequence of the input equals its reversal. Do not normalize, fold case, strip whitespace, or treat grapheme clusters as indivisible. The empty string is a palindrome. Inputs have at most 64 scalars.',sig,sig+''' {
    return text == text_reverse(text);
}''',[('empty',['']),('single',['🌍']),('ascii',['level']),('case_sensitive',['Level']),('unicode',['é🌍é']),
       ('combining',['a\u0301']),('decomposed_symmetric',['a\u0301a']),('spacing',[' a ']),('nonpalindrome',['ab']),('escaped',['"\\"'])],
       lambda s:f'print(scalar_palindrome({scarp_string(s)}));\n',lambda s:line(s==s[::-1]),
       ['tests/text_unicode_transforms.rs','examples/escapes.srp']))

    sig = 'pure funcra column_totals(matrix: tensor<float, 2, 3>) -> tensor<float, 3>'
    def tensor_harness(values):
        a,b,c,d,e,f=map(floating,values)
        return (f'bind matrix: tensor<float, 2, 3> = [[{a}, {b}, {c}], [{d}, {e}, {f}]];\n'
                'bind result = column_totals(matrix);\nprint(result[0], result[1], result[2]);\n')
    def tensor_oracle(values):
        return line(*(float(sum(values[i::3])) for i in range(3)))
    rows.append(task('tensor-column-totals','Reduce a rectangular tensor across rows',
        'For a 2x3 float tensor, return a rank-one tensor of length 3 containing the sum of each column (axis 0). Do not flatten or sum rows instead. Inputs are small exact binary fractions and results are exactly representable.',sig,sig+''' {
    return tensor_sum_axis(matrix, 0);
}''',[('ordinary',[[1,2,3,4,5,6]]),('zeros',[[0,0,0,0,0,0]]),('cancellation',[[1,-2,3,-1,2,-3]]),
       ('fraction',[[.5,.25,.125,.25,.5,.375]]),('distinct_columns',[[1,10,100,2,20,200]]),('negative',[[-3,-2,-1,-6,-5,-4]])],
       tensor_harness,tensor_oracle,['tests/source_tensors.rs'],'advanced'))
    return rows
