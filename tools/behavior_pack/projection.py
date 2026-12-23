"""Derive a redacted review projection from exact replay receipts.

The result is a local review artifact, not a training export or blind
benchmark. Because the repository contains expectations, publication can make
even a development-separated family visible to downstream model builders.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Iterable

from .replay import REPLAY_KIND
from .spec import (
    EXECUTION_MODES, HASH, REVIEW, PackError, ReviewCase, ReviewPack, decode_json,
    digest, exact_keys, regular_or_directory, require, safe_name,
)

MAX_RECEIPT = 256 * 1024
MAX_PROMPTS = 2 * 1024 * 1024
MAX_INDEX = 32 * 1024
PROJECTION = "scarp-behavior-review-prompts-v1"

RECEIPT_KEYS = frozenset({
    "schema", "pack_id", "compiler", "compiler_commit", "compiler_executable_sha256",
    "pack_manifest_sha256", "scope", "status", "verified", "requested", "rows", "failures",
    "data_license_review", "train_export_authorized", "distribution_authorized",
    "public_regression_is_not_blind",
})
OBSERVATION_KEYS = frozenset({
    "id", "family", "operation", "status", "exit_code", "version", "argv",
    "source_sha256", "metadata_sha256", "expected_sha256", "expected_stderr_sha256", "stdin_sha256", "stdout_sha256",
    "stderr_sha256", "stdout_bytes", "stderr_bytes", "diagnostic",
})
ERROR_KEYS = frozenset({"code", "severity", "file", "start", "end", "span", "message_sha256"})


@dataclass(frozen=True)
class ReceiptCoverage:
    pack_id: str
    whole_pack: bool
    matched: frozenset[str]
    manifest_hash: str
    receipt_hash: str


@dataclass(frozen=True)
class ReviewProjection:
    payload: bytes
    index: bytes
    records: int
    split: str


def bounded_receipt(path: Path) -> bytes:
    require(path.is_absolute(), "receipt: use an explicit absolute file path")
    regular_or_directory(path)
    require(path.stat().st_size <= MAX_RECEIPT, "receipt: input exceeds the maximum record size")
    with path.open("rb") as stream:
        data = stream.read(MAX_RECEIPT + 1)
    require(0 < len(data) <= MAX_RECEIPT, "receipt: missing or oversized JSON")
    return data


def _is_hash(value: object) -> bool:
    return type(value) is str and HASH.fullmatch(value) is not None


def _nonnegative_int(value: object, upper: int) -> bool:
    return type(value) is int and 0 <= value <= upper


def _record_expected(case: ReviewCase) -> list[str]:
    if case.operation not in EXECUTION_MODES:
        return ["verify", "--diagnostic-format=json", "case.srp"]
    return ["exec", "--input-file", "case.stdin", "case.srp"] if case.stdin is not None else ["exec", "case.srp"]


def _pair(value: object, case: str, name: str, limit: int, *, minimum: int) -> tuple[int, int]:
    require(type(value) is list and len(value) == 2 and
            all(type(item) is int and minimum <= item <= limit for item in value),
            f"{case}: malformed receipt {name}")
    return value[0], value[1]


def _position(raw: bytes, index: int, case: str) -> tuple[int, int]:
    try:
        parts = raw[:index].decode("utf-8").split("\n")
    except UnicodeDecodeError as error:
        raise PackError(f"{case}: receipt span splits a UTF-8 scalar") from error
    return len(parts), len(parts[-1]) + 1


def _check_error(raw: object, case: ReviewCase) -> None:
    require(case.diagnostic is not None, f"{case.id}: no diagnostic declared")
    assert case.diagnostic is not None
    row = exact_keys(raw, ERROR_KEYS, case.id + ".diagnostic")
    require(row["code"] == case.diagnostic.code and row["severity"] == "error" and row["file"] == "case.srp",
            f"{case.id}: diagnostic claim differs")
    require(_is_hash(row["message_sha256"]), f"{case.id}: invalid diagnostic digest")
    begin, finish = _pair(row["span"], case.id, "byte span", len(case.source), minimum=0)
    start = _pair(row["start"], case.id, "start", 25_000, minimum=1)
    end = _pair(row["end"], case.id, "end", 25_000, minimum=1)
    require(begin <= finish and start <= end and start[0] == case.diagnostic.line,
            f"{case.id}: inconsistent diagnostic positions")
    require(start == _position(case.source, begin, case.id) and end == _position(case.source, finish, case.id),
            f"{case.id}: receipt coordinates disagree with pinned source")


def _verify_observation(data: object, pack: ReviewPack, case: ReviewCase) -> None:
    row = exact_keys(data, OBSERVATION_KEYS, case.id)
    expected = {
        "id": case.id, "family": case.family, "operation": case.operation,
        "status": "verified_exact", "version": pack.pin.version,
        "argv": _record_expected(case), "source_sha256": case.source_hash, "metadata_sha256": case.metadata_hash,
        "expected_sha256": case.fixture_hash, "expected_stderr_sha256": case.stderr_fixture_hash,
        "stdin_sha256": case.stdin_hash,
    }
    for key, value in expected.items():
        require(row[key] == value, f"{case.id}: receipt {key} disagrees with reviewed input")
    for key in ("stdout_sha256", "stderr_sha256"):
        require(_is_hash(row[key]), f"{case.id}: invalid {key}")
    for key in ("stdout_bytes", "stderr_bytes"):
        require(_nonnegative_int(row[key], 64 * 1024), f"{case.id}: invalid {key}")
    require(_nonnegative_int(row["exit_code"], 1), f"{case.id}: invalid exit status")
    if case.operation == "static-diagnostic":
        require(row["exit_code"] == 1 and ((row["stdout_bytes"] == 0) != (row["stderr_bytes"] == 0)),
                f"{case.id}: diagnostic should have exactly one output channel")
        for kind in ("stdout", "stderr"):
            require(row[kind + "_bytes"] != 0 or row[kind + "_sha256"] == digest(b""),
                    f"{case.id}: empty diagnostic channel has wrong digest")
        _check_error(row["diagnostic"], case)
    else:
        require(row["exit_code"] == 0 and row["diagnostic"] is None,
                f"{case.id}: successful observation includes a diagnostic")
        stderr = case.expected_stderr or b""
        require(row["stderr_bytes"] == len(stderr) and row["stderr_sha256"] == digest(stderr),
                f"{case.id}: observed standard error differs from expectations")
        stdout = case.expected if case.expected is not None else b""
        require(row["stdout_bytes"] == len(stdout) and row["stdout_sha256"] == digest(stdout),
                f"{case.id}: observed output differs from the exact fixture")


def validate_receipt(pack: ReviewPack, raw: bytes) -> ReceiptCoverage:
    receipt = exact_keys(decode_json(raw, "receipt", MAX_RECEIPT), RECEIPT_KEYS, "receipt")
    identity = {
        "schema": REPLAY_KIND, "pack_id": pack.id, "compiler": pack.pin.version,
        "compiler_commit": pack.pin.commit, "compiler_executable_sha256": pack.pin.executable_sha256,
        "pack_manifest_sha256": pack.manifest_hash, "status": "verified_exact",
        "data_license_review": "pending",
    }
    for key, expected in identity.items():
        require(receipt[key] == expected, f"receipt: {key} does not match the reviewed pack")
    require(receipt["train_export_authorized"] is False and receipt["distribution_authorized"] is False and
            receipt["public_regression_is_not_blind"] is True, "receipt: review boundaries were misstated")
    require(receipt["failures"] == [], "receipt: replay includes failures")
    require(receipt["scope"] in ("complete-pack", "selected-only"), "receipt: invalid coverage scope")
    found = receipt["rows"]
    require(type(found) is list and 1 <= len(found) <= len(pack.cases), "receipt: invalid row list")
    require(_nonnegative_int(receipt["verified"], len(pack.cases)) and
            _nonnegative_int(receipt["requested"], len(pack.cases)) and
            receipt["verified"] == receipt["requested"] == len(found), "receipt: counts do not reconcile")
    expected = {case.id: case for case in pack.cases}
    verified: set[str] = set()
    ordered = []
    for row in found:
        require(type(row) is dict, "receipt: malformed row")
        key = safe_name(row.get("id"))
        require(key in expected and key not in verified, f"receipt: unknown or duplicated case {key}")
        _verify_observation(row, pack, expected[key])
        verified.add(key)
        ordered.append(key)
    whole = verified == set(expected)
    require(whole == (receipt["scope"] == "complete-pack"), "receipt: claimed pack completeness differs")
    require(ordered == sorted(ordered), "receipt: row order is not canonical")
    return ReceiptCoverage(pack.id, whole, frozenset(verified), pack.manifest_hash, digest(raw))


def _serialize_rows(content: Iterable[dict]) -> bytes:
    return "".join(
        json.dumps(row, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")) + "\n"
        for row in content
    ).encode("utf-8")


def _prompt(case: ReviewCase) -> str:
    if case.operation == "execute-streams":
        return case.intent + " Predict both separate output streams exactly under the stated interpreter."
    if case.operation == "execute":
        return case.intent + " Predict the exact standard output of the saved source under the stated interpreter."
    return case.intent + " Decide whether static verification passes; when it fails, report the first diagnostic code."


def project_review(pack: ReviewPack, coverage: ReceiptCoverage, split: str) -> ReviewProjection:
    require(split in {"development", "public-regression"}, "review projections cannot use a training split")
    require(coverage.whole_pack and coverage.pack_id == pack.id and coverage.manifest_hash == pack.manifest_hash,
            "review projection requires an exact complete-pack receipt")
    families = {family.id: family for family in pack.families}
    content = []
    for case in pack.cases:
        family = families[case.family]
        if family.split != split:
            continue
        require(case.id in coverage.matched, f"{case.id}: missing exact replay receipt")
        content.append({
            "id": case.id,
            "family": family.id,
            "public_role": split,
            "title": case.title,
            "instruction": _prompt(case),
            "compiler_version": pack.pin.version,
            "operation": case.operation,
            "source": case.source.decode(),
            "stdin": case.stdin.decode() if case.stdin is not None else None,
            "origin": "first-party-original",
            "review": REVIEW,
        })
    require(bool(content), "review: selected role is empty")
    payload = _serialize_rows(content)
    index = {
        "schema": PROJECTION,
        "dataset_review_status": REVIEW,
        "distribution_authorized": False,
        "train_export_authorized": False,
        "blind_eval": False,
        "pack_manifest_sha256": pack.manifest_hash,
        "pinned_replay_sha256": coverage.receipt_hash,
        "prompt_jsonl_sha256": digest(payload),
        "split": split,
        "rows": len(content),
        "family_count": len({row["family"] for row in content}),
        "omitted": ["expected_stdout", "expected_stderr", "expected_diagnostic", "answer_explanations", "absolute_paths"],
    }
    return ReviewProjection(payload, _serialize_rows([index]), len(content), split)


def _bounded_member(path: Path, maximum: int) -> bytes:
    regular_or_directory(path)
    require(0 < path.stat().st_size <= maximum, f"projection: missing or oversized {path.name}")
    with path.open("rb") as handle:
        body = handle.read(maximum + 1)
    require(0 < len(body) <= maximum, f"projection: invalid {path.name} size")
    return body


def verify_review_bundle(
    pack: ReviewPack,
    coverage: ReceiptCoverage,
    split: str,
    directory: Path,
) -> dict:
    """Reconstruct and compare the complete canonical local projection."""
    require(directory.is_absolute(), "projection: inspect an explicit absolute directory")
    regular_or_directory(directory, directory=True)
    names = {entry.name for entry in directory.iterdir()}
    require(names == {"review-prompts.jsonl", "manifest.json"}, "projection: unexpected bundle layout")
    prompts = _bounded_member(directory / "review-prompts.jsonl", MAX_PROMPTS)
    index = _bounded_member(directory / "manifest.json", MAX_INDEX)
    parsed = decode_json(index, "review manifest", MAX_INDEX)
    require(type(parsed) is dict and parsed.get("prompt_jsonl_sha256") == digest(prompts),
            "projection: prompt bytes disagree with the local manifest pin")
    expected = project_review(pack, coverage, split)
    # A locally edited index can simply replace its prompt hash. Re-deriving
    # from the verified receipt catches that too, without parsing prompt text.
    require(expected.payload == prompts and expected.index == index,
            "projection: output differs from exact reproduced source and receipt")
    return {
        "schema": "scarp-behavior-review-projection-verification-v1",
        "status": "exact_local_match",
        "split": split,
        "rows": expected.records,
        "prompt_jsonl_sha256": digest(prompts),
        "manifest_sha256": digest(index),
        "blind_eval": False,
        "distribution_authorized": False,
        "train_export_authorized": False,
    }
