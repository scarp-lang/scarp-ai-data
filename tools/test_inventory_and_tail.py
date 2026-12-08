"""Independent unit tests for source, outcomes and report boundary checks."""

import copy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

import check_inventory_and_tail as lanes


class InventoryOracleTests(unittest.TestCase):
    def test_model_observes_old_versions_out_of_order(self):
        sample = lanes.InventoryCase(
            "time-travel",
            (("k", 3), ("k", 4), ("k", None), ("k", 7), ("k", 0)),
            ((5, "k"), (0, "k"), (2, "k"), (4, "k"), (3, "k")),
        )
        self.assertEqual(
            lanes.expected_inventory(sample),
            b"true 7 2\n7\n0\nfalse 0 0\ntrue 7 2\n3\n4\ntrue 7 1\n7\nfalse 0 0\n",
        )

    def test_source_observes_versions_without_mutating_earlier_bindings(self):
        case = lanes.InventoryCase("render", (('a"b', 0), ("é", None)), ((0, "é"), (2, "é")))
        source = lanes.render_inventory(case)
        self.assertIn('ledger.apply(version_0, "a\\"b", 0)', source)
        self.assertIn('ledger.remove(version_1, "é")', source)
        self.assertIn('query.lookup(version_0, "é")', source)
        self.assertIn('query.lookup(version_2, "é")', source)
        self.assertNotIn("var version_", source)

    def test_inventory_matrix_is_unique_and_observes_including_empty_epoch(self):
        matrix = tuple(lanes.inventory_matrix())
        self.assertEqual(len(matrix), 125)
        self.assertEqual(len({case.edits for case in matrix}), len(matrix))
        for case in matrix:
            self.assertEqual({epoch for epoch, _ in case.observations}, {0, 1, 2, 3})
            self.assertTrue(lanes.expected_inventory(case).endswith(b"\n"))


class TailOracleTests(unittest.TestCase):
    def test_late_precondition_and_call_limit_are_distinct(self):
        case = lanes.TailCase("state", "verify_limit", 12, 491, 3, 12)
        self.assertEqual(lanes.expected_tail(case), ("E0026", 4, "needs acc <= 500;"))
        cut = lanes.TailCase("cut", "verify_limit", 12, 491, 3, 4)
        self.assertEqual(lanes.expected_tail(cut), ("E0027", 4, None))

    def test_first_frame_budget_failure_precedes_all_contracts(self):
        stop = lanes.TailCase("stop", "advance", -1, 900, 7, 0)
        self.assertEqual(lanes.expected_tail(stop), ("E0027", 0, None))
        run = lanes.TailCase("run", "advance", -1, 900, 7, 1)
        self.assertEqual(lanes.expected_tail(run), ("E0026", 0, "needs remaining >= 0;"))

    def test_defaults_recompute_only_after_an_actual_transfer(self):
        passed = lanes.TailCase("passed", "advance", 0, 10, -7, 1)
        transferred = lanes.TailCase("transferred", "advance", 2, 10, -7, 3)
        missing = lanes.TailCase("missing", "advance", 0, 10, None, 1)
        self.assertEqual(lanes.expected_tail(passed), (None, 0, -7))
        self.assertEqual(lanes.expected_tail(transferred), (None, 2, 15))
        self.assertEqual(lanes.expected_tail(missing), (None, 0, 12))

    def test_utf8_spans_are_not_scalar_columns(self):
        text = "// 測🌾\r\n✨call(alfa);"
        self.assertEqual(lanes.expected_location(text, "call"), {
            "span": [15, 19],
            "start": {"line": 2, "column": 2},
            "end": {"line": 2, "column": 6},
        })


def result(stdout=b"", stderr=b"", returncode=1):
    return subprocess.CompletedProcess([], returncode, stdout=stdout, stderr=stderr)


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.module = "// 杉🌾\n" + (
            lanes.ROOT / "contract-tail-fold/fold.srp"
        ).read_text(encoding="utf-8")
        self.case = lanes.TailCase("failure", "verify_limit", 2, 499, 2, 3, True)
        self.primary = self.location("fold.srp", self.module, "needs acc <= 500;",
                                     self.module.index("funcra verify_limit"))
        self.recursive = self.location(
            "fold.srp", self.module, "verify_limit(remaining - 1, acc + step, step)",
        )
        self.initial = self.location("entry.srp", self.case.source(), self.case.call())
        self.proof = {
            "code": "E0026", "severity": "error", "span_encoding": "utf-8-bytes",
            "column_encoding": "unicode-scalar", "position_base": 1, "primary": self.primary,
            "related": [{"location": self.recursive}, {"location": self.initial}],
        }

    @staticmethod
    def location(path, source, marker, start=0):
        return {"path": path, **lanes.expected_location(source, marker, start)}

    def affirm(self, proof, stdout=b""):
        lanes.check_tail(self.case, result(stdout=stdout, stderr=json.dumps(proof).encode()), self.module)

    def test_accepts_compact_tail_trace_for_contract_failure(self):
        self.affirm(self.proof)

    def test_rejects_a_respecified_primary_path(self):
        shifted = copy.deepcopy(self.proof)
        shifted["primary"]["path"] = "entry.srp"
        with self.assertRaisesRegex(ValueError, "wrong diagnostic file"):
            self.affirm(shifted)

    def test_rejects_report_that_uses_character_offsets_instead_of_bytes(self):
        shifted = copy.deepcopy(self.proof)
        shifted["primary"]["span"][0] -= len("杉🌾".encode()) - len("杉🌾")
        with self.assertRaisesRegex(ValueError, "wrong location"):
            self.affirm(shifted)

    def test_rejects_reordered_or_truncated_related_frames(self):
        shifted = copy.deepcopy(self.proof)
        shifted["related"].reverse()
        with self.assertRaisesRegex(ValueError, "wrong diagnostic file"):
            self.affirm(shifted)
        shifted["related"].pop()
        with self.assertRaisesRegex(ValueError, "wrong diagnostic call-trace length"):
            self.affirm(shifted)

    def test_rejects_buffered_output_leak_and_multiple_stderr_objects(self):
        with self.assertRaisesRegex(ValueError, "non-atomic"):
            self.affirm(self.proof, b"prior output\n")
        with self.assertRaisesRegex(ValueError, "not one diagnostic"):
            lanes.failure_payload("extra stderr", result(stderr=b'{}\n{}\n'), "E0026")

    def test_mutation_scope_restores_original_on_nonbehavioral_result(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "module.srp"
            original = b"return 4;\n"
            path.write_bytes(original)
            mutation = lanes.Mutation(path.name, "return 4;", "return 5;")
            with mock.patch.object(lanes, "native", return_value=result(
                stdout=b"4\n", returncode=0,
            )), self.assertRaisesRegex(ValueError, "must execute"):
                lanes.verify_mutant("ignored", path.parent, mutation, "", (b"4\n", b""))
            self.assertEqual(path.read_bytes(), original)
