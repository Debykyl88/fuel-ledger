# Fuel Ledger

Measure fuel use in litres per 100 km from chronological refuelling records.
Vehicles can be interleaved. The report lists each reliable interval and
identifies data gaps by vehicle and record number.

Python 3.10 or later. No runtime dependencies. The example records are synthetic.

## Try the CSV command

From the project directory, run the example without installing anything.

```sh
python -m fuel_ledger examples/fills.csv
```

```csv
vehicle,start_record,end_record,distance_km,litres,litres_per_100km
GOLD,2,4,250,22.5,9.000
BLUE,1,5,400,112.0,28.000
BLUE,5,6,300,78,26.000
```

In the first BLUE interval, the tank was full at 1,000 km. A partial fill
added 30.5 L. At 1,400 km another 81.5 L filled the tank. The vehicle used
112 L over 400 km, or **28.000 L/100 km**. The first purchase established the
starting level. The last purchase counts once and establishes the next start.

To install into a virtual environment, run `python -m pip install .` there.
The installed command is `fuel-ledger examples/fills.csv`.

## Use the Python API

```python
from decimal import Decimal
from fuel_ledger import Fill, analyze

report = analyze([
    Fill("BLUE", 1000, 45, full=True),
    Fill("BLUE", 1150, "30.5", full=False),
    Fill("BLUE", 1400, "81.5", full=True),
    Fill("BLUE", 1800, 72, full=True, missing_before=True),
    Fill("BLUE", 2100, 78, full=True),
])

assert [item.litres_per_100km for item in report.intervals] == [
    Decimal("28.000"), Decimal("26.000")
]
assert report.issues[0].reason == "missing_fill"
assert report.issues[0].record == 4
```

The gap before record 4 invalidates the interval from 1,400 to 1,800 km.
Record 4 still establishes a known starting level for the next interval.

## Input contract

Use UTF-8 CSV with a comma delimiter, decimal points and this exact header.

```csv
vehicle,odometer_km,litres,full,missing_before
BLUE,1000,45,true,false
BLUE,1150,30.5,false,false
BLUE,1400,81.5,true,false
```

| Field | Meaning |
| --- | --- |
| `vehicle` | Case-sensitive printable identifier with no surrounding whitespace. |
| `odometer_km` | Non-negative kilometres. Leave blank for an unknown reading. |
| `litres` | Positive volume added during this event. |
| `full` | `true` for a confirmed full tank, `false` for partial, blank for unknown. |
| `missing_before` | `true` if one or more fills have gone unrecorded since this vehicle's previous row. Otherwise `false`. |

Use `True`, `False` and `None` in Python. `missing_before` defaults to
`False` in the API and must be specified in CSV. Numeric inputs accept
integers, fixed-point strings or finite `Decimal` values. Floats are rejected.
Use up to 12 integer digits and 6 decimal places. Only the final rate is
rounded, to 3 decimal places with ties rounded up.

## Reading the report

Intervals appear in closing-record order. Record numbers start at 1, count
all vehicles and exclude the header. Each interval includes both record
numbers, the distance and the summed litres, so it can be audited.

| Issue | Handling |
| --- | --- |
| `no_opening_full` | Ignore a partial fill before the first confirmed full tank. |
| `no_closing_full` | Report the last partial fill at end of input. The open interval has no estimate. |
| `missing_fill` | Discard the open interval before processing this event. |
| `unknown_odometer`, `unknown_full` | Discard the open interval and skip this event. |
| `odometer_reset`, `same_odometer` | A lower or repeated reading within an open interval breaks continuity. A confirmed full tank at the new reading starts a fresh interval. |

A lone full tank is an anchor, so it produces neither a rate nor a warning.
Problems affect only the vehicle involved. Try `python -m fuel_ledger examples/gaps.csv`
to see which intervals remain usable.

The CLI writes UTF-8 CSV to standard output and issues to standard error. Exit
code 0 means no issues. Code 1 means a report was produced with warnings.
Code 2 means invalid input or an unreadable file and produces no CSV.

## Data handling

The calculator runs locally without network access or telemetry. It reads
the specified file and writes to the console or the streams you redirect.
Both results and warnings can contain vehicle identifiers. Use pseudonyms
before sharing them. When importing CSV into a spreadsheet, treat vehicle
identifiers as text, particularly for externally supplied data.

## Limits

- Supply events in chronological order for each vehicle. There is no timestamp
  sorting or automatic detection of unreported purchases, unit errors or
  implausible jumps in mileage. Mark known gaps explicitly.
- Use a consistent tank level and the same fuel type at each full fill. Use
  separate identifiers for independent tanks. Split purchases at the same
  reading should be combined before analysis.
- A high rate alone cannot establish fraud, fuel loss or a mechanical problem.
  For a combined rate, divide total counted litres by total counted kilometres
  and multiply by 100. Averaging rounded interval rates gives unequal distances
  the same weight.

## Development

Run `python -m unittest discover -s tests -v` from the project directory.
Use synthetic records in examples, tests and reports of bugs.

[MIT license](LICENSE).
