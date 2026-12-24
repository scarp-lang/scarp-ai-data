"""Strict source format for the Scarp behavior-receipt review pack.

Reading the pack never downloads data, invokes Scarp, or accepts a claim of
dataset readiness. Cases are original standalone source examples paired with
fixed assertions about a specific published interpreter.
"""
from __future__ import annotations

import hashlib
import json
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

PACK_SCHEMA = "scarp-behavior-pack-v1"
CASE_SCHEMA = "scarp-behavior-case-v1"
REVIEW = "pending_data_license_review"
SPLITS = frozenset({"development", "public-regression"})
OBSERVATIONS = frozenset({"execute", "execute-streams", "static-pass", "static-diagnostic"})
EXECUTION_MODES = frozenset({"execute", "execute-streams"})
PURPOSES = frozenset({"invariance", "boundary", "separation", "diagnostic", "ordering", "encoding"})
ID = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*\Z")
HASH = re.compile(r"[0-9a-f]{64}\Z")
GIT_SHA = re.compile(r"[0-9a-f]{40}\Z")
DIAGNOSTIC = re.compile(r"E\d{4}\Z")
WINDOWS_DEVICE = re.compile(r"(?:con|aux|prn|nul|com[1-9]|lpt[1-9])(?:\.|$)", re.IGNORECASE)
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]")
SECRETS_OR_LOCAL = re.compile(
    r"(?i)(?:[a-z]:[\\/](?:users|research|projects)[\\/]|/home/[^\s/]+/"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:gh[pousr]_[A-Za-z0-9_]{16,}|sk-[A-Za-z0-9_]{16,})\b)"
)

MAX_CASES = 60
MAX_FAMILIES = 30
MAX_JSON = 96 * 1024
MAX_SOURCE = 24 * 1024
MAX_FIXTURE = 12 * 1024


class PackError(ValueError):
    """A precise, deterministic format or review-boundary failure."""


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise PackError(reason)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe_name(value: object) -> str:
    require(type(value) is str and len(value) <= 72 and ID.fullmatch(value) is not None,
            f"Expected a lower-case bounded identifier, got {value!r}")
    require(WINDOWS_DEVICE.fullmatch(value) is None, f"Reserved filename: {value!r}")
    return value


def plain_text(value: object, field: str, maximum: int) -> str:
    require(type(value) is str, f"{field}: expected a string")
    require(1 <= len(value) <= maximum and value == value.strip(), f"{field}: invalid length or spacing")
    require(not CONTROL.search(value), f"{field}: unexpected control or bidi format character")
    require(not SECRETS_OR_LOCAL.search(value), f"{field}: unexpectedly includes local or credential-like content")
    return value


def exact_keys(value: object, fields: Iterable[str], context: str) -> dict:
    require(type(value) is dict, f"{context}: expected an object")
    expected = set(fields)
    missing = sorted(expected - value.keys())
    unexpected = sorted(value.keys() - expected)
    require(not missing and not unexpected, f"{context}: missing fields {missing}; extras {unexpected}")
    return value


def regular_or_directory(path: Path, *, directory: bool = False) -> None:
    try:
        actual = path.lstat()
    except OSError as error:
        raise PackError(f"Missing path: {path.name}") from error
    attrs = getattr(actual, "st_file_attributes", 0)
    reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    require(not (attrs & reparse) and not stat.S_ISLNK(actual.st_mode),
            f"Symbolic links and reparse points are not pack inputs: {path.name}")
    correct = stat.S_ISDIR(actual.st_mode) if directory else stat.S_ISREG(actual.st_mode)
    require(correct, f"Wrong filesystem member type: {path.name}")


