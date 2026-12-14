"""Polls all sources and runs the model."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_LATITUDE, CONF_LONGITUDE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from . import api
from .const import (
    CONF_FOREST_K,
    CONF_FOREST_SECTORS,
    CONF_HOME_BUILDINGS,
    CONF_LOCKERS,
    CONF_SC_EXCLUDE,
    CONF_SC_RADIUS_KM,
    CONF_SC_WEIGHT,
    CONF_USE_SC,
    CONF_USE_WIND,
    CONF_WIND_K,
    DEFAULT_FOREST_K,
    DEFAULT_SC_RADIUS_KM,
    DEFAULT_SC_WEIGHT,
    DEFAULT_USE_SC,
    DEFAULT_USE_WIND,
    DEFAULT_WIND_K,
    DOMAIN,
    EXTERNAL_INTERVAL,
    KEEP_LAST_GOOD,
    LOCKER_MAX_AGE_MIN,
    UPDATE_INTERVAL,
)
from .model import (
    KIND_INPOST,
    KIND_SC,
    Estimate,
    Expected,
    Incoming,
    Params,
    Point,
    Wind,
    estimate,
    expected,
    incoming,
)

_LOGGER = logging.getLogger(__name__)

type AirV3ConfigEntry = ConfigEntry[AirV3Coordinator]


@dataclass
class AirData:
    """Everything the entities show."""

    lockers: dict[str, api.LockerReading | None]
    weather: dict[str, float | None]
    cams: dict[str, Any]
    sc_points: list[api.ScPoint]
    pm25: Estimate
    pm10: Estimate
    incoming: Incoming
    expected: Expected = field(default_factory=Expected)
    errors: dict[str, str] = field(default_factory=dict)


def parse_exclude(text: str | None) -> set[int]:
    """Sensor.Community ids from a comma/space separated string."""
    out = set()
    for part in (text or "").replace(",", " ").split():
        if part.strip().isdigit():
            out.add(int(part))
    return out


class AirV3Coordinator(DataUpdateCoordinator[AirData]):
    """Fetches lockers every 5 min and the slower sources every 10 min."""

    config_entry: AirV3ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: AirV3ConfigEntry) -> None:
        """Set up from the config entry."""
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=UPDATE_INTERVAL)
        self.session = async_get_clientsession(hass)
        d = entry.data
        self.lat: float = d[CONF_LATITUDE]
        self.lon: float = d[CONF_LONGITUDE]
        self.home_buildings: int = d[CONF_HOME_BUILDINGS]
        self.forest_sectors: list[float] = d[CONF_FOREST_SECTORS]
        self.lockers: list[dict[str, Any]] = d[CONF_LOCKERS]
        o = entry.options
        self.params = Params(
            forest_k=o.get(CONF_FOREST_K, DEFAULT_FOREST_K),
            use_wind=o.get(CONF_USE_WIND, DEFAULT_USE_WIND),
            wind_k=o.get(CONF_WIND_K, DEFAULT_WIND_K),
            sc_weight=o.get(CONF_SC_WEIGHT, DEFAULT_SC_WEIGHT),
        )
        self.use_sc: bool = o.get(CONF_USE_SC, DEFAULT_USE_SC)
        self.sc_radius: float = o.get(CONF_SC_RADIUS_KM, DEFAULT_SC_RADIUS_KM)
        self.sc_exclude = parse_exclude(o.get(CONF_SC_EXCLUDE))
        # last good values and when they were fetched
        self._lockers: dict[str, tuple[datetime, api.LockerReading]] = {}
        self._weather: tuple[datetime, dict[str, float | None]] | None = None
        self._cams: tuple[datetime, dict[str, Any]] | None = None
        self._sc: tuple[datetime, list[api.ScPoint]] | None = None
        self._external_at: datetime | None = None

    def _fresh[T](self, cached: tuple[datetime, T] | None, now: datetime) -> T | None:
        if cached and now - cached[0] <= KEEP_LAST_GOOD:
            return cached[1]
        return None

    async def _async_update_data(self) -> AirData:
        now = dt_util.utcnow()
        errors: dict[str, str] = {}

        codes = [lk["code"] for lk in self.lockers]
        results = await asyncio.gather(
            *(api.fetch_locker_reading(self.session, c) for c in codes), return_exceptions=True
        )
        for code, res in zip(codes, results, strict=True):
            if isinstance(res, api.LockerReading):
                self._lockers[code] = (now, res)
            elif isinstance(res, Exception):
                errors[code] = str(res)

        if self._external_at is None or now - self._external_at >= EXTERNAL_INTERVAL - UPDATE_INTERVAL / 5:
            self._external_at = now
            jobs = [
                api.fetch_weather(self.session, self.lat, self.lon),
                api.fetch_cams(self.session, self.lat, self.lon),
            ]
            if self.use_sc:
                jobs.append(api.fetch_sensor_community(self.session, self.lat, self.lon, self.sc_radius))
            ext = await asyncio.gather(*jobs, return_exceptions=True)
            for name, res in zip(("weather", "cams", "sensor_community"), ext, strict=False):
                if isinstance(res, Exception):
                    errors[name] = str(res)
                    _LOGGER.debug("%s failed: %s", name, res)
                elif name == "weather":
                    self._weather = (now, res)
                elif name == "cams":
                    self._cams = (now, res)
                else:
                    self._sc = (now, res)

        lockers = {}
        for code in codes:
            reading = self._fresh(self._lockers.get(code), now)
            age = reading.age_minutes(now) if reading else None
            lockers[code] = reading if reading and (age is None or age <= LOCKER_MAX_AGE_MIN) else None
        weather = self._fresh(self._weather, now) or {}
        cams = self._fresh(self._cams, now) or {}
        sc = [p for p in (self._fresh(self._sc, now) or []) if p.id not in self.sc_exclude] if self.use_sc else []

        if not any(lockers.values()) and not sc:
            raise UpdateFailed(f"No source answered: {errors}")

        wind = Wind(weather.get("wind_speed"), weather.get("wind_direction"))
        pm25_points = self._points(lockers, sc, "pm25")
        pm25 = estimate(pm25_points, self.home_buildings, self.forest_sectors, self.params, wind)
        pm10 = estimate(self._points(lockers, sc, "pm10"), self.home_buildings, self.forest_sectors, self.params, wind)
        return AirData(
            lockers=lockers,
            weather=weather,
            cams=cams,
            sc_points=sc,
            pm25=pm25,
            pm10=pm10,
            incoming=incoming(
                [p for p in pm25_points if p.kind == KIND_INPOST],
                pm25.regional,
                wind,
                weather.get("boundary_layer_height"),
            ),
            expected=expected(cams.get("pm25"), cams.get("forecast") or [], weather.get("boundary_layer_height")),
            errors=errors,
        )

    def _points(self, lockers: dict[str, api.LockerReading | None], sc: list[api.ScPoint], attr: str) -> list[Point]:
        pts = []
        for lk in self.lockers:
            reading = lockers.get(lk["code"])
            value = getattr(reading, attr) if reading else None
            if value is not None:
                pts.append(Point(lk["code"], KIND_INPOST, lk["distance_km"], lk["bearing"], value, lk["buildings"]))
        for p in sc:
            value = getattr(p, attr)
            if value is not None:
                pts.append(Point(f"SC{p.id}", KIND_SC, p.distance_km, p.bearing, value))
        return pts
