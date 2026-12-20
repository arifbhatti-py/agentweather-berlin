
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests
from dotenv import find_dotenv, load_dotenv


load_dotenv(find_dotenv())

API_KEY = os.getenv("OPENWEATHER_API_KEY")
if not API_KEY:
    raise ValueError("OPENWEATHER_API_KEY not found in .env")

LAT = 52.5244
LON = 13.4105

START_DATE = datetime(2021, 12, 1, tzinfo=timezone.utc)
END_DATE = datetime(2026, 12, 1, tzinfo=timezone.utc)

START_TIMESTAMP = int(START_DATE.timestamp())
END_TIMESTAMP = int(END_DATE.timestamp())

API_URL = "https://api.openweathermap.org/data/2.5/air_pollution/history"

# Conservative limit; confirm account quota before increasing.
DAILY_SCRIPT_LIMIT = 2000
MAX_RETRIES = 3

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)

RAW_FILE = RAW_DIR / "openweather_berlin_hourly_aqi.jsonl"
CSV_FILE = RAW_DIR / "openweather_berlin_hourly_aqi.csv"
CHECKPOINT_FILE = RAW_DIR / "openweather_aqi_checkpoint.json"


def load_checkpoint():
    if CHECKPOINT_FILE.exists():
        with open(CHECKPOINT_FILE, "r", encoding="utf-8") as f:
            return json.load(f)

    return {
        "next_timestamp": START_TIMESTAMP,
        "calls_today": 0,
        "quota_date": None,
        "complete": False,
    }


def save_checkpoint(checkpoint):
    with open(CHECKPOINT_FILE, "w", encoding="utf-8") as f:
        json.dump(checkpoint, f, indent=4)


def load_existing_timestamps():
    timestamps = set()

    if RAW_FILE.exists():
        with open(RAW_FILE, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    timestamps.add(json.loads(line)["dt"])

    return timestamps


def make_request(params):
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = requests.get(
                API_URL, params=params, timeout=60
            )
            response.raise_for_status()
            return response.json()

        except requests.exceptions.RequestException as error:
            print(f"Attempt {attempt} failed: {error}")
            if attempt == MAX_RETRIES:
                raise
            time.sleep(2 ** attempt)


def save_records(records, existing_timestamps):
    added = 0

    with open(RAW_FILE, "a", encoding="utf-8") as f:
        for record in records:
            dt = record.get("dt")

            if dt is None or dt in existing_timestamps:
                continue

            if not START_TIMESTAMP <= dt < END_TIMESTAMP:
                continue

            f.write(json.dumps(record) + "\n")
            existing_timestamps.add(dt)
            added += 1

    return added


def create_csv():
    records = []

    with open(RAW_FILE, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                records.append(json.loads(line))

    rows = []

    for record in records:
        components = record.get("components", {})
        rows.append({
            "dt": record["dt"],
            "datetime_utc": pd.to_datetime(
                record["dt"], unit="s", utc=True
            ),
            "aqi": record.get("main", {}).get("aqi"),
            **components,
        })

    df = pd.DataFrame(rows)
    df = df.sort_values("dt").drop_duplicates("dt")
    df.to_csv(CSV_FILE, index=False)

    print("\nCSV created:", CSV_FILE)
    print("Records:", len(df))
    print("First timestamp:", df["datetime_utc"].min())
    print("Last timestamp:", df["datetime_utc"].max())
    print("Missing AQI:", df["aqi"].isna().sum())


def main():
    checkpoint = load_checkpoint()

    if checkpoint["complete"]:
        print("AQI ingestion already complete.")
        return

    today = datetime.now(timezone.utc).date().isoformat()

    if checkpoint["quota_date"] != today:
        checkpoint["quota_date"] = today
        checkpoint["calls_today"] = 0

    existing = load_existing_timestamps()

    print("Existing AQI records:", len(existing))
    print("Starting timestamp:", checkpoint["next_timestamp"])

    while checkpoint["next_timestamp"] < END_TIMESTAMP:

        if checkpoint["calls_today"] >= DAILY_SCRIPT_LIMIT:
            print("Daily limit reached. Resume next UTC day.")
            save_checkpoint(checkpoint)
            return

        start = checkpoint["next_timestamp"]
        end = min(start + 24 * 3600, END_TIMESTAMP)

        result = make_request({
            "lat": LAT,
            "lon": LON,
            "start": start,
            "end": end,
            "appid": API_KEY,
        })

        records = result.get("list", [])

        added = save_records(records, existing)

        checkpoint["calls_today"] += 1

        # Advance by the requested window, not the last returned record.
        checkpoint["next_timestamp"] = end
        save_checkpoint(checkpoint)

        print(
            f"Requests today: {checkpoint['calls_today']}"
            f" | New records: {added}"
            f" | Total records: {len(existing)}"
        )

        time.sleep(0.2)

    checkpoint["complete"] = True
    save_checkpoint(checkpoint)

    create_csv()
    print("\nHistorical AQI ingestion completed.")


if __name__ == "__main__":
    main()
