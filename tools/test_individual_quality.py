"""Regression tests for argument/harness binding and the quality gate."""
import copy
import json
import unittest
from check_individual_batch import check_all, DATA_DIR, read
from individual_quality import render_harness, validate_learning, mutations
from check_individual_lookup import check as check_first


class QualityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = check_all()
        cls.first = read(DATA_DIR / "safe-list-index.json")

    def test_all_harnesses_reconstruct(self):
        for path, data in self.rows:
            for case in data["cases"]:
                with self.subTest(task=path.stem, case=case["id"]):
                    self.assertEqual(render_harness(path.stem, case["arguments"]), case["harness"])

    def test_input_type_and_domain_rejection(self):
        for slug, args in [
            ("safe-array-replace", {"xs":[1,2], "i":"0", "v":9}),
            ("safe-array-replace", {"xs":[1,2,3], "i":"-0", "v":9}),
            ("generic-map-lookup", {"k":"integer","v":"integer","xs":[[True,4]],"key":1}),
            ("generic-map-lookup", {"k":"string","v":"integer","xs":[["x",1],["x",2]],"key":"x"}),
            ("generic-option-default", {"type":"integer","present":False,"value":9,"fallback":1}),
            ("median-three-integers", {"values":["1","2","9223372036854775808"]}),
            ("normalize-rational", {"n":True,"d":2}),
            ("first-match-position", {"xs":[0]*65,"target":0}),
            ("exact-factorial", {"n":1.0}),
        ]:
            with self.subTest(slug=slug, args=args), self.assertRaises(ValueError):
                render_harness(slug, args)

    def test_same_expected_does_not_excuse_wrong_harness(self):
        for path, data in self.rows:
            case = data["cases"][0]
            self.assertNotEqual(render_harness(path.stem, case["arguments"]), 'print("constant");\n')

    def test_first_harness_tamper_rejected(self):
        first = copy.deepcopy(self.first)
        first["cases"][0]["harness"] = 'print("none");\n'
        with self.assertRaisesRegex(ValueError, "harness"):
            check_first(first)

    def test_learning_metadata_required(self):
        for _, data in self.rows:
            bad = copy.deepcopy(data)
            bad["learning"]["pitfalls"] = []
            with self.assertRaises(ValueError):
                validate_learning(bad)

    def test_every_task_has_behavioral_mutants(self):
        rows = [(DATA_DIR / "safe-list-index.json", self.first), *self.rows]
        for path, data in rows:
            examples = list(mutations(path.stem, data))
            self.assertTrue(examples)
            self.assertEqual(len(examples), len({x[0] for x in examples}))
            self.assertTrue(all(code != data["reference"] for _, _, code in examples))


class RunHarnessTests(unittest.TestCase):
    def test_rejects_noncanonical_and_overflow_inputs_and_list_size(self):
        for value in ("-0", "+1", "01", 1, str(2**63)):
            with self.subTest(value=value), self.assertRaises(ValueError):
                render_harness("encode-integer-runs", {"xs": [value]})
        with self.assertRaisesRegex(ValueError, "run input length"):
            render_harness("encode-integer-runs", {"xs": ["0"]*65})

    def test_reads_persistent_result_and_verifies_original_list(self):
        code = render_harness("encode-integer-runs", {"xs": ["1", "0", "1"]})
        self.assertIn("bind runs = encode_runs(original);", code)
        self.assertIn("assert(original == [list: 1, 0, 1]);", code)
        self.assertIn("print(run[0], run[1]);", code)


class MergeHarnessTests(unittest.TestCase):
    def test_rejects_unsorted_or_mistyped_rows_before_emitting_source(self):
        for bad in ([["1","x"], ["0","y"]], [["0",True]], [[0,"x"]],
                    [["0", "x\n"]], [["0","x"]] * 33):
            with self.subTest(rows=bad), self.assertRaises(ValueError):
                render_harness("merge-sorted-runs", {"left": bad, "right": []})

    def test_emits_escaped_payloads_and_preserves_both_inputs(self):
        args = {"left": [["-5", 'q"uote']], "right": [["5", "भारतीय"]]}
        source = render_harness("merge-sorted-runs", args)
        self.assertIn(r'assert(left == [list: (-5, "q\"uote")]);', source)
        self.assertIn('assert(right == [list: (5, "भारतीय")]);', source)
        self.assertIn("print(entry[0], entry[1]);", source)


