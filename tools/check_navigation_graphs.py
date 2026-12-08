"""Replay release-scoped declaration and reference graph qualification fixtures."""

import argparse
from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import tempfile

from individual_compiler import ARCHIVE_SHA256, ARCHIVE_URL, COMMIT, VERSION, prepare_compiler
from individual_record import no_duplicates


FIXTURES = Path(__file__).resolve().parents[1] / "candidates/alpha1/navigation-graphs"
MARKER = re.compile(r"\[\[((?:d|r):[^|\[\]\n]+)\|([^\[\]\n]+)\]\]")
KINDS = frozenset({"module", "import_alias", "binding", "function", "parameter", "record"})
ROLES = frozenset({"import", "write", "read", "namespace", "call"})
PIN = {"version": VERSION, "commit": COMMIT, "archive_url": ARCHIVE_URL,
       "archive_sha256": ARCHIVE_SHA256}


@dataclass(frozen=True)
class Site:
    file: str
    span: tuple[int, int]
    start: tuple[int, int]
    end: tuple[int, int]


@dataclass(frozen=True)
class Declaration:
    name: str
    kind: str
    owner: Site | None
    public: bool
    mutable: bool
    target_module: str | None


def source_path(name):
    if not isinstance(name, str) or not re.fullmatch(r"(?:[A-Za-z][\w-]*/)*[A-Za-z][\w-]*\.srp", name):
        raise ValueError(f"invalid fixture path: {name!r}")
    return PurePosixPath(name).as_posix()


def pos(source, offset):
    prefix = source[:offset]
    return prefix.count("\n") + 1, len(prefix.rsplit("\n", 1)[-1]) + 1


def annotated(name, text):
    offset = 0
    clean, marks = "", []
    for match in MARKER.finditer(text):
        clean += text[offset:match.start()]
        start = len(clean.encode("utf-8"))
        start_pos = pos(clean, len(clean))
        spec, token = match.groups()
        clean += token
        marks.append((spec.split(":"), token, Site(
            name, (start, len(clean.encode("utf-8"))), start_pos, pos(clean, len(clean))
        )))
        offset = match.end()
    clean += text[offset:]
    if "[[" in clean or "]]" in clean:
        raise ValueError(f"unparsed marker in {name}")
    return clean, marks


def read_fixture(path, header=""):
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=no_duplicates)
    if set(data) != {"id", "entry", "files", "modules"}:
        raise ValueError("invalid fixture fields")
    sites, declarations, pending_refs, sources = {}, {}, [], {}

    def remember(label, site):
        if label in sites or site in declarations:
            raise ValueError("duplicate declaration annotation")
        sites[label] = site

    for label, name in data["modules"].items():
        name = source_path(name)
        site = Site(name, (0, 0), (1, 1), (1, 1))
        remember(label, site)
        declarations[site] = Declaration(name, "module", None, False, False, name)

    entries = []
    for name, lines in data["files"].items():
        name = source_path(name)
        text, marks = annotated(name, header + "\n".join(lines) + "\n")
        sources[name] = text
        for spec, token, site in marks:
            if spec[0] == "r" and len(spec) == 3 and spec[1] in ROLES:
                pending_refs.append((site, spec[1], spec[2]))
            elif spec[0] == "d" and len(spec) >= 4 and spec[1] in KINDS - {"module"}:
                remember(spec[2], site)
                entries.append((site, spec[1], token, spec[3], spec[4:]))
            else:
                raise ValueError(f"invalid annotation: {spec!r}")
    if set(sources) != set(data["modules"].values()) or data["entry"] not in sources:
        raise ValueError("every module must have exactly one fixture source")
    for site, kind, name, owner, flags in entries:
        if kind == "import_alias":
            if len(flags) != 1 or flags[0] not in sources:
                raise ValueError("an import alias must declare its target file")
            target_module, flags = flags[0], []
        else:
            target_module = None
        if set(flags) - {"mutable", "public"} or len(flags) != len(set(flags)):
            raise ValueError("invalid declaration flags")
        if site in declarations:
            raise ValueError("duplicate declaration site")
        declarations[site] = Declaration(name, kind, sites[owner], "public" in flags,
                                         "mutable" in flags, target_module)
    references = Counter((site, kind, sites[target]) for site, kind, target in pending_refs)
    if any(value != 1 for value in references.values()):
        raise ValueError("duplicate reference site")
    return data["id"], data["entry"], sources, declarations, references


def unique_rows(rows):
    table = {}
    for row in rows:
        identity = row["id"]
        if type(identity) is not int or identity < 0 or identity in table:
            raise ValueError("invalid or duplicate report id")
        table[identity] = row
    return table


