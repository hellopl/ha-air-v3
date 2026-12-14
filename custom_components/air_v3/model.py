"""The air-v3 model: PM at home from nearby parcel lockers and Sensor.Community.

    weight_i     = 1/d_i² × similarity_i × (1 + k·cos(bearing_i − wind_from))   InPost lockers
                   sc_weight/d_i² × (1 + k·cos(...))                             Sensor.Community points
    similarity_i = min(B_i, B_home) / max(B_i, B_home), B = buildings within 1 km
    outliers     : values outside [median/5; median×3] are dropped (with ≥ 3 points)
    regional     = Σ w·x / Σ w
    home         = regional × (1 − forest_k × f)
    f            = mean forest share around home; with the wind term, blended towards the share
                   in the sector the wind comes from (fully at ≥ 3 m/s)
    k            = wind_k × min(u / 3 m/s, 1), only when the wind term is enabled

Standard library only, so it can be tested without Home Assistant.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
import math

from .geo import direction_name, sector_value

KIND_INPOST = "inpost"
KIND_SC = "sc"

# Polish GIOŚ 1-hour index, upper bounds in µg/m³.
GIOS_LEVELS = ("very_good", "good", "moderate", "sufficient", "bad", "very_bad")
GIOS_PM25_BOUNDS = (13, 35, 55, 75, 110)
GIOS_PM10_BOUNDS = (20, 50, 80, 110, 150)


@dataclass(frozen=True)
class Point:
    """One measurement point with a reading."""

    name: str
    kind: str
    distance_km: float
    bearing: float
    value: float
    buildings: int | None = None  # InPost lockers only


@dataclass(frozen=True)
class Wind:
    """Wind at home: speed in m/s and the direction it comes FROM, degrees."""

    speed: float | None
    direction: float | None

    @property
    def known(self) -> bool:
        """Both speed and direction are known."""
        return self.speed is not None and self.direction is not None

    def describe(self) -> str:
        """Short text such as 'W 3.1 m/s'."""
        if not self.known:
            return "-"
        return f"{direction_name(self.direction)} {self.speed:.1f} m/s"


@dataclass(frozen=True)
class Params:
    """Tuning of the model. Defaults are the values validated in December 2026."""

    forest_k: float = 0.3
    use_wind: bool = False
    wind_k: float = 0.4
    sc_weight: float = 0.5


@dataclass
class Estimate:
    """Result of the model for one pollutant."""

    value: float | None
    regional: float | None = None
    factor: float = 1.0
    forest: float = 0.0
    used: list[str] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)
    total: int = 0
    upwind: list[str] = field(default_factory=list)
    wind_used: bool = False

    @property
    def sc_used(self) -> int:
        """How many Sensor.Community points were used."""
        return sum(1 for n in self.used if n.startswith("SC"))


def median(values: Sequence[float]) -> float:
    """Median of a non-empty sequence."""
    v = sorted(values)
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def similarity(buildings: int, home_buildings: int) -> float:
    """Building-density similarity 0..1 between a site and home."""
    return min(buildings, home_buildings) / max(buildings, home_buildings, 1)


def estimate(
    points: Sequence[Point],
    home_buildings: int,
    forest_sectors: Sequence[float],
    params: Params,
    wind: Wind | None = None,
) -> Estimate:
    """Estimate the value at home."""
    has_wind = params.use_wind and wind is not None and wind.known
    a = min(wind.speed / 3, 1.0) if has_wind else 0.0
    k = params.wind_k * a
    phi = wind.direction if has_wind else 0.0

    raw: list[tuple[str, float, float, float]] = []  # name, weight, value, upwind cosine
    for p in points:
        if p.value is None or p.value < 0 or math.isnan(p.value):
            continue
        up = math.cos(math.radians(p.bearing - phi))
        if p.kind == KIND_SC:
            d = max(p.distance_km, 1.0)
            w = params.sc_weight / (d * d)
        else:
            d = max(p.distance_km, 0.3)
            sim = similarity(p.buildings or 0, home_buildings)
            w = 1 / (d * d) * max(sim, 0.05)
        raw.append((p.name, w * (1 + k * up), p.value, up))

    if not raw:
        return Estimate(value=None)

    n = len(raw)
    med = median([x for _, _, x, _ in raw])
    res = Estimate(value=None, total=n, wind_used=has_wind)
    sw = swx = 0.0
    for name, w, x, up in raw:
        if n < 3 or med <= 0 or med / 5 <= x <= med * 3:
            sw += w
            swx += w * x
            res.used.append(name)
            if up > 0.5 and a > 0.3:
                res.upwind.append(f"{name} {round(x)}")
        else:
            res.dropped.append(name)

    f_avg = sum(forest_sectors) / len(forest_sectors) if forest_sectors else 0.0
    f_up = sector_value(forest_sectors, phi) if a > 0 and forest_sectors else f_avg
    f = f_avg + a * (f_up - f_avg)
    res.forest = round(f, 2)
    res.factor = round(1 - params.forest_k * f, 2)
    if sw > 0:
        base = swx / sw
        res.regional = round(base, 1)
        res.value = round(base * (1 - params.forest_k * f), 1)
    return res


MODE_FRONT = "front"
MODE_BUILDUP = "buildup"
# A plume carried by the wind needs at least this wind and mixing layer; below it smoke piles up everywhere.
FRONT_MIN_WIND = 2.0
FRONT_MIN_BLH = 150.0


@dataclass
class Incoming:
    """'Smog is coming' check."""

    on: bool = False
    station: str | None = None
    pm25: int | None = None
    eta_min: int | None = None
    station2: str | None = None
    pm25_2: int | None = None
    wind: str = "-"
    mode: str | None = None
    bearing: float | None = None
    wind_speed: float | None = None
    boundary_layer_height: float | None = None


def eta_range(eta_min: float | None) -> tuple[int, int] | None:
    """ETA as a range of 0.75–1.5 × the estimate in 15-minute steps.

    The wind is a model value for the area, not a measurement at the house, so one number would be
    false precision.
    """
    if eta_min is None:
        return None
    lo = max(15, round(eta_min * 0.75 / 15) * 15)
    hi = max(lo + 15, round(eta_min * 1.5 / 15) * 15)
    return lo, hi


def incoming(
    lockers: Sequence[Point],
    regional: float | None,
    wind: Wind | None,
    blh: float | None = None,
    min_wind: float = 1.0,
    ratio: float = 1.5,
    threshold: float = 50.0,
) -> Incoming:
    """Smog is coming when at least two InPost lockers within ±45° upwind read ≥ ratio × regional
    background and the worst of them is above the threshold. ETA = distance / wind speed.

    One locker alone gave false alarms in validation, hence two.

    mode: 'front' = a plume carried by the wind (wind ≥ 2 m/s and mixing layer ≥ 150 m or unknown);
    'buildup' = weak wind or a low mixing layer: smoke piles up everywhere at once and the ETA means
    little (13 Dec 2026: wind 1.2 m/s, mixing layer 100 m, all eight lockers rose together).
    """
    res = Incoming(
        wind=wind.describe() if wind else "-",
        wind_speed=wind.speed if wind else None,
        boundary_layer_height=blh,
    )
    if wind is None or not wind.known or wind.speed <= min_wind or regional is None:
        return res
    low = blh is not None and blh < FRONT_MIN_BLH
    res.mode = MODE_BUILDUP if wind.speed < FRONT_MIN_WIND or low else MODE_FRONT
    hits = [
        p
        for p in lockers
        if p.kind == KIND_INPOST
        and p.value is not None
        and math.cos(math.radians(p.bearing - wind.direction)) > 0.707
        and p.value >= ratio * regional
    ]
    hits.sort(key=lambda p: p.value, reverse=True)
    if hits:
        best = hits[0]
        res.station = best.name
        res.bearing = best.bearing
        res.pm25 = round(best.value)
        res.eta_min = round(best.distance_km * 1000 / wind.speed / 60)
    if len(hits) >= 2:
        res.station2 = hits[1].name
        res.pm25_2 = round(hits[1].value)
        res.on = hits[0].value > threshold
    return res


# "Smog expected": early warning from the CAMS forecast and the mixing layer, before any locker rises.
EXPECTED_MIN_PEAK = 50.0
EXPECTED_MIN_RATIO = 3.0
EXPECTED_MAX_BLH = 500.0


@dataclass
class Expected:
    """'Smog expected' check."""

    on: bool = False
    cams_now: float | None = None
    peak: float | None = None
    peak_time: datetime | None = None
    boundary_layer_height: float | None = None


def _utc(text: str) -> datetime | None:
    try:
        t = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def expected(
    cams_now: float | None,
    forecast: Sequence[tuple[str, float | None]],
    blh: float | None,
    min_peak: float = EXPECTED_MIN_PEAK,
    ratio: float = EXPECTED_MIN_RATIO,
    max_blh: float = EXPECTED_MAX_BLH,
) -> Expected:
    """Smog is expected when the CAMS model forecasts PM2.5 ≥ min_peak within 12 h, at least ratio × the
    current model value, and the mixing layer is already below max_blh (an evening inversion forming).

    Uses no local data, so it works wherever CAMS and Open-Meteo do. 13 Dec 2026: it would have fired at
    15:30, 2.5 h before the lockers raised 'smog incoming'; CAMS over-read the peak about 2.5×, so the
    peak value is a hint of direction, not a number to show as is.
    """
    res = Expected(cams_now=cams_now, boundary_layer_height=blh)
    points = [(t, float(v)) for t, v in forecast if isinstance(v, int | float)]
    if not points:
        return res
    t, peak = max(points, key=lambda p: p[1])
    res.peak = round(peak, 1)
    res.peak_time = _utc(t)
    res.on = (
        cams_now is not None
        and blh is not None
        and peak >= min_peak
        and peak >= ratio * max(cams_now, 1.0)
        and blh < max_blh
    )
    return res


def gios_level(value: float | None, bounds: Sequence[float] = GIOS_PM25_BOUNDS) -> str | None:
    """GIOŚ index level for a 1-hour value, or None without data."""
    if value is None:
        return None
    for level, upper in zip(GIOS_LEVELS, bounds, strict=False):
        if value <= upper:
            return level
    return GIOS_LEVELS[-1]
