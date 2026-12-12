"""Clients for the free public APIs used by air-v3. No API keys.

- InPost points API: parcel lockers with air sensors and their latest readings.
- Overpass (OpenStreetMap): building counts and forest polygons, used once at setup.
- Open-Meteo: wind and boundary layer height; CAMS Europe air quality model.
- Sensor.Community: outdoor PM sensors around home.

Only aiohttp and the standard library, so it can be used without Home Assistant.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
import json
import logging
from typing import Any
from urllib.parse import quote

import aiohttp

from .geo import FOREST_QUERY_RADIUS_M, Ring, bearing_deg, distance_km

_LOGGER = logging.getLogger(__name__)

USER_AGENT = "ha-air-v3 (Home Assistant integration; https://github.com/hellopl/ha-air-v3)"
HEADERS = {"User-Agent": USER_AGENT}

INPOST_POINTS_URL = "https://api-pl-points.easypack24.net/v1/points"
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
CAMS_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
SENSOR_COMMUNITY_URL = "https://data.sensor.community/airrohr/v1/filter/area={lat:.4f},{lon:.4f},{radius:g}"
OVERPASS_URLS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
)


class AirApiError(Exception):
    """A request to one of the sources failed."""


async def _get_json(session: aiohttp.ClientSession, url: str, timeout: float = 30, **kw: Any) -> Any:
    try:
        async with asyncio.timeout(timeout):
            async with session.get(url, headers=HEADERS, **kw) as resp:
                resp.raise_for_status()
                return await resp.json(content_type=None)
    except (TimeoutError, aiohttp.ClientError, ValueError) as err:
        raise AirApiError(f"{url.split('?')[0]}: {err!r}") from err


# --- InPost


@dataclass(frozen=True)
class Locker:
    """An InPost parcel locker with an air sensor."""

    code: str
    latitude: float
    longitude: float
    description: str


@dataclass(frozen=True)
class LockerReading:
    """Latest averaged measurement window of one locker."""

    pm25: float | None
    pm10: float | None
    pm1: float | None
    temperature: float | None
    humidity: float | None
    pressure: float | None
    till: datetime | None

    def age_minutes(self, now: datetime | None = None) -> float | None:
        """Minutes since the end of the measurement window."""
        if self.till is None:
            return None
        return ((now or datetime.now(UTC)) - self.till).total_seconds() / 60


async def fetch_air_lockers(session: aiohttp.ClientSession) -> list[Locker]:
    """All InPost parcel lockers that have an air sensor.

    The nearest-points search returns only the 25 nearest points of any kind, so the whole list
    (about 5 MB) is fetched and filtered, as the InPost Air integration does.
    """
    params = {
        "type": "parcel_locker_only",
        "fields": "name,location,location_description,air_index_level",
        "per_page": "50000",
    }
    data = await _get_json(session, INPOST_POINTS_URL, timeout=120, params=params)
    out = []
    for item in (data or {}).get("items", []):
        if not isinstance(item, dict) or item.get("air_index_level") is None or not item.get("name"):
            continue
        loc = item.get("location") or {}
        if loc.get("latitude") is None or loc.get("longitude") is None:
            continue
        out.append(
            Locker(
                code=str(item["name"]),
                latitude=float(loc["latitude"]),
                longitude=float(loc["longitude"]),
                description=str(item.get("location_description") or "").strip(),
            )
        )
    return out


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


async def fetch_locker_reading(session: aiohttp.ClientSession, code: str) -> LockerReading:
    """Latest readings of one locker."""
    data = await _get_json(session, f"{INPOST_POINTS_URL}/{quote(code, safe='')}/air-sensors")
    cur = (data or {}).get("current") or {}
    values: dict[str, float] = {}
    for v in cur.get("values") or []:
        if isinstance(v, dict) and isinstance(v.get("value"), int | float):
            values[str(v.get("name")).upper()] = float(v["value"])
    return LockerReading(
        pm25=values.get("PM25"),
        pm10=values.get("PM10"),
        pm1=values.get("PM1"),
        temperature=values.get("TEMPERATURE"),
        humidity=values.get("HUMIDITY"),
        pressure=values.get("PRESSURE"),
        till=_parse_time(cur.get("tillDateTime")),
    )


# --- Overpass


async def overpass(session: aiohttp.ClientSession, query: str, tries: int = 4, pause: float = 10) -> dict[str, Any]:
    """Run an Overpass query. The service is shared and often busy: retry, rotating mirrors."""
    last = ""
    for t in range(tries):
        url = OVERPASS_URLS[t % len(OVERPASS_URLS)]
        try:
            async with asyncio.timeout(200):
                async with session.post(url, data={"data": query}, headers=HEADERS) as resp:
                    text = await resp.text()
                    if resp.status == 200:
                        try:
                            return json.loads(text)
                        except ValueError:
                            last = f"non-JSON answer from {url}"
                    else:
                        last = f"HTTP {resp.status} from {url}"
        except (TimeoutError, aiohttp.ClientError) as err:
            last = f"{err!r} ({url})"
        _LOGGER.debug("Overpass busy: %s; retry %s/%s", last, t + 1, tries)
        if t + 1 < tries:
            await asyncio.sleep(pause * (t + 1))
    raise AirApiError(f"Overpass failed: {last}")


async def building_counts(
    session: aiohttp.ClientSession, sites: list[tuple[float, float]], radius_m: int = 1000
) -> list[int]:
    """Number of OSM buildings (ways) within the radius of each site, one request for all."""
    q = "[out:json][timeout:120];" + "".join(
        f'way["building"](around:{radius_m},{la:.6f},{lo:.6f});out count;' for la, lo in sites
    )
    data = await overpass(session, q)
    counts = []
    for el in data.get("elements", []):
        tags = el.get("tags") or {}
        counts.append(int(tags.get("ways") or tags.get("total") or 0))
    if len(counts) != len(sites):
        raise AirApiError(f"Overpass returned {len(counts)} counts for {len(sites)} sites")
    return counts


async def forest_rings(
    session: aiohttp.ClientSession, lat: float, lon: float, radius_m: int = FOREST_QUERY_RADIUS_M
) -> list[Ring]:
    """Outer rings of forest and wood polygons around a point."""
    around = f"(around:{radius_m},{lat:.6f},{lon:.6f})"
    q = (
        "[out:json][timeout:180];("
        f'way["landuse"="forest"]{around};way["natural"="wood"]{around};'
        f'relation["landuse"="forest"]{around};relation["natural"="wood"]{around};'
        ");out geom;"
    )
    data = await overpass(session, q)
    rings: list[Ring] = []
    for el in data.get("elements", []):
        if el.get("type") == "way" and el.get("geometry"):
            rings.append([(g["lat"], g["lon"]) for g in el["geometry"]])
        elif el.get("type") == "relation":
            for m in el.get("members") or []:
                if m.get("role") == "outer" and m.get("geometry"):
                    rings.append([(g["lat"], g["lon"]) for g in m["geometry"]])
    return rings


# --- Open-Meteo


async def fetch_weather(session: aiohttp.ClientSession, lat: float, lon: float) -> dict[str, float | None]:
    """Wind (m/s, direction it comes from) and boundary layer height (m) now."""
    params = {
        "latitude": f"{lat:.4f}",
        "longitude": f"{lon:.4f}",
        "current": "wind_speed_10m,wind_direction_10m,wind_gusts_10m,boundary_layer_height",
        "wind_speed_unit": "ms",
        "timezone": "UTC",
    }
    data = await _get_json(session, OPEN_METEO_URL, params=params)
    cur = (data or {}).get("current") or {}

    def num(key: str) -> float | None:
        v = cur.get(key)
        return float(v) if isinstance(v, int | float) else None

    out = {
        "wind_speed": num("wind_speed_10m"),
        "wind_direction": num("wind_direction_10m"),
        "wind_gusts": num("wind_gusts_10m"),
        "boundary_layer_height": num("boundary_layer_height"),
    }
    if out["wind_speed"] is None:
        raise AirApiError("Open-Meteo: no current wind")
    return out


async def fetch_cams(session: aiohttp.ClientSession, lat: float, lon: float) -> dict[str, Any]:
    """CAMS Europe PM2.5 now and the hourly forecast for the next 12 hours."""
    params = {
        "latitude": f"{lat:.4f}",
        "longitude": f"{lon:.4f}",
        "current": "pm2_5",
        "hourly": "pm2_5",
        "forecast_hours": "12",
        "timezone": "UTC",
    }
    data = await _get_json(session, CAMS_URL, params=params)
    cur = (data or {}).get("current") or {}
    hourly = (data or {}).get("hourly") or {}
    values = [v for v in hourly.get("pm2_5") or [] if isinstance(v, int | float)]
    if not isinstance(cur.get("pm2_5"), int | float):
        raise AirApiError("CAMS: no current PM2.5")
    return {
        "pm25": float(cur["pm2_5"]),
        "forecast": list(zip(hourly.get("time") or [], hourly.get("pm2_5") or [], strict=False)),
        "max_12h": max(values) if values else None,
    }


# --- Sensor.Community


@dataclass(frozen=True)
class ScPoint:
    """Latest reading of one outdoor Sensor.Community PM sensor."""

    id: int
    sensor_type: str
    distance_km: float
    bearing: float
    pm25: float | None
    pm10: float | None


async def fetch_sensor_community(
    session: aiohttp.ClientSession, lat: float, lon: float, radius_km: float
) -> list[ScPoint]:
    """Outdoor PM sensors within the radius, newest reading of each, nearest first."""
    url = SENSOR_COMMUNITY_URL.format(lat=lat, lon=lon, radius=radius_km)
    rows = await _get_json(session, url, timeout=45)
    if not isinstance(rows, list):
        raise AirApiError("Sensor.Community: unexpected answer")
    rows.sort(key=lambda r: str(r.get("timestamp", "")), reverse=True)
    seen: set[int] = set()
    out = []
    for r in rows:
        try:
            sid = int(r["sensor"]["id"])
            loc = r["location"]
            if int(loc.get("indoor") or 0) or sid in seen:
                continue
            vals = {v["value_type"]: v["value"] for v in r.get("sensordatavalues") or []}
            if "P2" not in vals:
                continue
            pm25 = float(vals["P2"])
            pm10 = float(vals["P1"]) if "P1" in vals else None
            plat, plon = float(loc["latitude"]), float(loc["longitude"])
        except (KeyError, TypeError, ValueError):
            continue
        if not 0 <= pm25 < 1000:
            continue
        seen.add(sid)
        out.append(
            ScPoint(
                id=sid,
                sensor_type=str((r["sensor"].get("sensor_type") or {}).get("name") or ""),
                distance_km=round(distance_km(lat, lon, plat, plon), 2),
                bearing=round(bearing_deg(lat, lon, plat, plon)),
                pm25=pm25,
                pm10=pm10 if pm10 is not None and 0 <= pm10 < 2000 else None,
            )
        )
    out.sort(key=lambda p: p.distance_km)
    return out
