"""Build and publish one exact public-source migration, including PR snapshots."""
import hashlib
import io
import json
import os
import re
import stat
import subprocess
import sys
import zipfile
from pathlib import Path, PurePosixPath

from publish_hf_card import CARD, REPO, ROOT, PublicationBlocked, merge_card, validate_card

BUNDLE = ROOT / "distribution" / "huggingface" / "source-migration"
GITHUB = "scarp-lang/scarp-ai-data"
PREFIX = "source-migration/"
FORMAT = "scarp-hf-full-source-migration/v1"
OID = re.compile(r"[a-f0-9]{40}")
MAX_MEMBER = 10 * 1024 * 1024
MAX_TOTAL = 50 * 1024 * 1024
CREDENTIAL = re.compile(
    rb"-----BEGIN (?:OPENSSH |RSA |EC |DSA |ENCRYPTED )?PRIVATE KEY-----"
    rb"|(?:hf_[A-Za-z0-9]{30,}|gh[pousr]_[A-Za-z0-9]{28,}|github_pat_[A-Za-z0-9_]{50,})"
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args])


def okay_path(name):
    p = PurePosixPath(name)
    return not (
        not name or p.is_absolute() or "\\" in name or ":" in name
        or any(t in {"", ".", ".."} or t.lower() == ".git" for t in name.split("/"))
        or any(ord(c) < 32 for c in name)
    )


def members(blob):
    if len(blob) > MAX_MEMBER:
        raise PublicationBlocked("compressed source archive exceeds scope")
    tracked = {}
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        infos = zf.infolist()
        if len(infos) > 5000 or sum(i.file_size for i in infos) > MAX_TOTAL:
            raise PublicationBlocked("source archive expands beyond the approved envelope")
        folded = set()
        for i in infos:
            if i.is_dir():
                if not okay_path(i.filename.rstrip("/")):
                    raise PublicationBlocked("invalid archive directory path")
                continue
            if (not okay_path(i.filename)
                    or stat.S_ISLNK(i.external_attr >> 16)
                    or i.filename.lower() in folded
                    or i.file_size > MAX_MEMBER):
                raise PublicationBlocked("unsafe, duplicate or oversized source path")
            folded.add(i.filename.lower())
            data = zf.read(i)
            if CREDENTIAL.search(data):
                raise PublicationBlocked("source contains credential-shaped content; not mirrored")
            tracked[i.filename] = data
    return tracked


def export_tree(revision):
    if not OID.fullmatch(revision):
        raise PublicationBlocked("a full public git commit is required")
    tree = {}
    for row in git("ls-tree", "-r", "-l", "-z", revision).split(b"\0"):
        if not row:
            continue
        attrs, name = row.split(b"\t", 1)
        mode, kind, oid, size = attrs.decode("ascii").split()
        if kind != "blob" or mode not in {"100644", "100755"}:
            raise PublicationBlocked("cannot mirror nested repository or symlink as a regular file")
        tree[name.decode("utf-8")] = (oid, int(size), mode)
    if sum(row[1] for row in tree.values()) > MAX_TOTAL or any(row[1] > MAX_MEMBER for row in tree.values()):
        raise PublicationBlocked("tracked source exceeds approved envelope")
    # Read the raw objects so export attributes cannot omit or substitute source bytes.
    query = "".join(oid + "\n" for oid, _, _ in tree.values()).encode("ascii")
    meta = subprocess.run(["git", "-C", str(ROOT), "cat-file", "--batch"],
                          input=query, capture_output=True, check=True)
    raw = io.BytesIO(meta.stdout)
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as out:
        for name, (oid, size, mode) in tree.items():
            if raw.readline() != f"{oid} blob {size}\n".encode("ascii"):
                raise PublicationBlocked("unexpected raw Git source object")
            body = raw.read(size)
            if raw.read(1) != b"\n" or hashlib.sha1(
                    f"blob {size}\0".encode("ascii") + body).hexdigest() != oid:
                raise PublicationBlocked("raw Git source object differs from the tree")
            record = zipfile.ZipInfo(name)
            record.create_system = 3
            record.external_attr = int(mode, 8) << 16
            out.writestr(record, body, compress_type=zipfile.ZIP_DEFLATED)
        if raw.read(1):
            raise PublicationBlocked("unexpected extra raw source objects")
    archive = packed.getvalue()
    by_path = members(archive)
    if set(by_path) != set(tree):
        raise PublicationBlocked("archive inventory differs from the Git source tree")
    return archive, by_path


def validate_views(meta):
    if meta["repo"] != GITHUB or not OID.fullmatch(meta["main"]):
        raise PublicationBlocked("unexpected GitHub source or invalid main revision")
    numbers = set()
    for row in meta["prs"]:
        n = row["number"]
        if (not isinstance(n, int) or isinstance(n, bool) or not 0 < n < 10000
                or n in numbers or row["author"] != "sanskarIN"
                or not isinstance(row["draft"], bool) or not OID.fullmatch(row["head"])
                or not OID.fullmatch(row["base"])):
            raise PublicationBlocked("unknown PR source, duplicate PR or missing review state")
        numbers.add(n)
    if not numbers or len(numbers) > 40:
        raise PublicationBlocked("empty or unusually large PR migration")


