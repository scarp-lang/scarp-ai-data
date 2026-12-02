"""Publish only the managed public dataset card, never candidate records."""
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CARD = ROOT / "distribution/huggingface/README.md"
REPO = "ScarpLang/scarp-ai-data"
MARKER = b"<!-- scarp-ai-data:managed-card-v1 -->\n"
LIMIT = 32 * 1024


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


def publish(api, download, data):
    """Only write README.md; compare the parent SHA and verify the result."""
    validate_card(data)
    info = api.repo_info(REPO, repo_type="dataset", revision="main")
    parent = info.sha
    if not parent:
        raise PublicationBlocked("missing remote commit")
    names = set(api.list_repo_files(REPO, repo_type="dataset", revision=parent))
    if "README.md" in names:
        existing = download(parent)
        data = merge_card(existing, data)
        if existing == data:
            return parent, "already current"
    commit = api.upload_file(
        path_or_fileobj=data, path_in_repo="README.md", repo_id=REPO,
        repo_type="dataset", revision="main", parent_commit=parent,
        commit_message="Publish Scarp AI Data project card",
    )
    revision = commit.oid
    if not revision or download(revision) != data:
        raise PublicationBlocked("remote commit verification failed")
    return revision, "published and verified"


def main():
    from huggingface_hub import HfApi, hf_hub_download
    token = os.environ.get("HF_TOKEN")
    if not token:
        raise SystemExit("HF_TOKEN repository secret is missing")
    api = HfApi(token=token)

    def download(revision):
        path = hf_hub_download(
            repo_id=REPO, filename="README.md", repo_type="dataset",
            revision=revision, token=token, force_download=True,
        )
        return Path(path).read_bytes()

    try:
        revision, result = publish(api, download, CARD.read_bytes())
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
    print(f"{REPO}: {result}; revision {revision}")


if __name__ == "__main__":
    main()