def lookup_report(report, command, root, sources):
    encoding = (report["schema_version"], report["kind"], report["span_encoding"],
                report["column_encoding"], report["position_base"])
    if encoding != (1, f"scarp.{command}", "utf-8-bytes", "unicode-scalar", 1):
        raise ValueError("unexpected navigation report header")
    source_rows = unique_rows(report["files"])
    files = {source_id: Path(row["path"]).relative_to(root).as_posix()
             for source_id, row in source_rows.items()}
    if set(files.values()) != set(sources) or len(files) != len(sources):
        raise ValueError("report files differ from fixture")

    def location(data):
        name = files[data["source"]]
        start, end = data["span"]
        raw = sources[name].encode("utf-8")
        if not 0 <= start <= end <= len(raw):
            raise ValueError("report span outside source")
        start_index = len(raw[:start].decode("utf-8"))
        end_index = len(raw[:end].decode("utf-8"))
        span = Site(name, (start, end), pos(sources[name], start_index), pos(sources[name], end_index))
        if span.start != (data["start"]["line"], data["start"]["column"]):
            raise ValueError("invalid start scalar position")
        if span.end != (data["end"]["line"], data["end"]["column"]):
            raise ValueError("invalid end scalar position")
        return span

    rows = unique_rows(report["symbols"])
    sites = {identity: location(row["location"]) for identity, row in rows.items()}
    if len(set(sites.values())) != len(sites):
        raise ValueError("multiple declarations at one site")
    symbols = {}
    for identity, row in rows.items():
        site = sites[identity]
        kind = row["kind"]
        name = row["name"] if kind != "module" else Path(row["name"]).relative_to(root).as_posix()
        owner = sites[row["owner"]] if row["owner"] is not None else None
        target = files[row["target_module"]] if row["target_module"] is not None else None
        if type(row["public"]) is not bool or type(row["mutable"]) is not bool:
            raise ValueError("report flags are not boolean")
        symbols[site] = Declaration(name, kind, owner, row["public"], row["mutable"], target)
    if command == "symbols":
        if "references" in report:
            raise ValueError("symbols-only report contained references")
        return symbols, Counter()
    refs = Counter((location(row["location"]), row["kind"], sites[row["target"]])
                   for row in report["references"])
    return symbols, refs


def compare(actual, expected, label):
    if actual == expected:
        return
    before, after = map(Counter, (expected, actual))
    lost = list((before - after).elements())[:4]
    extra = list((after - before).elements())[:4]
    raise ValueError(f"{label}: lost {lost!r}; unexpected {extra!r}")


def inspect(binary, command, entry):
    result = subprocess.run([str(binary), "inspect", command, "--json", str(entry)],
                            stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
    if result.returncode != 0 or result.stderr:
        raise ValueError(f"inspect {command} failed: {result!r}")
    return json.loads(result.stdout, object_pairs_hook=no_duplicates)


def qualify(archive, workspace):
    binary = prepare_compiler(workspace, PIN, archive)
    totals = Counter()
    for index, fixture in enumerate(sorted(FIXTURES.glob("*.json"))):
        for variant, header in (("original", ""), ("shifted", "// हिंदी 🌍\n\n")):
            label, entry, sources, wanted, references = read_fixture(fixture, header)
            root = workspace / f"fixture-{index}" / variant
            for name, source in sources.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(source.encode("utf-8"))
            reports = {}
            for command in ("symbols", "references"):
                actual, edges = lookup_report(inspect(binary, command, root / entry), command, root, sources)
                compare(actual.items(), wanted.items(), f"{label}/{variant}/{command}/symbols")
                reports[command] = actual
                compare(edges, references if command == "references" else Counter(),
                        f"{label}/{variant}/{command}/references")
                totals["invocations"] += 1
            if reports["symbols"] != reports["references"]:
                raise ValueError(f"inspect commands disagreed for {label}/{variant}")
            if variant == "original":
                totals["fixtures"] += 1
                totals["declarations"] += len(wanted)
                totals["references"] += len(references)
    if totals["fixtures"] == 0:
        raise ValueError("no navigation fixtures found")
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler-archive", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="scarp-navigation-") as tmp:
        totals = qualify(args.compiler_archive, Path(tmp))
    print(f"{VERSION}: {totals['fixtures']} graphs, {totals['declarations']} declarations, "
          f"{totals['references']} reference edges; {totals['invocations']} Linux inspections")
    print("All fixtures are candidates, not promoted records or portability claims.")


if __name__ == "__main__":
    main()
