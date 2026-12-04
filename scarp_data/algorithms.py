"""Original executable exercise candidates with independent Python oracles.

No result is compiler evidence. Keep related program shapes in the same family.
"""
from math import gcd, factorial, isqrt
from .core import make


def algorithms():
    rows = []
    def add(family, prompt, code, value, difficulty='intermediate'):
        if isinstance(value, bool):
            value = str(value).lower()
        rows.append(make(family, prompt, code + '\n', str(value) + '\n', difficulty))
    def function(family, prompt, body, args, expected, params='n: integer', result='integer'):
        code = f'pure funcra solve({params}) -> {result} {{\n{body}\n}}\nprint(solve({args}));'
        add(family, prompt, code, expected)
    for n in (0, 1, 5, 8, 11):
        function('factorial_loop', f'Compute {n}! using iteration, including the zero case.',
                 '    var product = 1;\n    var i = 0;\n    while i < n {\n        i += 1;\n        product = product * i;\n    }\n    return product;', n, factorial(n))
    for n in (0, 1, 6, 9, 13):
        a,b=0,1
        for _ in range(n): a,b=b,a+b
        function('fibonacci_loop', f'Return Fibonacci number F({n}), with F(0)=0 and F(1)=1.',
                 '    var a = 0;\n    var b = 1;\n    var i = 0;\n    while i < n {\n        bind next = a + b;\n        a = b;\n        b = next;\n        i += 1;\n    }\n    return a;', n, a)
    for a,b in ((0,17),(21,14),(81,27),(35,64),(144,96)):
        function('euclid', f'Find gcd({a}, {b}) using Euclid’s remainder algorithm.',
                 '    var x = a;\n    var y = b;\n    while y != 0 {\n        bind remainder = x % y;\n        x = y;\n        y = remainder;\n    }\n    return x;', f'{a}, {b}', gcd(a,b),'a: integer, b: integer')
    for n in (0,1,8,49,97):
        function('prime_trial', f'Test whether {n} is prime using trial division.',
                 '    if n < 2 { return false; }\n    var d = 2;\n    while d * d <= n {\n        if n % d == 0 { return false; }\n        d += 1;\n    }\n    return true;',n,n>=2 and all(n%d for d in range(2,isqrt(n)+1)),result='boolean')
    for n in (0,7,108,909,5678):
        function('digit_sum',f'Sum the decimal digits of {n} without converting to text.',
                 '    var rest = n;\n    var total = 0;\n    while rest > 0 {\n        total += rest % 10;\n        rest = rest / 10;\n    }\n    return total;',n,sum(map(int,str(n))))
    for n in (0,5,120,909,7864):
        function('digit_reverse',f'Reverse the digits of {n} as an integer.',
                 '    var rest = n;\n    var reversed = 0;\n    while rest > 0 {\n        reversed = reversed * 10 + rest % 10;\n        rest = rest / 10;\n    }\n    return reversed;',n,int(str(n)[::-1]))
    for n in (0,1,7,10,31):
        function('binary_popcount',f'Count the set bits of nonnegative integer {n} using division.',
                 '    var rest = n;\n    var count = 0;\n    while rest > 0 {\n        count += rest % 2;\n        rest = rest / 2;\n    }\n    return count;',n,n.bit_count())
    for n in (0,1,15,16,82):
        function('integer_sqrt',f'Calculate the floor square root of {n} by incrementing a candidate.',
                 '    var root = 0;\n    while (root + 1) * (root + 1) <= n {\n        root += 1;\n    }\n    return root;',n,isqrt(n))
    for a,b in ((2,0),(3,4),(5,3),(0,4),(7,2)):
        function('integer_power',f'Compute {a} raised to nonnegative power {b} using multiplication.',
                 '    var product = 1;\n    var i = 0;\n    while i < b {\n        product = product * a;\n        i += 1;\n    }\n    return product;',f'{a}, {b}',a**b,'a: integer, b: integer')
    for n in (1,4,7,10,15):
        add('repeat_squares',f'Use repeat to sum the squares of indices from zero to {n-1}.',
            f'var total = 0;\nrepeat {n} as index {{\n    total += index * index;\n}}\nprint(total);',sum(i*i for i in range(n)))
    for a,b,c in ((1,8,2),(9,4,1),(-4,-2,-5),(3,3,1),(0,0,0)):
        function('maximum_three',f'Return the largest of {a}, {b}, and {c}.',
                 '    var best = a;\n    if b > best { best = b; }\n    if c > best { best = c; }\n    return best;',f'{a}, {b}, {c}',max(a,b,c),'a: integer, b: integer, c: integer')
    for n in (-9,-1,0,2,14):
        function('sign_classification',f'Return -1, 0, or 1 according to the sign of {n}.',
                 '    if n < 0 { return -1; }\n    if n > 0 { return 1; }\n    return 0;',n,(n>0)-(n<0))
    for a,b,c in ((2,3,4),(8,9,10),(0,2,3),(-3,5,9),(4,4,4)):
        add('record_inventory',f'Use a record with stock, incoming and outgoing fields to compute {a}+{b}-{c}.',
            f'record Inventory {{ stock: integer, incoming: integer, outgoing: integer }}\nbind entry = new Inventory {{ stock: {a}, incoming: {b}, outgoing: {c} }};\nprint(entry->stock + entry->incoming - entry->outgoing);',a+b-c)
        add('tuple_weighted',f'Store {a}, {b}, {c} in a tuple and calculate first + twice second + three times third.',
            f'bind values: tuple<integer, integer, integer> = ({a}, {b}, {c});\nprint(values[0] + 2 * values[1] + 3 * values[2]);',a+2*b+3*c)
        add('list_middle',f'Construct a typed integer list of {a}, {b}, {c} and print the middle value.',
            f'bind items: list<integer> = [list: {a}, {b}, {c}];\nprint(items[1]);',b)
        add('array_dot',f'Compute the dot product of the integer arrays [{a}, {b}, {c}] and [2, 3, 4].',
            f'bind left: array<integer, 3> = [array: {a}, {b}, {c}];\nbind right: array<integer, 3> = [array: 2, 3, 4];\nprint(left[0] * right[0] + left[1] * right[1] + left[2] * right[2]);',2*a+3*b+4*c)
    for a,b in ((1,9),(7,2),(0,0),(-5,2),(23,15)):
        add('map_order_equality',f'Compare two maps with values {a} and {b} inserted in opposite order.',
            f'bind left: map<string, integer> = [map: "north": {a}, "south": {b}];\nbind right: map<string, integer> = [map: "south": {b}, "north": {a}];\nprint(left == right);',True)
        add('generic_integer',f'Implement a generic identity function and use it for {a}+{b}.',
            f'pure funcra preserve<T>(item: T) -> T {{ return item; }}\nprint(preserve({a} + {b}));',a+b)
    for n in (-3,0,1,8,42):
        add('variant_quantity',f'Classify quantity {n} as missing (0) or present (the positive quantity), then print its numeric payload.',
            f'variant Quantity {{ Missing(integer), Present(integer), }}\npure funcra classify(n: integer) -> variant Quantity {{\n    if n <= 0 {{ return new Quantity::Missing(0); }}\n    return new Quantity::Present(n);\n}}\nbind outcome = classify({n});\nmatch on outcome {{\n    case Missing(value) {{ print(value); }}\n    case Present(value) {{ print(value); }}\n}}',max(n,0),'advanced')
    for a,b in ((10**25,17),(10**30-1,1),(10**40,10**12),(10**22+7,8),(10**28,99)):
        add('bigint_add',f'Add large integers {a} and {b} without fixed-width overflow.',
            f'bind x: bigint = bigint("{a}");\nbind y: bigint = bigint("{b}");\nprint(x + y);',a+b)
        add('bigint_multiply',f'Multiply large integers {a} and {b} exactly.',
            f'bind x: bigint = bigint("{a}");\nbind y: bigint = bigint("{b}");\nprint(x * y);',a*b)
    return rows
