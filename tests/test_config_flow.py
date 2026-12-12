"""Config and options flow."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.air_v3.api import AirApiError
from custom_components.air_v3.const import CONF_LOCKERS, DOMAIN

from .conftest import make_scan


async def _start(hass: HomeAssistant):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"latitude": 52.0, "longitude": 21.0, "radius_km": 8, "max_lockers": 8}
    )
    return await advance(hass, result)


async def advance(hass: HomeAssistant, result):
    """Wait for the scan to finish, if it is still running."""
    if result["type"] is FlowResultType.SHOW_PROGRESS:
        await hass.async_block_till_done()
        result = await hass.config_entries.flow.async_configure(result["flow_id"])
    return result


async def test_full_flow(hass: HomeAssistant, mock_sources) -> None:
    with patch("custom_components.air_v3.config_flow.async_scan_site", AsyncMock(return_value=make_scan())):
        result = await _start(hass)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "lockers"
    assert result["description_placeholders"]["count"] == "3"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_LOCKERS: ["AAA01M", "BBB02M"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert [lk["code"] for lk in result["data"][CONF_LOCKERS]] == ["AAA01M", "BBB02M"]
    assert result["data"]["home_buildings"] == 500
    await hass.async_block_till_done()
    assert hass.states.get("sensor.air_v3_pm2_5") is not None


async def test_scan_failed(hass: HomeAssistant) -> None:
    with patch("custom_components.air_v3.config_flow.async_scan_site", AsyncMock(side_effect=AirApiError("busy"))):
        result = await _start(hass)
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "scan_failed"


async def test_no_lockers(hass: HomeAssistant) -> None:
    scan = make_scan()
    scan.lockers = []
    with patch("custom_components.air_v3.config_flow.async_scan_site", AsyncMock(return_value=scan)):
        result = await _start(hass)
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "no_lockers"


async def test_slow_scan_shows_progress(hass: HomeAssistant, mock_sources) -> None:
    import asyncio  # noqa: PLC0415

    async def slow(*_args):
        await asyncio.sleep(0.05)
        return make_scan()

    with patch("custom_components.air_v3.config_flow.async_scan_site", side_effect=slow):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"latitude": 52.0, "longitude": 21.0, "radius_km": 8, "max_lockers": 8}
        )
        assert result["type"] is FlowResultType.SHOW_PROGRESS
        await asyncio.sleep(0.1)
        await hass.async_block_till_done()
        result = await hass.config_entries.flow.async_configure(result["flow_id"])
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "lockers"
