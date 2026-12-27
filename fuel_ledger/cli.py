"""Read a complete CSV before writing any calculated intervals."""

import argparse
import codecs
import csv
from pathlib import Path
import sys

from .core import Fill, analyze


_FIELDS = ["vehicle", "odometer_km", "litres", "full", "missing_before"]


def _flag(value, field):
    if value not in ("true", "false"):
        raise ValueError(f"{field} must be true or false")
    return value == "true"


def _read(stream):
    rows = csv.reader(stream, strict=True)
    if next(rows, None) != _FIELDS:
        raise ValueError("expected CSV header " + ",".join(_FIELDS))
    for index, row in enumerate(rows, 1):
        if len(row) != len(_FIELDS):
            raise ValueError(f"record {index}: expected five columns")
        vehicle, km, volume, full, gap = row
        try:
            yield Fill(
                vehicle, km or None, volume,
                _flag(full, "full") if full else None,
                missing_before=_flag(gap, "missing_before"),
            )
        except ValueError as exc:
            raise ValueError(f"record {index}: {exc}") from exc


def main(argv=None):
    parser = argparse.ArgumentParser(description="Measure full-to-full fuel use.")
    parser.add_argument("input", type=Path, help="UTF-8 CSV in chronological order")
    args = parser.parse_args(argv)
    try:
        with args.input.open(encoding="utf-8-sig", newline="") as stream:
            report = analyze(_read(stream))
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))

    # Redirected output on Windows can otherwise inherit a legacy code page.
    destination = sys.stdout
    if hasattr(sys.stdout, "buffer"):
        destination = codecs.getwriter("utf-8")(sys.stdout.buffer)
    output = csv.writer(destination, lineterminator="\n")
    output.writerow(["vehicle", "start_record", "end_record", "distance_km",
                     "litres", "litres_per_100km"])
    for item in report.intervals:
        output.writerow([item.vehicle, item.start_record, item.end_record,
                         format(item.distance_km, "f"), format(item.litres, "f"),
                         format(item.litres_per_100km, "f")])
    for issue in report.issues:
        print(f"record {issue.record} ({issue.vehicle}): {issue.reason}", file=sys.stderr)
    return 1 if report.issues else 0
