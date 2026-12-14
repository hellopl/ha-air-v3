"""Setup, entities, options and reconfigure."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.air_v3.const import DOMAIN

from .conftest import make_scan
from .test_config_flow import advance


def _entry(**options) -> MockConfigEntry:
    scan = make_scan()
    data = {
        "latitude": scan.latitude,
        "longitude": scan.longitude,
        "radius_km": 8.0,
        "max_lockers": 8,
        "home_buildings": scan.home_buildings,
        "forest_sectors": scan.forest_sectors,
        "scanned_at": scan.scanned_at,
        "lockers": [vars(lk) for lk in scan.lockers],
    }
    return MockConfigEntry(domain=DOMAIN, data=data, options=options, unique_id="52.000,21.000", title="Air v3")


async def test_setup_and_entities(hass: HomeAssistant, mock_sources) -> None:
    entry = _entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    pm = hass.states.get("sensor.air_v3_pm2_5")
    assert pm is not None and float(pm.state) > 0
    # SC point 2 (400) is an outlier and must be dropped
    assert pm.attributes["dropped"] == ["SC2"]
    assert pm.attributes["sources_used"] == 5
    assert hass.states.get("sensor.air_v3_pm2_5_level").state in ("very_good", "good")
    assert float(hass.states.get("sensor.air_v3_wind_speed").state) > 0
    assert hass.states.get("sensor.air_v3_cams_pm2_5_max_12h").state == "18.0"
    assert hass.states.get("sensor.air_v3_locker_aaa01m_pm2_5").state == "30.0"
    incoming = hass.states.get("binary_sensor.air_v3_smog_incoming")
    assert incoming.state == "off"
    assert abs(incoming.attributes["pm2_5_home"] - float(pm.state)) < 0.11
    assert "mode" in incoming.attributes and "eta_to_min" in incoming.attributes
    assert hass.states.get("sensor.air_v3_pm10") is not None
    smog_expected = hass.states.get("binary_sensor.air_v3_smog_expected")
    assert smog_expected.state == "off" and smog_expected.attributes["peak"] == 12.0
    assert smog_expected.attributes["boundary_layer_height"] == 250.0

    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_sc_exclude_and_off(hass: HomeAssistant, mock_sources) -> None:
    entry = _entry(sc_exclude="2, 3")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    pm = hass.states.get("sensor.air_v3_pm2_5")
    assert pm.attributes["sensor_community_used"] == 1 and pm.attributes["dropped"] == []


async def test_options_flow(hass: HomeAssistant, mock_sources) -> None:
    entry = _entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "forest_k": 0,
            "use_wind": True,
            "wind_k": 0.4,
            "use_sensor_community": False,
            "sc_weight": 0.5,
            "sc_radius_km": 10,
            "sc_exclude": "",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    pm = hass.states.get("sensor.air_v3_pm2_5")
    assert pm.attributes["forest_factor"] == 1.0 and pm.attributes["wind_term"] is True
    assert pm.attributes["sensor_community_used"] == 0


async def test_reconfigure(hass: HomeAssistant, mock_sources) -> None:
    entry = _entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    scan = make_scan()
    scan.home_buildings = 700
    with patch("custom_components.air_v3.config_flow.async_scan_site", AsyncMock(return_value=scan)):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"latitude": 52.0, "longitude": 21.0, "radius_km": 8, "max_lockers": 8}
        )
        result = await advance(hass, result)
    assert result["step_id"] == "lockers"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"lockers": ["AAA01M"]})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.data["home_buildings"] == 700 and len(entry.data["lockers"]) == 1
