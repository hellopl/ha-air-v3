"""Fixtures."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest

from custom_components.air_v3 import api
from custom_components.air_v3.scan import ScannedLocker, SiteScan

HOME = (52.0, 21.0)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Load custom_components/ in every test."""
    return


def make_scan() -> SiteScan:
    """A scan with three lockers around a made-up home."""
    return SiteScan(
        latitude=HOME[0],
        longitude=HOME[1],
        home_buildings=500,
        forest_sectors=[0.4, 0.1, 0.4, 0.2, 0.6, 0.8, 0.9, 0.7],
        lockers=[
            ScannedLocker("AAA01M", 52.03, 21.02, 3.6, 47, 1400, "near a shop"),
            ScannedLocker("BBB02M", 51.97, 20.98, 3.9, 204, 2800, ""),
            ScannedLocker("CCC03APP", 52.04, 21.0, 4.9, 0, 600, ""),
        ],
    )


def reading(pm25: float, pm10: float | None = None) -> api.LockerReading:
    """A fresh locker reading."""
    return api.LockerReading(
        pm25=pm25,
        pm10=pm10 if pm10 is not None else pm25 * 1.2,
        pm1=pm25 * 0.6,
        temperature=1.0,
        humidity=95.0,
        pressure=1013.0,
        till=datetime.now(UTC),
    )


@pytest.fixture
def mock_sources():
    """Patch all live sources with fixed values."""
    values = {"AAA01M": 30.0, "BBB02M": 20.0, "CCC03APP": 10.0}

    async def locker(_session, code):
        return reading(values[code])

    with (
        patch("custom_components.air_v3.api.fetch_locker_reading", side_effect=locker),
        patch(
            "custom_components.air_v3.api.fetch_weather",
            AsyncMock(
                return_value={
                    "wind_speed": 4.0,
                    "wind_direction": 270.0,
                    "wind_gusts": 8.0,
                    "boundary_layer_height": 250.0,
                }
            ),
        ),
        patch(
            "custom_components.air_v3.api.fetch_cams",
            AsyncMock(return_value={"pm25": 12.0, "forecast": [("2026-12-12T12:00", 12.0)], "max_12h": 18.0}),
        ),
        patch(
            "custom_components.air_v3.api.fetch_sensor_community",
            AsyncMock(
                return_value=[
                    api.ScPoint(1, "SDS011", 2.0, 90, 15.0, 20.0),
                    api.ScPoint(2, "SDS011", 3.0, 180, 400.0, 500.0),
                    api.ScPoint(3, "PMS7003", 4.0, 0, 18.0, None),
                ]
            ),
        ),
    ):
        yield values