class EqualRangeHarnessTests(unittest.TestCase):
    def test_rejects_unsorted_or_noncanonical_inputs(self):
        for xs, key, error in (
            (["0", "-1"], "0", "not sorted"),
            (["01"], "0", "noncanonical integer"),
            ([], str(2**63), "outside signed"),
            (["0"] * 65, "0", "search input length"),
        ):
            with self.subTest(xs=xs, key=key):
                with self.assertRaisesRegex(ValueError, error):
                    render_harness("sorted-equal-range", {"xs": xs, "target": key})

    def test_negative_and_empty_inputs_preserve_typed_syntax(self):
        slug = "sorted-equal-range"
        self.assertIn("equal_range(original, -9)",
                      render_harness(slug, {"xs": [], "target": "-9"}))
        self.assertIn("[list: <integer>]",
                      render_harness(slug, {"xs": [], "target": "2"}))


class NondecreasingSpanHarnessTests(unittest.TestCase):
    def test_preserves_input_and_prints_half_open_bounds(self):
        slug = "longest-nondecreasing-span"
        src = render_harness(slug, {"xs": ["2", "-1", "-1"]})
        self.assertIn("longest_span(original)", src)
        self.assertIn("assert(original == [list: 2, -1, -1]);", src)
        self.assertIn("print(span[0], span[1]);", src)
        self.assertIn("[list: <integer>]", render_harness(slug, {"xs": []}))

    def test_rejects_ambiguous_or_oversized_arguments(self):
        slug = "longest-nondecreasing-span"
        for args in ({"xs": [0]}, {"xs": ["00"]}, {"xs": ["0"] * 65},
                     {"xs": [str(-2**63 - 1)]}, {"xs": [], "tie": "last"}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                render_harness(slug, args)


class MissingIntervalsHarnessTests(unittest.TestCase):
    def test_rejects_unrepresentable_or_malformed_domains(self):
        lower, upper = "-2", "2"
        for values, start, end, message in (
            (["1", "0"], lower, upper, "not sorted"),
            ([], "2", "-2", "inverted"),
            ([], str(2**63), upper, "outside signed"),
            (["0"] * 65, lower, upper, "gap input length"),
            ([True], lower, upper, "canonical integer"),
        ):
            with self.subTest(values=values, bounds=(start, end)), self.assertRaisesRegex(ValueError, message):
                render_harness("closed-missing-intervals", {"xs": values, "lower": start, "upper": end})

    def test_renders_exact_signed_bounds_and_immutable_original(self):
        args = {"xs": [], "lower": str(-2**63), "upper": str(2**63 - 1)}
        code = render_harness("closed-missing-intervals", args)
        self.assertIn("missing_intervals(original, -9223372036854775808, 9223372036854775807)", code)
        self.assertIn("assert(original == [list: <integer>]);", code)
        self.assertIn("print(gap[0], gap[1]);", code)


class SignedListRotationHarnessTests(unittest.TestCase):
    def test_rejects_noncanonical_or_oversized_input(self):
        for values, offset in (([True], "0"), ([], "-0"), ([], str(2**63)), (["0"] * 65, "0")):
            with self.subTest(values=values, offset=offset), self.assertRaises(ValueError):
                render_harness("rotate-list-signed", {"xs": values, "offset": offset})

    def test_renders_int_min_without_negating_it(self):
        code = render_harness("rotate-list-signed", {"xs": ["0", "-1"], "offset": str(-2**63)})
        self.assertIn("rotate_right(original, -9223372036854775808);", code)
        self.assertIn("assert(original == [list: 0, -1]);", code)


class MinimumGridRouteHarnessTests(unittest.TestCase):
    def test_rejects_invalid_shape_and_unbounded_cost(self):
        slug = "minimum-grid-route"
        for h, w, cells in ((0, 1, []), (7, 1, [0] * 7), (1, True, [0]),
                            (2, 2, [0] * 3), (1, 1, [False]), (1, 1, [1000001])):
            with self.subTest(h=h, w=w, cells=cells), self.assertRaises(ValueError):
                render_harness(slug, {"height": h, "width": w, "cells": cells})

    def test_harness_preserves_row_major_shape_and_signed_costs(self):
        source = render_harness("minimum-grid-route", {"height": 1, "width": 3,
                                                       "cells": [-1000000, 1, 1000000]})
        self.assertIn("min_route_cost(original, 1, 3);", source)
        self.assertIn("assert(original == [list: -1000000, 1, 1000000]);", source)


class UnicodeCommonPrefixHarnessTests(unittest.TestCase):
    def test_rejects_invalid_and_oversized_text(self):
        for texts in ((1,), [1], ["a"] * 13, ["a" * 33], ["\x00"], ["\ud800"]):
            with self.subTest(texts=texts), self.assertRaises(ValueError):
                render_harness("unicode-common-prefix", {"texts": texts})

    def test_literal_retains_combining_and_astral_scalars(self):
        code = render_harness("unicode-common-prefix", {"texts": ["e\u0301", "🌍x", 'a"b']})
        self.assertIn('e\u0301', code)
        self.assertIn('🌍x', code)
        self.assertIn('a\\"b', code)
        self.assertIn("print(text_len(prefix));", code)


class ModularPrefixHarnessTests(unittest.TestCase):
    def test_rejects_invalid_modulus_or_source_encodings(self):
        for xs, modulus in (([], "0"), ([], "-1"), ([], True), ([], str(2**63)),
                            (["0"] * 65, "1"), (["01"], "1"), ([0], "1")):
            with self.subTest(xs=xs, modulus=modulus), self.assertRaises(ValueError):
                render_harness("modular-prefix-sums", {"xs": xs, "modulus": modulus})

    def test_harness_preserves_full_signed_domain(self):
        code = render_harness("modular-prefix-sums",
                              {"xs": [str(-2**63)], "modulus": str(2**63 - 1)})
        self.assertIn("modular_prefixes(original, 9223372036854775807)", code)
        self.assertIn("assert(original == [list: -9223372036854775808]);", code)


class StableTwoKeyHarnessTests(unittest.TestCase):
    def test_rejects_bad_arity_boolean_and_oversized_lists(self):
        for jobs in ([["1"]], [["0", True]], [["1", str(2**63)]],
                     [["0", "0"]] * 13, {"job": ["0", "0"]}):
            with self.subTest(jobs=jobs), self.assertRaises(ValueError):
                render_harness("stable-two-key-order", {"jobs": jobs})

    def test_retains_ordinals_and_distinct_extreme_keys(self):
        boundary = [str(-2**63), str(2**63 - 1)]
        code = render_harness("stable-two-key-order", {"jobs": [boundary, boundary]})
        pair = "(-9223372036854775808, 9223372036854775807)"
        self.assertIn(f"assert(original == [list: {pair}, {pair}]);", code)
        self.assertIn("print(order[i]);", code)


class NextGreaterIndexHarnessTests(unittest.TestCase):
    def test_rejects_unbounded_leaf_types_and_lengths(self):
        for xs in ((1,), [1], [False], ["00"], [str(2**63)], ["0"] * 65):
            with self.subTest(xs=xs), self.assertRaises(ValueError):
                render_harness("next-greater-index", {"xs": xs})

    def test_retains_duplicate_and_extreme_values(self):
        code = render_harness("next-greater-index",
                              {"xs": [str(-2**63), str(-2**63), str(2**63 - 1)]})
        self.assertIn("assert(original == [list: -9223372036854775808, -9223372036854775808, "
                      "9223372036854775807]);", code)
        self.assertIn("print(indices[i]);", code)


if __name__ == "__main__":
    unittest.main()
