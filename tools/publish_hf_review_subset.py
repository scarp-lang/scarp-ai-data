
"""Exact-owner-review-only Hub publication guard. Real write requires protected workflow."""
import hashlib
import json
import os
from pathlib import Path

REPO = "ScarpLang/scarp-ai-data"
PARENT = "cf20c9ff16e11a7a1be60f52a443e46b8519f0aa"
PREFIX = "review/releases/2026-12-24-alpha7-positive-273/"
COUNT = 273
RECORD_PIN = "f6988a4b3629a571f9afb101fcef2e92b55ef0e7af8611401f8944513319ebaa"
RIGHTS_PIN = "a362e4e22e8ec8d309f6be10e170f962991bc7f554c931df5c9ef034d575ec1c"
FILES = ["LICENSE", "README.md", "rights.jsonl", "records.jsonl", "manifest.json"]
APPROVAL = "publish-alpha7-273-review-only-apache-2.0"

def need(ok, msg):
    if not ok:
        raise ValueError(msg)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def object_pairs(pairs):
    d = {}
    for k, v in pairs:
        need(k not in d, "duplicate object key")
        d[k] = v
    return d

def load(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=object_pairs)

def parse_jsonl(blob):
    need(blob.endswith(b"\n") and len(blob) < 2_000_000, "invalid JSONL size or line ending")
    raw = blob.splitlines()
    need(len(raw) == COUNT, "unexpected review record count")
    return [(line, load(line)) for line in raw]

def validate(root):
    need(root.is_dir() and {p.name for p in root.iterdir()} == set(FILES), "unapproved bundle paths")
    files = {name:(root/name).read_bytes() for name in FILES}
    need(sha(files["records.jsonl"]) == RECORD_PIN and sha(files["rights.jsonl"]) == RIGHTS_PIN, "approved input digest differs")
    need(b"Apache License" in files["LICENSE"] and b"Version 2.0" in files["LICENSE"], "missing upstream license")
    meta = load(files["manifest.json"])
    require_keys = {"repo", "exact_hub_parent", "directory", "row_count", "mode", "license", "training_admitted", "blind_holdout", "files"}
    need(set(meta) == require_keys, "wrong manifest fields")
    need(meta["repo"] == REPO and meta["exact_hub_parent"] == PARENT and meta["directory"] == PREFIX and meta["row_count"] == COUNT, "scope mismatch")
    need(meta["mode"] == "public-review-only" and meta["license"] == "Apache-2.0" and meta["training_admitted"] is False and meta["blind_holdout"] is False, "bad data policy")
    pins = {k:{"bytes":len(v),"sha256":sha(v)} for k,v in files.items() if k != "manifest.json"}
    need(meta["files"] == pins,"asset manifest mismatch")
    records = {obj["id"]:(raw,obj) for raw,obj in parse_jsonl(files["records.jsonl"])}
    authors = {obj["id"]:obj for _,obj in parse_jsonl(files["rights.jsonl"])}
    need(len(records) == len(authors) == COUNT and set(records) == set(authors),"id mismatch")
    for ident,(raw,record) in records.items():
        a=record["admission"]
        rr=authors[ident]
        need(not any(a.get(x) for x in ("training","distribution","blind_holdout")),"frozen historical flag changed")
        need(rr["status"] == "eligible_for_owner_public_review" and rr["training_admitted"] is False and rr["blind_holdout_eligible"] is False,"unqualified record")
        # The evidence ledger hashes canonical JSON with or without a terminal LF,
        # depending on the original producer. Strictly compare the frozen hashes.
        deterministic=json.dumps(record,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")
        need(rr["row_sha256"] in {sha(raw),sha(raw+b"\n"),sha(deterministic),sha(deterministic+b"\n")}, "row evidence binding mismatch")
    return files

def publish(api, fetch, make_add, root, authorization):
    need(authorization == APPROVAL, "exact scoped workflow confirmation required")
    files = validate(root)
    full = {PREFIX+path:blob for path,blob in files.items()}
    current=api.repo_info(repo_id=REPO,repo_type="dataset",revision="main").sha
    found={name:fetch(name,current) for name in full}
    if all(found[k]==v for k,v in full.items()):
        return {"status":"already_present","revision":current}
    need(all(blob is None for blob in found.values()),"partial or conflicting public review prefix")
    need(current == PARENT, "Hub parent moved, re-audit instead of overwriting")
    result=api.create_commit(repo_id=REPO,repo_type="dataset",revision="main",parent_commit=PARENT,
        operations=[make_add(path,blob) for path,blob in sorted(full.items())],
        commit_message="Add verified Scarp alpha.7 public review subset (273 records)")
    new=result.oid
    need(new and new != current,"Hub did not acknowledge a new commit")
    need(all(fetch(k,new)==v for k,v in full.items()),"public bytes did not verify")
    return {"status":"published","revision":new}

def main():
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("root",type=Path)
    parser.add_argument("--publish",action="store_true")
    parsed=parser.parse_args()
    if not parsed.publish:
        print(json.dumps({"verified_rows":COUNT,"files":sorted(validate(parsed.root)),"published":False}))
        return
    from huggingface_hub import CommitOperationAdd,HfApi,hf_hub_download
    from huggingface_hub.errors import EntryNotFoundError
    authed=HfApi(token=os.environ["HF_TOKEN"])
    def fetch(path,rev):
        try:
            p=hf_hub_download(repo_id=REPO,repo_type="dataset",filename=path,revision=rev,token=False)
        except EntryNotFoundError:
            return None
        return Path(p).read_bytes()
    ans=publish(authed,fetch,lambda p,b:CommitOperationAdd(path_in_repo=p,path_or_fileobj=b),
        parsed.root,os.environ.get("REVIEW_PUBLICATION_APPROVAL"))
    print(json.dumps(ans))

if __name__=="__main__":
    main()
