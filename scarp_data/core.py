"""Deterministic records, strict validation, and leakage controls."""
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = json.loads((ROOT / 'config/compiler.json').read_text(encoding='utf-8'))
MAX_TEXT = 65536
HEX = re.compile(r'[0-9a-f]{64}\Z')
FIELDS = {'schema_version','id','category','difficulty','family','split','prompt','code',
          'stdin','expected','compiler','provenance','license_status','validation'}

def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)

def digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()

def identity(record):
    return 'srp-' + digest(canonical({k: record[k] for k in ('family','prompt','code','stdin')}))

def split_for(family):
    group = {'grouping':'precedence', 'negative_division':'integer_division',
             'comparison_true':'comparison', 'skip_loop':'sum_loop',
             'string_equality':'string_literal', 'array_decimal':'decimal_sum'}.get(family, family)
    # Reserve a complete semantic group for the initial held-out test set.
    if group == 'comparison': return 'test'
    n = int(digest('scarp-split-v1:' + group)[:8], 16) % 100
    return 'train' if n < 80 else 'validation' if n < 90 else 'test'

def make(family, prompt, code, stdout, difficulty='beginner', stdin='', category='code_generation', exit_code=0, stderr=''):
    record = dict(schema_version=1, category=category, difficulty=difficulty, family=family,
                  split=split_for(family), prompt=prompt, code=code, stdin=stdin,
                  expected=dict(exit_code=exit_code, stdout=stdout, stderr=stderr),
                  compiler={k: LOCK[k] for k in ('version','commit')},
                  provenance={'kind':'original_generated','generator':'scarp_data.generate:v1'},
                  license_status='pending_review', validation={'status':'pending'})
    record['id'] = identity(record)
    return record

def check(record):
    if not isinstance(record, dict) or set(record) != FIELDS:
        raise ValueError('record fields do not match schema')
    if type(record['schema_version']) is not int or record['schema_version'] != 1:
        raise ValueError('unsupported schema')
    if record['compiler'] != {k: LOCK[k] for k in ('version','commit')}:
        raise ValueError('compiler pin mismatch')
    if record['category'] not in ('code_generation','diagnostic') or record['difficulty'] not in ('beginner','intermediate','advanced'):
        raise ValueError('invalid category or difficulty')
    for key in ('family','prompt','code','stdin'):
        val = record[key]
        if not isinstance(val,str) or len(val.encode('utf-8')) > MAX_TEXT or '\x00' in val:
            raise ValueError('invalid text: ' + key)
    if not re.fullmatch(r'[a-z][a-z0-9_]{0,63}',record['family']) or not record['prompt'].strip() or not record['code'].strip():
        raise ValueError('empty or invalid required text')
    if record['split'] != split_for(record['family']):
        raise ValueError('family split mismatch')
    e = record['expected']
    if not isinstance(e,dict) or set(e) != {'exit_code','stdout','stderr'} or type(e['exit_code']) is not int or not 0 <= e['exit_code'] <= 125:
        raise ValueError('invalid expected outcome')
    for k in ('stdout','stderr'):
        if not isinstance(e[k],str) or len(e[k].encode('utf-8')) > MAX_TEXT:
            raise ValueError('invalid expected stream')
    if record['provenance'] != {'kind':'original_generated','generator':'scarp_data.generate:v1'}:
        raise ValueError('unsupported provenance')
    if record['license_status'] != 'pending_review' or record['validation'] != {'status':'pending'}:
        raise ValueError('candidate cannot self-certify')
    if record['id'] != identity(record):
        raise ValueError('record ID mismatch')

# Conservative lexical fingerprint: masks literal values while preserving the
# surrounding syntax. It is a leakage guard, not a semantic equivalence test.
TOKENS = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|[0-9]+(?:\.[0-9]+)?[dD]?|[A-Za-z_][A-Za-z_0-9]*|[^\s]')

def shape(code):
    tokens = []
    for match in TOKENS.finditer(code):
        token = match.group()
        if token.startswith('//'): continue
        if token.startswith('"'): token = '<string>'
        elif token[0].isdigit(): token = '<decimal>' if token.endswith(('d','D')) else '<number>'
        tokens.append(token)
    return digest(canonical(tokens))

def check_all(records):
    ids, programs, shapes = set(), set(), {}
    for r in records:
        check(r)
        key = digest(canonical([r['code'].strip(),r['stdin']]))
        if r['id'] in ids or key in programs:
            raise ValueError('duplicate ID or program: ' + r['id'])
        fingerprint = shape(r['code'])
        if fingerprint in shapes and shapes[fingerprint] != r['split']:
            raise ValueError('cross-split lexical template overlap: ' + r['id'])
        shapes[fingerprint] = r['split']
        ids.add(r['id']); programs.add(key)
    return records

def read_jsonl(path):
    def unique(pairs):
        result = {}
        for k,v in pairs:
            if k in result: raise ValueError('duplicate JSON key: ' + k)
            result[k] = v
        return result
    def invalid_constant(value):
        raise ValueError('non-JSON numeric constant: ' + value)
    with Path(path).open(encoding='utf-8') as f:
        return [json.loads(line, object_pairs_hook=unique, parse_constant=invalid_constant) for line in f if line.strip()]

def write_jsonl(path, records):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_bytes(''.join(canonical(r)+'\n' for r in records).encode('utf-8'))
    temp.replace(path)

def file_hash(path):
    with Path(path).open('rb') as f:
        h = hashlib.sha256()
        for block in iter(lambda:f.read(65536), b''): h.update(block)
        return h.hexdigest()
