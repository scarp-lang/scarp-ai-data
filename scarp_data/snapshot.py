"""Build immutable, reviewed JSONL snapshots; no remote publishing side effects."""
import json
import re
import shutil
import tempfile
from collections import Counter
from pathlib import Path
from .core import LOCK, HEX, canonical, digest, check_all, file_hash, read_jsonl, write_jsonl

from .snapshot_layout import SPLITS, verify_layout, verify_manifest_shape
REVISION = re.compile(r'v[1-9][0-9]*(?:\.[0-9]+){0,2}\Z')
LICENSES = {'Apache-2.0', 'MIT', 'CC0-1.0', 'CC-BY-4.0', 'BSD-2-Clause', 'BSD-3-Clause'}


def read_object(path):
    def unique(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError('duplicate JSON key: ' + key)
            obj[key] = value
        return obj
    def invalid_constant(value):
        raise ValueError('non-JSON numeric constant: ' + value)
    return json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=unique, parse_constant=invalid_constant)


def write_object(path, obj):
    Path(path).write_bytes((canonical(obj) + '\n').encode('utf-8'))


def candidate_digest(records):
    return digest("".join(canonical(r) + "\n" for r in sorted(records, key=lambda r: r["id"])))


def read_candidate(path):
    before = file_hash(path)
    records = check_all(read_jsonl(path))
    if not records or before != file_hash(path):
        raise ValueError('empty or changed candidate file')
    if before != candidate_digest(records):
        raise ValueError('candidate file must use canonical JSONL sorted by ID')
    return records, before


def review_template(candidate, destination):
    records, source_hash = read_candidate(candidate)
    with Path(destination).open('x', encoding='utf-8', newline='\n') as f:
        f.write(canonical({'schema_version': 1, 'input_sha256': source_hash,
            'reviewer': '', 'records': {r['id']: {'license': None, 'approved': False} for r in records}}) + '\n')


def verify_evidence(records, source_hash, report, review):
    ids = {r['id'] for r in records}
    if (not isinstance(report, dict) or type(report.get('schema_version')) is not int
            or report['schema_version'] != 1 or report.get('input_sha256') != source_hash):
        raise ValueError('validation evidence does not match candidate bytes')
    a = report.get('compiler', {})
    if (a.get('compiler') != {k: LOCK[k] for k in ('version', 'commit')}
            or a.get('archive_sha256') != LOCK['linux_x64']['sha256']
            or not HEX.fullmatch(str(a.get('binary_sha256', '')))
            or not re.fullmatch(r'sha256:[0-9a-f]{64}', str(a.get('image', '')))):
        raise ValueError('invalid compiler evidence')
    results = report.get('results', [])
    if not isinstance(results, list) or len(results) != len(ids):
        raise ValueError('incomplete validation evidence')
    if any(not isinstance(r, dict) or not isinstance(r.get('id'), str) for r in results):
        raise ValueError('malformed validation result')
    by_id = {r['id']: r for r in results}
    if set(by_id) != ids or canonical(report.get('counts')) != canonical({'pass': len(ids)}):
        raise ValueError('not all candidates passed exactly once')
    for r in records:
        result = by_id[r['id']]
        if result.get('status') != 'pass' or canonical(result.get('actual')) != canonical(r['expected']) or canonical(result.get('expected')) != canonical(r['expected']):
            raise ValueError('incorrect validation result: ' + r['id'])
    if (not isinstance(review, dict) or type(review.get('schema_version')) is not int
            or review['schema_version'] != 1 or review.get('input_sha256') != source_hash
            or not isinstance(review.get('reviewer'), str) or not review['reviewer'].strip()):
        raise ValueError('missing human review or stale review')
    approvals = review.get('records', {})
    if not isinstance(approvals, dict) or set(approvals) != ids:
        raise ValueError('review must cover every record')
    for id_, item in approvals.items():
        if not isinstance(item, dict) or item.get('approved') is not True or item.get('license') not in LICENSES:
            raise ValueError('unapproved or unsupported license: ' + id_)
    return approvals


