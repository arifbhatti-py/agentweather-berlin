# Data Sources

## Project Location

Berlin, Germany

## Candidate Data Sources

| Source | Purpose | Status |
|---|---|---|
| DWD CDC | Historical weather observations | Under evaluation |
| OpenWeather | Current weather and hourly forecasts | Selected candidate |
| UBA Air Data API v4 | Historical air-quality observations | Selected candidate |
| AQICN | Live air-quality data | Usage terms under review |

## Candidate Monitoring Stations

### Weather

- Station: Berlin-Tempelhof
- DWD Station ID: 00433
- Hourly variable availability: To be verified

### Air Quality

- Station: Berlin Mitte
- Station ID: DEBE068
- Station type: Urban background
- Available hourly measurements include PM10, PM2.5,
  NO2, NO and NOx.

## Outstanding Questions

1. Verify hourly weather data availability at DWD station 00433.
2. Confirm the historical UVI data source.
3. Establish one consistent AQI definition.
4. Review AQICN data storage and redistribution restrictions.
5. Verify API access limits and subscription requirements.