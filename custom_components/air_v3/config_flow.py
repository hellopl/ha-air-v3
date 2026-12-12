"""Config flow: location → site scan (lockers, buildings, forest) → pick lockers."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_LATITUDE, CONF_LONGITUDE
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)
import voluptuous as vol

from .api import AirApiError
from .const import (
    CONF_FOREST_K,
    CONF_FOREST_SECTORS,
    CONF_HOME_BUILDINGS,
    CONF_LOCKERS,
    CONF_MAX_LOCKERS,
    CONF_RADIUS_KM,
    CONF_SC_EXCLUDE,
    CONF_SC_RADIUS_KM,
    CONF_SC_WEIGHT,
    CONF_SCANNED_AT,
    CONF_USE_SC,
    CONF_USE_WIND,
    CONF_WIND_K,
    DEFAULT_FOREST_K,
    DEFAULT_MAX_LOCKERS,
    DEFAULT_RADIUS_KM,
    DEFAULT_SC_RADIUS_KM,
    DEFAULT_SC_WEIGHT,
    DEFAULT_USE_SC,
    DEFAULT_USE_WIND,
    DEFAULT_WIND_K,
    DOMAIN,
)
from .scan import SiteScan, async_scan_site

_LOGGER = logging.getLogger(__name__)


def _num(lo: float, hi: float, step: float, unit: str | None = None) -> NumberSelector:
    cfg = NumberSelectorConfig(min=lo, max=hi, step=step, mode=NumberSelectorMode.BOX)
    if unit:
        cfg["unit_of_measurement"] = unit
    return NumberSelector(cfg)


class AirV3ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up air-v3."""

    VERSION = 1

    def __init__(self) -> None:
        """Init the flow."""
        self._input: dict[str, Any] = {}
        self._scan_task: asyncio.Task[SiteScan] | None = None
        self._scan: SiteScan | None = None
        self._error = ""

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: Any) -> AirV3OptionsFlow:
        """Options: model tuning."""
        return AirV3OptionsFlow()

    def _location_schema(self, defaults: dict[str, Any]) -> vol.Schema:
        return vol.Schema(
            {
                vol.Required(CONF_LATITUDE, default=defaults[CONF_LATITUDE]): vol.Coerce(float),
                vol.Required(CONF_LONGITUDE, default=defaults[CONF_LONGITUDE]): vol.Coerce(float),
                vol.Required(CONF_RADIUS_KM, default=defaults[CONF_RADIUS_KM]): _num(3, 20, 0.5, "km"),
                vol.Required(CONF_MAX_LOCKERS, default=defaults[CONF_MAX_LOCKERS]): _num(1, 15, 1),
            }
        )

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Where is home and how far to look."""
        errors = {}
        if user_input is not None:
            lat, lon = user_input[CONF_LATITUDE], user_input[CONF_LONGITUDE]
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                errors["base"] = "bad_location"
            else:
                await self.async_set_unique_id(f"{lat:.3f},{lon:.3f}")
                self._abort_if_unique_id_configured()
                self._input = user_input
                return await self.async_step_scan()
        defaults = {
            CONF_LATITUDE: round(self.hass.config.latitude, 5),
            CONF_LONGITUDE: round(self.hass.config.longitude, 5),
            CONF_RADIUS_KM: DEFAULT_RADIUS_KM,
            CONF_MAX_LOCKERS: DEFAULT_MAX_LOCKERS,
        }
        return self.async_show_form(step_id="user", data_schema=self._location_schema(defaults), errors=errors)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Scan again (new lockers appear over time) or move home."""
        entry = self._get_reconfigure_entry()
        if user_input is not None:
            self._input = user_input
            return await self.async_step_scan()
        defaults = {
            k: entry.data.get(k, d)
            for k, d in (
                (CONF_LATITUDE, self.hass.config.latitude),
                (CONF_LONGITUDE, self.hass.config.longitude),
                (CONF_RADIUS_KM, DEFAULT_RADIUS_KM),
                (CONF_MAX_LOCKERS, DEFAULT_MAX_LOCKERS),
            )
        }
        return self.async_show_form(step_id="reconfigure", data_schema=self._location_schema(defaults))

    async def async_step_scan(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Find lockers and measure buildings and forest (OpenStreetMap). Can take a few minutes."""
        if self._scan_task is None:
            self._scan_task = self.hass.async_create_task(
                async_scan_site(
                    async_get_clientsession(self.hass),
                    self.hass.async_add_executor_job,
                    self._input[CONF_LATITUDE],
                    self._input[CONF_LONGITUDE],
                    float(self._input[CONF_RADIUS_KM]),
                    int(self._input[CONF_MAX_LOCKERS]),
                ),
                "air_v3 site scan",
            )
        if not self._scan_task.done():
            return self.async_show_progress(step_id="scan", progress_action="scan", progress_task=self._scan_task)
        try:
            self._scan = self._scan_task.result()
        except AirApiError as err:
            self._error = str(err)
            return self.async_show_progress_done(next_step_id="scan_failed")
        except Exception as err:  # noqa: BLE001
            _LOGGER.exception("Site scan failed")
            self._error = repr(err)
            return self.async_show_progress_done(next_step_id="scan_failed")
        finally:
            self._scan_task = None
        if not self._scan.lockers:
            return self.async_show_progress_done(next_step_id="no_lockers")
        return self.async_show_progress_done(next_step_id="lockers")

    async def async_step_scan_failed(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Scan failed: usually Overpass is busy. Try again later."""
        return self.async_abort(reason="scan_failed", description_placeholders={"error": self._error[:300]})

    async def async_step_no_lockers(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """No lockers with air sensors nearby."""
        return self.async_abort(
            reason="no_lockers", description_placeholders={"radius": str(self._input[CONF_RADIUS_KM])}
        )

    async def async_step_lockers(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Pick which of the found lockers to use."""
        assert self._scan is not None
        scan = self._scan
        # The flow manager passes the previous step's input along when the scan finishes at once.
        if user_input is not None and CONF_LOCKERS in user_input:
            chosen = set(user_input[CONF_LOCKERS])
            if not chosen:
                return self._lockers_form(scan, {"base": "no_lockers_selected"})
            data = {
                CONF_LATITUDE: scan.latitude,
                CONF_LONGITUDE: scan.longitude,
                CONF_RADIUS_KM: float(self._input[CONF_RADIUS_KM]),
                CONF_MAX_LOCKERS: int(self._input[CONF_MAX_LOCKERS]),
                CONF_HOME_BUILDINGS: scan.home_buildings,
                CONF_FOREST_SECTORS: scan.forest_sectors,
                CONF_SCANNED_AT: scan.scanned_at,
                CONF_LOCKERS: [vars(lk) for lk in scan.lockers if lk.code in chosen],
            }
            if self.source == "reconfigure":
                return self.async_update_reload_and_abort(self._get_reconfigure_entry(), data=data)
            return self.async_create_entry(title="Air v3", data=data)
        return self._lockers_form(scan, {})

    def _lockers_form(self, scan: SiteScan, errors: dict[str, str]) -> ConfigFlowResult:
        options = [SelectOptionDict(value=lk.code, label=lk.label()) for lk in scan.lockers]
        schema = vol.Schema(
            {
                vol.Required(CONF_LOCKERS, default=[lk.code for lk in scan.lockers]): SelectSelector(
                    SelectSelectorConfig(options=options, multiple=True, mode=SelectSelectorMode.LIST)
                )
            }
        )
        dirs = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
        forest = ", ".join(f"{d} {round(v * 100)}%" for d, v in zip(dirs, scan.forest_sectors, strict=True))
        return self.async_show_form(
            step_id="lockers",
            data_schema=schema,
            errors=errors,
            description_placeholders={
                "count": str(len(scan.lockers)),
                "home_buildings": str(scan.home_buildings),
                "forest": forest,
            },
        )


class AirV3OptionsFlow(OptionsFlow):
    """Model tuning."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Edit options."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        o = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(CONF_FOREST_K, default=o.get(CONF_FOREST_K, DEFAULT_FOREST_K)): _num(0, 1, 0.05),
                vol.Required(CONF_USE_WIND, default=o.get(CONF_USE_WIND, DEFAULT_USE_WIND)): BooleanSelector(),
                vol.Required(CONF_WIND_K, default=o.get(CONF_WIND_K, DEFAULT_WIND_K)): _num(0, 1.5, 0.05),
                vol.Required(CONF_USE_SC, default=o.get(CONF_USE_SC, DEFAULT_USE_SC)): BooleanSelector(),
                vol.Required(CONF_SC_WEIGHT, default=o.get(CONF_SC_WEIGHT, DEFAULT_SC_WEIGHT)): _num(0, 1, 0.05),
                vol.Required(CONF_SC_RADIUS_KM, default=o.get(CONF_SC_RADIUS_KM, DEFAULT_SC_RADIUS_KM)): _num(
                    2, 25, 1, "km"
                ),
                vol.Optional(CONF_SC_EXCLUDE, default=o.get(CONF_SC_EXCLUDE, "")): TextSelector(),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
