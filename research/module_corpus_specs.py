"""Original alpha.1 module-graph tasks with independently specified outcomes."""
from compatibility import TARGET, pin

MODULES_DOC = 'docs/modules.md'
MODULES_TEST = 'tests/modules.rs'
FILES_TEST = 'tests/module_files.rs'
CALLABLES_TEST = 'tests/exported_module_callables.rs'
DIAGNOSTICS_TEST = 'tests/diagnostic_json.rs'
SOURCE_BLOBS = {
    MODULES_DOC: '355fa6967c0cf7234121e2107035e47c6e8c632d',
    MODULES_TEST: 'd686ffda85e86f4820a7f9d8b7685506e6074717',
    FILES_TEST: '38d2c8f4863184e2f2483f81cb46ae9213af088a',
    CALLABLES_TEST: 'fba1a9b38c60c549dfb757f0c04cd64f926d0b0d',
    DIAGNOSTICS_TEST: 'd44fb29fe7be234d44309ad0b2fcf483b5bd3d99',
}


def exec_case(label, entry, libraries, *outputs):
    return {'id':label,'entry':'main.srp','files':{'main.srp':entry,**libraries},
            'expected':{'mode':'exec_exact','exit_code':0,'stdout':''.join(f'{value}\n' for value in outputs),'stderr':''}}


def broken_case(label, entry, libraries, code, owner):
    return {'id':label,'entry':'main.srp','files':{'main.srp':entry,**libraries},
            'expected':{'mode':'verify_diagnostic','exit_code':1,'stdout':'',
                        'diagnostic_code':code,'primary_source':owner}}


def record(slug, title, contract, refs, cases):
    return {'schema_version':1,'id':'scarp-v008-module-'+slug,'title':title,'contract':contract,
            'compiler':pin(TARGET),'intended_use':'training_candidate','license_status':'pending_review',
            'validation':{'status':'pending'},
            'provenance':{'kind':'original_generated','oracle':'module_corpus_specs:v1','source_references':[
                {'url':f"https://github.com/scarp-lang/scarp/blob/{TARGET['commit']}/{path}",
                 'git_blob_sha':SOURCE_BLOBS[path]} for path in sorted(refs)]},
            'cases':cases}


def named_defaults():
    cases = []
    for label, value, bias, mult, alias, named in [
        ('default', 4, 3, 2, 'calc', False),
        ('negative_default', -6, -4, 3, 'mathlib', False),
        ('named_reverse_order', 7, 0, -2, 'scaled', True),
        ('explicit_zero', 0, 9, 0, 'adjustment', True),
    ]:
        default = mult if not named else 5
        module = (f'bind bias = {bias};\n'
                  f'pub pure funcra scaled(value: integer, times: integer = {default}) -> integer {{\n'
                  '    return add_bias(value) * times;\n}\n'
                  'pure funcra add_bias(value: integer) -> integer { return value + bias; }\n')
        args = f'times: {mult}, value: {value}' if named else str(value)
        entry = f'import "lib/adjust.srp" as {alias};\nprint({alias}.scaled({args}));\n'
        cases.append(exec_case(label,entry,{'lib/adjust.srp':module},(value+bias)*mult))
    return record('defaults','Bind defaults and named arguments across module files',
                  'An exported function may read private constants and helpers in its defining file. '
                  'Omitted parameters use that declaration’s default; explicit named parameters map by name.',
                  (MODULES_DOC,CALLABLES_TEST),cases)


def relative_graph():
    cases = []
    for label, root_step, nested_step, a, b in (
        ('different_namespaces', 19, 3, 4, 5),
        ('negative_offsets', -17, -8, -3, 2),
        ('zero_nested_offset', 11, 0, 0, -7),
        ('equal_constants_distinct_origins', 4, 4, 1, 10),
    ):
        entry = ('import "settings.srp" as root_config;\n'
                 'import "lib/measure.srp" as reading;\n'
                 f'print(root_config.adjust({a}));\nprint(reading.adjust({b}));\n')
        module = ('import "settings.srp" as local_config;\n'
                  'pub pure funcra adjust(n: integer) -> integer { return local_config.adjust(n); }\n')
        layout = {'settings.srp': f'pub pure funcra adjust(n: integer) -> integer {{ return n + {root_step}; }}\n',
                  'lib/settings.srp': f'pub pure funcra adjust(n: integer) -> integer {{ return n + {nested_step}; }}\n',
                  'lib/measure.srp':module}
        cases.append(exec_case(label,entry,layout,a+root_step,b+nested_step))
    return record('relative-graph','Resolve nested imports relative to their importer',
                  'The same import spelling resolves next to the importer, not the entry or current directory. '
                  'Public members with the same name in different modules retain distinct definitions.',
                  (MODULES_DOC,FILES_TEST),cases)