def small_text(path: Path, maximum: int, *, empty: bool = False, source: bool = False) -> bytes:
    regular_or_directory(path)
    require(path.stat().st_size <= maximum, f"Oversized review member: {path.name}")
    with path.open("rb") as stream:
        data = stream.read(maximum + 1)
    require(len(data) <= maximum, f"Review member changed or exceeded limit: {path.name}")
    try:
        decoded = data.decode("utf-8", errors="strict")
    except UnicodeDecodeError as error:
        raise PackError(f"{path.name}: invalid UTF-8") from error
    require(not data.startswith(b"\xef\xbb\xbf") and b"\r" not in data,
            f"{path.name}: use canonical UTF-8 without BOM and LF")
    require(bool(data) or empty, f"{path.name}: empty member was not declared")
    require(not data or data.endswith(b"\n"), f"{path.name}: missing final LF")
    require(not SECRETS_OR_LOCAL.search(decoded), f"{path.name}: local path or credential-like source not admitted")
    if source:
        require(not re.search(r"(?m)^\s*(?:pub\s+)?import\b", decoded),
                f"{path.name}: pack v1 only accepts standalone source")
    return data


def _unique_object(pairs: list[tuple[str, Any]]) -> dict:
    result = {}
    for key, value in pairs:
        require(key not in result, f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _nonfinite(value: str) -> None:
    raise PackError(f"Non-finite JSON value: {value}")


def decode_json(data: bytes, context: str, maximum: int = MAX_JSON) -> object:
    require(len(data) <= maximum, f"{context}: JSON exceeds its bound")
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object, parse_constant=_nonfinite)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as error:
        raise PackError(f"{context}: invalid JSON") from error


def read_metadata(path: Path) -> tuple[object, str]:
    data = small_text(path, MAX_JSON)
    return decode_json(data, path.name), digest(data)


def exact_members(path: Path, names: set[str]) -> None:
    actual = {entry.name for entry in path.iterdir()}
    require(actual == names,
            f"{path.name}: unexpected member layout; missing {sorted(names - actual)}, extra {sorted(actual - names)}")


@dataclass(frozen=True)
class CompilerPin:
    version: str
    tag_object: str
    commit: str
    platform: str
    archive: str
    archive_sha256: str
    executable_sha256: str
    executable_bytes: int
    release: str


@dataclass(frozen=True)
class Family:
    id: str
    split: str
    overview: str
    shared_concepts: tuple[str, ...]


@dataclass(frozen=True)
class Evidence:
    code: str
    line: int
    related: tuple[str, ...]


@dataclass(frozen=True)
class ReviewCase:
    id: str
    family: str
    counterpart: str | None
    purpose: str
    operation: str
    title: str
    intent: str
    rationale: str
    gotcha: str
    source: bytes
    expected: bytes | None
    expected_stderr: bytes | None
    stdin: bytes | None
    diagnostic: Evidence | None
    source_hash: str
    metadata_hash: str
    fixture_hash: str | None
    stderr_fixture_hash: str | None
    stdin_hash: str | None


@dataclass(frozen=True)
class ReviewPack:
    id: str
    root: Path
    manifest_hash: str
    pin: CompilerPin
    families: tuple[Family, ...]
    cases: tuple[ReviewCase, ...]

    def summary(self) -> dict:
        splits = {}
        for split in sorted(SPLITS):
            ids = {family.id for family in self.families if family.split == split}
            splits[split] = {
                "families": len(ids),
                "cases": sum(case.family in ids for case in self.cases),
            }
        return {
            "pack_id": self.id,
            "schema": PACK_SCHEMA,
            "compiler": self.pin.version,
            "manifest_sha256": self.manifest_hash,
            "license_review_status": REVIEW,
            "splits": splits,
            "public_regression_is_not_blind": True,
            "train_export_authorized": False,
        }


def _text_items(value: object, field: str, min_items: int, max_items: int, max_text: int) -> tuple[str, ...]:
    require(type(value) is list and min_items <= len(value) <= max_items, f"{field}: invalid count")
    result = tuple(plain_text(item, field, max_text) for item in value)
    require(len(set(result)) == len(result), f"{field}: duplicate entries")
    return result


