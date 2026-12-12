"""Base entity of air-v3."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import ATTRIBUTION, DOMAIN
from .coordinator import AirV3Coordinator


class AirV3Entity(CoordinatorEntity[AirV3Coordinator]):
    """Entity of one air-v3 config entry, with a stable English entity_id: <domain>.air_v3_<key>."""

    _attr_has_entity_name = True
    _attr_attribution = ATTRIBUTION

    def __init__(self, coordinator: AirV3Coordinator, description: EntityDescription) -> None:
        """Init."""
        super().__init__(coordinator)
        self.entity_description = description
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{description.key}"
        # Names are translated; entity_ids stay English and predictable for dashboards and automations.
        platform = type(self).__module__.rsplit(".", 1)[-1]
        self.entity_id = f"{platform}.air_v3_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="Air v3",
            manufacturer="air-v3",
            model="PM2.5 at home (InPost + Sensor.Community)",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url="https://github.com/hellopl/ha-air-v3",
        )
