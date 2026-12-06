"""Cross-file runtime diagnostics and output transactions on published alpha.1."""
import module_corpus as shared
import module_corpus_specs as specs


DATA = shared.ROOT / 'research/datasets/v008-module-runtime.jsonl'


def error_case(label, main, files, code, primary, related):
    return {
        'id': label, 'entry': 'main.srp', 'files': {'main.srp':main, **files},
        'expected': {
            'mode': 'exec_diagnostic', 'exit_code':1, 'stdout':'',
            'diagnostic_code':code, 'primary_source':primary,
            'related_sources':related,
        },
    }


def generate():
    direct = 'import "lib/leaf.srp" as leaf;\nprint("prefix");\nprint(leaf.value(0));\n'
    wrapped = 'import "lib/wrap.srp" as wrap;\nprint("prefix");\nprint(wrap.value(0));\n'
    wrapper = ('import "leaf.srp" as leaf;\n'
               'pub funcra value(n:integer)->integer { return leaf.value(n); }')
    division = 'pub funcra value(n:integer)->integer { return 40/n; }'
    precondition = 'pub funcra value(n:integer)->integer needs n>0; { return n; }'
    postcondition = 'pub funcra value(n:integer)->integer ensures result>0; { return n; }'
    leaf = 'lib/leaf.srp'
    wrap = 'lib/wrap.srp'
    return [
        specs.record('runtime-division-trace', 'Preserve origin through imported calls',
                     'A runtime division error belongs to the imported operator site. '
                     'The related call edges run from inner to outer; a buffered prefix is not published.',
                     (specs.MODULES_DOC,specs.DIAGNOSTICS_TEST), [
                         error_case('direct',direct,{leaf:division},'E0008',leaf,['main.srp']),
                         error_case('through_wrapper',wrapped,{leaf:division,wrap:wrapper},
                                    'E0008',leaf,[wrap,'main.srp']),
                         specs.exec_case('success',wrapped.replace('value(0)','value(4)'),
                                         {leaf:division,wrap:wrapper},'prefix',10),
                     ]),
        specs.record('runtime-contract-trace', 'Keep imported contract failures in the defining file',
                     'Both failed preconditions and postconditions name their defining file and '
                     'carry the exact callsite source order instead of treating the importer as the primary.',
                     (specs.MODULES_DOC,specs.DIAGNOSTICS_TEST),[
                         error_case('precondition',wrapped,{leaf:precondition,wrap:wrapper},
                                    'E0026',leaf,[wrap,'main.srp']),
                         error_case('postcondition',wrapped,{leaf:postcondition,wrap:wrapper},
                                    'E0026',leaf,[wrap,'main.srp']),
                         specs.exec_case('success',wrapped.replace('value(0)','value(4)'),
                                         {leaf:postcondition,wrap:wrapper},'prefix',4),
                     ]),
    ]


if __name__ == '__main__':
    raise SystemExit(shared.main(description=__doc__,data=DATA,generate=generate))
