"""Algebraic and verifier safeguards for telemetry word candidates."""
from itertools import product
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import check_telemetry_candidates as telemetry


class WireLaws(unittest.TestCase):
    def test_inverse_for_all_boundary_field_combinations(self):
        words = set()
        for fields in telemetry.FIXTURE_FIELDS:
            word = telemetry.pack_oracle(*fields)
            words.add(word)
            self.assertEqual(telemetry.unpack_oracle(word), fields)
        self.assertEqual(len(words), len(telemetry.FIXTURE_FIELDS))

    def test_every_signed_12_bit_value_round_trips_without_affecting_adjacent_fields(self):
        old = telemetry.pack_oracle(683, 2, -137, 90)
        fixed_fields = old & 0xfff000ff
        for signed in range(-2048, 2048):
            line = telemetry.expected("edit", [old, signed])
            word = int(line.split()[1])
            self.assertEqual(word & 0xfff000ff, fixed_fields)
            self.assertEqual(telemetry.unpack_oracle(word), (683, 2, signed, 90))
            self.assertEqual(telemetry.expected("edit", [word, signed]), line)

    def test_clear_then_set_obeys_last_write_wins_including_the_sign_bit(self):
        for word, first, next_ in product(
            [0, telemetry.WORD_MAX, 0x81000100, 0x7ff000ff],
            [-2048, -137, 0, 2047],
            [-2048, -1, 1, 2047],
        ):
            initial_edit = int(telemetry.expected("edit", (word, first)).split()[1])
            self.assertEqual(
                telemetry.expected("edit", [initial_edit, next_]),
                telemetry.expected("edit", [word, next_]),
            )

    def test_unsigned_carrier_msb_does_not_determine_delta_sign(self):
        self.assertEqual(telemetry.unpack_oracle(0x80000000), (512, 0, 0, 0))
        self.assertEqual(telemetry.unpack_oracle(0x000fff00), (0, 0, -1, 0))
        self.assertEqual(telemetry.unpack_oracle(0x00080000), (0, 0, -2048, 0))
        self.assertEqual(telemetry.unpack_oracle(0x8007ff00), (512, 0, 2047, 0))

    def test_circular_order_is_reversal_dual_and_invariant_under_origin_shift(self):
        words = range(256)
        expected_reverse = {"some ahead":"some behind", "some behind":"some ahead",
                            "some equal":"some equal", "some ambiguous":"some ambiguous"}
        counts = {key: 0 for key in expected_reverse}
        for old, next_ in product(words, repeat=2):
            actual = telemetry.expected("order", [old, next_])
            counts[actual] += 1
            self.assertEqual(telemetry.expected("order", [next_, old]), expected_reverse[actual])
            self.assertEqual(telemetry.expected("order", [(old+73) % 256, (next_+73) % 256]), actual)
        self.assertEqual(counts, {"some ahead":32512, "some behind":32512,
                                  "some equal":256, "some ambiguous":256})

    def test_sample_inventory_covers_full_sequence_and_raw_single_bit_basis(self):
        order = set(telemetry.case_rows("order"))
        valid = set(product(range(256), repeat=2))
        self.assertEqual(len(order - valid), 16)
        self.assertLessEqual(valid, order)
        unpack = set(telemetry.case_rows("unpack"))
        for index in range(32):
            self.assertIn((1 << index,), unpack)
            self.assertIn((telemetry.WORD_MAX - (1 << index),), unpack)
        for name in telemetry.ARITY:
            generated = telemetry.case_rows(name)
            self.assertEqual(len(generated), len(set(generated)))


class Gates(unittest.TestCase):
    def test_plain_integer_type_and_i64_range_are_checked_before_interpolation(self):
        for args in ((True, 0), (0.0, 0), ("0); print(1);", 0), (0, 1 << 63), (0,)):
            with self.assertRaisesRegex(ValueError, "unsafe argument shape"):
                telemetry.harness("order", args, 0)
        self.assertEqual(telemetry.expected("unpack", [telemetry.I64_MIN]), "none")
        self.assertEqual(telemetry.expected("unpack", [telemetry.I64_MAX]), "none")

    def test_fixture_requires_the_declared_exact_observation(self):
        with tempfile.TemporaryDirectory() as root:
            copy = Path(root) / "family"
            shutil.copytree(telemetry.FAMILY, copy)
            file = copy / "manifest.json"
            data = json.loads(file.read_text())
            data["tasks"]["order"]["cases"][4][2] = "some ahead"
            file.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "fixture drift"):
                telemetry.records(copy)

    def test_source_hash_reports_transitive_validation_changes(self):
        with tempfile.TemporaryDirectory() as root:
            copy = Path(root) / "family"
            shutil.copytree(telemetry.FAMILY, copy)
            _, source, hashes = telemetry.records(copy)
            shared = copy / "validate.srp"
            shared.write_text(shared.read_text() + "\n", encoding="utf-8")
            _, changed, next_hash = telemetry.records(copy)
            self.assertNotEqual(hashes["validate.srp"], next_hash["validate.srp"])
            self.assertEqual(hashes["manifest.json"], next_hash["manifest.json"])
            for name in source:
                self.assertNotEqual(source[name], changed[name])

    def test_mutants_have_behavior_labels_and_precise_nonambiguous_edit_sites(self):
        tasks, sources, _ = telemetry.records()
        for name, mutations in telemetry.MUTANTS.items():
            labels = {case_id for case_id, _, _ in tasks[name]["cases"]}
            self.assertEqual(len({names for names, _, _, _ in mutations}), 2)
            for _, label, before, after in mutations:
                self.assertIn(label, labels)
                self.assertEqual(sources[name].count(before), 1)
                self.assertNotEqual(before, after)


if __name__ == "__main__":
    unittest.main()
