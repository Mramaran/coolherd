# Weather files

Source: Open-Meteo Historical Weather API (https://archive-api.open-meteo.com/v1/archive), ERA5 / ERA5-Land reanalysis.
This is gridded model output, not station data, and it describes outdoor air, not shed air. The grid cell
coordinates returned by the API differ slightly from the requested point (see the first lines of each file).

Licence: CC BY 4.0. Attribution: weather data by Open-Meteo, https://open-meteo.com/

Fetched on 8 December 2026 with `host.twin.weather.fetch` (hourly = temperature_2m, relative_humidity_2m,
shortwave_radiation, wind_speed_10m; wind_speed_unit=ms; timezone=Asia/Kolkata; format=csv). Each file holds
8 days (192 hourly rows) so that 7 full days can be simulated. Times are local (IST, UTC+5:30).

| File | Place | Requested coordinates | Dates fetched | Role |
|---|---|---|---|---|
| raichur_2022-05-01.csv | Raichur, Karnataka | 16.2012 N, 77.3245 E | 2022-05-01 to 2022-05-08 | hot-dry main week |
| chennai_2022-05-01.csv | Chennai, Tamil Nadu | 13.08 N, 80.27 E | 2022-05-01 to 2022-05-08 | hot-humid main week |
| raichur_2022-02-01.csv | Raichur, Karnataka | 16.2012 N, 77.3245 E | 2022-02-01 to 2022-02-08 | hot-dry shoulder week |
| chennai_2022-01-01.csv | Chennai, Tamil Nadu | 13.08 N, 80.27 E | 2022-01-01 to 2022-01-08 | hot-humid shoulder week |

These weeks were fixed on 4 December 2026, before any controller was run on them.

## Season files (fixed 8 December 2026, before any season run)

One district town per major dairy state plus the two existing sites (Raichur, Chennai), each fetched for the
2022 hot season: 1 March to 30 June 2022 is simulated, and the files run to 2022-07-01 so the last day is
covered. 2952 hourly rows per file. The new towns' coordinates come from the Open-Meteo geocoding API
(https://geocoding-api.open-meteo.com/v1/search), filtered by state; none were typed by hand. Raichur and
Chennai reuse the coordinates above. Fetched with `python -m host.sil.season fetch`.

| File | Place | State | Requested coordinates | Coordinates from | Grid cell returned | Dates fetched |
|---|---|---|---|---|---|---|
| bikaner_2022-03-01_season.csv | Bikaner | Rajasthan | 28.01762 N, 73.31495 E | geocoded (Open-Meteo) | 28.01406 N, 73.34086 E | 2022-03-01 to 2022-07-01 |
| ludhiana_2022-03-01_season.csv | Ludhiana | Punjab | 30.91204 N, 75.85379 E | geocoded (Open-Meteo) | 30.896309 N, 75.83432 E | 2022-03-01 to 2022-07-01 |
| karnal_2022-03-01_season.csv | Karnal | Haryana | 29.69197 N, 76.98448 E | geocoded (Open-Meteo) | 29.70123 N, 76.94896 E | 2022-03-01 to 2022-07-01 |
| anand_2022-03-01_season.csv | Anand | Gujarat | 22.55251 N, 72.9552 E | geocoded (Open-Meteo) | 22.530754 N, 72.91494 E | 2022-03-01 to 2022-07-01 |
| mathura_2022-03-01_season.csv | Mathura | Uttar Pradesh | 27.5035 N, 77.67215 E | geocoded (Open-Meteo) | 27.521967 N, 77.70437 E | 2022-03-01 to 2022-07-01 |
| bhopal_2022-03-01_season.csv | Bhopal | Madhya Pradesh | 23.25469 N, 77.40289 E | geocoded (Open-Meteo) | 23.233742 N, 77.35849 E | 2022-03-01 to 2022-07-01 |
| nagpur_2022-03-01_season.csv | Nagpur | Maharashtra | 21.14631 N, 79.08491 E | geocoded (Open-Meteo) | 21.124779 N, 79.11585 E | 2022-03-01 to 2022-07-01 |
| guntur_2022-03-01_season.csv | Guntur | Andhra Pradesh | 16.29974 N, 80.45729 E | geocoded (Open-Meteo) | 16.274164 N, 80.42735 E | 2022-03-01 to 2022-07-01 |
| raichur_2022-03-01_season.csv | Raichur | Karnataka | 16.2012 N, 77.3245 E | existing | 16.203865 N, 77.36243 E | 2022-03-01 to 2022-07-01 |
| chennai_2022-03-01_season.csv | Chennai | Tamil Nadu | 13.08 N, 80.27 E | existing | 13.110721 N, 80.2459 E | 2022-03-01 to 2022-07-01 |