def _pin(raw: object) -> CompilerPin:
    data = exact_keys(raw, CompilerPin.__annotations__, "compiler")
    require(type(data["version"]) is str and re.fullmatch(r"\d+\.\d+\.\d+-alpha\.\d+", data["version"]),
            "compiler: invalid experimental version")
    require(data["platform"] == "windows-x64-msvc", "compiler: this v1 pack pins an exact Windows binary")
    require(type(data["tag_object"]) is str and GIT_SHA.fullmatch(data["tag_object"]) and
            type(data["commit"]) is str and GIT_SHA.fullmatch(data["commit"]),
            "compiler: missing annotated tag or peeled commit")
    require(data["tag_object"] != data["commit"], "compiler: annotated tag and commit are distinct")
    require(data["release"] == f"https://github.com/scarp-lang/scarp/releases/tag/v{data['version']}",
            "compiler: release does not name the declared official version")
    require(data["archive"] == f"scarp-{data['version']}-x86_64-pc-windows-msvc.zip",
            "compiler: unexpected archive name")
    for key in ("archive_sha256", "executable_sha256"):
        require(type(data[key]) is str and HASH.fullmatch(data[key]), f"compiler: invalid {key}")
    require(type(data["executable_bytes"]) is int and 100_000 <= data["executable_bytes"] <= 32 * 1024 * 1024,
            "compiler: invalid executable size")
    return CompilerPin(**data)


def _families(raw: object) -> tuple[Family, ...]:
    require(type(raw) is list and 2 <= len(raw) <= MAX_FAMILIES, "pack: invalid family count")
    found = []
    seen = set()
    for field in raw:
        data = exact_keys(field, Family.__annotations__, "family")
        name = safe_name(data["id"])
        require(name not in seen, f"duplicate family: {name}")
        require(type(data["split"]) is str and data["split"] in SPLITS, f"{name}: invalid review split")
        overview = plain_text(data["overview"], f"{name}.overview", 280)
        shared = _text_items(data["shared_concepts"], f"{name}.shared_concepts", 2, 7, 55)
        found.append(Family(name, data["split"], overview, shared))
        seen.add(name)
    require({family.split for family in found} == SPLITS, "pack: both review partitions must exist")
    return tuple(found)


def _error_row(raw: object, case: str) -> Evidence:
    data = exact_keys(raw, Evidence.__annotations__, f"{case}.diagnostic")
    require(type(data["code"]) is str and DIAGNOSTIC.fullmatch(data["code"]), f"{case}: invalid code")
    require(type(data["line"]) is int and 1 <= data["line"] <= 400, f"{case}: invalid diagnostic line")
    related = _text_items(data["related"], f"{case}.related", 0, 4, 150)
    return Evidence(data["code"], data["line"], related)


def _case(path: Path, family_ids: set[str]) -> ReviewCase:
    regular_or_directory(path, directory=True)
    name = safe_name(path.name)
    raw, metadata_hash = read_metadata(path / "case.json")
    data = exact_keys(raw, (
        "schema", "id", "family", "counterpart", "purpose", "operation", "title", "intent",
        "rationale", "gotcha", "origin", "review", "files", "diagnostic",
    ), name)
    require(data["schema"] == CASE_SCHEMA and data["id"] == name, f"{name}: case identity or schema differs")
    require(type(data["family"]) is str and data["family"] in family_ids, f"{name}: unknown family")
    counterpart = data["counterpart"]
    if counterpart is not None:
        safe_name(counterpart)
        require(counterpart != name, f"{name}: a case cannot be its own counterpart")
    require(type(data["purpose"]) is str and data["purpose"] in PURPOSES, f"{name}: unsupported purpose")
    operation = data["operation"]
    require(type(operation) is str and operation in OBSERVATIONS, f"{name}: unsupported operation")
    require(data["origin"] == "first-party-original" and data["review"] == REVIEW,
            f"{name}: origin or pending licensing review not affirmed")
    title = plain_text(data["title"], f"{name}.title", 110)
    intent = plain_text(data["intent"], f"{name}.intent", 550)
    rationale = plain_text(data["rationale"], f"{name}.rationale", 550)
    gotcha = plain_text(data["gotcha"], f"{name}.gotcha", 420)
    expected_names = {"source.srp"}
    if operation in EXECUTION_MODES:
        expected_names.add("expected.stdout")
    if operation == "execute-streams":
        expected_names.add("expected.stderr")
    references = data["files"]
    if type(references) is dict and "input.stdin" in references:
        require(operation in EXECUTION_MODES, f"{name}: stdin is valid only for interpreter cases")
        expected_names.add("input.stdin")
    files = exact_keys(references, expected_names, f"{name}.files")
    exact_members(path, expected_names | {"case.json"})
    payload: dict[str, bytes] = {}
    for filename in sorted(files):
        pin = files[filename]
        require(type(pin) is str and HASH.fullmatch(pin), f"{name}/{filename}: invalid SHA-256")
        loaded = small_text(path / filename,
                            MAX_SOURCE if filename == "source.srp" else MAX_FIXTURE,
                            empty=filename != "source.srp", source=filename == "source.srp")
        require(digest(loaded) == pin, f"{name}/{filename}: bytes differ from declared SHA-256")
        payload[filename] = loaded
    require(operation != "execute-streams" or bool(payload["expected.stderr"]),
            f"{name}: stream cases must explicitly demonstrate a nonempty stderr")
    diagnostic = _error_row(data["diagnostic"], name) if operation == "static-diagnostic" else None
    require(operation == "static-diagnostic" or data["diagnostic"] is None, f"{name}: extraneous diagnostic")
    require(diagnostic is None or diagnostic.line <= len(payload["source.srp"].splitlines()),
            f"{name}: diagnostic falls outside the source fixture")
    return ReviewCase(
        name, data["family"], counterpart, data["purpose"], operation, title, intent, rationale, gotcha,
        payload["source.srp"], payload.get("expected.stdout"), payload.get("expected.stderr"),
        payload.get("input.stdin"), diagnostic,
        files["source.srp"], metadata_hash, files.get("expected.stdout"), files.get("expected.stderr"),
        files.get("input.stdin"),
    )


