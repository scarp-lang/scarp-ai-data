"""Compare two already-qualified review snapshots without mixing claims."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .projection import MAX_RECEIPT, ReceiptCoverage, validate_receipt
from .spec import ReviewPack, decode_json, require

DELTA_SCHEMA = "scarp-behavior-review-delta-v1"
RUNTIME_FIELDS = (
    "exit_code", "stdout_sha256", "stderr_bytes", "stdout_bytes", "diagnostic",
)
INPUT_FIELDS = ("source_sha256", "stdin_sha256")
EXPECTATION_FIELDS = ("expected_sha256", "expected_stderr_sha256", "operation")


@dataclass(frozen=True)
class EvidenceView:
    pack: ReviewPack
    receipt: ReceiptCoverage
    by_case: dict[str, dict]

    @property
    def partition(self) -> dict[str, str]:
        by_family = {family.id: family.split for family in self.pack.families}
        return {case.id: by_family[case.family] for case in self.pack.cases}

    @property
    def family_map(self) -> dict[str, str]:
        return {case.id: case.family for case in self.pack.cases}


def evidence_view(pack: ReviewPack, submitted: bytes) -> EvidenceView:
    receipt = validate_receipt(pack, submitted)
    require(receipt.whole_pack, "delta comparison requires a complete receipt on both sides")
    parsed = decode_json(submitted, "replay comparison", MAX_RECEIPT)
    return EvidenceView(pack, receipt, {item["id"]: item for item in parsed["rows"]})


def changed_fields(old: dict, new: dict, fields: Iterable[str]) -> list[str]:
    return [field for field in fields if old[field] != new[field]]


def _observed_change(old: dict, new: dict) -> list[str]:
    names = changed_fields(old, new, RUNTIME_FIELDS)
    # The raw stderr JSON may contain an absolute temporary path and differs
    # across runs. Compare the normalized diagnostic semantics instead.
    if old["operation"] in {"execute", "execute-streams"} and new["operation"] in {"execute", "execute-streams"}:
        if old["stderr_sha256"] != new["stderr_sha256"]:
            names.append("stderr_sha256")
    return names


def _summary(row: dict, family: str, split: str) -> dict:
    return {
        "family": family,
        "partition": split,
        "operation": row["operation"],
        "source_sha256": row["source_sha256"],
        "fixture_sha256": row["expected_sha256"],
        "stderr_fixture_sha256": row["expected_stderr_sha256"],
        "stdin_sha256": row["stdin_sha256"],
        "observed_exit": row["exit_code"],
        "observed_stdout_sha256": row["stdout_sha256"],
        "diagnostic_code": row["diagnostic"]["code"] if row["diagnostic"] is not None else None,
    }


def compare_evidence(before: EvidenceView, after: EvidenceView) -> dict:
    """Compare like-for-like receipts; report where inputs or roles changed."""
    old_ids, new_ids = set(before.by_case), set(after.by_case)
    old_partition = before.partition
    new_partition = after.partition
    old_family = before.family_map
    new_family = after.family_map
    compiler_key = ("version", "tag_object", "commit", "executable_sha256", "platform")
    compiler_changes = [
        name for name in compiler_key
        if getattr(before.pack.pin, name) != getattr(after.pack.pin, name)
    ]
    matched = []
    groups = {
        "unchanged": 0,
        "observed_change": 0,
        "new_inputs_or_expectations": 0,
        "partition_review_required": 0,
        "added": len(new_ids - old_ids),
        "removed": len(old_ids - new_ids),
    }
    for key in sorted(old_ids & new_ids):
        left, right = before.by_case[key], after.by_case[key]
        input_fields = changed_fields(left, right, INPUT_FIELDS)
        expectation_fields = changed_fields(left, right, EXPECTATION_FIELDS)
        observation_fields = _observed_change(left, right)
        metadata_change = left["metadata_sha256"] != right["metadata_sha256"]
        partition_change = (old_partition[key] != new_partition[key] or old_family[key] != new_family[key])
        if partition_change:
            decision = "partition_review_required"
        elif input_fields or expectation_fields:
            decision = "new_inputs_or_expectations"
        elif observation_fields:
            decision = "observed_change"
        else:
            decision = "unchanged"
        groups[decision] += 1
        matched.append({
            "id": key,
            "classification": decision,
            "program_inputs_changed": input_fields,
            "declared_expectations_changed": expectation_fields,
            "replay_observations_changed": observation_fields,
            "case_metadata_changed": metadata_change,
            "before": _summary(left, old_family[key], old_partition[key]),
            "after": _summary(right, new_family[key], new_partition[key]),
        })
    return {
        "schema": DELTA_SCHEMA,
        "before_pack": before.pack.id,
        "after_pack": after.pack.id,
        "before_manifest_sha256": before.receipt.manifest_hash,
        "after_manifest_sha256": after.receipt.manifest_hash,
        "before_receipt_sha256": before.receipt.receipt_hash,
        "after_receipt_sha256": after.receipt.receipt_hash,
        "compiler_fields_changed": compiler_changes,
        "safe_to_call_a_compiler_change": False,
        "specific_limit": (
            "A change is an observed difference in these pinned receipts. "
            "Changed source, fixtures or partitions are not a compiler regression; matching output is not blind validation."
        ),
        "training_ready": False,
        "added": sorted(new_ids - old_ids),
        "removed": sorted(old_ids - new_ids),
        "counts": groups,
        "same_id_cases": matched,
    }
