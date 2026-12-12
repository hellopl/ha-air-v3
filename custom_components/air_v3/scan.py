"""One-time site scan: nearby lockers with air sensors, building density and forest around home.

Replaces the setup.mjs helper of the air-v3 package. Runs in the config flow.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

import aiohttp

from . import api
from .geo import bearing_deg, direction_name, distance_km, forest_sectors

# Runs a blocking function off the event loop (hass.async_add_executor_job in Home Assistant).
Executor = Callable[..., Awaitable[Any]]


@dataclass
class ScannedLocker:
    """A locker found by the scan, with its site constants."""

    code: str
    latitude: float
    longitude: float
    distance_km: float
    bearing: float
    buildings: int
    description: str

    def label(self) -> str:
        """One-line description for the setup form."""
        desc = f" · {self.description[:40]}" if self.description else ""
        return (
            f"{self.code} · {self.distance_km:.1f} km {direction_name(self.bearing)} · {self.buildings} buildings{desc}"
        )


@dataclass
class SiteScan:
    """Result of the scan."""

    latitude: float
    longitude: float
    home_buildings: int
    forest_sectors: list[float]
    lockers: list[ScannedLocker] = field(default_factory=list)
    forest_polygons: int = 0
    scanned_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))

    def as_dict(self) -> dict[str, Any]:
        """Plain dict for the config entry."""
        return asdict(self)


def nearby_lockers(
    lockers: list[api.Locker], lat: float, lon: float, radius_km: float, max_count: int
) -> list[tuple[api.Locker, float, float]]:
    """Lockers within the radius, nearest first: (locker, km, bearing)."""
    found = []
    for lk in lockers:
        d = distance_km(lat, lon, lk.latitude, lk.longitude)
        if d <= radius_km:
            found.append((lk, d, bearing_deg(lat, lon, lk.latitude, lk.longitude)))
    found.sort(key=lambda t: t[1])
    return found[:max_count]


async def async_scan_site(
    session: aiohttp.ClientSession,
    executor: Executor,
    lat: float,
    lon: float,
    radius_km: float,
    max_lockers: int,
) -> SiteScan:
    """Find lockers and measure the neighbourhoods. Takes from seconds to a few minutes (Overpass)."""
    all_lockers = await api.fetch_air_lockers(session)
    near = nearby_lockers(all_lockers, lat, lon, radius_km, max_lockers)
    sites = [(lat, lon)] + [(lk.latitude, lk.longitude) for lk, _, _ in near]
    counts = await api.building_counts(session, sites)
    rings = await api.forest_rings(session, lat, lon)
    sectors = await executor(forest_sectors, rings, lat, lon)
    return SiteScan(
        latitude=lat,
        longitude=lon,
        home_buildings=counts[0],
        forest_sectors=sectors,
        forest_polygons=len(rings),
        lockers=[
            ScannedLocker(
                code=lk.code,
                latitude=lk.latitude,
                longitude=lk.longitude,
                distance_km=round(d, 2),
                bearing=round(b),
                buildings=counts[i + 1],
                description=lk.description,
            )
            for i, (lk, d, b) in enumerate(near)
        ],
    )
