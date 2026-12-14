"""Constants for air-v3."""

from datetime import timedelta

DOMAIN = "air_v3"
ATTRIBUTION = "Data: InPost, Sensor.Community, Open-Meteo (CAMS Europe), © OpenStreetMap contributors"

# Config entry data (written by the site scan)
CONF_RADIUS_KM = "radius_km"
CONF_MAX_LOCKERS = "max_lockers"
CONF_LOCKERS = "lockers"
CONF_HOME_BUILDINGS = "home_buildings"
CONF_FOREST_SECTORS = "forest_sectors"
CONF_SCANNED_AT = "scanned_at"

# Options
CONF_FOREST_K = "forest_k"
CONF_USE_WIND = "use_wind"
CONF_WIND_K = "wind_k"
CONF_USE_SC = "use_sensor_community"
CONF_SC_WEIGHT = "sc_weight"
CONF_SC_RADIUS_KM = "sc_radius_km"
CONF_SC_EXCLUDE = "sc_exclude"

DEFAULT_RADIUS_KM = 8.0
DEFAULT_MAX_LOCKERS = 8
DEFAULT_FOREST_K = 0.3
DEFAULT_USE_WIND = False
DEFAULT_WIND_K = 0.4
DEFAULT_USE_SC = True
DEFAULT_SC_WEIGHT = 0.5
DEFAULT_SC_RADIUS_KM = 10.0

# Lockers average over ~75 min and refresh about every 5 min; the other sources change slower.
UPDATE_INTERVAL = timedelta(minutes=5)
EXTERNAL_INTERVAL = timedelta(minutes=10)
# A locker reading whose window ended longer ago than this is ignored (sensor offline).
LOCKER_MAX_AGE_MIN = 180
# Keep the last good value of a failing source this long.
KEEP_LAST_GOOD = timedelta(minutes=45)
# "Smog incoming" stays on this long after the condition clears.
INCOMING_HOLD = timedelta(minutes=30)
# "Smog expected" stays on this long after the condition clears (the forecast moves hour by hour).
EXPECTED_HOLD = timedelta(minutes=60)
