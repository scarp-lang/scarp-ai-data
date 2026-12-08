"""Arithmetic laws and strict fixture provenance for Gregorian candidates."""
from datetime import date, timedelta
from itertools import product
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import check_gregorian_candidates as calendar


def payload(line):
    return tuple(map(int, line.split()[1:]))


class DateLaws(unittest.TestCase):
    def test_one_complete_leap_cycle_has_97_leap_days_and_fixed_period(self):
        accepted_leap_days = 0
        for year in calendar.CYCLE_YEARS:
            first = payload(calendar.observer("ordinal", (year, 1, 1)))[0]
            next_first = payload(calendar.observer("ordinal", (year + 1, 1, 1)))[0]
            accepts_february = calendar.observer("ordinal", (year, 2, 29)) != "none"
            self.assertEqual(next_first - first, 366 if accepts_february else 365)
            accepted_leap_days += accepts_february
            ordinal_next_cycle = payload(calendar.observer("ordinal", (year + 400, 1, 1)))[0]
            self.assertEqual(ordinal_next_cycle - first, 146097)
        self.assertEqual(accepted_leap_days, 97)

    def test_inverse_serial_round_trips_each_boundary_fixture_and_both_extremes(self):
        for value, in calendar.candidates("date"):
            observation = calendar.observer("date", [value])
            if not 1 <= value <= calendar.MAX_ORDINAL:
                self.assertEqual(observation, "none")
                continue
            self.assertEqual(payload(calendar.observer("ordinal", payload(observation))), (value,))
        self.assertEqual(payload(calendar.observer("date", (1,))), (1, 1, 1))
        self.assertEqual(payload(calendar.observer("date", (3652059,))), (9999, 12, 31))

    def test_shift_is_reversible_for_the_valid_samples_including_both_extremes(self):
        for year, month, day, offset in calendar.candidates("shift"):
            original = (year, month, day)
            result = calendar.observer("shift", (*original, offset))
            if result != "none":
                inverse = calendar.observer("shift", (*payload(result), -offset))
                self.assertEqual(payload(inverse), original)

    def test_large_and_boundary_displacements_never_wrap_to_valid_dates(self):
        self.assertEqual(calendar.observer("shift", (9999, 12, 31, 1)), "none")
        self.assertEqual(calendar.observer("shift", (1, 1, 1, -1)), "none")
        self.assertEqual(calendar.observer("shift", (2025, 1, 1, calendar.I64_MIN)), "none")
        self.assertEqual(calendar.observer("shift", (2025, 1, 1, calendar.I64_MAX)), "none")
        self.assertEqual(calendar.observer("shift", (1, 1, 1, 3652058)), "some 9999 12 31")
        self.assertEqual(calendar.observer("shift", (9999, 12, 31, -3652058)), "some 1 1 1")

    def test_week_date_round_trips_and_completes_the_long_iso_year_cycle(self):
        week_53_years = 0
        for year in calendar.CYCLE_YEARS:
            week_53_years += payload(calendar.observer("week", (year, 12, 28)))[1] == 53
        self.assertEqual(week_53_years, 71)
        for args in calendar.candidates("week"):
            result = calendar.observer("week", args)
            if result != "none":
                restored = date.fromisocalendar(*payload(result))
                self.assertEqual(calendar.date_tuple(restored), args)

    def test_weekday_progress_and_400_year_translation_for_new_year_edges(self):
        for year, offset in product((1, 400, 1899, 1999, 2020, 2099, 2200), (-3, -2, -1, 0, 1, 2, 3)):
            if year == 1 and offset < 0:
                continue
            start = date(year, 1, 1) + timedelta(days=offset)
            later = date(start.year + 400, start.month, start.day)
            y1, w1, d1 = payload(calendar.observer("week", calendar.date_tuple(start)))
            y2, w2, d2 = payload(calendar.observer("week", calendar.date_tuple(later)))
            self.assertEqual((y2 - 400, w2, d2), (y1, w1, d1))

    def test_native_case_schedules_are_unique_and_cover_both_signed_limits(self):
        for name in calendar.ARITY:
            cases = calendar.candidates(name)
            self.assertEqual(len(cases), len(set(cases)))
            values = {item for row in cases for item in row}
            self.assertTrue({calendar.I64_MIN, calendar.I64_MAX} <= values)


class EvidenceGates(unittest.TestCase):
    def test_non_i64_values_are_not_interpolated(self):
        for args in ([True, 1, 1], [1, 1, 1.5], [1, 1, "1); print(3);"], [1], [1, 1, 1 << 63]):
            with self.assertRaisesRegex(ValueError, "unsafe interpolation"):
                calendar.harness("week", args, 0)
        self.assertIn(str(calendar.I64_MIN), calendar.harness("shift", (1, 1, 1, calendar.I64_MIN), 0))

    def test_candidate_gate_or_unversioned_citation_are_not_tolerated(self):
        with tempfile.TemporaryDirectory() as location:
            copied = Path(location) / "family"
            shutil.copytree(calendar.FAMILY, copied)
            path = copied / "manifest.json"
            original = json.loads(path.read_bytes())
            altered = json.loads(path.read_bytes())
            altered["license_status"] = "approved"
            path.write_text(json.dumps(altered), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "candidate gate"):
                calendar.records(copied)
            original["syntax_references"][1] = original["syntax_references"][1].replace(calendar.COMMIT, "main")
            path.write_text(json.dumps(original), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "unversioned syntax citation"):
                calendar.records(copied)

    def test_mutants_select_unique_sites_and_explicit_calendar_boundaries(self):
        tasks, sources, _ = calendar.records()
        for name, checks in calendar.MUTANTS.items():
            self.assertEqual(len({slug for slug, _, _, _ in checks}), 2)
            fixtures = {case[0] for case in tasks[name]["cases"]}
            for _, witness, text, replacement in checks:
                self.assertIn(witness, fixtures)
                self.assertEqual(sources[name].count(text), 1)
                self.assertNotEqual(text, replacement)


if __name__ == "__main__":
    unittest.main()
