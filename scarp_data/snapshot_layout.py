"""Fail-closed layout and metadata checks for schema-v1 publication snapshots.

This is a distribution integrity check, not a security boundary against a
concurrent writer. Validate a quiescent local directory before uploading it.
"""
import re
import stat
from pathlib import Path

SPLITS = ('train', 'validation', 'test')
DATA_FILES = frozenset(f'data/{split}.jsonl' for split in SPLITS)
FILES = DATA_FILES | {'README.md', 'evidence/validation.json', 'evidence/review.json'}
DIRECTORIES = frozenset({'data', 'evidence'})
HEX = re.compile(r'[0-9a-f]{64}\Z')
MANIFEST_FIELDS = frozenset({'schema_version', 'revision', 'compiler',
                             'candidate_sha256', 'records', 'splits', 'licenses', 'files'})


def _mode(path):
    try:
        info = path.lstat()
    except OSError as exc:
        raise ValueError(f'missing or unreadable snapshot path: {path}') from exc
    # Windows junctions and other reparse points must not bypass the symlink check.
    if (stat.S_ISLNK(info.st_mode) or
            getattr(info, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400)):
        raise ValueError(f'linked snapshot path: {path}')
    return info.st_mode


def verify_layout(root):
    """Require exactly the six payload files and manifest, with real directories."""
    root = Path(root)
    if not stat.S_ISDIR(_mode(root)):
        raise ValueError('snapshot root must be a directory')
    expected = FILES | {'manifest.json'}
    found_files, found_dirs = set(), set()
    pending = [root]
    while pending:
        directory = pending.pop()
        try:
            entries = sorted(directory.iterdir(), key=lambda p: p.name)
        except OSError as exc:
            raise ValueError(f'unreadable snapshot directory: {directory}') from exc
        for entry in entries:
            relative = entry.relative_to(root).as_posix()
            mode = _mode(entry)
            if stat.S_ISDIR(mode):
                if relative not in DIRECTORIES:
                    raise ValueError(f'unexpected snapshot directory: {relative}')
                found_dirs.add(relative)
                pending.append(entry)
            elif stat.S_ISREG(mode):
                if relative not in expected:
                    raise ValueError(f'unexpected snapshot file: {relative}')
                found_files.add(relative)
            else:
                raise ValueError(f'non-regular snapshot entry: {relative}')
    if found_files != expected or found_dirs != DIRECTORIES:
        raise ValueError('incomplete snapshot layout')


def _positive(value):
    return type(value) is int and value > 0


def _hash(value):
    return isinstance(value, str) and HEX.fullmatch(value) is not None


def verify_manifest_shape(manifest):
    """Validate counts/types before Python equality can equate True and 1."""
    if (not isinstance(manifest, dict) or set(manifest) != MANIFEST_FIELDS or
            type(manifest['schema_version']) is not int or manifest['schema_version'] != 1):
        raise ValueError('invalid snapshot manifest fields or schema')
    if (not _positive(manifest['records']) or not _hash(manifest['candidate_sha256']) or
            not isinstance(manifest['compiler'], dict) or not isinstance(manifest['revision'], str)):
        raise ValueError('invalid snapshot manifest metadata')
    splits = manifest['splits']
    if (not isinstance(splits, dict) or set(splits) != set(SPLITS) or
            not all(_positive(n) for n in splits.values()) or sum(splits.values()) != manifest['records']):
        raise ValueError('invalid snapshot split counts')
    licenses = manifest['licenses']
    if (not isinstance(licenses, dict) or not licenses or
            not all(isinstance(k, str) and k and _positive(n) for k, n in licenses.items()) or
            sum(licenses.values()) != manifest['records']):
        raise ValueError('invalid snapshot license counts')
    files = manifest['files']
    if not isinstance(files, dict) or set(files) != FILES:
        raise ValueError('unexpected snapshot files')
    for name, info in files.items():
        fields = {'sha256', 'records'} if name in DATA_FILES else {'sha256'}
        if not isinstance(info, dict) or set(info) != fields or not _hash(info['sha256']):
            raise ValueError(f'invalid snapshot file metadata: {name}')
        if name in DATA_FILES:
            split = Path(name).stem
            if not _positive(info['records']) or info['records'] != splits[split]:
                raise ValueError(f'invalid snapshot file count: {name}')
