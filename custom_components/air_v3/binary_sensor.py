"""'Smog incoming' binary sensor."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity, BinarySensorEntityDescription
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import INCOMING_HOLD
from .coordinator import AirV3ConfigEntry, AirV3Coordinator
from .entity import AirV3Entity
from .model import Incoming, eta_range


async def async_setup_entry(
    hass: HomeAssistant, entry: AirV3ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the binary sensor."""
    async_add_entities([SmogIncoming(entry.runtime_data)])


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
