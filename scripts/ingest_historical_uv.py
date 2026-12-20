
from pathlib import Path

import pandas as pd
import requests

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"

OUTPUT_FILE = RAW_DIR / "openmeteo_berlin_hourly_uv.csv"

API_URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"

PARAMS = {
    "latitude": 52.52,
    "longitude": 13.405,
    "start_date": "2021-12-01",
    "end_date": "2026-11-30",
    "hourly": "uv_index",
    "timezone": "UTC",
}

def main():
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    print("Requesting historical UV Index data from Open-Meteo...")

    response = requests.get(API_URL, params=PARAMS, timeout=180)
    response.raise_for_status()

    data = response.json()

    if "hourly" not in data:
        raise ValueError(f"Hourly data missing: {data}")

    df = pd.DataFrame({
        "datetime_utc": data["hourly"]["time"],
        "uv_index": data["hourly"]["uv_index"],
    })

    df["datetime_utc"] = pd.to_datetime(
        df["datetime_utc"], utc=True
    )

    df = df.sort_values("datetime_utc").reset_index(drop=True)

    if df["datetime_utc"].duplicated().any():
        raise ValueError("Duplicate timestamps found.")

    df.to_csv(OUTPUT_FILE, index=False)

    print("\nUV data download completed.")
    print("Records:", len(df))
    print("First timestamp:", df["datetime_utc"].min())
    print("Last timestamp:", df["datetime_utc"].max())
    print("Missing UV values:", df["uv_index"].isna().sum())
    print("Unique UV values:", df["uv_index"].nunique())
    print("Saved to:", OUTPUT_FILE)


if __name__ == "__main__":
    main()
