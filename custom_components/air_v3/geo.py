"""Geometry helpers: distances, bearings and forest cover around a point.

Standard library only, so the model can be tested without Home Assistant.
"""

from __future__ import annotations

from collections.abc import Sequence
import math

EARTH_RADIUS_KM = 6371.0
DIRECTIONS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")

# Forest is measured in a ring 0.5-4 km around home, split into 8 sectors of 45 degrees.
FOREST_INNER_KM = 0.5
FOREST_OUTER_KM = 4.0
FOREST_QUERY_RADIUS_M = 4200

Ring = Sequence[tuple[float, float]]  # closed polygon ring of (lat, lon)


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in km."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Initial bearing from point 1 to point 2, degrees clockwise from north."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def offset(lat: float, lon: float, km: float, bearing: float) -> tuple[float, float]:
    """Point at a distance and bearing. Flat approximation, fine below ~10 km."""
    b = math.radians(bearing)
    return (
        lat + km * math.cos(b) / 111.2,
        lon + km * math.sin(b) / (111.2 * math.cos(math.radians(lat))),
    )


def direction_name(bearing: float) -> str:
    """Compass name (N, NE, ...) of a bearing."""
    return DIRECTIONS[int(((bearing % 360) + 22.5) // 45) % 8]


class PolygonIndex:
    """Point-in-polygon test over many rings, with bounding boxes to skip far rings."""

    def __init__(self, rings: Sequence[Ring]) -> None:
        """Index the rings."""
        self._rings = [list(r) for r in rings if len(r) >= 3]
        self._boxes = [
            (
                min(p[0] for p in r),
                max(p[0] for p in r),
                min(p[1] for p in r),
                max(p[1] for p in r),
            )
            for r in self._rings
        ]

    def __len__(self) -> int:
        """Number of rings."""
        return len(self._rings)

    def contains(self, lat: float, lon: float) -> bool:
        """Whether the point lies inside any ring (even-odd rule per ring)."""
        for ring, (la0, la1, lo0, lo1) in zip(self._rings, self._boxes, strict=True):
            if lat < la0 or lat > la1 or lon < lo0 or lon > lo1:
                continue
            inside = False
            j = len(ring) - 1
            for i, (yi, xi) in enumerate(ring):
                yj, xj = ring[j]
                if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
                    inside = not inside
                j = i
            if inside:
                return True
        return False


def forest_sectors(rings: Sequence[Ring], lat: float, lon: float) -> list[float]:
    """Forest share 0.5-4 km around a point in 8 sectors (N, NE, ... NW), 0..1.

    Samples a polar grid (every 0.25 km and 3 degrees); samples are weighted by radius,
    so each one stands for about the same area.
    """
    index = PolygonIndex(rings)
    radii = [FOREST_INNER_KM + 0.25 * i for i in range(int((FOREST_OUTER_KM - FOREST_INNER_KM) / 0.25) + 1)]
    angles = [-22.5 + 3 * i for i in range(15)]
    out = []
    for sector in range(8):
        total = forest = 0.0
        for km in radii:
            for a in angles:
                y, x = offset(lat, lon, km, sector * 45 + a)
                total += km
                if index.contains(y, x):
                    forest += km
        out.append(round(forest / total, 2) if total else 0.0)
    return out


def sector_value(sectors: Sequence[float], direction: float) -> float:
    """Value of 8 sector centres at a direction, linear between neighbours."""
    i = (direction % 360) / 45
    i0 = int(i)
    f = i - i0
    return sectors[i0 % 8] * (1 - f) + sectors[(i0 + 1) % 8] * f
