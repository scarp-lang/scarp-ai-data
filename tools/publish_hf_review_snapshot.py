"""Publish one managed ScarpLang review-mirror commit, not a training split."""
import hashlib
import io
import json
import os
import re
import zipfile
from pathlib import Path

from publish_hf_card import CARD, REPO, ROOT, PublicationBlocked, merge_card, validate_card

PREFIX = "review/"
FILES = ("open-pr-changes.jsonl", "candidate-index.jsonl", "public-tooling.zip")
SCHEMA = "scarp-hub-review-snapshot/v1"
CAP = 8 * 1024 * 1024
HEX = re.compile(r"[0-9a-f]{40}")
BLOB_PATH = re.compile(r"blobs/([0-9a-f]{64})")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def validate_bundle(root):
    root = Path(root)
    if {p.name for p in root.iterdir()} != {"manifest.json", *FILES}:
        raise PublicationBlocked("unexpected review bundle inventory")
    payload = {}
    for name in ("manifest.json", *FILES):
        item = root / name
        if not item.is_file() or item.is_symlink() or item.stat().st_size > CAP:
            raise PublicationBlocked("unexpected review bundle member")
        payload[name] = item.read_bytes()
    if sum(map(len, payload.values())) > CAP:
        raise PublicationBlocked("review bundle exceeds size cap")
    manifest = json.loads(payload["manifest.json"])
    if (
        manifest.get("schema") != SCHEMA
        or manifest.get("repository") != "scarp-lang/scarp-ai-data"
        or set(manifest.get("files", {})) != set(FILES)
        or manifest.get("intended_use") != "public engineering review; no training split"
    ):
        raise PublicationBlocked("unexpected review bundle manifest")
    for name in FILES:
        if manifest["files"][name] != {"bytes": len(payload[name]), "sha256": sha256(payload[name])}:
            raise PublicationBlocked("review payload digest mismatch")

    views = manifest["views"]
    if not views or views[0].get("view") != "main" or not HEX.fullmatch(views[0].get("head", "")):
        raise PublicationBlocked("missing canonical main source")
    ids = {view["view"] for view in views}
    if len(ids) != len(views) or len(views) - 1 != manifest["counts"]["open_prs"]:
        raise PublicationBlocked("invalid source view count")
    for view in views[1:]:
        if (view.get("author") != "sanskarIN"
                or view.get("view") != f"pr-{view.get('number')}"
                or not isinstance(view.get("draft"), bool)
                or not HEX.fullmatch(view.get("head", ""))
                or not HEX.fullmatch(view.get("compare_from", ""))):
            raise PublicationBlocked("unrecognized PR source or review status")

    allowed_metadata = {"view", "path", "git_blob", "bytes", "distribution", "id", "format",
                        "license_status", "intended_use", "compiler", "validation"}
    catalog = [json.loads(line) for line in payload["candidate-index.jsonl"].splitlines()]
    if len(catalog) != manifest["counts"]["candidate_metadata"] or any(
        set(row) - allowed_metadata or row.get("view") not in ids
        or row.get("distribution") != "metadata_only"
        or (row.get("compiler") is not None and set(row["compiler"]) - {"version", "commit"})
        for row in catalog
    ):
        raise PublicationBlocked("candidate catalog is not metadata-only")
    changes = [json.loads(line) for line in payload["open-pr-changes.jsonl"].splitlines()]
    if (len(changes) != manifest["counts"]["changes"]
            or any(set(row) != {"view", "path", "state", "before_blob", "after_blob", "after_bytes"}
                   or row["view"] not in ids or row["view"] == "main"
                   or row["state"] not in {"added", "modified", "deleted"} for row in changes)
            or any(sum(row["view"] == view["view"] for row in changes) != view["changed_files"]
                   for view in views[1:])):
        raise PublicationBlocked("invalid PR change index")

    approved = set()
    for view in views:
        for entry in view["tool_map"]:
            if "tool_sha256" in entry:
                approved.add(entry["tool_sha256"])
    with zipfile.ZipFile(io.BytesIO(payload["public-tooling.zip"])) as zf:
        members = zf.infolist()
        if len(members) != manifest["counts"]["tool_blobs"] or sum(m.file_size for m in members) > CAP:
            raise PublicationBlocked("invalid archive member count or size")
        seen = set()
        for member in members:
            match = BLOB_PATH.fullmatch(member.filename)
            if not match or match[1] in seen or match[1] not in approved or sha256(zf.read(member)) != match[1]:
                raise PublicationBlocked("unexpected archive member or digest")
            seen.add(match[1])
        if seen != approved:
            raise PublicationBlocked("missing approved public tool blob")
    return {PREFIX + name: body for name, body in payload.items()}


def publish(api, download, operation_add, card, files):
    validate_card(card)
    permitted = {PREFIX + name for name in ("manifest.json", *FILES)}
    if set(files) != permitted or not all(name.startswith(PREFIX) for name in files):
        raise PublicationBlocked("unexpected publication file list")
    parent = api.repo_info(REPO, repo_type="dataset", revision="main").sha
    if not parent:
        raise PublicationBlocked("missing remote parent commit")
    existing = set(api.list_repo_files(REPO, repo_type="dataset", revision=parent))
    if "README.md" not in existing:
        raise PublicationBlocked("missing existing managed card")
    if any(name.startswith(PREFIX) and name not in permitted for name in existing):
        raise PublicationBlocked("unexpected content in managed remote namespace")
    if PREFIX + "manifest.json" in existing:
        prior = json.loads(download(PREFIX + "manifest.json", parent))
        if prior.get("schema") != SCHEMA or prior.get("repository") != "scarp-lang/scarp-ai-data":
            raise PublicationBlocked("existing review manifest is not managed")
    elif existing & permitted:
        raise PublicationBlocked("partial unmanaged review snapshot")
    readme = download("README.md", parent)
    desired = {"README.md": merge_card(readme, card), **files}
    operations = [
        operation_add(path_in_repo=name, path_or_fileobj=data)
        for name, data in sorted(desired.items())
        if name not in existing or download(name, parent) != data
    ]
    if not operations:
        return parent, "already current"
    commit = api.create_commit(
        repo_id=REPO, repo_type="dataset", revision="main", parent_commit=parent,
        operations=operations, commit_message="Mirror Scarp AI Data main and open PR review snapshot",
    )
    revision = commit.oid
    if not revision or any(download(name, revision) != data for name, data in desired.items()):
        raise PublicationBlocked("remote commit verification failed")
    return revision, "published and verified in one commit"


def main():
    from huggingface_hub import CommitOperationAdd, HfApi, hf_hub_download

    token = os.environ.get("HF_TOKEN")
    if not token:
        raise SystemExit("HF_TOKEN repository secret is missing")
    api = HfApi(token=token)

    def download(name, revision):
        return Path(hf_hub_download(
            repo_id=REPO, filename=name, repo_type="dataset", revision=revision,
            token=token, force_download=True,
        )).read_bytes()

    try:
        files = validate_bundle(ROOT / "distribution/huggingface/review")
        revision, status = publish(api, download, CommitOperationAdd, CARD.read_bytes(), files)
    except PublicationBlocked as exc:
        print("Review snapshot blocked:", str(exc))
        raise SystemExit(1) from None
    except Exception as exc:
        response = getattr(exc, "response", None)
        print("Review snapshot request failed:", type(exc).__name__, getattr(response, "status_code", None))
        raise SystemExit(1) from None
    print(f"{REPO}: {status}; revision {revision}")


if __name__ == "__main__":
    main()
