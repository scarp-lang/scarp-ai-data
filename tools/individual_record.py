"""Read individual v1 candidate records without silently accepting format drift."""
import hashlib
import json
import math
from itertools import chain
import re
from pathlib import Path

from individual_compiler import COMMIT, check_pin, require

RECORD_FIELDS = frozenset({
    "format", "id", "title", "difficulty", "intended_use", "contract", "signature",
    "reference", "explanation", "compiler", "provenance", "license_status",
    "validation", "cases", "learning",
})
RECORD_BYTES = 256 * 1024
MAX_CASES = 512
TASK_FILENAME = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*\.json\Z")
CASE_ID = re.compile(r"[a-z][a-z0-9_]*\Z")


def case_source(program, case):
    """Assemble exactly the bytes encoded for one compiler invocation."""
    return program + "\n" + case["harness"]


def source_sha256(source):
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def fields(value, keys, label):
    require(type(value) is dict, f"{label}: expected JSON object")
    extras, missing = set(value) - keys, keys - set(value)
    require(not missing and not extras,
            f"{label}: missing {sorted(missing)!r}; unexpected {sorted(extras)!r}")


def text(value, label, limit):
    require(type(value) is str and value.strip() and len(value) <= limit,
            f"{label}: expected bounded non-empty text")


def no_duplicates(pairs):
    value = {}
    for key, item in pairs:
        require(key not in value, f"duplicate JSON key: {key}")
        value[key] = item
    return value


def reject_nonfinite(value):
    raise ValueError(f"non-standard JSON number: {value}")


def finite_json_float(literal):
    """Reject decimal exponent overflow as well as special JSON constants."""
    value = float(literal)
    require(math.isfinite(value), "non-finite JSON number")
    return value


def decode_json(raw):
    """Decode evidence JSON using only finite numbers and Unicode scalars.

    The JSON decoder joins valid surrogate pairs but otherwise preserves
    isolated surrogates; the latter cannot be hashed or passed to Scarp
    as UTF-8. Check keys as well as values before any schema-specific work.
    The iterator stack uses space proportional to nesting, not row count.
    """
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    value = json.loads(
        raw, object_pairs_hook=no_duplicates,
        parse_constant=reject_nonfinite, parse_float=finite_json_float,
    )
    pending = [iter((value,))]
    while pending:
        for entry in pending[-1]:
            if isinstance(entry, dict):
                pending.append(chain.from_iterable(entry.items()))
                break
            if isinstance(entry, list):
                pending.append(iter(entry))
                break
            if isinstance(entry, str) and not entry.isascii():
                try:
                    entry.encode("utf-8")
                except UnicodeEncodeError as exc:
                    raise ValueError("unpaired Unicode surrogate") from exc
        else:
            pending.pop()
    return value


# Reject ambiguous path encodings rather than normalizing them. The linter
# checks the identity written in a record; it does not fetch external pages.
SOURCE_SEGMENT = r"[A-Za-z0-9_][A-Za-z0-9_.-]*"
SOURCE_CITATION = re.compile(
    rf"https://github\.com/scarp-lang/scarp/blob/{COMMIT}/"
    rf"{SOURCE_SEGMENT}(?:/{SOURCE_SEGMENT})*"
    r"(?:#L(?P<start>[1-9][0-9]{0,8})(?:-L(?P<end>[1-9][0-9]{0,8}))?)?\Z"
)


def require_source_citation(value, label):
    text(value, label, 1024)
    found = SOURCE_CITATION.fullmatch(value)
    require(found and (found["end"] is None or int(found["start"]) <= int(found["end"])),
            f"{label}: expected a release-pinned GitHub source URL or ascending line range")


def lint_record(data, label):
    fields(data, RECORD_FIELDS, label)
    for name, limit in (("id", 96), ("title", 256), ("contract", 8000), ("explanation", 8000),
                        ("signature", 2048), ("reference", 32000)):
        text(data[name], f"{label}/{name}", limit)
    require(data["difficulty"] in ("beginner", "intermediate", "advanced"),
            f"{label}: unknown difficulty")
    fields(data["compiler"], {"version", "commit", "archive_url", "archive_sha256"}, label + "/compiler")
    check_pin(data["compiler"])
    fields(data["provenance"], {"kind", "syntax_references", "oracle"}, label + "/provenance")
    provenance = data["provenance"]
    require(provenance["kind"] == "original_generated", f"{label}: unknown provenance kind")
    text(provenance["oracle"], label + "/provenance/oracle", 256)
    origins = provenance["syntax_references"]
    require(type(origins) is list and 1 <= len(origins) <= 32, f"{label}: missing or excessive syntax references")
    for origin in origins:
        require_source_citation(origin, label + "/provenance/syntax_reference")
    require(len(origins) == len(set(origins)), f"{label}: duplicate syntax references")
    fields(data["validation"], {"status"}, label + "/validation")
    require(type(data["learning"]) is dict, f"{label}: invalid learning metadata")
    cases = data["cases"]
    require(type(cases) is list and 1 <= len(cases) <= MAX_CASES, f"{label}: invalid case count")
    seen = set()
    for i, case in enumerate(cases):
        origin = f"{label}/cases[{i}]"
        fields(case, {"id", "arguments", "harness", "expected"}, origin)
        key = case["id"]
        require(type(key) is str and len(key) <= 96 and CASE_ID.fullmatch(key) and key not in seen,
                f"{origin}: invalid or duplicate case identity")
        seen.add(key)
        require(type(case["arguments"]) is dict, f"{origin}: expected argument object")
        text(case["harness"], origin + "/harness", 16000)
        fields(case["expected"], {"exit_code", "stdout", "stderr"}, origin + "/expected")
        require(type(case["expected"]["exit_code"]) is int, f"{origin}: invalid exit code type")
        for stream in ("stdout", "stderr"):
            value = case["expected"][stream]
            require(type(value) is str and len(value) <= 65536, f"{origin}: invalid {stream}")


def read_record(path: Path):
    require(path.is_file() and not path.is_symlink(), f"{path.name}: expected a regular task file")
    with path.open("rb") as f:
        raw = f.read(RECORD_BYTES + 1)
    require(len(raw) <= RECORD_BYTES, f"{path.name}: task file exceeds byte limit")
    try:
        data = decode_json(raw)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ValueError(f"{path.name}: {exc}") from exc
    lint_record(data, path.name)
    return data


def check_inventory(directory: Path, names):
    expected = {name + ".json" for name in names}
    actual = set()
    for member in directory.iterdir():
        require(member.is_file() and not member.is_symlink() and TASK_FILENAME.fullmatch(member.name),
                f"unexpected entry in {directory.name}: {member.name}")
        actual.add(member.name)
    require(actual == expected,
            f"{directory.name}: missing tasks {sorted(expected - actual)!r}; unregistered tasks {sorted(actual - expected)!r}")
