"""Diagnostics: configuration (location redacted), source errors and the last model result."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_LATITUDE, CONF_LONGITUDE
from homeassistant.core import HomeAssistant

from .coordinator import AirV3ConfigEntry

TO_REDACT = {CONF_LATITUDE, CONF_LONGITUDE, "latitude", "longitude"}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: AirV3ConfigEntry) -> dict[str, Any]:
    """Return diagnostics."""
    data = entry.runtime_data.data
    return {
        "data": async_redact_data(dict(entry.data), TO_REDACT),
        "options": dict(entry.options),
        "errors": data.errors if data else None,
        "pm2_5": asdict(data.pm25) if data else None,
        "pm10": asdict(data.pm10) if data else None,
        "incoming": asdict(data.incoming) if data else None,
        "lockers_online": sorted(k for k, v in data.lockers.items() if v) if data else None,
        "sensor_community_points": len(data.sc_points) if data else None,
    }