def _clean_source(source: bytes) -> str:
    # A conservative second check for pure formatting copies. This is not a
    # parser or proof of semantic non-overlap between families.
    decoded = source.decode("utf-8")
    return "\n".join(line.strip() for line in decoded.splitlines() if line.strip())


def _check_index(families: tuple[Family, ...], cases: tuple[ReviewCase, ...]) -> None:
    rows = {case.id: case for case in cases}
    seen_exact = set()
    seen_format = set()
    covered = set()
    for case in cases:
        require(case.source_hash not in seen_exact, f"Duplicate exact source: {case.id}")
        seen_exact.add(case.source_hash)
        format_key = _clean_source(case.source)
        require(format_key not in seen_format, f"Duplicate formatted source: {case.id}")
        seen_format.add(format_key)
        covered.add(case.family)
        if case.counterpart is not None:
            other = rows.get(case.counterpart)
            require(other is not None and other.counterpart == case.id,
                    f"{case.id}: counterpart must point back")
            require(other.family == case.family, f"{case.id}: counterpart cannot cross a family or split")
    require(covered == {family.id for family in families}, "pack: every family must have a case")
    for family in families:
        require(sum(case.family == family.id for case in cases) >= 2,
                f"{family.id}: require more than one independently useful case in each family")


def load_pack(root: Path) -> ReviewPack:
    require(root.is_absolute(), "pack: use an explicit absolute root")
    regular_or_directory(root, directory=True)
    exact_members(root, {"pack.json", "cases"})
    regular_or_directory(root / "cases", directory=True)
    raw, manifest_hash = read_metadata(root / "pack.json")
    data = exact_keys(raw, ("schema", "id", "compiler", "families", "case_order", "license_review"), "pack")
    require(data["schema"] == PACK_SCHEMA and data["license_review"] == REVIEW,
            "pack: schema or license review gate differs")
    pack_id = safe_name(data["id"])
    pin = _pin(data["compiler"])
    families = _families(data["families"])
    order = _text_items(data["case_order"], "pack.case_order", 2, MAX_CASES, 72)
    order = tuple(safe_name(item) for item in order)
    exact_members(root / "cases", set(order))
    require(order == tuple(sorted(order)), "pack: case order must be canonical ASCII order")
    cases = tuple(_case(root / "cases" / name, {family.id for family in families}) for name in order)
    _check_index(families, cases)
    return ReviewPack(pack_id, root, manifest_hash, pin, families, cases)
