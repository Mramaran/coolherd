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