def build(candidate, report_path, review_path, revision, destination):
    if not REVISION.fullmatch(revision):
        raise ValueError('dataset revision must look like v1 or v1.1')
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    records, source_hash = read_candidate(candidate)
    report_hash, review_hash = file_hash(report_path), file_hash(review_path)
    report, review = read_object(report_path), read_object(review_path)
    if report_hash != file_hash(report_path) or review_hash != file_hash(review_path):
        raise ValueError('evidence changed while reading')
    approvals = verify_evidence(records, source_hash, report, review)
    counts = Counter(r['split'] for r in records)
    if set(counts) != set(SPLITS):
        raise ValueError('snapshot requires all three splits')
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix='.snapshot-', dir=destination.parent))
    try:
        files = {}
        for split in SPLITS:
            rows = []
            for r in sorted(records, key=lambda r: r['id']):
                if r['split'] != split:
                    continue
                row = dict(r, license_status='approved', license=approvals[r['id']]['license'],
                           validation={'status': 'pass', 'report_sha256': report_hash})
                rows.append(row)
            name = f'data/{split}.jsonl'
            write_jsonl(tmp/name, rows)
            files[name] = {'sha256': file_hash(tmp/name), 'records': len(rows)}
        (tmp/'evidence').mkdir()
        # Canonical copies differ from the original byte hashes if source formatting differs.
        # Keep exact evidence bytes instead; verify again before commit.
        for path, name, expected in ((report_path,'validation.json',report_hash),(review_path,'review.json',review_hash)):
            dest = tmp/'evidence'/name
            shutil.copyfile(path,dest)
            if file_hash(dest) != expected:
                raise ValueError('evidence changed during snapshot')
            files[f'evidence/{name}'] = {'sha256': expected}
        card = ('---\nlanguage:\n- en\npretty_name: Scarp AI Data\nconfigs:\n- config_name: default\n  data_files:\n'
                + ''.join(f'  - split: {s}\n    path: data/{s}.jsonl\n' for s in SPLITS)
                + '---\n\n# Scarp AI Data '+revision+'\n\n'
                + f'Compiler: `{LOCK["version"]}` (`{LOCK["commit"]}`).\n\n'
                + 'Original generated programming exercises with recorded executable checks and maintainer review. '
                + 'Licenses are recorded individually; see the manifest and evidence. '
                + 'The evaluation splits are public; they are not a secret benchmark. '
                + 'Parameterized exercises may be closely related within a split; semantic diversity is not guaranteed.\n\n'
                + '| Split | Records |\n| --- | ---: |\n' + ''.join(f'| {s} | {counts[s]} |\n' for s in SPLITS))
        (tmp/'README.md').write_bytes(card.encode('utf-8'))
        files['README.md'] = {'sha256': file_hash(tmp/'README.md')}
        manifest = {'schema_version': 1, 'revision': revision, 'compiler': report['compiler'],
                    'candidate_sha256': source_hash, 'records': len(records), 'splits': dict(counts),
                    'licenses': dict(Counter(item['license'] for item in approvals.values())), 'files': files}
        write_object(tmp/'manifest.json', manifest)
        verify_snapshot(tmp)
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(destination)
        tmp.rename(destination)
        return manifest
    finally:
        if tmp.exists():
            shutil.rmtree(tmp)


def verify_snapshot(path):
    path = Path(path)
    verify_layout(path)
    m = read_object(path/'manifest.json')
    verify_manifest_shape(m)
    for name, info in m['files'].items():
        file = path/name
        if file.is_symlink() or not file.is_file() or file_hash(file) != info.get('sha256'):
            raise ValueError('file digest mismatch: ' + name)
    rows = []
    for split in SPLITS:
        name = f'data/{split}.jsonl'
        part = read_jsonl(path/name)
        if len(part) != m['files'][name]['records'] or len(part) != m['splits'][split] or any(r['split'] != split for r in part):
            raise ValueError('split mismatch: ' + split)
        rows.extend(part)
    if len(rows) != m['records'] or len({r['id'] for r in rows}) != len(rows):
        raise ValueError('snapshot count or ID mismatch')
    if not REVISION.fullmatch(str(m.get('revision',''))):
        raise ValueError('invalid snapshot revision')
    report = read_object(path/'evidence/validation.json')
    review = read_object(path/'evidence/review.json')
    approvals = review.get('records', {})
    original = []
    for row in rows:
        if (row.get('license_status') != 'approved' or row.get('license') != approvals.get(row['id'], {}).get('license')
                or row.get('validation') != {'status':'pass','report_sha256':m['files']['evidence/validation.json']['sha256']}):
            raise ValueError('published metadata mismatch')
        r = dict(row); del r['license']; r['license_status'] = 'pending_review'; r['validation'] = {'status':'pending'}
        original.append(r)
    check_all(original)
    if candidate_digest(original) != m['candidate_sha256']:
        raise ValueError('snapshot records do not match the original candidate digest')
    verify_evidence(original, m['candidate_sha256'], report, review)
    if m['compiler'] != report['compiler'] or m['licenses'] != dict(Counter(r['license'] for r in rows)):
        raise ValueError('manifest metadata mismatch')
    verify_layout(path)
    return m
