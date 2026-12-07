"""Rooted module graphs and nominal public type boundaries for Scarp alpha.1."""

from module_corpus import main
from module_corpus_specs import broken_case, exec_case
import release_corpus as release

DATA = release.ROOT / 'datasets/v008-nominal-module-boundaries.jsonl'
SOURCES = {
    'docs/development/source-records.md': '0018922c3120f990bb766b5fd8591b0031907f6d',
    'docs/development/source-variants.md': 'f87b158d5cad777814b7bb4c9b999ca3c1b6159e',
    'tests/source_records.rs': 'c4d8188bd92b5ac22644e9c1c76dc4cf603c9cb2',
    'tests/source_variants.rs': '34faab0e06f4435459584178138acbdf2493640a',
}


def row(slug, title, contract, cases):
    result = release.record('nominal-module-' + slug,'cli_workflow',title,contract,
                            'advanced',[],cases)
    result['provenance'] = {
        'kind':'original_generated','oracle':'nominal_module_corpus:v1',
        'source_references':[{'url':release.SOURCE+path,'git_blob_sha':blob} for path,blob in SOURCES.items()],
    }
    return result


def aliases():
    library = ('pub record Metric { value: integer }\n'
               'pub pure funcra adjust(m: record Metric, delta: integer) -> integer { return m->value + delta; }\n')
    imports = 'import "types/measure.srp" as decl;\nimport "./types/measure.srp" as spare;\n'
    cases = []
    for label,value,delta in (('nominal_alias_same_origin',8,4),
                              ('nominal_alias_signed_value',-4,2),
                              ('nominal_alias_zero_value',0,-5)):
        entry = (imports + f'bind a: record decl.Metric = new spare.Metric {{ value: {value} }};\n'
                 + f'print(decl.adjust(a,{delta}));\n')
        cases.append(exec_case(label,entry,{'types/measure.srp':library},value+delta))
    bad = ('import "types/measure.srp" as decl;\nimport "types/duplicate.srp" as spare;\n'
           'bind a: record decl.Metric = new spare.Metric { value: 8 };\nprint(decl.adjust(a,4));\n')
    cases.append(broken_case('nominal_same_layout_different_file',bad,
                             {'types/measure.srp':library,'types/duplicate.srp':library},'E0015','main.srp'))
    return cases


def relative_types():
    types = 'pub record Entry { units: integer }\n'
    imports = ('import "catalog/api.srp" as catalog;\n'
               'import "catalog/types.srp" as nested;\nimport "types.srp" as root;\n')
    wrappers = (
        'import "./types.srp" as internal;\n'
        'pub pure funcra pack(v: integer) -> record internal.Entry { return new internal.Entry { units: v }; }\n'
        'pub pure funcra score(value: record internal.Entry, extra: integer) -> integer { return value->units * 2 + extra; }\n'
    )
    files = {'catalog/api.srp':wrappers,'catalog/types.srp':types,'types.srp':types}
    cases = []
    for label,units,bonus in (('nominal_importer_relative_record',7,3),
                              ('nominal_importer_relative_negative_units',-3,9),
                              ('nominal_importer_relative_zero',0,0)):
        entry = (imports + f'bind snapshot: record nested.Entry = catalog.pack({units});\n'
                 + f'print(catalog.score(snapshot,{bonus}));\n')
        cases.append(exec_case(label,entry,files,2*units+bonus))
    wrong = imports + 'bind value = new root.Entry { units: 7 };\nprint(catalog.score(value,3));\n'
    cases.append(broken_case('nominal_root_basename_is_not_nested_type',wrong,files,'E0015','main.srp'))
    hidden = imports + 'bind value = new catalog.Entry { units: 7 };\nprint(value->units);\n'
    cases.append(broken_case('nominal_nested_type_not_reexported',hidden,files,'E0071','main.srp'))
    return cases


