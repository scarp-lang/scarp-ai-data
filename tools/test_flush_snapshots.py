"""Checks of timeline reference model and split/native evidence validation."""

from dataclasses import replace
import json
import subprocess
import unittest

import check_flush_snapshots as suite
from check_inventory_and_tail import expected_location


class TimelineTests(unittest.TestCase):
    def test_old_arrays_are_value_snapshots_after_both_assignments(self):
        case = suite.AUTHORED[2]
        self.assertEqual(suite.versions(case), ((4, 9), (4, 7), (12, 7)))
        after, before, merged = suite.oracle(case, "exec")
        self.assertEqual(after.decode(), "पूर्व [array: 4, 9]\nअब [array: 12, 7] [array: 4, 7]\n")
        self.assertEqual(before, b"")
        self.assertEqual(merged, after)

    def test_replacing_exact_slot_twice_does_not_retroactively_edit_middle(self):
        case = suite.SnapshotCase("same-slot", (1, 3), ((1, 9), (1, -4)), ("none", "none"), False)
        self.assertEqual(suite.versions(case), ((1, 3), (1, 9), (1, -4)))
        stdout, stderr, _ = suite.oracle(case, "run")
        self.assertIn("[array: 1, -4] [array: 1, 9]".encode(), stdout)
        self.assertIn("[array: 1, -4] [array: 1, 3]".encode(), stderr)

    def test_flush_selected_lane_before_fault_not_both_lanes(self):
        case = suite.AUTHORED[1]
        stdout, stderr, merged = suite.oracle(case, "exec")
        self.assertEqual(stdout, b"")
        self.assertEqual(stderr, "raw🌱 (9, 4)मध्य [array: 4, 9] [array: 4, 7]\n".encode())
        self.assertEqual(merged, stderr)

    def test_run_without_interactive_keeps_atomicity_on_fault(self):
        case = suite.AUTHORED[1]
        self.assertEqual(suite.oracle(case, "run"), (b"", b"", b""))
        self.assertEqual(suite.oracle(case, "check"), (b"", b"", b""))
        self.assertEqual(suite.oracle(case, "run-interactive"), suite.oracle(case, "exec"))

    def test_same_descriptor_flush_order_differs_without_changing_stream_bytes(self):
        case = suite.AUTHORED[3]
        normal, live = suite.oracle(case, "run"), suite.oracle(case, "exec")
        self.assertEqual(live[:2], normal[:2])
        self.assertTrue(normal[2].startswith("पूर्व".encode()))
        self.assertTrue(live[2].startswith("raw🌱".encode()))

    def test_each_repeated_flush_only_releases_newly_pending_events(self):
        case = replace(suite.AUTHORED[1], flushes=("stderr", "stderr"))
        live = suite.oracle(case, "exec")
        transcript = live[1].decode()
        self.assertEqual(transcript.count("raw🌱"), 1)
        self.assertEqual(transcript.count("मध्य"), 1)
        self.assertEqual(transcript.count("अंत"), 1)
        self.assertNotIn("done", transcript)


class SplitEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.case = suite.AUTHORED[1]
        entry = suite.render(self.case)
        self.diag = {
            "code": "E0008", "severity": "error", "position_base": 1,
            "span_encoding": "utf-8-bytes", "column_encoding": "unicode-scalar",
            "primary": {"path": "entry.srp", **expected_location(entry, "/", entry.index(suite.LATE_FAULT))},
            "related": [],
        }
        self.payload = json.dumps(self.diag).encode()
        self.stderr = suite.oracle(self.case, "exec")[1]

    def test_accepts_exact_live_stderr_then_one_error(self):
        native = subprocess.CompletedProcess([], 1, b"", self.stderr + self.payload)
        suite.verify_split(self.case, "exec", native)

    def test_reports_stream_leak_wrong_status_and_missing_flush(self):
        for process in (
            subprocess.CompletedProcess([], 1, b"leaked\n", self.stderr + self.payload),
            subprocess.CompletedProcess([], 0, b"", self.stderr + self.payload),
            subprocess.CompletedProcess([], 1, b"", self.payload),
        ):
            with self.subTest(process=process), self.assertRaises(ValueError):
                suite.verify_split(self.case, "exec", process)

    def test_incompatible_output_cannot_hide_behind_valid_json(self):
        process = subprocess.CompletedProcess([], 1, b"", self.stderr + b"wrong\n" + self.payload)
        with self.assertRaisesRegex(ValueError, "not one diagnostic"):
            suite.verify_split(self.case, "exec", process)