def build(input_path, root=BUNDLE):
    meta = json.loads(Path(input_path).read_text(encoding="utf-8-sig"))
    validate_views(meta)
    root = Path(root)
    if root.exists():
        raise PublicationBlocked("refusing to replace an earlier local bundle")
    snapshot = {"format": FORMAT, **meta, "archives": {}}
    names = [("main.zip", meta["main"])] + [
        (f'pr-{row["number"]}.zip', row["head"]) for row in meta["prs"]
    ]
    objects = {}
    for name, oid in names:
        zip_bytes, contents = export_tree(oid)
        objects[name] = zip_bytes
        snapshot["archives"][name] = {
            "commit": oid, "files": len(contents), "bytes": len(zip_bytes),
            "sha256": digest(zip_bytes),
            "tree": {path: digest(data) for path, data in sorted(contents.items())},
        }
    if sum(map(len, objects.values())) > MAX_TOTAL:
        raise PublicationBlocked("all compressed archives exceed approved envelope")
    root.mkdir(parents=True)
    for name, body in objects.items():
        (root / name).write_bytes(body)
    (root / "manifest.json").write_text(
        json.dumps(snapshot, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8", newline="\n",
    )
    print(f'Pinned {len(objects)} exact source trees, {sum(x["files"] for x in snapshot["archives"].values())} files.')


def prepare(root=BUNDLE):
    root = Path(root)
    item = root / "manifest.json"
    if item.is_symlink() or item.stat().st_size > MAX_MEMBER:
        raise PublicationBlocked("unusual source migration manifest")
    raw = item.read_bytes()
    meta = json.loads(raw)
    if meta.get("format") != FORMAT:
        raise PublicationBlocked("unexpected source migration format")
    validate_views(meta)
    pins = {"main.zip": meta["main"], **{f'pr-{x["number"]}.zip': x["head"] for x in meta["prs"]}}
    if set(meta["archives"]) != set(pins) or {x.name for x in root.iterdir()} != {"manifest.json", *pins}:
        raise PublicationBlocked("unexpected source archive inventory")
    result = {PREFIX + "manifest.json": raw}
    count = 0
    for name, commit in pins.items():
        item = root / name
        data = item.read_bytes()
        count += len(data)
        record = meta["archives"][name]
        if item.is_symlink() or count > MAX_TOTAL or (
            record["commit"], record["bytes"], record["sha256"]
        ) != (commit, len(data), digest(data)):
            raise PublicationBlocked("source archive provenance, size or digest mismatch")
        packed = members(data)
        tree = {path: digest(body) for path, body in packed.items()}
        if tree != record["tree"] or len(tree) != record["files"] or "LICENSE" not in tree:
            raise PublicationBlocked("source archive does not contain its exact recorded tree and license")
        result[PREFIX + name] = data
        if name == "main.zip":
            result.update({PREFIX + "main/" + path: body for path, body in packed.items()})
    if sum(map(len, result.values())) > MAX_TOTAL:
        raise PublicationBlocked("full publication exceeds approved envelope")
    return result


def publish(api, download, operation, card, files):
    validate_card(card)
    if PREFIX + "manifest.json" not in files or any(not okay_path(p) or not p.startswith(PREFIX) for p in files):
        raise PublicationBlocked("unexpected remote path")
    parent = api.repo_info(REPO, repo_type="dataset", revision="main").sha
    if not parent:
        raise PublicationBlocked("missing remote parent")
    existing = set(api.list_repo_files(REPO, repo_type="dataset", revision=parent))
    if "README.md" not in existing:
        raise PublicationBlocked("missing managed card")
    prior_paths = {p for p in existing if p.startswith(PREFIX)}
    unexpected = prior_paths - set(files)
    if unexpected:
        raise PublicationBlocked("unexpected previous migration files; no delete or overwrite attempted")
    manifest_name = PREFIX + "manifest.json"
    if prior_paths and (manifest_name not in prior_paths or
                        json.loads(download(manifest_name, parent)).get("format") != FORMAT):
        raise PublicationBlocked("existing migration namespace is not managed")
    card_bytes = merge_card(download("README.md", parent), card)
    desired = {"README.md": card_bytes, **files}
    operations = [operation(path_in_repo=name, path_or_fileobj=data)
                  for name, data in sorted(desired.items())
                  if name not in existing or download(name, parent) != data]
    if not operations:
        return parent, "already current"
    r = api.create_commit(repo_id=REPO, repo_type="dataset", revision="main",
                          parent_commit=parent, operations=operations,
                          commit_message="Migrate Scarp AI Data main and all open PR source snapshots")
    if not r.oid or any(download(path, r.oid) != body for path, body in desired.items()):
        raise PublicationBlocked("migration commit failed byte-for-byte readback")
    return r.oid, "verified full source migration in one commit"


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--build":
        build(sys.argv[2])
        return
    from huggingface_hub import CommitOperationAdd, HfApi, hf_hub_download

    token = os.environ.get("HF_TOKEN")
    if not token:
        raise SystemExit("HF_TOKEN repository secret is missing")
    api = HfApi(token=token)

    def download(name, revision):
        return Path(hf_hub_download(repo_id=REPO, filename=name, repo_type="dataset",
                                    revision=revision, force_download=True, token=token)).read_bytes()

    try:
        revision, outcome = publish(api, download, CommitOperationAdd, CARD.read_bytes(), prepare())
    except PublicationBlocked as exc:
        print("Source migration blocked:", str(exc))
        raise SystemExit(1) from None
    except Exception as exc:
        response = getattr(exc, "response", None)
        print("Hub source migration failed:", type(exc).__name__, getattr(response, "status_code", None))
        raise SystemExit(1) from None
    print(f"{REPO}: {outcome}; revision {revision}")


if __name__ == "__main__":
    main()