def privacy():
    imports = 'import "records/vault.srp" as vault;\n'
    graphs = (
        ('nominal_private_return_type',
         'record Internal { amount: integer }\n'
         'pub pure funcra export_balance(n: integer) -> record Internal { return new Internal { amount: n }; }\n',
         'record Internal { amount: integer }\n'
         'pub pure funcra export_balance(n: integer) -> integer {\n'
         '    bind v = new Internal { amount: n }; return v->amount;\n}\n',
         'print(vault.export_balance(16));\n',16),
        ('nominal_private_variant_payload',
         'record Node { offset: integer }\npub variant Signal { Quiet, Pulse(record Node) }\n',
         'record Node { offset: integer }\npub variant Signal { Quiet, Pulse(integer) }\n'
         'pub pure funcra signal(n: integer) -> variant Signal {\n'
         '    bind internal = new Node { offset: n }; return new Signal::Pulse(internal->offset);\n}\n',
         'match on vault.signal(-6) { case Quiet { print(0); } case Pulse(amount) { print(amount); } }\n',-6),
        ('nominal_nested_private_array_element',
         'record Coordinate { x: integer }\npub record Panel { points: array<record Coordinate, 2> }\n',
         'record Coordinate { x: integer }\npub record Panel { points: array<integer, 2> }\n'
         'pub pure funcra positions() -> record Panel {\n'
         '    bind p = new Coordinate { x: 4 }; return new Panel { points: [array: p->x, 8] };\n}\n',
         'bind p = vault.positions();\nprint(p->points[0],p->points[1]);\n','4 8'),
    )
    cases = []
    for label,bad,good,call,expected in graphs:
        cases.append(broken_case(label + '_broken',imports,{'records/vault.srp':bad},
                                 'E0041','records/vault.srp'))
        cases.append(exec_case(label + '_repaired',imports+call,{'records/vault.srp':good},expected))
    return cases


def exported_variants():
    declaration = ('pub record Reading { count: integer }\n'
                   'pub variant Packet { Missing, Reading(record Reading) }\n'
                   'pub pure funcra normalize(p: variant Packet, shift: integer) -> integer {\n'
                   '    match on p { case Missing { return -1; }\n'
                   '       case Reading(value) { return value->count + shift; } }\n}\n')
    imports = 'import "stream/a.srp" as source;\nimport "./stream/a.srp" as same;\n'
    files = {'stream/a.srp':declaration}
    cases = []
    for label,n,shift in (('nominal_exported_variant_record_payload',3,7),
                          ('nominal_exported_variant_negative_payload',-8,-6)):
        entry = (imports + f'bind v: variant source.Packet = new same.Packet::Reading(new same.Reading {{ count: {n} }});\n'
                 + f'print(source.normalize(v,{shift}));\n')
        cases.append(exec_case(label,entry,files,n+shift))
    cases.append(exec_case('nominal_exported_variant_nullary_case',
                           imports+'print(source.normalize(new same.Packet::Missing(),6));\n',files,-1))
    wrong = ('import "stream/a.srp" as source;\nimport "stream/b.srp" as other;\n'
             'print(source.normalize(new other.Packet::Missing(),0));\n')
    cases.append(broken_case('nominal_variant_distinct_origin_even_identical_tags',wrong,
                             {**files,'stream/b.srp':declaration},'E0015','main.srp'))
    return cases


def generate():
    return [
        row('record-identity','Distinguish canonical aliases from identical record layouts',
            'Two aliases of the same file identify the same type; identically shaped records '
            'defined in a different file do not.',aliases()),
        row('relative-public-types','Resolve an exported type through the importer-relative graph',
            'A public wrapper refers to the type next to its own file. The same basename in '
            'the entry directory does not share that type and importing a file does not re-export its aliases.',
            relative_types()),
        row('private-nominal-leaks','Repair private types escaping through public nested declarations',
            'Keep the implementation types private while exposing only valid public interface shapes.',
            privacy()),
        row('qualified-variant-payload','Construct qualified variant tags and consume their nominal payloads',
            'Qualified constructors preserve the variant identity of their source module. '
            'Identical tags in independent modules are not interchangeable.',exported_variants()),
    ]


if __name__ == '__main__':
    raise SystemExit(main(description=__doc__,data=DATA,generate=generate))
