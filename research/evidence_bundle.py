"""Seal or replay both research reports against an exact, clean Git checkout.

Report replay checks consistency with independently read candidate definitions;
it does not establish who executed a compiler or approve dataset publication.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess

import contrastive
import release_corpus

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = 'manifest.json'
RELEASE = 'release.json'
CONTRASTIVE = 'contrastive.json'
MAX_REPORT_BYTES = 32 * 1024 * 1024
MAX_MANIFEST_BYTES = 64 * 1024
SHA = re.compile(r'[0-9a-f]{40}\Z')


def read_json(path, limit):
    """Read only a bounded regular file, never a report symlink or pipe."""
    initial = path.lstat()
    if not stat.S_ISREG(initial.st_mode):
        raise ValueError(f'not a regular evidence file: {path.name}')
    flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    with os.fdopen(os.open(path, flags), 'rb') as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or not os.path.samestat(initial, opened):
            raise ValueError(f'evidence file changed while opening: {path.name}')
        if not 0 < opened.st_size <= limit:
            raise ValueError(f'evidence file size outside bounds: {path.name}')
        payload = stream.read(limit + 1)
        final = os.fstat(stream.fileno())
        if (len(payload) != opened.st_size or final.st_size != opened.st_size
                or final.st_mtime_ns != opened.st_mtime_ns):
            raise ValueError(f'evidence file changed while reading: {path.name}')
    value = json.loads(payload.decode('utf-8'), object_pairs_hook=release_corpus.no_duplicate,
                       parse_constant=release_corpus.reject_constant)
    if not isinstance(value, dict):
        raise ValueError(f'evidence file must contain a JSON object: {path.name}')
    return value, hashlib.sha256(payload).hexdigest()


def checked_head(root, expected):
    if not SHA.fullmatch(expected):
        raise ValueError('provide the full reviewed commit SHA, not a branch or tag')
    actual = subprocess.check_output(['git','rev-parse','HEAD'], cwd=root, text=True).strip()
    if actual != expected:
        raise ValueError('checkout is not the reviewed commit')
    status = subprocess.check_output(['git','status','--porcelain','--untracked-files=no'],
                                     cwd=root, text=True)
    if status:
        raise ValueError('review requires a clean tracked checkout')
    return actual


def assemble(directory, head, release_input, contrastive_input):
    """Replay both full reports, including outcomes of failed cases."""
    release_rows, release_digest = release_corpus.check(release_input)
    contrastive_rows, contrastive_digest = contrastive.check(contrastive_input)
    release, release_hash = read_json(directory / RELEASE, MAX_REPORT_BYTES)
    relative, contrastive_hash = read_json(directory / CONTRASTIVE, MAX_REPORT_BYTES)
    release_summary = release_corpus.verify_report(release_rows, release_digest, release)
    relative_summary = contrastive.verify_report(contrastive_rows, relative)
    return {
        'schema_version': 1,
        'repository_commit': head,
        'reports': {
            RELEASE: {
                'sha256': release_hash,
                'corpus_sha256': release_digest,
                'compiler_tag': release_corpus.TARGET['tag'],
                'results': {key: release_summary[key] for key in ('records', 'cases', 'all_passed')},
            },
            CONTRASTIVE: {
                'sha256': contrastive_hash,
                'corpus_sha256': contrastive_digest,
                'compiler_tag': contrastive.BASELINE['tag'],
                'results': relative_summary,
            },
        },
        'all_passed': release_summary['all_passed'] and relative_summary['all_passed'],
        'evidence_authenticity': 'not independently established',
        'license_approval': False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('seal', 'verify'))
    parser.add_argument('directory', type=Path)
    parser.add_argument('--expected-head', required=True)
    args = parser.parse_args()
    head = checked_head(ROOT, args.expected_head)
    expected = assemble(args.directory, head, release_corpus.DATA, contrastive.DATA)
    # Rechecking also catches a concurrent switch between replaying the reports
    # and committing the comparison result to the manifest.
    checked_head(ROOT, args.expected_head)
    manifest = args.directory / MANIFEST
    if args.command == 'seal':
        with manifest.open('xb') as stream:
            stream.write((release_corpus.canonical(expected)+'\n').encode('utf-8'))
    else:
        supplied, _ = read_json(manifest, MAX_MANIFEST_BYTES)
        if release_corpus.canonical(supplied) != release_corpus.canonical(expected):
            raise ValueError('bundle manifest contradicts the reviewed checkout or report contents')
    print(release_corpus.canonical(expected))
    return 0 if expected['all_passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
