"""Check fixed Gregorian date arithmetic against the pinned released CLI."""
import argparse
from datetime import date, timedelta
import json
from pathlib import Path
import re

from scarp_research_evidence import replay_family
from scarp_research_release import COMMIT, I64_MAX, I64_MIN, i64, parse_json, read_small, require, sha256

FAMILY = Path(__file__).resolve().parents[1] / "research" / "gregorian-alpha1"
ARITY = {"ordinal":3, "date":1, "shift":4, "week":3}
MUTANTS = {
    "ordinal": [
        ("counts_ordinal_from_zero", "origin", "var result = before_year(year) + day;",
         "var result = before_year(year) + day - 1;"),
        ("accepts_all_century_leap_days", "not_leap_century",
         "year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)", "year % 4 == 0"),
    ],
    "date": [
        ("assigns_last_day_to_next_year", "last_year_day", "before_year(middle) < serial",
         "before_year(middle) <= serial"),
        ("assigns_last_day_to_next_month", "last_january_day", "remaining > days_in_month(low, month)",
         "remaining >= days_in_month(low, month)"),
    ],
    "shift": [
        ("reverses_displacement", "backward_leap_day", "serial_to_date(serial + offset)",
         "serial_to_date(serial - offset)"),
        ("rejects_exact_lower_limit", "moves_to_origin", "offset < 1 - serial", "offset <= 1 - serial"),
    ],
    "week": [
        ("uses_calendar_not_week_year", "previous_week_year", "serial_to_date(thursday)[0]",
         "serial_to_date(serial)[0]"),
        ("offsets_the_weekday", "ordinary_midweek", "(serial - 1) % 7 + 1", "serial % 7 + 1"),
    ],
}
MAX_ORDINAL = date.max.toordinal()
CYCLE_YEARS = tuple(range(1600, 2000))
SPECIAL_YEARS = (1, 2, 4, 99, 100, 400, 1582, 1900, 1999, 2000, 2004,
                 2020, 2021, 2024, 2100, 2400, 9998, 9999)
LIMIT = 80
PREFIX = "scarp-gregorian-"

def argument_ok(name, args):
    return (name in ARITY and type(args) in (tuple, list)
            and len(args) == ARITY[name] and all(i64(value) for value in args))

def date_tuple(day):
    return day.year, day.month, day.day

def observer(name, args):
    require(argument_ok(name, args), f"{name}: malformed signed integer input")
    try:
        if name == "date":
            result = date_tuple(date.fromordinal(args[0]))
        else:
            start = date(*args[:3])
            if name == "ordinal":
                result = (start.toordinal(),)
            elif name == "week":
                result = tuple(start.isocalendar())
            else:
                result = date_tuple(start + timedelta(days=args[3]))
    except (ValueError, OverflowError):
        # Above validation represents a bad date or a signed offset that is
        # outside the requested supported domain, not a program exception.
        return "none"
    return "some " + " ".join(map(str, result))

def candidates(name):
    if name == "ordinal":
        # Exercise every possible year position of the full recurring cycle,
        # not all 146097 dates. Every February 29 includes invalid years.
        dates = [(year, month, day) for year in CYCLE_YEARS
                 for month, day in ((2, 28), (2, 29), (3, 1))]
        return sorted(set([*dates, *((y, 1, 1) for y in SPECIAL_YEARS),
                           *((y, 12, 31) for y in SPECIAL_YEARS),
                           (I64_MIN, 1, 1), (I64_MAX, 1, 1), (1, 0, 1),
                           (1, I64_MAX, 1), (1, 1, I64_MIN)]))
    if name == "date":
        # Serial positions immediately around every January in one cycle
        # catch inclusive/exclusive mistakes in the inverse search.
        across = tuple(date(year, 1, 1).toordinal() for year in CYCLE_YEARS)
        numbers = {n + offset for n in across for offset in (-1, 0, 1)}
        numbers.update(date(y, m, 1).toordinal() - 1 for y in SPECIAL_YEARS for m in range(2, 13))
        numbers.update((I64_MIN, -1, 0, 1, 2, 365, 366,
                        MAX_ORDINAL - 1, MAX_ORDINAL, MAX_ORDINAL + 1, I64_MAX))
        return [(n,) for n in sorted(numbers)]
    if name == "week":
        # Dec 29–31 and Jan 1–4 contain every day that can disagree with the
        # Gregorian year. Include the week-53 and Sunday/Monday controls.
        return sorted({(year, month, day) for year in (*CYCLE_YEARS, *SPECIAL_YEARS)
                       for month, day in ((12, 29), (12, 30), (12, 31), (1, 1), (1, 2), (1, 3), (1, 4))}
                      | {(1900, 2, 29), (I64_MIN, 12, 31), (I64_MAX, 1, 1), (1, -1, 1)})
    dates = ((1, 1, 1), (1, 1, 2), (4, 2, 29), (1900, 3, 1),
             (2000, 2, 29), (2020, 12, 31), (2024, 1, 1), (9999, 12, 30), (9999, 12, 31))
    offsets = (I64_MIN, -365, -31, -1, 0, 1, 31, 365, I64_MAX)
    rows = {(*d, delta) for d in dates for delta in offsets}
    for start in dates:
        serial = date(*start).toordinal()
        for delta in (-serial, 1 - serial, MAX_ORDINAL - serial, MAX_ORDINAL + 1 - serial):
            rows.add((*start, delta))
    rows.update(((0, 1, 1, 0), (1, 0, 1, 0), (1900, 2, 29, 0)))
    return sorted(rows)

