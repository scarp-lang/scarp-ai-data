"""Published alpha.1 reference tasks for owned values on distinct control-flow edges."""
from combinatorics_corpus import dataset_cli
import release_corpus as release


DATA = release.ROOT / 'datasets' / 'v008-lifetime-control.jsonl'
MAX_BYTES = 64 * 1024
SOURCES = {
    'docs/memory-lifetimes.md': 'e4fa5451c59e07ef875d27e4c318eee4cb4cbc03',
    'tests/scope_retirement.rs': '8d5bcc833f5f9bd54830ed1dd792c96739a6388d',
    'tests/source_scalar_literal_patterns.rs': 'b139915e7fce29982a8897935d76b7a57569545b',
}


def task(name, title, contract, params, examples, oracle, reference):
    cases = []
    for label, *values in examples:
        args = dict(zip(params, values, strict=True))
        call = ', '.join(release.text(value) for value in values)
        expected = oracle(*values)
        invocation = f'{name}({call})'
        if isinstance(expected, tuple):
            harness = f'bind got = {invocation};\n' + ''.join(
                f'print(got[{i}]);\n' for i, _ in enumerate(expected))
            stdout = ''.join(release.out(value) for value in expected)
        else:
            harness = f'print({invocation});\n'
            stdout = release.out(expected)
        cases.append(release.case(label, args, harness, stdout))
    row = release.record('lifetime-'+name.replace('_','-'), 'code_generation',
                         title, contract, 'advanced', [], cases, reference)
    row['provenance'] = {
        'kind': 'original_generated', 'oracle': 'lifetime_control_corpus:v1',
        'source_references': [{'url': release.SOURCE+path, 'git_blob_sha': sha}
                              for path, sha in SOURCES.items()],
    }
    return row


def commands(prefix, selector):
    routes = {-1: 'undo', 2: 'save', 7: 'commit'}
    return prefix + ':' + routes[selector] if selector in routes else 'unrouted'


def audit_loop(prefix, stop, reserve):
    accepted = [f'{prefix}*' for index in range(min(stop, reserve)) if index % 2 == 0]
    return ''.join(accepted)


def generate():
    return [
        task('route_command', 'Route an owned label through a scalar dispatch',
             'Append :undo, :save or :commit for selectors -1, 2 and 7. For any other '
             'selector return unrouted without incorporating the prefix.',
             ('prefix','selector'),
             [('negative','k',-1),('save','x',2),('unicode','नमस्ते',7),
              ('unused','ignored',99),('zero','',0),('quote','a"b',2)],
             commands,
             """pure funcra route_command(prefix: string, selector: integer) -> string {
    match on selector {
        case -1 { return text_concat(prefix, ":undo"); }
        case 2 { return text_concat(prefix, ":save"); }
        case 7 { return text_concat(prefix, ":commit"); }
        case _ { return "unrouted"; }
    }
}"""),
        task('first_snapshot', 'Keep the original string through a scoped update',
             'Capture the input as an immutable snapshot, optionally update a distinct '
             'variable inside a nested scope, then return the original and current text.',
             ('initial','replacement','replace'),
             [('no','left','right',False),('yes','left','right',True),
              ('empty','','new',True),('clear','full','',True),
              ('unicode','日本','भारत',True),('escape','a\\b','c"d',False)],
             lambda old,new,replace: (old, new if replace else old),
             """pure funcra first_snapshot(initial: string, replacement: string, replace: boolean) -> tuple<string,string> {
    var current = initial;
    bind saved = current;
    if replace {
        bind local_change = replacement;
        current = local_change;
    }
    return (saved, current);
}"""),
        task('scan_audit', 'Collect bounded audit labels across continue and break',
             'Visit indices 0 through reserve exclusive; stop before index stop. '
             'Ignore odd indices. Concatenate prefix followed by * once for every accepted index.',
             ('prefix','stop','reserve'),
             [('early','a',1,9),('skip','b',5,7),('before','c',0,4),
              ('capacity','d',8,2),('none','e',12,0),('unicode','é',4,7)],
             audit_loop,
             """pure funcra scan_audit(prefix: string, stop: integer, reserve: integer) -> string {
    var result_text = "";
    repeat reserve as index {
        if index >= stop { break; }
        bind item = text_concat(prefix, "*");
        if index % 2 != 0 { continue; }
        result_text = text_concat(result_text, item);
    }
    return result_text;
}"""),
        task('receipt_label', 'Return a captured alias checked by a postcondition',
             'Build a label from head and suffix. Return the stored alias and enforce '
             'that its text length equals the sum of both input lengths.',
             ('head','suffix'),
             [('plain','pkg',':ok'),('both_empty','',''),('one_empty','','v'),
              ('unicode','क','🌍'),('escaped','line\n','end'),('backslash','a\\','b')],
             lambda left,right: left + right,
             """pure funcra receipt_label(head: string, suffix: string) -> string
    ensures text_len(result) == text_len(head) + text_len(suffix);
    {
        bind built = text_concat(head, suffix);
        bind saved = built;
        return saved;
    }"""),
        task('repeat_suffix', 'Carry a rebuilt text value through terminal self-calls',
             'Starting with the supplied text, append ! exactly count times. '
             'Use a terminal self-call for the step; a count of zero returns its argument.',
             ('count','text'),
             [('term',0,'a'),('one',1,''),('many',6,'ok'),
              ('unicode',3,'🌍'),('identical',2,'!'),('larger',16,'x')],
             lambda count,text: text + '!' * count,
             """pure funcra repeat_suffix(count: integer, text: string) -> string {
    if count == 0 { return text; }
    return repeat_suffix(count - 1, text_concat(text, "!"));
}"""),
    ]


def check(path):
    rows = generate()
    expected = release.bytes_for(rows)
    with path.open('rb') as stream:
        current = stream.read(MAX_BYTES+1)
    if not 0 < len(expected) <= MAX_BYTES or current != expected:
        raise ValueError('Lifetime control corpus is not the canonical generated content')
    return rows, release.sha(current)


if __name__ == '__main__':
    raise SystemExit(dataset_cli(description=__doc__, data=DATA, generate=generate, check=check))
