"""Full-to-full calculations. Record numbers are one-based across all vehicles."""

from dataclasses import dataclass
from decimal import Context, Decimal, ROUND_HALF_UP, localcontext
import re
from typing import Iterable


_NUMBER = re.compile(r"[0-9]{1,12}(?:\.[0-9]{1,6})?")


def _quantity(value: str | int | Decimal, name: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise TypeError(f"{name} must be a decimal string, int or Decimal")
    if isinstance(value, str) and not _NUMBER.fullmatch(value):
        raise ValueError(f"{name} needs 1-12 digits and up to 6 decimal places")
    number = Decimal(value)
    if not number.is_finite() or number < 0 or number >= 10**12:
        raise ValueError(f"{name} must be finite and in [0, 1000000000000)")
    if number.as_tuple().exponent < -6:
        raise ValueError(f"{name} allows at most 6 decimal places")
    return number if number else Decimal(0)


@dataclass(frozen=True, slots=True, init=False)
class Fill:
    """A refuelling event. missing_before means one or more fills went unrecorded."""

    vehicle: str
    odometer_km: Decimal | None
    litres: Decimal
    full: bool | None
    missing_before: bool

    def __init__(
        self,
        vehicle: str,
        odometer_km: str | int | Decimal | None,
        litres: str | int | Decimal,
        full: bool | None,
        *,
        missing_before: bool = False,
    ):
        if not isinstance(vehicle, str) or not vehicle or not vehicle.isprintable():
            raise ValueError("vehicle must be a non-empty printable string")
        if vehicle.strip() != vehicle:
            raise ValueError("vehicle must have no surrounding whitespace")
        if full is not None and type(full) is not bool:
            raise TypeError("full must be True, False or None")
        if type(missing_before) is not bool:
            raise TypeError("missing_before must be True or False")
        km = None if odometer_km is None else _quantity(odometer_km, "odometer_km")
        volume = _quantity(litres, "litres")
        if not volume:
            raise ValueError("litres must be positive")
        object.__setattr__(self, "vehicle", vehicle)
        object.__setattr__(self, "odometer_km", km)
        object.__setattr__(self, "litres", volume)
        object.__setattr__(self, "full", full)
        object.__setattr__(self, "missing_before", missing_before)


@dataclass(frozen=True, slots=True)
class Interval:
    vehicle: str
    start_record: int
    end_record: int
    distance_km: Decimal
    litres: Decimal
    litres_per_100km: Decimal


@dataclass(frozen=True, slots=True)
class Issue:
    vehicle: str
    record: int
    reason: str


@dataclass(frozen=True, slots=True)
class Report:
    intervals: tuple[Interval, ...]
    issues: tuple[Issue, ...]


@dataclass(slots=True)
class _Tank:
    start: int
    start_km: Decimal
    last: int
    last_km: Decimal
    litres: Decimal = Decimal(0)


def analyze(fills: Iterable[Fill]) -> Report:
    """Process chronological records without sorting or joining across gaps."""
    tanks: dict[str, _Tank] = {}
    intervals: list[Interval] = []
    issues: list[Issue] = []
    with localcontext(Context(prec=50, rounding=ROUND_HALF_UP)):
        for index, fill in enumerate(fills, 1):
            if not isinstance(fill, Fill):
                raise TypeError(f"record {index} must be a Fill")
            vehicle, km = fill.vehicle, fill.odometer_km
            tank = tanks.get(vehicle)
            if fill.missing_before:
                issues.append(Issue(vehicle, index, "missing_fill"))
                tanks.pop(vehicle, None)
                tank = None
            if km is None or fill.full is None:
                if km is None:
                    issues.append(Issue(vehicle, index, "unknown_odometer"))
                if fill.full is None:
                    issues.append(Issue(vehicle, index, "unknown_full"))
                tanks.pop(vehicle, None)
                continue
            if tank and km <= tank.last_km:
                reason = "odometer_reset" if km < tank.last_km else "same_odometer"
                issues.append(Issue(vehicle, index, reason))
                del tanks[vehicle]
            elif tank:
                tank.litres += fill.litres
                tank.last, tank.last_km = index, km
                if fill.full:
                    distance = km - tank.start_km
                    rate = (100 * tank.litres / distance).quantize(Decimal("0.001"))
                    intervals.append(Interval(
                        vehicle, tank.start, index, distance, tank.litres, rate
                    ))
            elif not fill.full and not fill.missing_before:
                issues.append(Issue(vehicle, index, "no_opening_full"))

            # A reliable full tank closes one interval and anchors the next.
            if fill.full:
                tanks[vehicle] = _Tank(index, km, index, km)

    for vehicle, tank in tanks.items():
        if tank.last != tank.start:
            issues.append(Issue(vehicle, tank.last, "no_closing_full"))
    return Report(tuple(intervals), tuple(sorted(issues, key=lambda x: x.record)))
