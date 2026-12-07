"""Audit provenance for the reviewed alpha.1 candidate inventory in one pass."""

import argparse
from collections import Counter
from functools import partial
import hashlib
from pathlib import Path
import re

import combinatorics_corpus
import exec_corpus
import lexical_compatibility_corpus
import lifetime_control_corpus
import modular_fibonacci_corpus
import module_corpus
import module_runtime_corpus
import native_parity_corpus
import population_variance_corpus
import quadratic_symbols_corpus
import raw_text_migration_corpus
import release_corpus as release
import signed_division_corpus
import source_provenance as source
import text_matching_corpus


# Explicit catalogue: never silently skip an absent corpus, nor auto-load code
# or treat newly dropped JSONL files as reviewed source definitions.
STANDARD = (
    ('collection-release', release),
    ('combinatorics', combinatorics_corpus),
    ('lexical-compatibility', lexical_compatibility_corpus),
    ('lifetime-control', lifetime_control_corpus),
    ('modular-fibonacci', modular_fibonacci_corpus),
    ('module-boundaries', module_corpus),
    ('population-variance', population_variance_corpus),
    ('quadratic-symbols', quadratic_symbols_corpus),
    ('raw-text-migration', raw_text_migration_corpus),
    ('signed-division', signed_division_corpus),
    ('text-matching', text_matching_corpus),
)
READERS = {
    **{name: partial(module.check, module.DATA) for name, module in STANDARD},
    'exec-routing': partial(exec_corpus.checked, exec_corpus.DATA),
    'module-runtime': partial(module_corpus.check, module_runtime_corpus.DATA,
                              module_runtime_corpus.generate),
    'native-parity': partial(native_parity_corpus.check, native_parity_corpus.DATA),
}
MAX_SOURCE_BYTES = 4 * 1024 * 1024
RECORD_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,127}\Z')


def collect(corpora):
    """Normalize only the documented native and standard citation formats."""
    if set(corpora) != set(READERS):
        raise ValueError('audit requires the full reviewed alpha.1 inventory')
    pin = release.PIN
    references = []
    ids = set()
    for corpus, (rows, digest) in sorted(corpora.items()):
        if not rows or release.sha(release.bytes_for(rows)) != digest:
            raise ValueError(f'{corpus}: canonical corpus digest mismatch')
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError(f'{corpus}: invalid record')
            record_id = row.get('id')
            if not isinstance(record_id, str) or not RECORD_ID.fullmatch(record_id):
                raise ValueError(f'{corpus}: invalid record ID')
            context = f'{corpus}/{record_id}'
            if record_id in ids:
                raise ValueError(f'{context}: duplicate record')
            ids.add(record_id)
            if row.get('compiler') != pin:
                raise ValueError(f'{context}: compiler pin mismatch')
            if row.get('license_status') != 'pending_review' or row.get('validation') != {'status': 'pending'}:
                raise ValueError(f'{context}: candidate cannot self-certify')
            if corpus == 'native-parity':
                if 'provenance' in row:
                    raise ValueError(f'{context}: ambiguous native citation format')
                entries = [row.get('source_reference')]
            else:
                provenance = row.get('provenance')
                if ('source_reference' in row or not isinstance(provenance, dict)
                        or provenance.get('kind') != 'original_generated'
                        or not isinstance(provenance.get('oracle'), str)
                        or not provenance['oracle'].strip()):
                    raise ValueError(f'{context}: invalid citation provenance')
                entries = provenance.get('source_references')
            if not isinstance(entries, list) or not entries:
                raise ValueError(f'{context}: missing source references')
            paths = set()
            for entry in entries:
                if not isinstance(entry, dict) or set(entry) != {'url', 'git_blob_sha'}:
                    raise ValueError(f'{context}: malformed citation')
                claimed = entry['git_blob_sha']
                if not isinstance(claimed, str) or not source.SHA.fullmatch(claimed):
                    raise ValueError(f'{context}: malformed blob SHA')
                try:
                    path = source.reference_path(entry['url'], pin['commit'])
                except ValueError as error:
                    raise ValueError(f'{context}: {error}') from error
                if path in paths:
                    raise ValueError(f'{context}: duplicate source citation {path}')
                paths.add(path)
                references.append(source.Reference(corpus, record_id, pin['commit'], path, claimed))
    return references


def checked_tree(repo):
    if source.git(repo, 'rev-parse', '--show-object-format').strip() != b'sha1':
        raise ValueError('expected Git SHA-1 object format for the published compiler pin')
    pinned = release.PIN['commit']
    tag = release.TARGET['tag']
    peeled = source.git(repo, 'rev-parse', '--verify', f'refs/tags/{tag}^{{commit}}').strip()
    if peeled != pinned.encode('ascii'):
        raise ValueError(f'{tag}: tag does not resolve to the pinned compiler commit')
    return source.tree_entries(source.git(repo, 'ls-tree', '-r', '--full-tree', '-z', pinned))

def verify_blob_contents(repo, object_ids):
    """Recompute Git object identity from each unique cited payload."""
    for oid in sorted(set(object_ids)):
        declared = source.git(repo, 'cat-file', '-s', oid).strip()
        if not declared.isdigit() or len(declared) > 7 or int(declared) > MAX_SOURCE_BYTES:
            raise ValueError(f'cited blob size outside the audit bound: {oid}')
        payload = source.git(repo, 'cat-file', 'blob', oid)
        if len(payload) != int(declared):
            raise ValueError(f'cited blob size disagrees with payload: {oid}')
        header = f'blob {len(payload)}\0'.encode('ascii')
        # Git's published SHA-1 object name is checked for correspondence;
        # it is not an independent trust signature or license attestation.
        observed = hashlib.sha1(usedforsecurity=False)
        observed.update(header)
        observed.update(payload)
        if observed.hexdigest() != oid:
            raise ValueError(f'cited blob payload disagrees with Git object name: {oid}')



def audit(repo, *, archive=None):
    corpora = {name: read() for name, read in READERS.items()}
    references = collect(corpora)
    rows = source.verify_references(references, {release.PIN['commit']: checked_tree(repo)})
    source.check_objects(repo, [row['blob_sha'] for row in rows])
    verify_blob_contents(repo, [row['blob_sha'] for row in rows])
    counts = Counter(row['corpus'] for row in rows)
    unique = {row['blob_sha'] for row in rows}
    return {
        'schema_version': 1,
        'compiler_tag': release.TARGET['tag'],
        'compiler': release.PIN,
        'corpora': {
            name: {'records': len(records), 'corpus_sha256': digest, 'references': counts[name]}
            for name, (records, digest) in sorted(corpora.items())
        },
        'reference_count': len(rows),
        'unique_compiler_paths': len({row['path'] for row in rows}),
        'distinct_git_blobs': len(unique),
        'references': rows,
        'archive_identity': source.inspect_archive(archive, release.TARGET) if archive else None,
        'compiler_execution': False,
        'license_approval': False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('compiler_repo', type=Path, help='Scarp Git repository containing v0.0.8-alpha.1')
    parser.add_argument('--archive', type=Path, help='optional official Linux x86-64 alpha.1 archive')
    parser.add_argument('--report', type=Path, help='write JSON to a new file instead of stdout')
    args = parser.parse_args()
    report = release.canonical(audit(args.compiler_repo, archive=args.archive)) + '\n'
    if args.report:
        with args.report.open('xb') as stream:
            stream.write(report.encode('utf-8'))
    else:
        print(report, end='')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
