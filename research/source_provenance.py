"""Check reviewed corpus citations against exact compiler Git trees and releases."""
import argparse
from collections import Counter
from dataclasses import dataclass
from io import BytesIO
import json
from pathlib import Path
import re
import stat
import subprocess
import sys
import tarfile

import contrastive
import release_corpus
from compatibility import ARCHIVE_MAX, BASELINE, TARGET, canonical, digest_bytes, pin

ROOT = Path(__file__).resolve().parents[1]
RELEASES = (BASELINE, TARGET)
SHA = re.compile(r'[0-9a-f]{40}\Z')
PATH = re.compile(r'[A-Za-z0-9_./-]+\Z')
CITATION = re.compile(r'https://github\.com/scarp-lang/scarp/blob/([0-9a-f]{40})/(.+)\Z')
CONFIG = {
    'curated': (BASELINE, 'syntax_references', None),
    'contrastive': (BASELINE, 'syntax_references', 'git_blob'),
    'release': (TARGET, 'source_references', 'git_blob_sha'),
}
RELEASE_TARGET = 'x86_64-unknown-linux-gnu'
META_BYTES = 4096


@dataclass(frozen=True)
class Reference:
    corpus: str
    record_id: str
    commit: str
    path: str
    asserted_blob: str | None


def reference_path(url, commit):
    match = CITATION.fullmatch(url) if isinstance(url, str) else None
    if not match or match[1] != commit:
        raise ValueError('source URL must reference the pinned Scarp compiler commit')
    path = match[2]
    if not PATH.fullmatch(path) or any(part in ('', '.', '..') for part in path.split('/')):
        raise ValueError('invalid repository-relative source path')
    return path


def collect(corpora):
    references = []
    record_ids = set()
    if set(corpora) != set(CONFIG):
        raise ValueError('expected all three cited corpora')
    for name, (release, field, blob_field) in CONFIG.items():
        for record in corpora[name]:
            record_id = record['id']
            if record_id in record_ids or record['compiler'] != pin(release):
                raise ValueError(f'{name}/{record_id}: duplicate record or compiler pin mismatch')
            record_ids.add(record_id)
            cited = record['provenance'].get(field)
            if not isinstance(cited, list) or not cited:
                raise ValueError(f'{name}/{record_id}: missing source references')
            record_paths = set()
            for entry in cited:
                if blob_field is None:
                    url, claimed = entry, None
                else:
                    if not isinstance(entry, dict) or set(entry)!={'url',blob_field}:
                        raise ValueError(f'{name}/{record_id}: malformed blob citation')
                    url, claimed = entry['url'], entry[blob_field]
                    if not isinstance(claimed,str) or not SHA.fullmatch(claimed):
                        raise ValueError(f'{name}/{record_id}: malformed blob SHA')
                path = reference_path(url, release['commit'])
                if path in record_paths:
                    raise ValueError(f'{name}/{record_id}: duplicate source citation {path}')
                record_paths.add(path)
                references.append(Reference(name,record_id,release['commit'],path,claimed))
    return references


def git(repo,*args,input_bytes=None):
    return subprocess.run(['git','--no-replace-objects','-C',str(repo),*args], input=input_bytes,
                          stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=30).stdout


def tree_entries(data):
    """Parse NUL-delimited ls-tree output; special entries cannot prove citations."""
    entries = {}
    regular = (b'100644',b'100755')
    if data and not data.endswith(b'\0'):
        raise ValueError('Git tree inventory is not NUL terminated')
    for row in data.split(b'\0')[:-1]:
        header, raw_path = row.split(b'\t',1)
        mode, object_type, raw_oid = header.split(b' ')
        path = raw_path.decode('utf-8')
        oid = raw_oid.decode('ascii')
        if path in entries or not SHA.fullmatch(oid):
            raise ValueError('malformed or duplicate Git tree entry')
        entries[path] = oid if mode in regular and object_type==b'blob' else None
    return entries


def read_trees(repo):
    if git(repo,'rev-parse','--show-object-format').strip()!=b'sha1':
        raise ValueError('expected Git SHA-1 object format for published compiler pins')
    result = {}
    for release in RELEASES:
        pinned = release['commit']
        peeled = git(repo,'rev-parse','--verify',f"refs/tags/{release['tag']}^{{commit}}").strip().decode('ascii')
        if peeled!=pinned:
            raise ValueError(f"{release['tag']}: tag does not resolve to the pinned compiler commit")
        result[pinned] = tree_entries(git(repo,'ls-tree','-r','--full-tree','-z',pinned))
    return result


def check_objects(repo, object_ids):
    """Ensure cited blobs exist locally, not just their hashes in fetched trees."""
    unique = sorted(set(object_ids))
    output = git(repo,'cat-file','--batch-check=%(objectname) %(objecttype)',
                 input_bytes=''.join(oid+'\n' for oid in unique).encode('ascii'))
    if output.splitlines() != [f'{oid} blob'.encode('ascii') for oid in unique]:
        raise ValueError('a cited Git blob is absent or not a blob')


