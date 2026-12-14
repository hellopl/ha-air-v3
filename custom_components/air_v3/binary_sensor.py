"""'Smog incoming' and 'smog expected' binary sensors."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity, BinarySensorEntityDescription
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import EXPECTED_HOLD, INCOMING_HOLD
from .coordinator import AirV3ConfigEntry, AirV3Coordinator
from .entity import AirV3Entity
from .model import Expected, Incoming, eta_range


async def async_setup_entry(
    hass: HomeAssistant, entry: AirV3ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the binary sensors."""
    async_add_entities([SmogIncoming(entry.runtime_data), SmogExpected(entry.runtime_data)])


class SmogIncoming(AirV3Entity, BinarySensorEntity):
    """On when at least two lockers upwind read ≥ 1.5× the background and the worst is above 50.

    Stays on for 30 minutes after the condition clears, so a flapping reading does not re-alert.
    """

    def __init__(self, coordinator: AirV3Coordinator) -> None:
        """Init."""
        super().__init__(
            coordinator,
            BinarySensorEntityDescription(key="smog_incoming", translation_key="smog_incoming"),
        )
        self._last: Incoming | None = None
        self._last_on: datetime | None = None
        self._update_state()

    def _update_state(self) -> None:
        data = self.coordinator.data
        now = dt_util.utcnow()
        if data and data.incoming.on:
            self._last, self._last_on = data.incoming, now
        held = self._last_on is not None and now - self._last_on < INCOMING_HOLD
        self._attr_is_on = held
        cur = self._last if held else (data.incoming if data else None)
        rng = eta_range(cur.eta_min) if cur else None
        self._attr_extra_state_attributes: dict[str, Any] = {
            "mode": cur.mode if cur else None,
            "station": cur.station if cur else None,
            "bearing": cur.bearing if cur else None,
            "pm2_5": cur.pm25 if cur else None,
            "eta_min": cur.eta_min if cur else None,
            "eta_from_min": rng[0] if rng else None,
            "eta_to_min": rng[1] if rng else None,
            "station_2": cur.station2 if cur else None,
            "pm2_5_2": cur.pm25_2 if cur else None,
            "pm2_5_home": data.pm25.value if data else None,
            "wind": data.incoming.wind if data else None,
            "wind_speed": cur.wind_speed if cur else None,
            "boundary_layer_height": cur.boundary_layer_height if cur else None,
            "last_seen": self._last_on.isoformat() if held and self._last_on else None,
        }

    @callback
    def _handle_coordinator_update(self) -> None:
        self._update_state()
        super()._handle_coordinator_update()


class SmogExpected(AirV3Entity, BinarySensorEntity):
    """On when the CAMS model forecasts PM2.5 ≥ 50 within 12 h (≥ 3× now) and the mixing layer is below 500 m.

    An early warning hours before the lockers rise; stays on for 60 minutes after the condition clears.
    """

    def __init__(self, coordinator: AirV3Coordinator) -> None:
        """Init."""
        super().__init__(
            coordinator,
            BinarySensorEntityDescription(key="smog_expected", translation_key="smog_expected"),
        )
        self._last: Expected | None = None
        self._last_on: datetime | None = None
        self._update_state()

    def _update_state(self) -> None:
        data = self.coordinator.data
        now = dt_util.utcnow()
        if data and data.expected.on:
            self._last, self._last_on = data.expected, now
        held = self._last_on is not None and now - self._last_on < EXPECTED_HOLD
        self._attr_is_on = held
        cur = self._last if held else (data.expected if data else None)
        peak_time = cur.peak_time if cur else None
        self._attr_extra_state_attributes: dict[str, Any] = {
            "cams_now": cur.cams_now if cur else None,
            "peak": cur.peak if cur else None,
            "peak_time": peak_time.isoformat() if peak_time else None,
            "hours_to_peak": max(0, round((peak_time - now).total_seconds() / 3600)) if peak_time else None,
            "boundary_layer_height": cur.boundary_layer_height if cur else None,
            "pm2_5_home": data.pm25.value if data else None,
            "last_seen": self._last_on.isoformat() if held and self._last_on else None,
        }

    @callback
    def _handle_coordinator_update(self) -> None:
        self._update_state()
        super()._handle_coordinator_update()
