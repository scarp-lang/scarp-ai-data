"""Build a data-minimized, reproducible review snapshot from authorized Git refs."""
import hashlib
import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "distribution" / "huggingface" / "review"
REPO = "scarp-lang/scarp-ai-data"
HEX = re.compile(r"[0-9a-f]{40}")
TOOL = re.compile(r"tools/[A-Za-z0-9_-]+\.py")
FAMILY = ("datasets/", "fixtures/", "examples/", "receipts/")
MAX_FILE = 256 * 1024
MAX_TOOLS = 4 * 1024 * 1024


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args])


def sha256(value):
    return hashlib.sha256(value).hexdigest()


def tree(revision):
    if not HEX.fullmatch(revision):
        raise ValueError("a full source commit is required")
    data = {}
    for record in git("ls-tree", "-r", "-l", "-z", revision).split(b"\0"):
        if not record:
            continue
        attributes, name = record.split(b"\t", 1)
        mode, kind, oid, size = attributes.decode("ascii").split()
        if kind == "blob":
            data[name.decode("utf-8")] = (mode, oid, int(size))
    return data


def write_bundle(snapshot):
    if snapshot["repository"] != REPO:
        raise ValueError("unexpected source repository")
    prs = snapshot["prs"]
    if not prs or len({item["number"] for item in prs}) != len(prs):
        raise ValueError("empty or duplicate PR inventory")

    all_changes, catalog, tools, views = [], [], {}, []
    trees = {}

    def get_tree(commit):
        if commit not in trees:
            trees[commit] = tree(commit)
        return trees[commit]

    def read_blob(oid, size):
        if size > MAX_FILE:
            raise ValueError("individual public source file exceeded review cap")
        return git("cat-file", "blob", oid)

    def package_source(view_name, revision, paths, excluded):
        entries = get_tree(revision)
        for name in sorted(paths):
            mode, oid, size = entries[name]
            # Keep repository license and public verification tooling only.
            if mode == "100644" and (name == "LICENSE" or TOOL.fullmatch(name)):
                if oid not in tools:
                    content = read_blob(oid, size)
                    # These files come from maintainer-owned public trees only.
                    # Avoid exporting even obvious credentials from public source.
                    if re.search(rb"(?:-----BEGIN [A-Z ]*PRIVATE KEY-----|hf_[A-Za-z0-9]{30,}|gh[pousr]_[A-Za-z0-9]{28,})", content):
                        excluded.append({"path": name, "reason": "credential-shaped content"})
                        continue
                    tools[oid] = content
                    if sum(map(len, tools.values())) > MAX_TOOLS:
                        raise ValueError("tool review archive exceeded cap")
                excluded.append({"path": name, "tool_sha256": sha256(tools[oid])})
            elif name.startswith(FAMILY):
                row = {"view": view_name, "path": name, "git_blob": oid, "bytes": size,
                       "distribution": "metadata_only"}
                # Copy an explicitly scoped subset of structured review metadata,
                # never tasks, prompts, cases, reference solutions, or payloads.
                if mode == "100644" and name.endswith(".json") and size <= MAX_FILE:
                    try:
                        body = json.loads(read_blob(oid, size))
                    except (UnicodeError, ValueError):
                        body = None
                    if isinstance(body, dict):
                        for key in ("id", "format", "license_status", "intended_use"):
                            if isinstance(body.get(key), str):
                                row[key] = body[key]
                        if isinstance(body.get("compiler"), dict):
                            row["compiler"] = {k: v for k, v in body["compiler"].items()
                                               if k in {"version", "commit"} and isinstance(v, str)}
                        if isinstance(body.get("validation"), dict) and isinstance(body["validation"].get("status"), str):
                            row["validation"] = body["validation"]["status"]
                catalog.append(row)

    main = snapshot["main"]
    latest = get_tree(main)
    main_selection = []
    package_source("main", main, latest, main_selection)
    views.append({"view": "main", "head": main, "tracked_files": len(latest),
                  "tool_map": main_selection})
    for pull in sorted(prs, key=lambda item: item["number"]):
        head, base = pull["head"], pull["base"]
        get_tree(head)
        get_tree(base)
        comparison = git("merge-base", base, head).decode("ascii").strip()
        before, after = get_tree(comparison), get_tree(head)
        view = f"pr-{pull['number']}"
        changed = {name for name in before.keys() | after.keys() if before.get(name) != after.get(name)}
        selection = []
        package_source(view, head, changed & after.keys(), selection)
        for name in sorted(changed):
            old, new = before.get(name), after.get(name)
            all_changes.append({
                "view": view, "path": name,
                "state": "modified" if old and new else "added" if new else "deleted",
                "before_blob": old[1] if old else None, "after_blob": new[1] if new else None,
                "after_bytes": new[2] if new else None,
            })
        views.append({**pull, "view": view, "compare_from": comparison,
                      "changed_files": len(changed), "tool_map": selection})

    def lines(values):
        return (("\n".join(json.dumps(row, ensure_ascii=False, sort_keys=True) for row in values) + "\n")
                .encode("utf-8"))

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        hashes = {sha256(blob): blob for blob in tools.values()}
        for digest, blob in sorted(hashes.items()):
            info = zipfile.ZipInfo(f"blobs/{digest}", date_time=(1980, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, blob)
    payload = {
        "open-pr-changes.jsonl": lines(all_changes),
        "candidate-index.jsonl": lines(catalog),
        "public-tooling.zip": buf.getvalue(),
    }
    manifest = {
        "schema": "scarp-hub-review-snapshot/v1", "repository": REPO,
        "captured_utc": snapshot["captured_utc"], "views": views,
        "counts": {"open_prs": len(prs), "changes": len(all_changes),
                   "candidate_metadata": len(catalog), "tool_blobs": len(hashes)},
        "files": {key: {"bytes": len(value), "sha256": sha256(value)}
                  for key, value in payload.items()},
        "intended_use": "public engineering review; no training split",
    }
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for name, value in payload.items():
        (OUTPUT / name).write_bytes(value)
    (OUTPUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8", newline="\n",
    )
    print(json.dumps(manifest["counts"], sort_keys=True))


if __name__ == "__main__":
    write_bundle(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig")))
