# Air v3: PM2.5 at home, for Home Assistant

Estimates outdoor PM2.5 and PM10 **at your house** in Poland from the air sensors built into nearby
InPost parcel lockers, plus Sensor.Community, with corrections for how similar each locker's
neighbourhood is to yours and for the forest around you. One-click setup: the integration finds the
lockers and measures buildings and forest itself (OpenStreetMap). No API keys, no other integrations.

> 🇷🇺 Оценка PM2.5 у дома по датчикам почтоматов InPost и Sensor.Community: вес по расстоянию и по
> похожести застройки, поправка на лес. Почтоматы, здания и лес интеграция находит сама.
> 🇵🇱 Szacunek PM2.5 przy domu z czujników w paczkomatach InPost i Sensor.Community, z wagą zależną od
> odległości i podobieństwa zabudowy oraz poprawką na las. Integracja sama znajduje paczkomaty.

**Why:** the nearest official GIOŚ station is often 10+ km away, in a city. Parcel lockers are closer,
but they read high (≈1.5× GIOŚ in winter), and those in dense town centres catch chimney smoke your
suburban street does not. A plain average of the nearest lockers over-reports; this model corrects most of it.

## What it is for

Air v3 was not built as a number to look at. It was built for a real house with heat-recovery ventilation
(MVHR) and an indoor CO₂ / PM2.5 monitor, to answer everyday questions:

- **Airing:** is it a good moment to open the windows? Outside clean, CO₂ inside high → yes. Smog outside or
  on its way → better not, or air *now*, before it comes.
- **Ventilation and heat recovery:** turn the unit down (or to recirculation, if it has one) while smog
  is outside, and back up when the air clears, so the house filter does not have to work against the town's
  chimneys all evening.
- **Health:** a walk with the kids, a run, an open bedroom window at night, asthma or allergies. The Polish
  GIOŚ index (very good … very bad) and the CAMS 12-hour forecast tell you when to go out.
- **Checking the house:** with an indoor PM2.5 sensor you see how much dust the house keeps out. In our house
  indoor PM2.5 is about 0.3–0.4 × the outdoor value. A rising ratio means a filter, a leak or a source inside
  (cooking, candles).

> 🇷🇺 Зачем: проветривание (когда открыть окна), рекуператор/вентиляция (убавить при смоге, вернуть, когда
> чисто), здоровье (прогулки, сон с открытым окном), проверка дома (насколько фильтр держит пыль).
> 🇵🇱 Po co: wietrzenie (kiedy otworzyć okna), rekuperacja/wentylacja (ciszej przy smogu, normalnie gdy czysto),
> zdrowie (spacery, sen przy otwartym oknie), kontrola domu (ile pyłu zatrzymuje filtr).