def harness(name, args, index):
    require(argument_ok(name, args), f"{name}: unsafe interpolation")
    binding = f"answer_{index}"
    label = f"{PREFIX}{index}"
    fields = "v" if name == "ordinal" else "v[0], v[1], v[2]"
    arguments = ", ".join(map(str, args))
    return (f"bind {binding} = gregorian_{name}({arguments});\n"
            f'match on {binding} {{ case None {{ print("{label} none"); }} '
            f'case Some(v) {{ print("{label} some", {fields}); }} }}\n')

def records(root=FAMILY):
    raw = read_small(root / "manifest.json")
    manifest = parse_json(raw.decode())
    require(manifest["format"] == "scarp-research-gregorian/v1"
            and manifest["intended_use"] == "curated_training_candidate", "candidate format")
    require(manifest["validation"] == {"status":"pending"} and manifest["license_status"] == "pending_review",
            "candidate gate has changed")
    require(manifest["compiler"] == COMMIT, "compiler source mismatch")
    refs = manifest["syntax_references"]
    require(len(refs) == len(set(refs)) >= 3 and all(re.fullmatch(
        rf"https://github\.com/scarp-lang/scarp/blob/{COMMIT}/[a-zA-Z0-9_./-]+", ref
    ) and ".." not in ref.split("/") for ref in refs), "unversioned syntax citation")
    tasks = manifest["tasks"]
    require(set(tasks) == set(ARITY), "unknown task inventory")
    common = read_small(root / "common.srp")
    hashes = {"manifest.json":sha256(raw), "common.srp":sha256(common)}
    sources = {}
    for name, task in tasks.items():
        require(set(task) == {"contract", "invariant", "cases"} and all(
            type(task[key]) is str and task[key].strip() for key in ("contract", "invariant")
        ), f"{name}: incomplete contract")
        file = f"{name}.srp"
        source = read_small(root / file)
        hashes[file] = sha256(source)
        sources[name] = common.decode() + "\n" + source.decode()
        labels, seen = set(), set()
        require(6 <= len(task["cases"]) <= 12, f"{name}: explicit case count")
        for label, args, expected in task["cases"]:
            require(re.fullmatch(r"[a-z][a-z0-9_]*", label) and label not in labels, f"{name}: case identifier")
            labels.add(label)
            require(argument_ok(name, args), f"{name}: fixture inputs")
            key = tuple(args)
            require(key not in seen, f"{name}: repeated args")
            seen.add(key)
            require(observer(name, args) == expected, f"{name}/{label}: fixture drift")
    return tasks, sources, hashes

def verify(archive, root=FAMILY):
    return replay_family(archive, root, records, candidates, observer, MUTANTS,
                         harness, PREFIX, LIMIT, "gregorian", "scarp-gregorian-native-evidence/v1")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    report = verify(args.archive)
    content = json.dumps(report, sort_keys=True, indent=2) + "\n"
    with args.report.open("x", encoding="utf-8") as stream:
        stream.write(content)
    for name, result in report["tasks"].items():
        print(f"{name}: {result['explicit']['cases']} explicit, {result['generated']['cases']} generated, "
              f"{len(result['behaviorally_rejected_mutants'])} rejected executable mutants")
    print(f"report sha256: {sha256(content.encode())}")

if __name__ == "__main__":
    main()
