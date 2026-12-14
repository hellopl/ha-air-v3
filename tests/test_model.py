"""Model and geometry, no Home Assistant needed."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from custom_components.air_v3.geo import (
    bearing_deg,
    direction_name,
    distance_km,
    forest_sectors,
    sector_value,
)
from custom_components.air_v3.model import (
    KIND_INPOST,
    KIND_SC,
    Params,
    Point,
    Wind,
    estimate,
    eta_range,
    expected,
    gios_level,
    incoming,
)

SECTORS = [0.31, 0.07, 0.37, 0.18, 0.58, 0.79, 0.86, 0.68]


def locker(name, d, b, x, bld=500):
    return Point(name, KIND_INPOST, d, b, x, bld)


def test_geo_basics():
    assert distance_km(52, 21, 52, 21) == 0
    assert distance_km(52, 21, 53, 21) == pytest.approx(111.2, rel=0.01)
    assert bearing_deg(52, 21, 53, 21) == pytest.approx(0, abs=0.01)
    assert bearing_deg(52, 21, 52, 22) == pytest.approx(90, abs=0.5)
    assert direction_name(350) == "N" and direction_name(100) == "E" and direction_name(225) == "SW"
    assert sector_value(SECTORS, 0) == SECTORS[0]
    assert sector_value(SECTORS, 22.5) == pytest.approx((SECTORS[0] + SECTORS[1]) / 2)
    assert sector_value(SECTORS, 350) == pytest.approx(SECTORS[7] * 2 / 9 + SECTORS[0] * 7 / 9)


def test_forest_sectors_half_plane():
    # A huge "forest" covering everything east of home: E sector full, W sector empty.
    ring = [(51, 21.0001), (53, 21.0001), (53, 23), (51, 23)]
    s = forest_sectors([ring], 52, 21)
    assert s[2] == 1.0 and s[6] == 0.0
    assert 0.3 < s[0] < 0.7  # N sector is split by the boundary


def test_estimate_equal_sites_is_inverse_square_mean():
    pts = [locker("A", 2, 0, 10), locker("B", 4, 180, 40)]
    e = estimate(pts, 500, [0] * 8, Params(forest_k=0.3))
    # weights 1/4 and 1/16 → (10/4 + 40/16) / (1/4 + 1/16) = 16
    assert e.regional == 16.0 and e.value == 16.0 and e.factor == 1.0


def test_building_similarity_and_forest():
    pts = [locker("A", 2, 0, 10, bld=500), locker("B", 2, 180, 40, bld=5000)]
    e = estimate(pts, 500, [0.5] * 8, Params(forest_k=0.3))
    # B weighs 0.1 of A → (10 + 4) / 1.1
    assert e.regional == pytest.approx(12.7, abs=0.05)
    assert e.factor == 0.85 and e.value == pytest.approx(12.7 * 0.85, abs=0.1)


def test_outliers_dropped():
    pts = [locker("A", 2, 0, 20), locker("B", 3, 90, 25), locker("C", 3, 180, 22), locker("D", 3, 270, 300)]
    e = estimate(pts, 500, [0] * 8, Params())
    assert e.dropped == ["D"] and e.total == 4 and len(e.used) == 3


def test_sensor_community_weight():
    pts = [locker("A", 2, 0, 10), Point("SC1", KIND_SC, 2, 0, 40)]
    e = estimate(pts, 500, [0] * 8, Params(sc_weight=0.5))
    assert e.regional == 20.0 and e.sc_used == 1


def test_wind_term_only_when_enabled():
    pts = [locker("UP", 3, 270, 40), locker("DOWN", 3, 90, 10)]
    wind = Wind(5.0, 270.0)
    off = estimate(pts, 500, [0] * 8, Params(use_wind=False), wind)
    on = estimate(pts, 500, [0] * 8, Params(use_wind=True, wind_k=0.4), wind)
    assert off.regional == 25.0 and not off.wind_used
    assert on.regional == pytest.approx((40 * 1.4 + 10 * 0.6) / 2, abs=0.05) and on.wind_used
    assert on.upwind == ["UP 40"]


def test_no_points():
    assert estimate([], 500, SECTORS, Params()).value is None


def test_incoming_needs_two_upwind_lockers():
    wind = Wind(3.0, 270.0)  # from the west
    one = [locker("W1", 3, 265, 80), locker("E", 3, 90, 90)]
    assert not incoming(one, 30, wind).on
    two = [locker("W1", 3, 265, 80), locker("W2", 5, 290, 50)]
    res = incoming(two, 30, wind)
    assert res.on and res.station == "W1" and res.station2 == "W2"
    assert res.eta_min == round(3000 / 3 / 60)
    # worst must be above 50
    assert not incoming([locker("W1", 3, 265, 48), locker("W2", 5, 290, 46)], 30, wind).on
    # calm wind → never
    assert not incoming(two, 30, Wind(0.8, 270)).on


def test_incoming_mode():
    two = [locker("W1", 3, 265, 80), locker("W2", 5, 290, 50)]
    front = incoming(two, 30, Wind(3.0, 270), blh=400)
    assert front.on and front.mode == "front" and front.bearing == 265
    assert front.wind_speed == 3.0 and front.boundary_layer_height == 400
    # unknown mixing layer does not block a front
    assert incoming(two, 30, Wind(3.0, 270)).mode == "front"
    # weak wind or a low mixing layer → smoke piles up everywhere
    assert incoming(two, 30, Wind(1.2, 270), blh=400).mode == "buildup"
    assert incoming(two, 30, Wind(3.0, 270), blh=100).mode == "buildup"
    assert incoming(two, 30, Wind(1.2, 270), blh=100).on


def test_eta_range():
    assert eta_range(None) is None
    assert eta_range(37) == (30, 60)
    assert eta_range(73) == (60, 105)
    assert eta_range(5) == (15, 30)


def test_gios_level():
    assert gios_level(None) is None
    assert gios_level(13) == "very_good" and gios_level(13.1) == "good"
    assert gios_level(60) == "sufficient" and gios_level(500) == "very_bad"


def test_expected_evening_of_13_december():
    # 13 Dec 2026 15:30 Warsaw: CAMS 7.3 now, 149 forecast for 20:00 UTC, mixing layer 435 m.
    fc = [
        ("2026-12-13T14:00", 7.3),
        ("2026-12-13T17:00", 51.9),
        ("2026-12-13T20:00", 148.9),
        ("2026-12-13T21:00", None),
    ]
    e = expected(7.3, fc, 435.0)
    assert e.on and e.peak == 148.9
    assert e.peak_time == datetime(2026, 12, 13, 20, tzinfo=UTC)
    # mixing layer still high (afternoon): not yet
    assert not expected(7.3, fc, 660.0).on
    # unknown mixing layer or current value: no alert
    assert not expected(7.3, fc, None).on and not expected(None, fc, 300.0).on


def test_expected_needs_a_big_rise():
    fc = [("2026-12-13T14:00", 30.0), ("2026-12-13T20:00", 60.0)]
    assert not expected(30.0, fc, 200.0).on  # only 2× the current value
    assert not expected(5.0, [("2026-12-13T20:00", 40.0)], 200.0).on  # peak below 50
    assert expected(0.0, [("2026-12-13T20:00", 55.0)], 200.0).on  # a zero now does not divide by zero
    e = expected(5.0, [], 200.0)
    assert not e.on and e.peak is None and e.peak_time is None
