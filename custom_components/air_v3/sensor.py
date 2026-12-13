"""Sensors of air-v3."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    DEGREE,
    EntityCategory,
    UnitOfLength,
    UnitOfSpeed,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import AirData, AirV3ConfigEntry
from .entity import AirV3Entity
from .geo import direction_name
from .model import GIOS_LEVELS, GIOS_PM10_BOUNDS, Estimate, gios_level

# Same value as UnitOfDensity.MICROGRAMS_PER_CUBIC_METER. A literal keeps HA 2025.6 working and avoids
# CONCENTRATION_MICROGRAMS_PER_CUBIC_METER, which is deprecated and removed in HA 2027.8.
PM = "µg/m³"
# Added to Home Assistant in 2025; fall back on older versions.
WIND_DIRECTION = getattr(SensorDeviceClass, "WIND_DIRECTION", None)
MEASUREMENT_ANGLE = getattr(SensorStateClass, "MEASUREMENT_ANGLE", None)


def _estimate_attrs(e: Estimate) -> dict[str, Any]:
    return {
        "regional": e.regional,
        "forest_factor": e.factor,
        "forest_share": e.forest,
        "sources_used": len(e.used),
        "sources_total": e.total,
        "sensor_community_used": e.sc_used,
        "dropped": e.dropped,
        "upwind": e.upwind,
        "wind_term": e.wind_used,
    }


@dataclass(frozen=True, kw_only=True)
class AirV3SensorDescription(SensorEntityDescription):
    """Sensor with value and attribute getters."""

    value_fn: Callable[[AirData], Any]
    attrs_fn: Callable[[AirData], dict[str, Any] | None] = lambda _: None


SENSORS: tuple[AirV3SensorDescription, ...] = (
    AirV3SensorDescription(
        key="pm2_5",
        translation_key="pm25",
        device_class=SensorDeviceClass.PM25,
        native_unit_of_measurement=PM,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda d: d.pm25.value,
        attrs_fn=lambda d: {
            **_estimate_attrs(d.pm25),
            "level": gios_level(d.pm25.value),
            "wind": f"{direction_name(d.weather['wind_direction'])} {d.weather['wind_speed']:.1f} m/s"
            if d.weather.get("wind_speed") is not None and d.weather.get("wind_direction") is not None
            else None,
        },
    ),
    AirV3SensorDescription(
        key="pm10",
        translation_key="pm10",
        device_class=SensorDeviceClass.PM10,
        native_unit_of_measurement=PM,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda d: d.pm10.value,
        attrs_fn=lambda d: {**_estimate_attrs(d.pm10), "level": gios_level(d.pm10.value, GIOS_PM10_BOUNDS)},
    ),
    AirV3SensorDescription(
        key="pm2_5_level",
        translation_key="pm25_level",
        device_class=SensorDeviceClass.ENUM,
        options=list(GIOS_LEVELS),
        value_fn=lambda d: gios_level(d.pm25.value),
    ),
    AirV3SensorDescription(
        key="wind_speed",
        translation_key="wind_speed",
        device_class=SensorDeviceClass.WIND_SPEED,
        native_unit_of_measurement=UnitOfSpeed.METERS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda d: d.weather.get("wind_speed"),
    ),
    AirV3SensorDescription(
        key="wind_gusts",
        translation_key="wind_gusts",
        device_class=SensorDeviceClass.WIND_SPEED,
        native_unit_of_measurement=UnitOfSpeed.METERS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        entity_registry_enabled_default=False,
        value_fn=lambda d: d.weather.get("wind_gusts"),
    ),
    AirV3SensorDescription(
        key="wind_direction",
        translation_key="wind_direction",
        device_class=WIND_DIRECTION,
        native_unit_of_measurement=DEGREE,
        state_class=MEASUREMENT_ANGLE,
        suggested_display_precision=0,
        value_fn=lambda d: d.weather.get("wind_direction"),
    ),
    AirV3SensorDescription(
        key="boundary_layer_height",
        translation_key="boundary_layer_height",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.METERS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda d: d.weather.get("boundary_layer_height"),
    ),
    AirV3SensorDescription(
        key="cams_pm2_5",
        translation_key="cams_pm25",
        device_class=SensorDeviceClass.PM25,
        native_unit_of_measurement=PM,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda d: d.cams.get("pm25"),
        attrs_fn=lambda d: {"forecast_12h": [{"time": t, "pm2_5": v} for t, v in d.cams.get("forecast", [])]},
    ),
    AirV3SensorDescription(
        key="cams_pm2_5_max_12h",
        translation_key="cams_pm25_max_12h",
        device_class=SensorDeviceClass.PM25,
        native_unit_of_measurement=PM,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda d: d.cams.get("max_12h"),
    ),
    AirV3SensorDescription(
        key="sc_pm2_5",
        translation_key="sc_pm25",
        device_class=SensorDeviceClass.PM25,
        native_unit_of_measurement=PM,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: _median([p.pm25 for p in d.sc_points if p.pm25 is not None]),
        attrs_fn=lambda d: {
            "points": [
                {"id": p.id, "type": p.sensor_type, "km": p.distance_km, "bearing": p.bearing, "pm2_5": p.pm25}
                for p in d.sc_points
            ]
        },
    ),
)


def _median(v: list[float]) -> float | None:
    if not v:
        return None
    v = sorted(v)
    n = len(v)
    return round(v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2, 1)


async def async_setup_entry(
    hass: HomeAssistant, entry: AirV3ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add sensors."""
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [AirV3Sensor(coordinator, d) for d in SENSORS]
    entities += [LockerSensor(coordinator, lk) for lk in coordinator.lockers]
    async_add_entities(entities)


