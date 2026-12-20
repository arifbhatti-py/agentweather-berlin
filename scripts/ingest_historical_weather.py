import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

import pandas as pd
import requests
from dotenv import find_dotenv, load_dotenv


# --------------------------------------------------
# Configuration
# --------------------------------------------------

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

API_URL = "https://api.openweathermap.org/data/4.0/onecall/timeline/1h"

DAILY_SCRIPT_LIMIT = 1200
MAX_RETRIES = 3

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"

RAW_DIR.mkdir(parents=True, exist_ok=True)

RAW_FILE = RAW_DIR / "openweather_berlin_hourly.jsonl"
CSV_FILE = RAW_DIR / "openweather_berlin_hourly.csv"
CHECKPOINT_FILE = RAW_DIR / "openweather_checkpoint.json"


# --------------------------------------------------
# Checkpoint handling
# --------------------------------------------------

def load_checkpoint():
    if CHECKPOINT_FILE.exists():
        with open(CHECKPOINT_FILE, "r", encoding="utf-8") as file:
            return json.load(file)

    return {
        "next_url": None,
        "last_dt": None,
        "calls_today": 0,
        "quota_date": None,
        "complete": False,
    }


def save_checkpoint(checkpoint):
    with open(CHECKPOINT_FILE, "w", encoding="utf-8") as file:
        json.dump(checkpoint, file, indent=4)


def prepare_url_for_storage(url):
    """Remove the API key before saving a pagination URL."""
    parts = urlsplit(url)

    query = [
        (key, value)
        for key, value in parse_qsl(parts.query)
        if key.lower() != "appid"
    ]

    return urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment)
    )


def restore_api_key(url):
    """Attach the API key when resuming a saved pagination URL."""
    parts = urlsplit(url)

    query = [
        (key, value)
        for key, value in parse_qsl(parts.query)
        if key.lower() != "appid"
    ]

    query.append(("appid", API_KEY))

    return urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment)
    )


# --------------------------------------------------
# Existing records
# --------------------------------------------------

def load_existing_timestamps():
    timestamps = set()

    if RAW_FILE.exists():
        with open(RAW_FILE, "r", encoding="utf-8") as file:
            for line in file:
                if line.strip():
                    record = json.loads(line)
                    timestamps.add(record["dt"])

    return timestamps


# --------------------------------------------------
# API request
# --------------------------------------------------

def make_request(url, params=None):
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = requests.get(
                url,
                params=params,
                timeout=60,
            )

            response.raise_for_status()
            return response.json()

        except requests.exceptions.RequestException as error:
            print(f"Request attempt {attempt} failed: {error}")

            if attempt == MAX_RETRIES:
                raise

            time.sleep(2 ** attempt)


# --------------------------------------------------
# Save raw records
# --------------------------------------------------

def save_records(records, existing_timestamps):
    new_records = []

    with open(RAW_FILE, "a", encoding="utf-8") as file:
        for record in records:
            timestamp = record.get("dt")

            if timestamp is None:
                continue

            if not START_TIMESTAMP <= timestamp < END_TIMESTAMP:
                continue

            if timestamp in existing_timestamps:
                continue

            file.write(json.dumps(record) + "\n")

            existing_timestamps.add(timestamp)
            new_records.append(record)

    return len(new_records)


# --------------------------------------------------
# Main ingestion
# --------------------------------------------------

def main():

    checkpoint = load_checkpoint()

    if checkpoint["complete"]:
        print("Historical ingestion is already complete.")
        return

    today = datetime.now(timezone.utc).date().isoformat()

    if checkpoint["quota_date"] != today:
        checkpoint["quota_date"] = today
        checkpoint["calls_today"] = 0

    existing_timestamps = load_existing_timestamps()

    print("Starting OpenWeather historical ingestion")
    print("Start:", START_DATE)
    print("End:", END_DATE)
    print("Existing records:", len(existing_timestamps))
    print("Today's script requests:", checkpoint["calls_today"])

    if checkpoint["calls_today"] >= DAILY_SCRIPT_LIMIT:
        print("Daily script limit reached. Resume on the next UTC day.")
        return

    if checkpoint["next_url"]:
        current_url = restore_api_key(checkpoint["next_url"])
        params = None
    else:
        current_url = API_URL
        params = {
            "lat": LAT,
            "lon": LON,
            "start": START_TIMESTAMP,
            "units": "metric",
            "appid": API_KEY,
        }

    while True:

        if checkpoint["calls_today"] >= DAILY_SCRIPT_LIMIT:
            print("\nDaily request limit reached.")
            print("Progress saved. Run this script again on the next UTC day.")
            break

        checkpoint["calls_today"] += 1

        result = make_request(current_url, params=params)

        # Subsequent requests use the pagination URL.
        params = None

        records = result.get("data", [])

        added = save_records(records, existing_timestamps)

        if records:
            checkpoint["last_dt"] = max(
                record["dt"] for record in records
            )

        next_url = result.get("next")

        if next_url:
            checkpoint["next_url"] = prepare_url_for_storage(next_url)
        else:
            checkpoint["next_url"] = None

        save_checkpoint(checkpoint)

        print(
            f"Requests today: {checkpoint['calls_today']}"
            f" | New records: {added}"
            f" | Total records: {len(existing_timestamps)}"
        )

        if any(record.get("dt", 0) >= END_TIMESTAMP for record in records):
            checkpoint["complete"] = True
            checkpoint["next_url"] = None
            save_checkpoint(checkpoint)
            break

        if not next_url:
            raise RuntimeError(
                "API pagination ended before the requested date range was complete."
            )

        current_url = restore_api_key(next_url)

    if checkpoint["complete"]:
        print("\nHistorical download completed.")
        create_csv()


# --------------------------------------------------
# Convert raw JSONL into CSV
# --------------------------------------------------

def create_csv():

    records = []

    with open(RAW_FILE, "r", encoding="utf-8") as file:
        for line in file:
            if line.strip():
                records.append(json.loads(line))

    df = pd.DataFrame(records)

    df["datetime_utc"] = pd.to_datetime(df["dt"], unit="s", utc=True)

    df["rain_1h_mm"] = df["rain"].apply(
        lambda value: value.get("1h") if isinstance(value, dict) else None
    ) if "rain" in df.columns else None

    df["snow_1h_mm"] = df["snow"].apply(
        lambda value: value.get("1h") if isinstance(value, dict) else None
    ) if "snow" in df.columns else None

    if "weather" in df.columns:
        df["weather_main"] = df["weather"].apply(
            lambda value: value[0].get("main")
            if isinstance(value, list) and value else None
        )

        df["weather_description"] = df["weather"].apply(
            lambda value: value[0].get("description")
            if isinstance(value, list) and value else None
        )

    df = df.sort_values("dt").drop_duplicates(subset="dt")

    df.to_csv(CSV_FILE, index=False)

    print("\nCSV created:", CSV_FILE)
    print("Total hourly records:", len(df))
    print("First timestamp:", df["datetime_utc"].min())
    print("Last timestamp:", df["datetime_utc"].max())
    print("Rainfall records:", df["rain_1h_mm"].notna().sum())
    print("Missing rainfall values:", df["rain_1h_mm"].isna().sum())


if __name__ == "__main__":
    main()