Ready-made: the [smog notification blueprint](#smog-notification-blueprint) and the [recipes](#recipes) below.

### One real evening

<p align="center">
  <img src="https://raw.githubusercontent.com/hellopl/ha-air-v3/main/docs/screenshots/dashboard-now.png" width="45%" alt="Dashboard: outdoor and indoor PM2.5, CO₂, ventilation speed, airing advice and a 24-hour chart">
  <img src="https://raw.githubusercontent.com/hellopl/ha-air-v3/main/docs/screenshots/dashboard-why.png" width="45%" alt="Smog incoming alerts, mixing layer, wind, indoor CO₂ and ventilation speed over 24 hours">
</p>

13 December 2026, a suburban house near Warsaw. In the afternoon the mixing layer fell from 1,200 m to 40 m and
the wind dropped from 15 to 3 km/h: chimney smoke stayed near the ground and outdoor PM2.5 (blue) rose from 5 to
50 µg/m³. The official GIOŚ station in Warsaw (yellow) followed later and lower. Indoors (red) stayed at about
15 µg/m³: with the windows closed and filtered ventilation the house kept out 70 % of the dust (the noon peak
indoors is cooking). *Smog incoming* fired twice (orange bar); after the second one PM2.5 at home kept rising
for the next three hours. The advice card reads the inversion: air the house now if needed, then close the windows.

The dashboard uses built-in cards only: [`examples/dashboard.yaml`](examples/dashboard.yaml).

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
| `binary_sensor.air_v3_smog_incoming` | Smog is coming: ≥ 2 lockers within ±45° upwind read ≥ 1.5× the background and the worst is > 50. Attributes `mode` (see below), `station`, `bearing`, `pm2_5`, `eta_min`, `eta_from_min`/`eta_to_min`, `pm2_5_home`, `wind_speed`, `boundary_layer_height`. Stays on 30 min |
| `binary_sensor.air_v3_smog_expected` | Early warning, hours before the lockers rise: the CAMS model expects PM2.5 ≥ 50 within 12 h (at least 3× now) and the mixing layer is already below 500 m. Attributes `cams_now`, `peak`, `peak_time` (UTC), `hours_to_peak`, `boundary_layer_height`, `pm2_5_home`. Stays on 60 min. See below |
| `sensor.air_v3_wind_speed`, `_wind_direction`, `_wind_gusts` (disabled by default) | Open-Meteo wind at home |
| `sensor.air_v3_boundary_layer_height` | Mixing layer height; below ~300 m = inversion, smoke stays low |
| `sensor.air_v3_cams_pm2_5`, `_cams_pm2_5_max_12h` | CAMS Europe model (~10 km grid) now and its 12-hour maximum; `forecast_12h` attribute |
| `sensor.air_v3_sc_pm2_5` | Median of outdoor Sensor.Community sensors (diagnostic), `points` attribute |
| `sensor.air_v3_locker_<code>_pm2_5` | Each locker (diagnostic): PM2.5, with PM10, PM1, temperature, humidity, pressure, distance, bearing as attributes |

Lockers are polled every 5 minutes (each reading is a ~75-minute average), the other sources every 10.
A failing source keeps its last value for 45 minutes; a locker whose reading is older than 3 hours is ignored.

## Smog notification (blueprint)

[![Import the blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fhellopl%2Fha-air-v3%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fair_v3%2Fsmog_incoming.yaml)

`blueprints/automation/air_v3/smog_incoming.yaml` sends a phone notification in **English, Polish or Russian**.
The `mode` attribute of the smog sensor picks the wording:

- **front**: wind ≥ 2 m/s and mixing layer ≥ 150 m, a plume carried by the wind:
  *"🌫️ Smog coming from the south. MAR13M: 51; MAR12M: 34, here ≈18 µg/m³. Wind 2.4 m/s, expected in about
  30–60 min. Close the windows."* The arrival time is a range (0.75–1.5 × distance / wind): the wind is a model
  value for the area, not a measurement at your house.
- **buildup**: weak wind or a low mixing layer (an evening inversion). Smoke piles up everywhere at once,
  so there is no arrival time: *"🌫️ Air getting worse around here. Light wind, smoke stays near the ground:
  PM2.5 is rising at the parcel lockers (…), here ≈18 µg/m³ so far. Expect worse air within 1–3 h. Air the house
  now if needed, then close the windows."*

Optionally, 1–3 hours later it says *"It didn't reach us"* when PM2.5 at home did not rise by 30 % and 8 µg/m³.
Quiet hours (23:00–07:00 by default) and extra actions (e.g. a speaker) are inputs.

## Smog expected (early warning)

`binary_sensor.air_v3_smog_expected` turns on when two things meet: the CAMS model forecasts a big rise
(PM2.5 ≥ 50 within 12 hours and at least 3× the current model value), and the mixing layer is already below
500 m: the evening inversion that keeps the smoke of heating and traffic near the ground is forming. It uses no
local data, so it works wherever CAMS does, with or without parcel lockers.

On 13 December 2026 it would have fired at 15:30, 2.5 h before "smog incoming" (18:05) and about 2 h before
PM2.5 at home began to rise (6 → 57 µg/m³ by 01:30). Between 4 and 14 December CAMS forecast ≥ 50 twice;
both evenings did get worse. CAMS over-read the peak about 2.5× (149 vs 57), so take its number as a direction:
"the evening will be bad, air the house now", not as a value.

```yaml
automation:
  - alias: "Air: smog expected tonight"
    triggers:
      - trigger: state
        entity_id: binary_sensor.air_v3_smog_expected
        to: "on"
    conditions:
      - condition: time
        after: "07:00:00"
        before: "22:00:00"
      - condition: numeric_state
        entity_id: sensor.air_v3_pm2_5
        below: 50
    actions:
      - action: notify.mobile_app_your_phone  # your phone
        data:
          title: "Air getting worse in ~{{ state_attr('binary_sensor.air_v3_smog_expected', 'hours_to_peak') }} h"
          message: >-
            The mixing layer is down to {{ state_attr('binary_sensor.air_v3_smog_expected', 'boundary_layer_height') | int }} m
            and the CAMS model expects smog. Air the house now.
```

## Recipes

Entity ids marked "your …" in a comment are examples: put in your own CO₂ / PM2.5 monitor and ventilation unit.

**Good time to air the house**: outside clean, CO₂ inside high, no smog on its way.

```yaml
template:
  - binary_sensor:
      - name: "Good time to air the house"
        state: >-
          {% set outside = states('sensor.air_v3_pm2_5') | float(999) %}
          {% set co2 = states('sensor.living_room_co2') | float(0) %}  {# your CO₂ sensor #}
          {{ outside <= 25 and co2 >= 1000 and is_state('binary_sensor.air_v3_smog_incoming', 'off') }}
```

**Ventilation down while smog is outside, back when it clears.** Our own house keeps this manual,
because smog can last for days; if you automate it, keep a CO₂ limit.

```yaml
automation:
  - alias: "Ventilation: low while smog is outside"
    triggers:
      - trigger: numeric_state
        entity_id: sensor.air_v3_pm2_5
        above: 55
        for: "00:30:00"
    conditions:
      - condition: numeric_state
        entity_id: sensor.living_room_co2  # your CO₂ sensor
        below: 1200
    actions:
      - action: fan.set_percentage
        target:
          entity_id: fan.ventilation  # your MVHR unit
        data:
          percentage: 25
  - alias: "Ventilation: normal when the air is clean"
    triggers:
      - trigger: numeric_state
        entity_id: sensor.air_v3_pm2_5
        below: 25
        for: "01:00:00"
    actions:
      - action: fan.set_percentage
        target:
          entity_id: fan.ventilation
        data:
          percentage: 50
```

**How much dust the house keeps out** (needs an indoor PM2.5 sensor).

```yaml
template:
  - sensor:
      - name: "Indoor to outdoor PM2.5"
        unit_of_measurement: "%"
        state: >-
          {% set i = states('sensor.indoor_pm2_5') | float(none) %}  {# your indoor sensor #}
          {% set o = states('sensor.air_v3_pm2_5') | float(none) %}
          {{ (100 * i / o) | round(0) if i is not none and o is not none and o > 5 else none }}
```

**When to go out**: a dashboard card with the level now and the CAMS forecast. CAMS works on a ~10 km grid
and often reads high in an inversion: trust its trend more than its numbers.

```yaml
type: markdown
content: >-
  {% set f = state_attr('sensor.air_v3_cams_pm2_5', 'forecast_12h') or [] %}
  {% set v = f | map(attribute='pm2_5') | list %}
  Now **{{ states('sensor.air_v3_pm2_5') }} µg/m³**, {{ states('sensor.air_v3_pm2_5_level') | replace('_', ' ') }}.
  {% if v and v | max > 55 and v | max > 1.5 * v[0] %}
  The CAMS model expects worse air in about {{ v.index(v | max) }} h: go out earlier.
  {% elif v and v[0] > 55 and v | min < 0.5 * v[0] %}
  The CAMS model expects cleaner air in about {{ v.index(v | min) }} h.
  {% endif %}
```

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

## About

A small home experiment; things may change between versions.
Problems and ideas are welcome in [issues](https://github.com/hellopl/ha-air-v3/issues). MIT licence.