def verify_references(refs, trees):
    verified = []
    for ref in refs:
        observed = trees[ref.commit].get(ref.path)
        if observed is None:
            raise ValueError(f'{ref.corpus}/{ref.record_id}: no regular file at {ref.path}')
        if ref.asserted_blob is not None and observed!=ref.asserted_blob:
            raise ValueError(f'{ref.corpus}/{ref.record_id}: asserted Git blob differs at {ref.path}')
        verified.append({'corpus':ref.corpus,'record_id':ref.record_id,'commit':ref.commit,
                         'path':ref.path,'blob_sha':observed,'asserted':ref.asserted_blob is not None})
    return sorted(verified,key=lambda row:(row['corpus'],row['record_id'],row['path']))


def build_info(data):
    info = {}
    for line in data.decode('utf-8').splitlines():
        key, separator, value = line.partition('=')
        if not separator or not key or not value or key in info:
            raise ValueError('malformed or duplicate embedded build metadata')
        info[key] = value
    return info


def regular_member(archive, basename, release):
    prefix = f"scarp-{release['version']}-{RELEASE_TARGET}/"
    matches = [m for m in archive.getmembers() if m.name.rsplit('/',1)[-1]==basename]
    if (len(matches)!=1 or matches[0].name!=prefix+basename or not matches[0].isfile()
            or not 0<matches[0].size<=META_BYTES):
        raise ValueError(f'expected one bounded regular embedded {basename}')
    with archive.extractfile(matches[0]) as stream:
        return stream.read(META_BYTES+1)


def inspect_archive(path, release):
    # Work from one bounded byte snapshot so a same-path replacement cannot
    # substitute an archive after SHA verification. Read only named metadata.
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError('use a regular release archive file')
    with path.open('rb') as stream:
        data = stream.read(ARCHIVE_MAX+1)
    if not 0<len(data)<=ARCHIVE_MAX:
        raise ValueError('release archive size outside bounds')
    digest = digest_bytes(data)
    if digest!=release['linux_x64']['sha256']:
        raise ValueError(f"{release['tag']}: release archive SHA-256 mismatch")
    with tarfile.open(fileobj=BytesIO(data),mode='r:gz') as archive:
        info = build_info(regular_member(archive,'BUILD-INFO.txt',release))
        metadata = json.loads(regular_member(archive,'RELEASE-METADATA.json',release),
                              object_pairs_hook=release_corpus.no_duplicate,
                              parse_constant=release_corpus.reject_constant)
    expected = {**pin(release),'target':RELEASE_TARGET,'working_tree':'clean'}
    if any(info.get(k)!=v for k,v in expected.items()):
        raise ValueError(f"{release['tag']}: embedded build identity does not match the pin")
    if (not isinstance(metadata,dict) or type(metadata.get('schema_version')) is not int
            or metadata['schema_version']!=1 or metadata.get('version')!=release['version']):
        raise ValueError(f"{release['tag']}: embedded release identity does not match the pin")
    return {'tag':release['tag'],'archive_sha256':digest,'build_identity':expected}


def read_corpora():
    sys.path.insert(0,str(ROOT))
    from scarp_data import curated
    return {
        'curated':curated.read(curated.DEFAULT),
        'contrastive':contrastive.check(contrastive.DATA),
        'release':release_corpus.check(release_corpus.DATA),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('compiler_repo',type=Path,help='local Git repository containing both published Scarp tags')
    parser.add_argument('--baseline-archive',type=Path)
    parser.add_argument('--target-archive',type=Path)
    args = parser.parse_args()
    if bool(args.baseline_archive)!=bool(args.target_archive):
        parser.error('supply both archives for the artifact identity check, or neither')
    corpora = read_corpora()
    refs = collect({name:rows for name,(rows,_) in corpora.items()})
    trees = read_trees(args.compiler_repo)
    checked = verify_references(refs,trees)
    check_objects(args.compiler_repo,[entry['blob_sha'] for entry in checked])
    archives = []
    if args.baseline_archive:
        archives = [inspect_archive(args.baseline_archive,BASELINE),inspect_archive(args.target_archive,TARGET)]
    print(canonical({
        'schema_version':1, 'reference_counts':dict(Counter(r.corpus for r in refs)),
        'unique_source_paths':len({(r.commit,r.path) for r in refs}),
        'distinct_blobs':len({entry['blob_sha'] for entry in checked}),
        'corpus_sha256':{name:digest for name,(_,digest) in corpora.items()},
        'compiler_tags':{r['tag']:r['commit'] for r in RELEASES},
        'verified_archives':archives,'references':checked,
        'compiler_execution':False,'license_approval':False,
    }))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
