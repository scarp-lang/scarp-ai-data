"""Structural and oracle controls for the widest endpoints candidate."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from check_widest_nondecreasing_endpoints import (
    COMMIT, MAX_I64, MIN_I64, MUTANTS, RECORD, curated, harness,
    install_compiler, list_literal, mutated, oracle, recorded_cases, systematic,
)


class EndpointOracleTests(TestCase):
    def test_no_pair_uses_the_same_sentinel_for_empty_singleton_and_descending(self):
        for values in ([], [-3], [MIN_I64 + 1, MIN_I64], [4, 3, 2, 1]):
            with self.subTest(values=values):
                self.assertEqual(oracle(values), "ok -1 -1 0\n")

    def test_equal_endpoints_qualify_at_both_signed_extrema(self):
        for value in (MIN_I64, MAX_I64):
            with self.subTest(value=value):
                self.assertEqual(oracle([value, value]), "ok 0 1 1\n")

    def test_width_counts_distance_not_number_of_covered_positions(self):
        self.assertEqual(oracle([0, 0, 0, 0]), "ok 0 3 3\n")

    def test_tied_maximum_prefers_earliest_left(self):
        self.assertEqual(oracle([3, 1, 3, 1]), "ok 0 2 2\n")

    def test_endpoint_rule_does_not_require_order_inside_span(self):
        self.assertEqual(oracle([0, 100, -100, 0]), "ok 0 3 3\n")

    def test_lower_left_candidate_can_outperform_first_index(self):
        self.assertEqual(oracle([8, 1, 4, 5, 7]), "ok 1 4 3\n")

    def test_cap_is_inclusive_and_checked_even_when_all_values_are_equal(self):
        self.assertEqual(oracle([0] * 64), "ok 0 63 63\n")
        self.assertEqual(oracle([0] * 65), "error length\n")

    def test_input_literals_are_typed_and_harness_keeps_original(self):
        self.assertEqual(list_literal([]), "[list: <integer>]")
        self.assertEqual(list_literal([MIN_I64]), f"[list: {MIN_I64}]")
        self.assertIn("assert(source5 == [list: -1, 2]);", harness([-1, 2], "5"))

    def test_systematic_rows_have_exactly_one_identity_and_cover_signed_large_cases(self):
        rows = list(map(tuple, systematic()))
        self.assertEqual(len(rows), len(set(rows)))
        self.assertEqual(rows, list(map(tuple, systematic())))
        self.assertFalse(set(rows) & {tuple(xs) for xs in curated().values()})
        self.assertTrue(any(len(xs) == 66 and MIN_I64 in xs and MAX_I64 in xs for xs in rows))
        self.assertIn((1, 1, 1, 1, 1, 1, -1), rows)


class RecordTests(TestCase):
    def setUp(self):
        self.record = json.loads(RECORD.read_text(encoding="utf-8"))

    def test_curated_record_matches_oracle(self):
        self.assertEqual(len(recorded_cases(self.record)), 24)
        self.assertEqual(self.record["compiler"]["commit"], COMMIT)

    def test_drifted_expected_outputs_and_fixtures_fail_closed(self):
        for field, value in (("expected", {"stdout": "ok 0 0 1\n"}),
                             ("harness", "print(0);")):
            altered = deepcopy(self.record)
            altered["cases"][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                recorded_cases(altered)

    def test_gate_and_compiler_metadata_cannot_be_changed(self):
        for field, value in (("license_status", "approved"),
                             ("validation", {"status": "passed"}),
                             ("compiler", {"commit": "main"})):
            altered = dict(self.record, **{field: value})
            with self.subTest(field=field), self.assertRaises(ValueError):
                recorded_cases(altered)

    def test_mutants_change_distinct_single_anchors(self):
        reference = self.record["reference"]
        variants = {mutated(reference, name) for name in MUTANTS}
        self.assertEqual(len(variants), 8)
        self.assertNotIn(reference, variants)
        with self.assertRaisesRegex(ValueError, "non-unique"):
            mutated(reference + reference, "wide_cap")

    def test_rejects_unpinned_archive_before_extraction(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            archive = path / "wrong.tar.gz"
            archive.write_bytes(b"not the published artifact")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                install_compiler(archive, path)
            self.assertFalse((path / "scarp").exists())
