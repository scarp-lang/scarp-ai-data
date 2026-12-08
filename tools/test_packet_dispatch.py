from collections import Counter
from dataclasses import replace
import json
from math import factorial
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
import unittest

import check_packet_dispatch as c


class CallTests(unittest.TestCase):
    def test_hand_calculated_outputs_agree_with_independent_oracle(self):
        for case, expected in c.AUTHORED:
            with self.subTest(case=case.name):
                self.assertEqual(c.oracle(case), expected)

    def test_every_matrix_vector_covers_every_argument_order_exactly_once(self):
        groups = Counter(
            (case.tag, case.payload, tuple(sorted(case.arguments)))
            for case in c.call_matrix()
        )
        for (_, _, values), number in groups.items():
            self.assertEqual(number, factorial(len(values)))
        vectors = {
            (case.tag, case.payload, case.arguments)
            for case in c.call_matrix()
        }
        self.assertEqual(len(vectors), sum(groups.values()))

    def test_final_value_does_not_depend_on_order_but_explicit_trace_does(self):
        case = c.Call("test", "supplied", (4,), (
            ("packet", 0), ("offset", 2), ("multiplier", 0), ("delta", 7),
        ))
        swapped = replace(case, arguments=tuple(reversed(case.arguments)))
        self.assertEqual(c.oracle(case), "amount 4\noffset 2\nmultiplier 0\ndelta 7\nsupplied\n7\n")
        self.assertEqual(c.oracle(swapped), "delta 7\nmultiplier 0\noffset 2\namount 4\nsupplied\n7\n")

    def test_source_preserves_order_at_both_nested_call_levels(self):
        case = c.Call("test", "measured", (1, 2, 'a"🌍', 0), (
            ("delta", 3), ("packet", 0), ("offset", 2),
        ))
        line = next(line for line in c.render_call(case).splitlines() if line.startswith("bind answer"))
        self.assertEqual(line, 'bind answer = wire.reconcile(delta: mark("delta", 3), packet: '
                         'wire.measured(second: mark("second", 2), label: "a\\"🌍", '
                         'first: mark("first", 1), flag: mark("flag", 0)), offset: mark("offset", 2));')

    def test_missing_required_duplicate_and_unknown_args_cannot_pass_the_oracle(self):
        for values in (
            (("offset", 1),), (("packet", 0),),
            (("packet", 0), ("offset", 1), ("offset", 0)),
            (("packet", 0), ("offset", 1), ("scaler", 0)),
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                c.oracle(c.Call("test", "skip", (), values))


class RejectTests(unittest.TestCase):
    def test_each_static_mutation_binds_to_exactly_one_original_site(self):
        module = c.MODULE.read_text()
        for reject in c.REJECTS:
            if reject.change is not None:
                with self.subTest(case=reject.name):
                    self.assertNotEqual(c.mutate(module, reject.change), module)
                    with self.assertRaisesRegex(ValueError, "one mutation site"):
                        c.mutate(module + module, reject.change)
                    with self.assertRaisesRegex(ValueError, "one mutation site"):
                        c.mutate("", reject.change)

    def test_expected_location_separates_utf8_offsets_from_scalar_columns(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "main.srp").write_text('// "🌍"\nprint("é", label);\n', encoding="utf-8")
            result = c.wanted_location(root, c.Span("main.srp", "print", "label"))
            self.assertEqual(result, {"path": str(root / "main.srp"), "span": [22, 27],
                                      "start": {"line": 2, "column": 12},
                                      "end": {"line": 2, "column": 17}})

    def test_duplicate_field_diagnostic_requires_second_token_and_first_use(self):
        case = next(reject for reject in c.REJECTS if reject.name.startswith("duplicate-record-field"))
        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = c.mutate(c.MODULE_PREFIX + c.MODULE.read_text(encoding="utf-8"), case.change)
            (root / "decoder.srp").write_bytes(source.encode("utf-8"))
            first, = case.related
            first_location = c.wanted_location(root, first)
            last_location = c.wanted_location(root, case.primary)
            self.assertLess(first_location["span"][0], last_location["span"][0])
            standard = {
                "code": case.code, "schema_version": 1, "severity": "error",
                "span_encoding": "utf-8-bytes", "column_encoding": "unicode-scalar",
                "position_base": 1, "primary": last_location, "related": [{"location": first_location}],
            }

            def check(data, *, stdout=b"", code=1):
                return c.reject_matches(root, case, CompletedProcess([], code, stdout, json.dumps(data).encode()))

            self.assertTrue(check(standard))
            self.assertFalse(check(standard, code=0))
            self.assertFalse(check(standard, stdout=b"surprise"))
            self.assertFalse(check({**standard, "primary": first_location}))
            self.assertFalse(check({**standard, "related": []}))
            self.assertFalse(check({**standard, "code": "E0015"}))


if __name__ == "__main__":
    unittest.main()
