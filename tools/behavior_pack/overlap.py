"""Deterministic review hints for possible source-shape overlap.

This lightweight lexer is not the Scarp parser. It is deliberately suitable
for only retrospective review prompts and does not certify corpus isolation.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import itertools
import re
from typing import Iterator

from .spec import ReviewCase, ReviewPack

GRAM = 5
MIN_STREAK = 10
INTERESTING_DISTANCE = 0.70
MAX_REVIEW_PAIRS = 36

TOKEN = re.compile(
    r"(?P<comment>//[^\n]*|/\*[\s\S]*?\*/)"
    r'|(?P<string>"(?:[^"\\\n]|\\.)*")'
    r"|(?P<number>\d+(?:\.\d+)?)"
    r"|(?P<name>[^\W\d]\w*)"
    r"|(?P<operator>->|::|==|!=|<=|>=|\+=|-=|\S)",
    re.UNICODE,
)
KEYWORDS = frozenset({
    "bind", "var", "if", "else", "funcra", "pure", "record", "new", "match", "on", "case",
    "return", "repeat", "while", "assert", "print", "println", "and", "or", "true", "false",
    "integer", "decimal", "string", "boolean", "unit", "tuple", "map", "array", "list", "option", "result",
})


@dataclass(frozen=True)
class SourceShape:
    tokens: tuple[str, ...]
    short: bool
    grams: frozenset[tuple[str, ...]]


@dataclass(frozen=True)
class ReviewPair:
    left: str
    left_family: str
    left_partition: str
    right: str
    right_family: str
    right_partition: str
    coefficient: float
    shared_grams: int

    def as_json(self) -> dict:
        return {
            "left": self.left,
            "left_family": self.left_family,
            "left_partition": self.left_partition,
            "right": self.right,
            "right_family": self.right_family,
            "right_partition": self.right_partition,
            "coefficient": self.coefficient,
            "shared_grams": self.shared_grams,
            "review_only": True,
        }


def _tokens(source: str) -> Iterator[str]:
    for match in TOKEN.finditer(source):
        kind = match.lastgroup
        if kind == "comment":
            continue
        value = match.group()
        if kind == "string":
            yield "<string>"
        elif kind == "number":
            yield "<number>"
        elif kind == "name" and value not in KEYWORDS:
            yield "<identifier>"
        else:
            yield value


def shape(source: bytes) -> SourceShape:
    tokens = tuple(_tokens(source.decode("utf-8")))
    return SourceShape(
        tokens,
        len(tokens) < MIN_STREAK,
        frozenset(tokens[index:index + GRAM] for index in range(max(0, len(tokens) - GRAM + 1))),
    )


def candidate_pair(
    a: ReviewCase, b: ReviewCase, partitions: dict[str, str], signatures: dict[str, SourceShape]
) -> ReviewPair | None:
    if a.family == b.family:
        return None
    left, right = signatures[a.id], signatures[b.id]
    if left.short or right.short or not left.grams or not right.grams:
        return None
    overlap = left.grams & right.grams
    union = left.grams | right.grams
    ratio = len(overlap) / len(union)
    if ratio < INTERESTING_DISTANCE:
        return None
    return ReviewPair(
        a.id, a.family, partitions[a.family],
        b.id, b.family, partitions[b.family],
        round(ratio, 4), len(overlap),
    )


def review_overlap(pack: ReviewPack) -> dict:
    partitions = {family.id: family.split for family in pack.families}
    shapes = {case.id: shape(case.source) for case in pack.cases}
    pairs = []
    for left, right in itertools.combinations(pack.cases, 2):
        proposed = candidate_pair(left, right, partitions, shapes)
        if proposed is not None:
            pairs.append(proposed)
    pairs.sort(key=lambda item: (-item.coefficient, item.left, item.right))
    cross_partition = [item for item in pairs if item.left_partition != item.right_partition]
    labeled = Counter(case.purpose for case in pack.cases)
    operations = Counter(case.operation for case in pack.cases)
    concepts = sorted({concept for family in pack.families for concept in family.shared_concepts})
    return {
        "status": "heuristic_review_only",
        "schema": "scarp-behavior-overlap-v1",
        "manifest_sha256": pack.manifest_hash,
        "compared": len(pack.cases) * (len(pack.cases) - 1) // 2,
        "short_cases_not_graded": sum(model.short for model in shapes.values()),
        "program_shape": {
            "window_tokens": GRAM,
            "candidate_jaccard_floor": INTERESTING_DISTANCE,
            "keywords_retained": True,
            "source_literals_and_identifiers_folded": True,
        },
        "partitions": pack.summary()["splits"],
        "paired_rows": sum(case.counterpart is not None for case in pack.cases),
        "purposes": dict(sorted(labeled.items())),
        "operations": dict(sorted(operations.items())),
        "declared_concepts": concepts,
        "flagged_cross_family_pairs": len(pairs),
        "flagged_cross_partition_pairs": len(cross_partition),
        "shown": [item.as_json() for item in pairs[:MAX_REVIEW_PAIRS]],
        "scope_limit": "Similarity hints are neither proof of duplication nor evidence of no contamination.",
        "blind_eval": False,
        "train_export_authorized": False,
    }
