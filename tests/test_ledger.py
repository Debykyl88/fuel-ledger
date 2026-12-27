import csv
from decimal import Decimal as D, Inexact, localcontext
from io import StringIO
import os
from itertools import product
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from fuel_ledger import Fill, Interval, Issue, Report, analyze


ROOT = Path(__file__).resolve().parents[1]


def fill(km, volume=10, full=True, **kwargs):
    return Fill("A", km, volume, full, **kwargs)


class AnalysisTests(unittest.TestCase):
    def test_empty_and_single_full_have_no_consumption(self):
        self.assertEqual(analyze([]), Report((), ()))
        self.assertEqual(analyze([fill(0)]), Report((), ()))

    def test_excludes_opening_volume_and_never_charges_a_fill_twice(self):
        result = analyze([fill(0, 999), fill(25, "1.25", False),
                          fill(65, "2.75", False), fill(100, 4), fill(200, 6)])
        self.assertEqual(result.intervals, (
            Interval("A", 1, 4, D(100), D(8), D("8.000")),
            Interval("A", 4, 5, D(100), D(6), D("6.000")),
        ))
        self.assertFalse(result.issues)

    def test_mixed_vehicles_and_boundary_partials(self):
        rows = [fill(10, full=False), Fill("B", 0, 100, True), fill(35),
                fill(65, full=False), Fill("B", 100, "8.5", True)]
        result = analyze(iter(rows))
        self.assertEqual(result.intervals, (
            Interval("B", 2, 5, D(100), D("8.5"), D("8.500")),
        ))
        self.assertEqual(result.issues, (Issue("A", 1, "no_opening_full"),
                                         Issue("A", 4, "no_closing_full")))

    def test_unknown_records_invalidate_only_the_affected_tank(self):
        for bad, reason in [(fill(None), "unknown_odometer"),
                            (fill(30, full=None), "unknown_full"),
                            (fill(30, full=False, missing_before=True), "missing_fill")]:
            with self.subTest(bad=bad):
                result = analyze([fill(0), Fill("B", 0, 1, True), bad, fill(50),
                                  Fill("B", 100, 15, True), fill(150)])
                self.assertEqual([x.start_record for x in result.intervals], [2, 4])
                self.assertEqual(result.issues, (Issue("A", 3, reason),))

    def test_full_after_gap_can_anchor_a_new_interval(self):
        result = analyze([fill(0), fill(50, full=False),
                          fill(100, missing_before=True), fill(200, 9)])
        self.assertEqual(result.intervals, (Interval("A", 3, 4, D(100), D(9), D(9)),))
        self.assertEqual(result.issues, (Issue("A", 3, "missing_fill"),))

    def test_reset_after_partial_compares_against_last_reading(self):
        result = analyze([fill(100), fill(200, full=False), fill(150), fill(250)])
        self.assertEqual(result.issues, (Issue("A", 3, "odometer_reset"),))
        self.assertEqual(result.intervals[0].start_record, 3)
        self.assertEqual(len(result.intervals), 1)

    def test_duplicate_odometer_cannot_inflate_consumption(self):
        result = analyze([fill(0), fill(20, full=False), fill(20, full=False), fill(40)])
        self.assertFalse(result.intervals)
        self.assertEqual(result.issues, (Issue("A", 3, "same_odometer"),))

    def test_exact_decimal_inputs_and_half_up_rounding_in_foreign_context(self):
        with localcontext() as context:
            context.prec = 2
            context.traps[Inexact] = True
            result = analyze([fill("0.001"), fill("100.001", D("7.1235"))])
            self.assertEqual(result.intervals[0].litres_per_100km, D("7.124"))
            self.assertEqual(context.prec, 2)

    def test_all_full_partial_sequences_up_to_seven_records(self):
        for count in range(1, 8):
            for states in product((False, True), repeat=count):
                indices = [i for i, full in enumerate(states) if full]
                expected = [(a + 1, b + 1, 10 * (b - a), sum(range(a + 2, b + 2)))
                            for a, b in zip(indices, indices[1:])]
                rows = (fill(i * 10, i + 1, full) for i, full in enumerate(states))
                actual = [(x.start_record, x.end_record, x.distance_km, x.litres)
                          for x in analyze(rows).intervals]
                self.assertEqual(actual, expected, states)

    def test_invalid_quantities_are_rejected(self):
        for value in (True, 1.0, "", "1,23", "1e2", " 7", D("NaN"), D("Infinity"),
                      D("-0.4"), 10**12, "0.0000001", D("1e-7")):
            with self.subTest(value=value):
                with self.assertRaises((ValueError, TypeError)):
                    fill(value)
                with self.assertRaises((ValueError, TypeError)):
                    fill(0, value)
        with self.assertRaises(ValueError):
            fill(0, 0)

    def test_rejects_bad_identifiers_and_non_boolean_flags(self):
        for vehicle in ("", " A", "A\n", 12):
            with self.assertRaises(ValueError):
                Fill(vehicle, 0, 1, True)
        with self.assertRaises(TypeError):
            fill(1, full="false")
        with self.assertRaises(TypeError):
            fill(1, missing_before=1)
        with self.assertRaisesRegex(TypeError, "record 2"):
            analyze([fill(0), {}])


class CommandTests(unittest.TestCase):
    def run_file(self, path):
        return subprocess.run(
            [sys.executable, "-B", "-m", "fuel_ledger", str(path)], cwd=ROOT,
            capture_output=True, text=True, encoding="utf-8",
        )

    def test_example(self):
        result = self.run_file("examples/fills.csv")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        rows = list(csv.DictReader(StringIO(result.stdout)))
        self.assertEqual([r["litres_per_100km"] for r in rows], ["9.000", "28.000", "26.000"])

    def test_warnings_do_not_pollute_csv(self):
        result = self.run_file("examples/gaps.csv")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("record 3 (BLUE): missing_fill", result.stderr)
        self.assertIn("odometer_reset", result.stderr)
        self.assertIn("no_closing_full", result.stderr)
        self.assertEqual(len(result.stdout.splitlines()), 3)

    def test_utf8_csv_on_legacy_console_with_bom_and_quoted_vehicle(self):
        source = ('vehicle,odometer_km,litres,full,missing_before\n'
                  '"ȘOFER,1",0,10,true,false\n"ȘOFER,1",100,11,true,false\n')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fills.csv"
            path.write_text(source, encoding="utf-8-sig")
            result = subprocess.run(
                [sys.executable, "-B", "-m", "fuel_ledger", str(path)], cwd=ROOT,
                capture_output=True, env=dict(os.environ, PYTHONIOENCODING="cp1252"),
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = list(csv.DictReader(StringIO(result.stdout.decode("utf-8"))))
        self.assertEqual(rows[0]["vehicle"], "ȘOFER,1")

    def test_no_partial_results_on_malformed_input(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.csv"
            source = (ROOT / "examples/fills.csv").read_text(encoding="utf-8")
            for bad in ("A,20,5,yes,false", "A,20,3,false", "A,20,1,true,"):
                path.write_text(source.rstrip() + "\n" + bad, encoding="utf-8-sig")
                result = self.run_file(path)
                self.assertEqual(result.returncode, 2)
                self.assertIn("record 7", result.stderr)
                self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