def shared_graph():
    cases = []
    for label,left,right,base in (('diamond',4,9,2),('negative_shared_value',-3,8,-7),('zero_edges',0,0,16)):
        entry = ('import "lib/left.srp" as left;\nimport "lib/right.srp" as right;\n'
                 'import "lib/shared.srp" as shared;\nimport "lib/./shared.srp" as again;\n'
                 'print(left.value());\nprint(right.value());\nprint(shared.base == again.base);\n')
        files = {'lib/shared.srp':f'pub bind base = {base};\n',
                 'lib/left.srp':('import "shared.srp" as base;\n'
                                 f'pub pure funcra value() -> integer {{ return base.base + {left}; }}\n'),
                 'lib/right.srp':('import "./shared.srp" as base;\n'
                                  f'pub pure funcra value() -> integer {{ return base.base + {right}; }}\n')}
        cases.append(exec_case(label,entry,files,left+base,right+base,'true'))
    return record('shared-diamond','Read a shared dependency through multiple graph edges',
                  'Canonical aliases and a diamond-shaped source graph can reach the same public constant '
                  'without changing its value or conflating the two wrapper functions.',
                  (MODULES_DOC,MODULES_TEST,FILES_TEST),cases)


def private_visibility():
    library = {'helpers.srp':('bind offset = 3;\n'
                              'pure funcra raw(n: integer) -> integer { return n + offset; }\n'
                              'pub pure funcra exposed(n: integer) -> integer { return raw(n) * 2; }\n')}
    entry = 'import "helpers.srp" as h;\n'
    return record('visibility','Repair a direct call to a private imported helper',
                  'A private helper is usable by an exported wrapper, but it is not a member available to the importer.',
                  (MODULES_DOC,CALLABLES_TEST),[
        broken_case('private_function',entry+'print(h.raw(5));\n',library,'E0041','main.srp'),
        broken_case('private_constant',entry+'print(h.offset);\n',library,'E0041','main.srp'),
        exec_case('through_public_wrapper',entry+'print(h.exposed(5));\n',library,16),
    ])


def all_modules_verified():
    defs = ('pub pure funcra exported() -> integer { return 8; }\n'
            'pure funcra unused() -> integer { return %s; }\n')
    entry = 'import "lib/unused.srp" as demo;\nprint(demo.exported());\n'
    return record('check-unused','Find type errors inside unused private definitions',
                  'The full imported graph is checked before execution, even when its private declaration is never called. '
                  'The primary source belongs to the library that contains the type error.',
                  (MODULES_DOC,MODULES_TEST,DIAGNOSTICS_TEST),[
        broken_case('unused_wrong_return',entry,{'lib/unused.srp':defs % '"bad"'},'E0021','lib/unused.srp'),
        broken_case('unused_wrong_initializer',entry,{'lib/unused.srp':(
            'pub pure funcra exported() -> integer { return 8; }\n'
            'pure funcra unused() -> integer { bind n: integer = true; return n; }\n')},'E0015','lib/unused.srp'),
        exec_case('unused_well_typed',entry,{'lib/unused.srp':defs % '-7'},8),
    ])


def no_import_cycles():
    entry = 'import "a.srp" as a;\nprint(a.reading);\n'
    first = 'import "b.srp" as b;\npub bind reading = 17;\n'
    second = 'import "a.srp" as a;\npub bind extra = 9;\n'
    return record('cycle','Repair an import cycle even when cycle members are unused',
                  'Cycle detection follows import edges, not execution or member-use reachability. '
                  'Remove an unnecessary back edge rather than changing application output.',
                  (MODULES_DOC,FILES_TEST),[
        broken_case('unused_back_edge',entry,{'a.srp':first,'b.srp':second},'E0039','b.srp'),
        broken_case('self_import',entry,{'a.srp':first.replace('"b.srp"','"./a.srp"')},'E0039','a.srp'),
        exec_case('cycle_removed',entry,{'a.srp':first,'b.srp':'pub bind extra = 9;\n'},17),
    ])


def missing_and_unknown():
    entry = 'import "lib/sensors.srp" as sensor;\n'
    file = {'lib/sensors.srp':'pub bind pressure = 19;\n'}
    return record('unknown-member-and-missing-module','Distinguish a missing source file from a missing public symbol',
                  'An unavailable module file is a loader failure. A loaded module without the requested public member '
                  'is a name-resolution error. Fix each with a different change.',
                  (MODULES_DOC,FILES_TEST,DIAGNOSTICS_TEST),[
        broken_case('missing_module',entry+'print(sensor.pressure);\n',{},'E0038','main.srp'),
        broken_case('unknown_public_member',entry+'print(sensor.pressures);\n',file,'E0042','main.srp'),
        exec_case('known_public_member',entry+'print(sensor.pressure);\n',file,19),
    ])


def generate():
    return sorted([named_defaults(),relative_graph(),shared_graph(),private_visibility(),
                   all_modules_verified(),no_import_cycles(),missing_and_unknown()],key=lambda row:row['id'])
