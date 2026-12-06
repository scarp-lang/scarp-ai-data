"""Version-pinned source repairs with an independent location oracle."""
import re

DOC = 'docs/reference/diagnostics.md'
TEST = 'tests/diagnostic_json.rs'
SOURCE_BLOBS = {
    DOC: '8c62a38c9ab1b5e3af980d630b3679d2eec89d9b',
    TEST: 'd44fb29fe7be234d44309ad0b2fcf483b5bd3d99',
}
MARKER = re.compile(r'«([pr]):([^«»]*)»')


def location(source, start, end):
    """Compute half-open byte range and one-based scalar positions."""
    def pos(index):
        prefix = source[:index]
        lines = prefix.split('\n')
        return {'line': len(lines), 'column': len(lines[-1]) + 1}

    return {
        'span': [len(source[:start].encode('utf-8')), len(source[:end].encode('utf-8'))],
        'start': pos(start), 'end': pos(end),
    }


def locate(template):
    """Strip primary/related markers and derive coordinates from the source."""
    source = ''
    cursor = 0
    primary = []
    related = []
    for m in MARKER.finditer(template):
        source += template[cursor:m.start()]
        start = len(source)
        source += m.group(2)
        (primary if m.group(1) == 'p' else related).append((start, len(source)))
        cursor = m.end()
    source += template[cursor:]
    if len(primary) != 1 or '«p:' in source or '«r:' in source:
        raise ValueError('expected one primary marker and well-formed related markers')
    return source, {'primary': location(source, *primary[0]),
                    'related': [location(source, *pair) for pair in related]}


def generate(record, failure, success):
    # Repaired programs exercise the intended behavior, not merely compilation.
    specs = [
        ('annotated-binding-span', 'Locate the value and type in an annotated binding', 'E0015',
         '// café 🌍\nbind n: «r:integer» = «p:"é"»;\n',
         '// café 🌍\nbind n: integer = 2;\nprint(n * 3);\n', '6\n',
         'The byte span selects the string literal, including both quotes; the related location selects '
         'the declared integer type. Preserve the type and replace the value with an integer.'),
        ('immutable-write-span', 'Locate an immutable write after a multibyte value', 'E0013',
         'bind «r:word» = "🌍"; «p:word» = "é";\n',
         'var word = "🌍"; word = "é";\nprint(word);\n', 'é\n',
         'The primary span selects the second occurrence of word, the write target. '
         'The related span selects the immutable declaration. Use var when reassignment is intentional.'),
        ('unknown-name-span', 'Find an undefined name below a combining mark', 'E0010',
         '// cafe\u0301\nprint(«p:missing»);\n',
         '// cafe\u0301\nbind missing = 44;\nprint(missing);\n', '44\n',
         'Declare the name before use. Combining marks affect preceding byte offsets without '
         'creating an extra source line.'),
        ('duplicate-binding-span', 'Distinguish two declarations in a CRLF file', 'E0011',
         '// météo 🌧\r\nbind «r:code» = 41;\r\nbind «p:code» = 42;\r\n',
         '// météo 🌧\r\nbind code = 41;\r\nbind next_code = 42;\r\nprint(code, next_code);\r\n', '41 42\n',
         'The second declaration is primary and the earlier declaration is related. '
         'Preserve both values under distinct names. CRLF contributes two bytes per break.'),
        ('break-outside-loop-span', 'Repair a break statement outside a loop', 'E0016',
         '// stop early\n«p:break;»\n',
         '// stop early\nvar count = 0;\nwhile count < 2 { count += 1; break; }\nprint(count);\n', '1\n',
         'The offending range is the entire break statement. Put the break inside its intended loop.'),
        ('unknown-call-span', 'Locate an unresolved function callee', 'E0023',
         '// join notes\n«p:unknown_function»(1);\n',
         '// join notes\npure funcra double(n: integer) -> integer { return n * 2; }\n'
         'print(double(1));\n', '2\n',
         'The diagnostic points at the callee, not its argument. Define and call a known function.'),
        ('pure-output-span', 'Move printing outside a pure function', 'E0025',
         'pure funcra sample() -> integer { «p:print("résultat");» return 7; }\n',
         'pure funcra sample() -> integer { return 7; }\nprint("résultat", sample());\n', 'résultat 7\n',
         'The range covers the full print statement. Keep the calculation pure and print at the call site.'),
        ('missing-return-span', 'Complete the missing branch of a value-returning function', 'E0022',
         '«p:pure funcra partial(n: integer) -> integer '
         '{ if n > 0 { return n; } }»\n',
         'pure funcra partial(n: integer) -> integer { if n > 0 { return n; } return 0; }\n'
         'print(partial(3), partial(-2));\n', '3 0\n',
         'The function range is reported because the false branch has no return. Supply a fallback.'),
        ('semicolon-at-eof-span', 'Insert a missing semicolon at a zero-width EOF span', 'E0004',
         'bind ocean = "🌍"; print(ocean)«p:»',
         'bind ocean = "🌍"; print(ocean);\n', '🌍\n',
         'The diagnostic identifies an insertion point after the closing parenthesis, not the earlier emoji.'),
        ('unsupported-escape-span', 'Represent a literal backslash before an ordinary letter', 'E0003',
         'bind txt = "café«p:\\q»";\n',
         'bind txt = "café\\\\q";\nprint(txt);\n', 'café\\q\n',
         'The primary range covers the backslash and unsupported escape letter. '
         'Escape the backslash itself to retain the literal text.'),
    ]

    rows = []
    for slug, title, code, marked, repaired, stdout, contract in specs:
        source, locations = locate(marked)
        rows.append(record(slug, 'diagnostic_repair', title, contract, 'intermediate', [DOC, TEST], [
            {'id': 'broken', 'source': source, 'expected': {**failure(code), 'locations': locations}},
            {'id': 'repaired', 'source': repaired, 'expected': success(stdout)},
        ]))
    return rows
