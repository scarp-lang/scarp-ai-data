#!/usr/bin/env python3
"""Validate or replay the Scarp review-only behavior pack. No network use."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from behavior_pack.delta import compare_evidence, evidence_view
from behavior_pack.overlap import review_overlap
from behavior_pack.projection import bounded_receipt, project_review, validate_receipt, verify_review_bundle
from behavior_pack.replay import normalized_json, take_pack_receipt
from behavior_pack.spec import PackError, load_pack, regular_or_directory, require, safe_name

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PACK = ROOT / "datasets" / "behavior" / "0.0.8-alpha.6"


def write_receipt(path: Path, payload: dict) -> None:
    require(path.is_absolute(), "receipt: use an explicit absolute output filename")
    require(path.suffix.lower() == ".json" and path.stem.startswith("behavior-"),
            "receipt: use a behavior-*.json output filename")
    safe_name(path.stem)
    regular_or_directory(path.parent, directory=True)
    absolute_parent = path.parent.resolve(strict=True)
    require(absolute_parent == path.absolute().parent, "receipt: output parent resolves to a different path")
    # Never overwrite an earlier result or accidentally write into the tracked
    # corpus. A reproducibility receipt is not one of the source fixtures.
    require(not absolute_parent.is_relative_to(ROOT.resolve(strict=True)),
            "receipt: output must be outside the repository")
    data = normalized_json(payload)
    with path.open("xb") as file:
        file.write(data)


def write_review_bundle(path: Path, data: bytes, index: bytes) -> None:
    require(path.is_absolute() and path.name.startswith("behavior-review-"),
            "projection: use an explicit new absolute behavior-review-* directory")
    safe_name(path.name)
    regular_or_directory(path.parent, directory=True)
    parent = path.parent.resolve(strict=True)
    require(parent == path.absolute().parent and not parent.is_relative_to(ROOT.resolve(strict=True)),
            "projection: destination must be outside the repository in an ordinary local directory")
    path.mkdir(exist_ok=False)
    created = []
    try:
        for name, payload in (("review-prompts.jsonl", data), ("manifest.json", index)):
            target = path / name
            with target.open("xb") as stream:
                created.append(target)
                stream.write(payload)
    except OSError:
        # Only remove the two explicitly named files from this newly owned
        # directory. Never delete an existing directory or recursively clean.
        for target in reversed(created):
            target.unlink(missing_ok=True)
        path.rmdir()
        raise


def configured_path(value: str | None, default: Path | None, field: str) -> Path:
    if value is None:
        require(default is not None, f"{field}: provide an explicit path")
        assert default is not None
        return default
    path = Path(value)
    require(path.is_absolute(), f"{field}: use an absolute path")
    # Do not normalize away terminal symlinks before the underlying guard.
    return path


def parse_cli(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="No Hugging Face upload, model training, or hidden evaluation data is performed.",
    )
    parser.add_argument("--pack", help="Absolute pack directory; default is the repository's pinned pack.")
    mode = parser.add_subparsers(dest="mode", required=True)
    mode.add_parser("lint", help="Check dataset layout, provenance gates, fixtures and reviewed splits.")
    mode.add_parser("overlap", help="Print source-only review hints, not independent evaluation claims.")
    compare = mode.add_parser("compare-receipts", help="Compare two complete review receipts.")
    compare.add_argument("--before-pack", required=True, help="Prior exact review snapshot directory.")
    compare.add_argument("--before", required=True, help="Complete verified receipt for that prior pack.")
    compare.add_argument("--after", required=True, help="Complete verified receipt for the current pack.")
    replay = mode.add_parser("replay", help="Run exact standalone cases with the pinned Windows compiler.")
    replay.add_argument("--compiler", required=True, help="An already obtained verified Scarp executable.")
    replay.add_argument("--scratch", required=True, help="Existing absolute location for disposable sibling tests.")
    replay.add_argument("--only", action="append", metavar="CASE", help="Repeat to select an exact subset.")
    replay.add_argument("--out", help="Optional new behavior-*.json path outside the repository.")
    project = mode.add_parser("project-review", help="Create a local answer-omitting review prompt bundle.")
    project.add_argument("--receipt", required=True, help="Existing exact complete-pack replay receipt.")
    project.add_argument("--split", required=True, choices=("development", "public-regression"))
    project.add_argument("--destination", required=True, help="New behavior-review-* directory outside the repo.")
    verify = mode.add_parser("verify-projection", help="Rebuild and check the exact bytes of an existing local bundle.")
    verify.add_argument("--receipt", required=True, help="Original complete exact replay receipt.")
    verify.add_argument("--split", required=True, choices=("development", "public-regression"))
    verify.add_argument("--directory", required=True, help="Existing absolute local bundle directory.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_cli(argv)
    try:
        pack = load_pack(configured_path(args.pack, DEFAULT_PACK, "pack"))
        if args.mode == "lint":
            sys.stdout.buffer.write(normalized_json(pack.summary()))
            return 0
        if args.mode == "overlap":
            sys.stdout.buffer.write(normalized_json(review_overlap(pack)))
            return 0
        if args.mode == "compare-receipts":
            old = load_pack(configured_path(args.before_pack, None, "previous pack"))
            before = evidence_view(old, bounded_receipt(configured_path(args.before, None, "previous receipt")))
            after = evidence_view(pack, bounded_receipt(configured_path(args.after, None, "current receipt")))
            sys.stdout.buffer.write(normalized_json(compare_evidence(before, after)))
            return 0
        if args.mode in {"project-review", "verify-projection"}:
            receipt = bounded_receipt(configured_path(args.receipt, None, "receipt"))
            coverage = validate_receipt(pack, receipt)
            if args.mode == "verify-projection":
                match = verify_review_bundle(pack, coverage, args.split,
                                             configured_path(args.directory, None, "bundle"))
                sys.stdout.buffer.write(normalized_json(match))
                return 0
            projection = project_review(pack, coverage, args.split)
            write_review_bundle(configured_path(args.destination, None, "destination"),
                                projection.payload, projection.index)
            sys.stdout.buffer.write(projection.index)
            return 0
        binary = configured_path(args.compiler, None, "compiler")
        scratch = configured_path(args.scratch, None, "scratch")
        require(not scratch.resolve(strict=True).is_relative_to(ROOT.resolve(strict=True)),
                "scratch must be outside the source repository")
        if args.only is not None:
            requested = [safe_name(item) for item in args.only]
            require(len(set(requested)) == len(requested), "--only has a duplicate case")
            selected = set(requested)
        else:
            selected = None
        report = take_pack_receipt(pack, binary, scratch, selected)
        if args.out:
            write_receipt(configured_path(args.out, None, "output"), report)
        # Keep the command compact on the console. A report file, not terminal
        # prose, carries the exact per-case pins for another reviewer.
        summary = {name: field for name, field in report.items() if name != "rows"}
        sys.stdout.buffer.write(normalized_json(summary))
        return 0 if report["status"] == "verified_exact" else 1
    except (OSError, PackError, RuntimeError) as error:
        print(f"Scarp behavior pack rejected: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
