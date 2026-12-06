"""Original v0.0.8-alpha.1 candidates: collections, numerics, and diagnostic repairs.

Generation is deterministic. Expected outcomes are independent Python oracles,
not compiler execution evidence. No network, publication, or license approval
is performed by generation/checking.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys
import release_numeric
import release_diagnostics
from compatibility import TARGET, BASELINE, canonical, build_image, attest, valid_outcome, HEX, IMAGE

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'datasets' / 'v008-collection-candidates.jsonl'
PIN = {k: TARGET[k] for k in ('version', 'commit')}
SOURCE = 'https://github.com/scarp-lang/scarp/blob/' + PIN['commit'] + '/'
LOOKUP = 'tests/v008_collection_lookup.rs'
GENERIC = 'tests/generic_functions.rs'
MAP = 'tests/source_map_operations.rs'
DIAG = 'src/diagnostics.rs'
CLI = 'docs/reference/cli.md'
SOURCE_BLOBS = {
    LOOKUP: 'b115cc6229ecd5fbafb8aad16b5b9ff85c09344d',
    GENERIC: '5c7766ad41bdfe7f443bbcf772d8a4758e3e95a8',
    MAP: '97cf2d19aeb79e5b5164ec3a9ac497c5ddc5a958',
    DIAG: 'a0d2015a154779e124f9eeee9f6fbabd4c21ae4b',
    CLI: 'ee3cc811e0f0b8eac80116d9bdcc767de522c25c',
    'tests/source_typed_maps.rs': 'a236d983d107770122227ed86787723374f3a057',
    **release_numeric.SOURCE_BLOBS,
    **release_diagnostics.SOURCE_BLOBS,
}
RUN_ARGS = ['exec', '--max-steps', '100000', '--', '/input.srp']
VERIFY_ARGS = ['verify', '--diagnostic-format=json', '--', '/input.srp']
MAX_BYTES = 65536


def sha(data):
    return hashlib.sha256(data).hexdigest()


def bytes_for(rows):
    return ''.join(canonical(r) + '\n' for r in rows).encode('utf-8')


def text(value):
    if type(value) is bool:
        return str(value).lower()
    if type(value) is int and -(2**63) <= value < 2**63:
        return str(value)
    if type(value) is str:
        return json.dumps(value, ensure_ascii=False)
    raise ValueError('unsupported Scarp scalar literal')


def out(*values):
    return ' '.join(str(v).lower() if type(v) is bool else str(v) for v in values) + '\n'


def literal_collection(kind, typ, values):
    if kind not in ('list', 'array'):
        raise ValueError('unknown collection')
    return '[' + kind + ': ' + (', '.join(map(text, values)) if values else '<' + typ + '>') + ']'


def literal_map(key_type, value_type, entries):
    return '[map: ' + (', '.join(text(k) + ': ' + text(v) for k, v in entries)
                      if entries else f'<{key_type}, {value_type}>') + ']'


def success(stdout):
    return {'mode':'exec_exact', 'exit_code':0, 'stdout':stdout, 'stderr':''}


def failure(code):
    return {'mode':'verify_diagnostic', 'exit_code':1, 'stdout':'', 'diagnostic_code':code}


def record(slug, category, title, contract, difficulty, refs, cases, reference=None):
    result = {'schema_version':1, 'id':'scarp-v008-'+slug, 'category':category,
              'title':title, 'contract':contract, 'difficulty':difficulty,
              'compiler':dict(PIN), 'license_status':'pending_review',
              'validation':{'status':'pending'}, 'intended_use':'training_candidate',
              'provenance':{'kind':'original_generated', 'oracle':'release_corpus:v1',
                            'source_references':[{'url':SOURCE+p,'git_blob_sha':SOURCE_BLOBS[p]} for p in refs]},
              'cases':cases}
    if reference is not None:
        result['reference'] = reference.strip()+'\n'
    return result


def option_output(expr):
    return f'bind answer = {expr};\nmatch on answer {{ case None {{ print("missing"); }} case Some(v) {{ print("found", v); }} }}\n'


def lookup_oracle(xs, idx):
    # Explicitly exclude Python's negative indexing semantics.
    return out('found', xs[idx]) if 0 <= idx < len(xs) else out('missing')


def case(id_, args, harness, expected):
    return {'id':id_, 'arguments':args, 'harness':harness, 'expected':success(expected)}


def generate():
    rows=[]
    ref='''pure funcra inspect_at<T>(xs: list<T>, index: integer) -> option<T> {
    return list_get(xs, index);
}'''
    vals=[('empty',[],0),('negative',[8,0,-2],-1),('first',[9,0],0),('last',[1,2,-7],2),
          ('one_past',[3,4],2),('minimum',[0],-2**63),('maximum',[1],2**63-1),('zero_value',[0],0)]
    cases=[case(i,{'values':xs,'index':str(n)},option_output(f'inspect_at({literal_collection("list","integer",xs)}, {text(n)})'),lookup_oracle(xs,n)) for i,xs,n in vals]
    rows.append(record('safe-list-index','code_generation','Safe generic list indexing',
        'Return Some(element) for a valid zero-based integer index, otherwise None. A negative index is invalid even when the list is nonempty. Do not treat zero as missing or change the input. Use list_get in a generic function.',
        'intermediate',[LOOKUP],cases,ref))
    ref='''pure funcra signal_at<T>(items: array<T, 3>, index: integer) -> option<T> {
    return array_get(items, index);
}'''
    vals=[('first_false',[False,True,True],0),('middle_true',[False,True,False],1),('last_false',[True,True,False],2),
          ('negative',[True,False,True],-1),('one_past',[False,False,True],3),('far',[False,True,False],100),
          ('strings',['red','green','blue'],1),('empty_string',['','x','y'],0)]
    cases=[]
    for i,xs,n in vals:
        typ='boolean' if type(xs[0]) is bool else 'string'
        cases.append(case(i,{'values':xs,'index':str(n)},option_output(f'signal_at({literal_collection("array",typ,xs)}, {text(n)})'),lookup_oracle(xs,n)))
    rows.append(record('fixed-array-signal','code_generation','Optional fixed-array signal lookup',
        'For a fixed array of length three, use a generic function and array_get to return the element as Some when the index is valid, otherwise None. False and the empty string must be distinguishable from absence.',
        'intermediate',[LOOKUP,GENERIC],cases,ref))
    ref='''pure funcra fetch_value<K: MapKey, V>(items: map<K, V>, key: K) -> option<V> {
    return map_get(items, key);
}'''
    vals=[('integer_present','integer','string',[(7,'seven'),(-2,'minus')],-2),
          ('integer_missing','integer','string',[(7,'seven')],0),('boolean_false','boolean','integer',[(False,0),(True,8)],False),
          ('boolean_missing','boolean','integer',[(True,7)],False),('string_false','string','boolean',[('ready',False)],'ready'),
          ('string_case','string','boolean',[('ready',True)],'Ready'),('unicode','string','integer',[('é',4),('e\u0301',9)],'e\u0301'),
          ('empty','string','integer',[],'')]
    cases=[]
    for i,kt,vt,entries,k in vals:
        mapping=dict(entries); expected=out('found',mapping[k]) if k in mapping else out('missing')
        cases.append(case(i,{'key_type':kt,'value_type':vt,'entries':entries,'key':k},option_output(f'fetch_value({literal_map(kt,vt,entries)}, {text(k)})'),expected))
    # JSON roundtrip: convert tuple entry pairs into canonical arrays in metadata.
    for c in cases: c['arguments']['entries']=[list(pair) for pair in c['arguments']['entries']]
    rows.append(record('generic-map-lookup','code_generation','Generic map lookup across supported key types',
        'Return an Option containing the value for the exact key using one generic function with a MapKey constraint. Support integer, boolean and string keys. Missing keys return None. Do not conflate present zero or false with absence.',
        'advanced',[LOOKUP,GENERIC],cases,ref))
    ref='''pure funcra read_cell(items: map<string, list<integer>>, key: string, index: integer) -> option<integer> {
    bind found = map_get(items, key);
    match on found {
        case None { return new option<integer>::None(); }
        case Some(xs) { return list_get(xs, index); }
    }
}'''
    vals=[('missing_key',[('a',[5])],'b',0),('empty_list',[('a',[])],'a',0),('present_zero',[('a',[0,2])],'a',0),
          ('last',[('a',[1,8,3])],'a',2),('negative',[('a',[8])],'a',-1),('one_past',[('a',[8])],'a',1),
          ('multiple_keys',[('a',[1]),('b',[9,8])],'b',1),('empty_map',[],'a',0)]
    cases=[]
    for i,entries,k,n in vals:
        m='[map: '+(', '.join(text(key)+': '+literal_collection('list','integer',xs) for key,xs in entries) if entries else '<string, list<integer>>')+']'
        mapping=dict(entries); expected=lookup_oracle(mapping[k],n) if k in mapping else out('missing')
        cases.append(case(i,{'entries':[[key,xs] for key,xs in entries],'key':k,'index':str(n)},option_output(f'read_cell({m}, {text(k)}, {text(n)})'),expected))
    rows.append(record('nested-cell-lookup','code_generation','Compose safe map and list lookups',
        'Given a map of string keys to integer lists, return Some of the selected cell only if both the key and the index exist. Return None for a missing key or invalid index, including empty lists. Use map_get and list_get without unchecked indexing.',
        'advanced',[LOOKUP,'tests/source_typed_maps.rs',MAP],cases,ref))
    ref='''pure funcra insert_missing(items: map<string, integer>, key: string, value: integer) -> map<string, integer> {
    bind old = map_get(items, key);
    match on old {
        case None { return map_set(items, key, value); }
        case Some(_) { return items; }
    }
}'''
    vals=[('empty',[],'a',9),('present_zero',[('a',0)],'a',7),('present_negative',[('a',-9)],'a',0),
          ('new_key',[('a',1)],'b',2),('case_sensitive',[('A',1)],'a',2),('unicode',[('é',1)],'e\u0301',2),
          ('empty_key',[('x',3)],'',0),('unchanged',[('a',1),('b',2)],'b',99)]
    cases=[]
    for i,entries,k,v in vals:
        m=literal_map('string','integer',entries); original=dict(entries); updated=dict(original); updated.setdefault(k,v)
        probes=list(dict.fromkeys([a for a,b in entries]+[k]))
        harness=f'bind original = {m};\nbind updated = insert_missing(original, {text(k)}, {text(v)});\nprint(map_len(original), map_len(updated));\n'
        expected=out(len(original),len(updated))
        for probe in probes:
            # Check every prior entry and the new key, in both persistent snapshots.
            literal=text(probe)
            harness+=f'print(map_contains(original, {literal}), map_get_or(original, {literal}, 0), map_get_or(updated, {literal}, 0));\n'
            expected+=out(probe in original,original.get(probe,0),updated[probe])
        cases.append(case(i,{'entries':[list(p) for p in entries],'key':k,'value':str(v)},harness,expected))
    rows.append(record('persistent-insert-missing','code_generation','Insert only missing map keys',
        'Given a persistent string-to-integer map, insert the supplied value only when the exact key is absent. Keep all existing values, including zero and negatives, and preserve the original map. Use map_get and map_set.',
        'advanced',[LOOKUP,MAP],cases,ref))
    # Original diagnostic programs, grounded in compiler unit-test diagnostic kinds.
    repairs=[
        ('list-index-type','List index must be an integer','E0015','bind xs = [list: 4, 9];\nprint(list_get(xs, "1"));', 'bind xs = [list: 4, 9];\nassert(list_get(xs, 1) == new option<integer>::Some(9));\nprint("ok");', 'Pass an integer index, not a string.'),
        ('array-index-type','Array index must be an integer','E0015','bind xs = [array: 8, 3];\nprint(array_get(xs, false));','bind xs = [array: 8, 3];\nassert(array_get(xs, 0) == new option<integer>::Some(8));\nprint("ok");','Use integer 0 rather than a Boolean index.'),
        ('map-key-type','Map query key must match the map key type','E0015','bind xs = [map: 5: true];\nprint(map_get(xs, "5"));','bind xs = [map: 5: true];\nassert(map_get(xs, 5) == new option<boolean>::Some(true));\nprint("ok");','Query the integer-keyed map using an integer key.'),
        ('list-arity','List lookup takes two arguments','E0024','bind xs = [list: 3, 4];\nprint(list_get(xs, 0, 1));','bind xs = [list: 3, 4];\nassert(list_get(xs, 0) == new option<integer>::Some(3));\nprint("ok");','Remove the third argument.'),
        ('array-arity','Array lookup requires an index','E0024','bind xs = [array: 5, 7];\nprint(array_get(xs));','bind xs = [array: 5, 7];\nassert(array_get(xs, 1) == new option<integer>::Some(7));\nprint("ok");','Provide the missing integer index.'),
        ('map-arity','Map lookup requires a key','E0024','bind xs = [map: "north": 12];\nprint(map_get(xs));','bind xs = [map: "north": 12];\nassert(map_get(xs, "north") == new option<integer>::Some(12));\nprint("ok");','Supply the missing string key.'),
        ('generic-key-constraint','Generic map keys require MapKey','E0081','pure funcra size_of<K, V>(xs: map<K,V>) -> integer { return map_len(xs); }','pure funcra size_of<K: MapKey, V>(xs: map<K,V>) -> integer { return map_len(xs); }\nassert(size_of([map: "a": 3]) == 1);\nprint("ok");','Declare the MapKey constraint on K.'),
        ('generic-key-float','MapKey excludes float','E0086','pure funcra retain<K: MapKey>(key: K) -> K { return key; }\nretain::<float>(1.0);','pure funcra retain<K: MapKey>(key: K) -> K { return key; }\nassert(retain::<integer>(1) == 1);\nprint("ok");','Use a supported key type such as integer; float does not satisfy MapKey.'),
    ]
    for slug,title,code,broken,fixed,explanation in repairs:
        r=record(slug,'diagnostic_repair',title,explanation,'intermediate',[LOOKUP,GENERIC,DIAG,CLI],[
            {'id':'broken','source':broken+'\n','expected':failure(code)},
            {'id':'repaired','source':fixed+'\n','expected':success('ok\n')}])
        rows.append(r)
    rows.extend(release_numeric.generate(record, case, out))
    rows.extend(release_diagnostics.generate(record, failure, success))
    return sorted(rows,key=lambda r:r['id'])


def check(path):
    data=Path(path).read_bytes()
    if data != bytes_for(generate()):
        raise ValueError('candidate corpus is not the canonical generated content')
    rows=generate(); seen=set(); programs=set()
    for r in rows:
        if r['id'] in seen: raise ValueError('duplicate record')
        seen.add(r['id']); ids=set()
        for c in r['cases']:
            if c['id'] in ids: raise ValueError('duplicate case')
            ids.add(c['id']); src=program(r,c)
            if not src.strip() or len(src.encode())>MAX_BYTES or src in programs: raise ValueError('invalid or duplicate source')
            programs.add(src)
    return rows,sha(data)


def program(record, case):
    return record['reference']+'\n'+case['harness'] if 'reference' in record else case['source']


def no_duplicate(pairs):
    result={}
    for k,v in pairs:
        if k in result: raise ValueError('duplicate JSON key')
        result[k]=v
    return result


def reject_constant(x):
    raise ValueError('nonfinite JSON constant')


def decoded_diagnostic(stderr):
    # Accept a single JSON diagnostic only. Reject plain-text errors, multiple
    # objects, unstructured usage errors, wrong schema, and false/float versions.
    try:
        value=json.loads(stderr,object_pairs_hook=no_duplicate,parse_constant=reject_constant)
    except (ValueError, TypeError): return None
    if not isinstance(value,dict) or type(value.get('schema_version')) is not int or value['schema_version']!=1 or value.get('severity')!='error': return None
    if value.get('span_encoding')!='utf-8-bytes' or value.get('column_encoding')!='unicode-scalar' or type(value.get('position_base')) is not int or value['position_base']!=1: return None
    if not isinstance(value.get('message'),str) or not value['message'].strip(): return None
    code=value.get('code')
    return value if isinstance(code,str) and re.fullmatch(r'E[0-9]{4}',code) else None


def diagnostic_code(stderr):
    diagnostic = decoded_diagnostic(stderr)
    return diagnostic['code'] if diagnostic else None


def match_locations(expected, diagnostic):
    # Cases are single-file programs. Ignore the absolute staging directory
    # while demanding exact primary/related coordinates and one source owner.
    primary = diagnostic.get('primary')
    notes = diagnostic.get('related')
    if not isinstance(primary, dict) or not isinstance(notes, list) or len(notes) != len(expected['related']):
        return False
    owner = primary.get('path')
    if not isinstance(owner, str) or not owner.strip():
        return False
    for note in notes:
        if not isinstance(note, dict) or not isinstance(note.get('message'), str) or not note['message'].strip():
            return False
    locations = [primary, *(note.get('location') for note in notes)]
    for location, wanted in zip(locations, [expected['primary'], *expected['related']], strict=True):
        if (not isinstance(location, dict) or location.get('path') != owner
                or set(location) != {'path', 'span', 'start', 'end'}):
            return False
        # Canonical JSON rejects bool/float coordinates that compare equal to
        # integers in Python, and checks nested span/position shape exactly.
        observed = {key: location[key] for key in ('span', 'start', 'end')}
        if canonical(observed) != canonical(wanted):
            return False
    return True


def match_outcome(expected, actual):
    valid_outcome(actual)
    if 'status' in actual: return 'infrastructure_error'
    if expected['mode']=='exec_exact':
        return 'pass' if actual=={k:expected[k] for k in ('exit_code','stdout','stderr')} else 'fail'
    if expected['mode']!='verify_diagnostic': raise ValueError('unknown expectation mode')
    diagnostic = decoded_diagnostic(actual['stderr'])
    if (actual['exit_code'] != expected['exit_code'] or actual['stdout'] != expected['stdout']
            or diagnostic is None or diagnostic['code'] != expected['diagnostic_code']):
        return 'fail'
    if 'locations' in expected and not match_locations(expected['locations'], diagnostic):
        return 'fail'
    return 'pass'


def evaluate(rows, attestation, execute):
    attest(TARGET,attestation,execute,RUN_ARGS)
    # Preflight the static verifier independently. A valid source must not run.
    check=valid_outcome(execute(attestation['image'],VERIFY_ARGS,'','print(42);\n'))
    if check.get('exit_code')!=0 or check.get('stderr')!='' or '42' in check.get('stdout','').splitlines():
        raise ValueError('static verification preflight failed')
    bad=valid_outcome(execute(attestation['image'],VERIFY_ARGS,'','bind n: integer = "x";\n'))
    if match_outcome(failure('E0015'),bad)!='pass': raise ValueError('diagnostic preflight failed')
    results=[]
    for r in rows:
        outcomes=[]
        for c in r['cases']:
            expected=c['expected']; src=program(r,c)
            args=VERIFY_ARGS if expected['mode']=='verify_diagnostic' else RUN_ARGS
            actual=execute(attestation['image'],args,'',src)
            outcomes.append({'id':c['id'],'source_sha256':sha(src.encode()),'expected':expected,'actual':actual,'status':match_outcome(expected,actual)})
        results.append({'id':r['id'],'record_sha256':sha(canonical(r).encode()),'cases':outcomes,
                        'status':'pass' if all(c['status']=='pass' for c in outcomes) else 'fail'})
    return {'records':dict(Counter(r['status'] for r in results)), 'cases':dict(Counter(c['status'] for r in results for c in r['cases'])), 'results':results,
            'all_passed':bool(results) and all(r['status']=='pass' for r in results),'evidence_authenticity':'requires trusted execution and maintainer review'}


def verify_report(rows, digest, report):
    """Recompute report consistency; never certify external execution origin."""
    if digest!=sha(bytes_for(rows)):
        raise ValueError('corpus digest mismatch')
    fields={'schema_version','corpus_sha256','compiler','attestation','records','cases','results','all_passed','evidence_authenticity'}
    if (not isinstance(report,dict) or set(report)!=fields or type(report['schema_version']) is not int
            or report['schema_version']!=1 or report['corpus_sha256']!=digest or report['compiler']!=TARGET):
        raise ValueError('report identity mismatch')
    a=report['attestation']
    if (not isinstance(a,dict) or a.get('compiler')!=PIN or a.get('archive_sha256')!=TARGET['linux_x64']['sha256']
            or not isinstance(a.get('binary_sha256'),str) or not HEX.fullmatch(a['binary_sha256'])
            or not isinstance(a.get('image'),str) or not IMAGE.fullmatch(a['image'])):
        raise ValueError('report compiler attestation mismatch')
    results=report['results']
    if not isinstance(results,list) or len(results)!=len(rows): raise ValueError('report record count mismatch')
    rc,cc=Counter(),Counter()
    for row,result in zip(rows,results,strict=True):
        if (not isinstance(result,dict) or set(result)!={'id','record_sha256','cases','status'}
                or result['id']!=row['id'] or result['record_sha256']!=sha(canonical(row).encode())):
            raise ValueError('report record identity mismatch')
        cases=result['cases']
        if not isinstance(cases,list) or len(cases)!=len(row['cases']): raise ValueError('report case count mismatch')
        statuses=[]
        for case,outcome in zip(row['cases'],cases,strict=True):
            if (not isinstance(outcome,dict) or set(outcome)!={'id','source_sha256','expected','actual','status'}
                    or outcome['id']!=case['id'] or outcome['source_sha256']!=sha(program(row,case).encode())
                    or canonical(outcome['expected'])!=canonical(case['expected'])):
                raise ValueError('report case identity mismatch')
            status=match_outcome(case['expected'],outcome['actual'])
            if outcome['status']!=status: raise ValueError('report case status contradicts output')
            statuses.append(status); cc[status]+=1
        status='pass' if all(x=='pass' for x in statuses) else 'fail'
        if result['status']!=status: raise ValueError('report record status contradicts cases')
        rc[status]+=1
    passed=bool(results) and rc=={'pass':len(rows)}
    if (canonical(report['records'])!=canonical(dict(rc)) or canonical(report['cases'])!=canonical(dict(cc))
            or report['all_passed'] is not passed or report['evidence_authenticity']!='requires trusted execution and maintainer review'):
        raise ValueError('report summary mismatch')
    return {'records':dict(rc),'cases':dict(cc),'all_passed':passed,'evidence_authenticity':'not independently established'}


def inventory(rows):
    return {'records':len(rows),'cases':sum(len(r['cases']) for r in rows),'categories':dict(Counter(r['category'] for r in rows)), 'diagnostic_cases':sum(c['expected']['mode']=='verify_diagnostic' for r in rows for c in r['cases']),'compiler_verified_records':0,'license_approved_records':0}


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('command',choices=['generate','check','validate','verify-report']); p.add_argument('--input',type=Path,default=DATA); p.add_argument('--repo',type=Path); p.add_argument('--report',type=Path); p.add_argument('--base',default='ubuntu:24.04'); a=p.parse_args()
    if a.command=='generate':
        a.input.parent.mkdir(parents=True,exist_ok=True)
        # Never overwrite an existing differently generated corpus.
        data=bytes_for(generate())
        if a.input.exists():
            if a.input.read_bytes()!=data: raise FileExistsError(a.input)
        else:
            with a.input.open('xb') as stream: stream.write(data)
    rows,digest=check(a.input)
    if a.command=='verify-report':
        if not a.report: p.error('verify-report requires --report')
        report=json.loads(a.report.read_text(encoding='utf-8'),object_pairs_hook=no_duplicate,parse_constant=reject_constant)
        result=verify_report(rows,digest,report); print(canonical(result)); return 0 if result['all_passed'] else 1
    if a.command!='validate': print(canonical(inventory(rows))); return 0
    if not a.repo or not a.report: p.error('validate requires --repo and --report')
    if a.report.exists() or a.report.is_symlink(): raise FileExistsError(a.report)
    sys.path.insert(0,str(a.repo.resolve()))
    from scarp_data import runner
    from scarp_data.core import LOCK
    if LOCK!=BASELINE: raise ValueError('use the existing baseline repository runner')
    attestation=build_image(TARGET,a.base,runner.extract_binary)
    result=evaluate(rows,attestation,runner.run)
    if sha(a.input.read_bytes())!=digest: raise ValueError('candidate corpus changed during execution')
    report={'schema_version':1,'corpus_sha256':digest,'compiler':TARGET,'attestation':attestation,**result}
    verify_report(rows,digest,report)
    a.report.parent.mkdir(parents=True,exist_ok=True)
    with a.report.open('xb') as stream: stream.write((canonical(report)+'\n').encode())
    print(canonical({k:v for k,v in report.items() if k!='results'}))
    return 0 if result['all_passed'] else 1


if __name__=='__main__': raise SystemExit(main())
