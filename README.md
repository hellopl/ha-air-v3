# Air v3: PM2.5 at home, for Home Assistant

Estimates outdoor PM2.5 and PM10 **at your house** in Poland from the air sensors built into nearby
InPost parcel lockers, plus Sensor.Community, with corrections for how similar each locker's
neighbourhood is to yours and for the forest around you. One-click setup: the integration finds the
lockers and measures buildings and forest itself (OpenStreetMap). No API keys, no other integrations.

> 🇷🇺 Оценка PM2.5 у дома по датчикам почтоматов InPost и Sensor.Community: вес по расстоянию и по
> похожести застройки, поправка на лес. Почтоматы, здания и лес интеграция находит сама.
> 🇵🇱 Szacunek PM2.5 przy domu z czujników w paczkomatach InPost i Sensor.Community, z wagą zależną od
> odległości i podobieństwa zabudowy oraz poprawką na las. Integracja sama znajduje paczkomaty.

**Status: experiment.** The model has run in one house since December 2026; the integration is new and has
a handful of testers. Expect changes. Problems and ideas: [issues](https://github.com/hellopl/ha-air-v3/issues).

**Why:** the nearest official GIOŚ station is often 10+ km away, in a city. Parcel lockers are closer,
but they read high (≈1.5× GIOŚ in winter), and those in dense town centres catch chimney smoke your
suburban street does not. A plain average of the nearest lockers over-reports; this model corrects most of it.

## Install

1. Add this repository as a custom repository, type *Integration*: `https://github.com/hellopl/ha-air-v3`
   - Home Assistant 2026.12+: **Marketplace** in the sidebar → ⋮ → *Custom repositories*;
   - older versions with HACS: **HACS** → ⋮ → *Custom repositories*.

   Open **Air v3** in the list → *Download*, then restart Home Assistant. New versions then appear as updates.
   (Or copy `custom_components/air_v3` into your config folder by hand.)
2. Settings → Devices & services → Add integration → **Air v3**.
3. Confirm the location (your Home by default) and the search radius. The scan takes from seconds to a few
   minutes: the OpenStreetMap Overpass service is free and sometimes busy.
4. Untick lockers you know are broken, done.

Settings → the integration → ⋮ → **Reconfigure** scans again (new lockers appear over time).
**Configure** tunes the model.

## Entities

Entity ids are fixed English names; display names follow your language (English, Polish, Russian).

| Entity | Meaning |
|---|---|
| `sensor.air_v3_pm2_5` | PM2.5 estimate at home, µg/m³. Attributes: `regional` (before forest), `forest_factor`, `sources_used`/`sources_total`, `dropped` outliers, `level`, `wind` |
| `sensor.air_v3_pm10` | Same model for PM10 |
| `sensor.air_v3_pm2_5_level` | Polish GIOŚ index for PM2.5: very good … very bad |
| `binary_sensor.air_v3_smog_incoming` | Smog is coming: ≥ 2 lockers within ±45° upwind read ≥ 1.5× the background and the worst is > 50. Attributes `station`, `pm2_5`, `eta_min`. Stays on 30 min |
| `sensor.air_v3_wind_speed`, `_wind_direction`, `_wind_gusts` (disabled by default) | Open-Meteo wind at home |
| `sensor.air_v3_boundary_layer_height` | Mixing layer height; below ~300 m = inversion, smoke stays low |
| `sensor.air_v3_cams_pm2_5`, `_cams_pm2_5_max_12h` | CAMS Europe model (~10 km grid) now and its 12-hour maximum; `forecast_12h` attribute |
| `sensor.air_v3_sc_pm2_5` | Median of outdoor Sensor.Community sensors (diagnostic), `points` attribute |
| `sensor.air_v3_locker_<code>_pm2_5` | Each locker (diagnostic): PM2.5, with PM10, PM1, temperature, humidity, pressure, distance, bearing as attributes |

Lockers are polled every 5 minutes (each reading is a ~75-minute average), the other sources every 10.
A failing source keeps its last value for 45 minutes; a locker whose reading is older than 3 hours is ignored.

## The model

```
weight_i     = 1/d_i² × similarity_i                       (InPost lockers)
               0.5/d_i²                                     (Sensor.Community points, noisier)
similarity_i = min(B_i, B_home) / max(B_i, B_home)          B = buildings within 1 km (OpenStreetMap)
outliers     : values outside [median/5; median×3] are dropped
regional     = Σ w·x / Σ w
home         = regional × (1 − 0.3 × f)                     f = forest share 0.5–4 km around home
```

Optional, **experimental** wind term (Configure → *Wind term*): upwind sources weigh more,
`× (1 + 0.4·cos(bearing − wind_from))` at ≥ 3 m/s, and `f` becomes the forest share in the sector the wind
comes from. Off by default: it did not improve the result in validation and needs a windy smog episode to prove itself.

## Validation

One week of hourly data (December 2026, a suburban house, damp winter weather, no strong smog episode).
Reference: an indoor IKEA ALPSTUGA in the living room. Indoor air follows outdoor air through the ventilation,
so the outdoor series that best explains the indoor one is closest to the truth at the house; the scale does not
matter. Cooking hours were excluded and daily trends removed.

| Outdoor series | Correlation with indoor PM2.5 (detrended) | Mean, µg/m³ |
|---|---|---|
| Lockers, 1/d² × building similarity | **0.80** | 21 |
| air-v3 with wind term | 0.78 | 16 |
| Nearest GIOŚ station (~12 km) | 0.76 | 15 |
| Plain 1/d² average of 7 lockers | 0.75 | 24 |
| CAMS model | 0.70 | 20 |
| Sensor.Community median | 0.62 | 13 |

Building similarity helps; the forest factor puts the level next to GIOŚ; the wind term did not help in weak
winds. An alert at "> 50 for 30 min" on a plain locker average fired 3 false alarms in a week; on air-v3, none.

## Data sources

All free and keyless: [InPost points API](https://api-pl-points.easypack24.net/v1/points) (air sensors of
parcel lockers), [Sensor.Community](https://sensor.community), [Open-Meteo](https://open-meteo.com) weather and
CAMS Europe air quality, [OpenStreetMap](https://www.openstreetmap.org/copyright) via the Overpass API (once, at setup).
Not affiliated with InPost.

## Development

```
pip install -r requirements_test.txt
pytest -q && ruff check custom_components tests
```

MIT licence.
