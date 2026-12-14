import json
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
import unittest

import check_framed_stdin as c


class StreamTests(unittest.TestCase):
    def test_only_cr_directly_before_lf_is_consumed(self):
        stream = c.Stream(b"\r\r\n\nembedded\rcr\r")
        self.assertEqual(stream.read(*c.HEADER), "\r")
        self.assertEqual(stream.read(*c.HEADER), "")
        self.assertEqual(stream.read(*c.HEADER), "embedded\rcr\r")
        self.assertEqual(stream.read(*c.HEADER, fallback="eof"), "eof")
        self.assertEqual(stream.read(*c.HEADER, fallback="again"), "again")

    def test_one_strict_decode_never_inspects_later_lines(self):
        stream = c.Stream("é🌍\n".encode() + b"\xff\n")
        self.assertEqual(stream.read(*c.PROBE_ACTION), "é🌍")
        with self.assertRaises(c.Failure) as error:
            stream.read(*c.PROBE_PAYLOAD, fallback="this must not appear")
        self.assertEqual(error.exception, c.Failure(c.ENCODING_CODE, *c.PROBE_PAYLOAD))
        self.assertEqual(stream.offset, len(stream.wire))

    def test_final_partial_scalar_is_invalid_not_absent(self):
        for tail in (b"", b"\n", b"\r\n"):
            with self.subTest(tail=tail):
                self.assertEqual(c.receipt(b"single\n\xf0\x9f" + tail),
                                 c.bad(c.ENCODING_CODE, c.SINGLE))

    def test_newline_never_promotes_empty_final_line_at_eof(self):
        self.assertEqual(c.receipt(b"single\n"), c.good("mode single\nsingle 7 7\n[default]\n"))
        self.assertEqual(c.receipt(b"single\n\n"), c.good("mode single\nsingle 0 0\n[]\n"))

    def test_authored_wire_vectors_agree_with_independent_oracle(self):
        for label, data, expected in c.AUTHORED:
            with self.subTest(case=label):
                self.assertEqual(c.receipt(data), expected)

    def test_matrix_contains_ignored_and_reached_payloads_for_every_invalid_family(self):
        all_wires = set(c.wire_matrix()) | {wire for _, wire, _ in c.AUTHORED}
        for invalid in (b"\x80", b"\xc0\xaf", b"\xed\xa0\x80", b"\xf4\x90\x80\x80", b"\xf0\x9f"):
            ignored = b"stop\n" + invalid
            consumed = b"single\n" + invalid
            with self.subTest(invalid=invalid):
                self.assertIn(ignored, all_wires)
                self.assertIn(consumed, all_wires)
                self.assertEqual(c.receipt(ignored), c.good("mode stop\n"))
                self.assertEqual(c.receipt(consumed), c.bad(c.ENCODING_CODE, c.SINGLE))

    def test_matrix_and_authored_wires_do_not_overlap_and_are_each_unique(self):
        authored = [wire for _, wire, _ in c.AUTHORED]
        matrix = list(c.wire_matrix())
        self.assertEqual(len(authored) + len(matrix), len(set(authored + matrix)))


class ObservationTests(unittest.TestCase):
    def test_success_requires_exact_raw_bytes_on_both_channels(self):
        expected = c.good("mode single\nsingle 1 1\n[\0]\n")

        def run(out, err):
            return c.matches(None, expected, CompletedProcess([], 0, out, err))

        self.assertTrue(run(expected.out, expected.err))
        self.assertFalse(run(expected.out.replace(b"\0", b""), expected.err))
        self.assertFalse(run(expected.out, expected.err.rstrip()))

    def test_malformed_input_rejection_checks_output_atomicity_and_exact_module_site(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "main.srp").write_bytes(c.MAIN.encode())
            (root / "frame.srp").write_bytes(c.MODULE_PREFIX.encode() + c.SOURCE.read_bytes())
            prefix = c.location(root / "frame.srp", *c.PAIR_FALLBACK)
            whole = c.location(root / "frame.srp", *c.PAIR_PRIMARY)
            caller = c.location(root / "main.srp", "frame.receipt()", "frame.receipt()")
            self.assertLess(whole["span"][0], prefix["span"][0])
            diagnostic = {
                "schema_version": 1, "severity": "error", "code": c.ENCODING_CODE,
                "span_encoding": "utf-8-bytes", "column_encoding": "unicode-scalar",
                "position_base": 1, "primary": prefix, "related": [{"location": caller}],
            }
            expected = c.bad(c.ENCODING_CODE, c.PAIR_FALLBACK)

            def check(data, stdout=b"", code=1):
                return c.matches(root, expected, CompletedProcess([], code, stdout, json.dumps(data).encode()))

            self.assertTrue(check(diagnostic))
            self.assertFalse(check(diagnostic, stdout=b"session\n"))
            self.assertFalse(check(diagnostic, code=0))
            self.assertFalse(check({**diagnostic, "primary": whole}))
            self.assertFalse(check({**diagnostic, "related": []}))
            self.assertFalse(check({**diagnostic, "code": c.EOF_CODE}))
            with self.assertRaises(json.JSONDecodeError):
                c.matches(root, expected, CompletedProcess([], 1, b"", b"receipt\n" + json.dumps(diagnostic).encode()))


if __name__ == "__main__":
    unittest.main()