class AirV3Sensor(AirV3Entity, SensorEntity):
    """A model or source sensor."""

    entity_description: AirV3SensorDescription

    @property
    def native_value(self) -> Any:
        """Current value."""
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Details."""
        return self.entity_description.attrs_fn(self.coordinator.data)


class LockerSensor(AirV3Entity, SensorEntity):
    """PM2.5 of one parcel locker, with its other readings as attributes."""

    _attr_translation_key = "locker_pm25"
    _attr_device_class = SensorDeviceClass.PM25
    _attr_native_unit_of_measurement = PM
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 0
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: Any, locker: dict[str, Any]) -> None:
        """Init for one locker."""
        self._locker = locker
        code = locker["code"]
        super().__init__(
            coordinator,
            SensorEntityDescription(key=f"locker_{code.lower()}_pm2_5"),
        )
        self._attr_translation_placeholders = {"code": code}

    @property
    def _reading(self) -> Any:
        return self.coordinator.data.lockers.get(self._locker["code"])

    @property
    def available(self) -> bool:
        """Unavailable when the locker sensor is offline."""
        return super().available and self._reading is not None and self._reading.pm25 is not None

    @property
    def native_value(self) -> float | None:
        """PM2.5, rounded: the API gives 15 decimals, which only bloats the database."""
        return round(self._reading.pm25, 1) if self._reading and self._reading.pm25 is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Locker constants and other readings."""
        r = self._reading
        lk = self._locker
        return {
            "distance_km": lk["distance_km"],
            "bearing": lk["bearing"],
            "direction": direction_name(lk["bearing"]),
            "buildings_1km": lk["buildings"],
            "description": lk.get("description"),
            "pm10": _r1(r.pm10) if r else None,
            "pm1": _r1(r.pm1) if r else None,
            "temperature": _r1(r.temperature) if r else None,
            "humidity": _r1(r.humidity) if r else None,
            "pressure": _r1(r.pressure) if r else None,
            "measured_until": r.till.isoformat() if r and r.till else None,
        }


def _r1(v: float | None) -> float | None:
    return round(v, 1) if v is not None else None
