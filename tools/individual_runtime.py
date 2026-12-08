"""Release-pinned exec probes: successful controls and atomic runtime failures.

These are qualification canaries, not training data or execution attestation.
The stderr path is environment-specific; source spans and positions are not.
"""

import json
from dataclasses import dataclass

from individual_compiler import require
from individual_record import no_duplicates, reject_nonfinite, source_sha256

# Test buffered non-interactive output only. Do not use input, prompts,
# or explicit flushing; their externally visible effects are outside this check.
ARGS = ("exec", "--diagnostic-format=json", "--max-steps", "100000", "--", "/input.srp")


@dataclass(frozen=True)
class Probe:
    name: str
    source: str
    stdout: str = ""
    code: str = ""
    focus: str = ""

    def diagnostic_span(self):
        # Python indexes Unicode scalars; the report also exposes UTF-8 byte
        # offsets. Calculate both encodings independently from known source.
        start = self.source.rindex(self.focus)
        end = start + len(self.focus)
        return {
            "span": [len(self.source[:i].encode("utf-8")) for i in (start, end)],
            "start": position(self.source[:start]),
            "end": position(self.source[:end]),
        }


def position(before):
    return {"line": before.count("\n") + 1, "column": len(before.rsplit("\n", 1)[-1]) + 1}


def pair(name, successful, failing, tail_stdout, code, focus):
    prefix = 'print("🌍buffer");\n'
    return (Probe(name + "_control", prefix + successful + "\n", "🌍buffer\n" + tail_stdout),
            Probe(name + "_failure", prefix + failing + "\n", code=code, focus=focus))


PROBES = (
    *pair("division", 'bind prefix = "é"; print(8 / 2);',
          'bind prefix = "é"; print(8 / 0);', "4\n", "E0008", "/"),
    *pair("assertion", "assert(true); print(7);",
          "assert(false); print(7);", "7\n", "E0065", "assert(false);"),
    *pair("list_index", "bind xs = [list: 9]; print(xs[0]);",
          "bind xs = [list: 9]; print(xs[1]);", "9\n", "E0079", "1"),
    *pair("overflow", "bind n = 9223372036854775807; print(n + 0);",
          "bind n = 9223372036854775807; print(n + 1);", "9223372036854775807\n", "E0007", "+"),
)


def run_probes(execute):
    return [{"id": probe.name, "source_sha256": source_sha256(probe.source),
             "actual": execute(ARGS, probe.source)} for probe in PROBES]


def check_outcome(probe, actual):
    expected_exit = int(bool(probe.code))
    label = probe.name
    require(type(actual) is dict and set(actual) == {"exit_code", "stdout", "stderr"},
            f"{label}: unexpected outcome fields")
    require(type(actual["exit_code"]) is int and actual["exit_code"] == expected_exit,
            f"{label}: wrong process status")
    require(type(actual["stdout"]) is str and actual["stdout"] == probe.stdout,
            f"{label}: unexpected or uncommitted stdout")
    stderr = actual["stderr"]
    require(type(stderr) is str and len(stderr.encode("utf-8")) <= 65536,
            f"{label}: invalid stderr")
    if not probe.code:
        require(stderr == "", f"{label}: successful control emitted stderr")
        return
    try:
        diagnostic = json.loads(stderr, object_pairs_hook=no_duplicates,
                                parse_constant=reject_nonfinite)
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"{label}: invalid diagnostic JSON: {exc}") from exc
    require(type(diagnostic) is dict and diagnostic.get("severity") == "error"
            and diagnostic.get("code") == probe.code, f"{label}: wrong diagnostic code or severity")
    for field, expected in (("schema_version", 1), ("position_base", 1),
                            ("span_encoding", "utf-8-bytes"), ("column_encoding", "unicode-scalar")):
        value = diagnostic.get(field)
        require(type(value) is type(expected) and value == expected,
                f"{label}: unexpected diagnostic {field}")
    primary = diagnostic.get("primary")
    require(type(primary) is dict and type(primary.get("path")) is str and primary["path"],
            f"{label}: missing primary source location")
    expected = probe.diagnostic_span()
    actual_span = {key: primary.get(key) for key in expected}
    # Canonical serialization prevents Python bool/int equality aliasing.
    require(json.dumps(actual_span, sort_keys=True) == json.dumps(expected, sort_keys=True),
            f"{label}: unexpected diagnostic span or position")


def verify_probes(rows):
    require(type(rows) is list and len(rows) == len(PROBES), "runtime probes: incomplete coverage")
    for probe, row in zip(PROBES, rows, strict=True):
        require(type(row) is dict and set(row) == {"id", "source_sha256", "actual"},
                f"{probe.name}: unexpected probe fields")
        require(row["id"] == probe.name and row["source_sha256"] == source_sha256(probe.source),
                f"{probe.name}: stale runtime source or probe identity")
        check_outcome(probe, row["actual"])
    return len(PROBES)
