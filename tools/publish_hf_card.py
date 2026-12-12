"""Publish only the managed public dataset card, never candidate records."""
import argparse
import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CARD = ROOT / "distribution/huggingface/README.md"
REPO = "ScarpLang/scarp-ai-data"
MARKER = b"<!-- scarp-ai-data:managed-card-v1 -->\n"
LIMIT = 32 * 1024
CARD_ONLY_FILES = {".gitattributes", "README.md"}
REVISION = re.compile(r"[0-9a-f]{40}\Z")


def validate_card(data):
    if not data.startswith(MARKER) or len(data) > LIMIT:
        raise ValueError("unexpected card format or size")
    if b"no training dataset release is available yet" not in data:
        raise ValueError("missing development status")
    if b"licensing and publication review remain pending" not in data:
        raise ValueError("missing licensing notice")
    data.decode("utf-8", errors="strict")
    return data


class PublicationBlocked(ValueError):
    """A fixed, non-sensitive guard failure."""


def merge_card(existing, data):
    # Preserve the original front matter byte-for-byte. Only metadata-only
    # or previously managed cards can be changed automatically.
    if not existing.strip():
        return data
    if existing.startswith(MARKER):
        return data
    header = re.match(rb"\A---\r?\n(?:[^\r\n]*\r?\n)*?---(?:\r?\n|\Z)", existing)
    if header:
        remaining = existing[header.end():]
        if not remaining.strip() or remaining.startswith(MARKER):
            prefix = header.group()
            if not prefix.endswith(b"\n"):
                prefix += b"\n"
            return prefix + data
    raise PublicationBlocked("existing unmanaged README body; manual reconciliation required")


@dataclass(frozen=True)
class CardPlan:
    parent: str
    existing: bytes | None
    updated: bytes

    def receipt(self):
        return {
            "repository": REPO,
            "revision": "main",
            "parent_commit": self.parent,
            "path": "README.md",
            "change_required": self.existing != self.updated,
            "existing_sha256": (
                None if self.existing is None else hashlib.sha256(self.existing).hexdigest()
            ),
            "proposed_sha256": hashlib.sha256(self.updated).hexdigest(),
            "candidate_records_uploaded": 0,
        }


def plan(api, download, data):
    """Check exact public repository, pinned file inventory and existing card."""
    validate_card(data)
    info = api.repo_info(REPO, repo_type="dataset", revision="main")
    if info.id != REPO or info.private is not False or info.gated is not False:
        raise PublicationBlocked("unexpected dataset identity or visibility")
    parent = info.sha
    if not isinstance(parent, str) or REVISION.fullmatch(parent) is None:
        raise PublicationBlocked("invalid remote commit identity")
    names = set(api.list_repo_files(REPO, repo_type="dataset", revision=parent))
    if names - CARD_ONLY_FILES:
        raise PublicationBlocked("non-card files found; manual reconciliation required")
    existing = download(parent) if "README.md" in names else None
    if existing is not None:
        if len(existing) > LIMIT:
            raise PublicationBlocked("remote README exceeds card limit")
        data = merge_card(existing, data)
    if len(data) > LIMIT:
        raise PublicationBlocked("combined README exceeds card limit")
    return CardPlan(parent, existing, data)


def publish(api, download, data, *, expected_parent, expected_sha256):
    """Only write the reviewed README, then verify pinned commit readback."""
    proposed = plan(api, download, data)
    if proposed.parent != expected_parent:
        raise PublicationBlocked("Hub head changed since review")
    if proposed.receipt()["proposed_sha256"] != expected_sha256:
        raise PublicationBlocked("proposed README changed since review")
    if proposed.existing == proposed.updated:
        return proposed.parent, "already current"
    data, parent = proposed.updated, proposed.parent
    commit = api.upload_file(
        path_or_fileobj=data, path_in_repo="README.md", repo_id=REPO,
        repo_type="dataset", revision="main", parent_commit=parent,
        commit_message="Publish Scarp AI Data project card",
    )
    revision = commit.oid
    if not isinstance(revision, str) or REVISION.fullmatch(revision) is None or download(revision) != data:
        raise PublicationBlocked("remote commit verification failed")
    return revision, "published and verified"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true", help="apply a reviewed README-only plan")
    parser.add_argument("--expected-parent", help="parent_commit printed by the read-only plan")
    parser.add_argument("--expected-sha256", help="proposed_sha256 printed by the read-only plan")
    args = parser.parse_args(argv)
    if args.publish:
        if (not args.expected_parent or REVISION.fullmatch(args.expected_parent) is None
                or not args.expected_sha256
                or re.fullmatch(r"[0-9a-f]{64}", args.expected_sha256) is None):
            parser.error("--publish requires an exact --expected-parent and --expected-sha256")
        token = os.environ.get("HF_TOKEN")
        if not token:
            raise SystemExit("HF_TOKEN is missing; use the approved repository secret")
    elif args.expected_parent is not None or args.expected_sha256 is not None:
        parser.error("review hashes are only used with --publish")
    else:
        token = False  # Public read; never load cached credentials for a preview.

    from huggingface_hub import HfApi, hf_hub_download
    api = HfApi(token=token)

    def download(revision):
        path = hf_hub_download(
            repo_id=REPO, filename="README.md", repo_type="dataset",
            revision=revision, token=token, force_download=True,
        )
        return Path(path).read_bytes()

    try:
        data = CARD.read_bytes()
        if args.publish:
            revision, result = publish(
                api, download, data, expected_parent=args.expected_parent,
                expected_sha256=args.expected_sha256,
            )
            print(f"{REPO}: {result}; revision {revision}")
        else:
            print(json.dumps(plan(api, download, data).receipt(), indent=2, sort_keys=True))
    except Exception as exc:
        # Never log credentials or raw network request/response objects.
        if isinstance(exc, PublicationBlocked):
            print("Card publication blocked:", str(exc))
        elif isinstance(exc, ValueError):
            print("Card publication blocked by a validation or overwrite guard.")
        else:
            response = getattr(exc, "response", None)
            print("Hub request failed:", type(exc).__name__, getattr(response, "status_code", None))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
