"""
Step 1: fetch weather, marine and tide data for one spot and print it.

Run it with:  python3 fetch_spot.py

This script only *gets* data. It doesn't score it or save it yet;
those are later steps.
"""

from datetime import date, timedelta

import requests

# ---------------------------------------------------------------------------
# The spot we're checking. Change these to try a different place.
# ---------------------------------------------------------------------------

SPOT_NAME = "Hanauma Bay, Oahu"
LATITUDE = 21.2690
LONGITUDE = -157.6938

# NOAA tide predictions come from fixed tide stations, not from any
# latitude/longitude, so we pick the station closest to the spot.
# Find station IDs at https://tidesandcurrents.noaa.gov/map/
NOAA_STATION_ID = "1612340"  # Honolulu

# The spot's time zone, so "now" and the times users type in mean local
# time at the beach, not whatever zone your computer happens to be in.
# Names come from the standard list, e.g. "America/Los_Angeles".
SPOT_TIMEZONE = "Pacific/Honolulu"

# If an API doesn't answer within this many seconds, give up instead of
# hanging forever.
TIMEOUT_SECONDS = 20


def fetch_weather():
    """Get current weather plus hourly rain for the past 3 days."""
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": LATITUDE,
        "longitude": LONGITUDE,
        # "current" asks for a single snapshot of right now.
        "current": "temperature_2m,wind_speed_10m,wind_direction_10m,"
                   "wind_gusts_10m,cloud_cover,precipitation",
        # Rain that already fell matters for clarity: runoff carries dirt into
        # the water. So we also ask for hourly rain, going 3 days back.
        "hourly": "precipitation",
        "past_days": 3,
        "forecast_days": 1,
        "wind_speed_unit": "mph",
        "temperature_unit": "fahrenheit",
        "precipitation_unit": "inch",
        # "auto" means: report times in the spot's local time zone.
        "timezone": "auto",
    }
    response = requests.get(url, params=params, timeout=TIMEOUT_SECONDS)
    # raise_for_status() turns an HTTP error (like 400 or 500) into a Python
    # exception, so we notice right away instead of printing bad data.
    response.raise_for_status()
    # The API answers in JSON; .json() turns it into Python dicts and lists.
    return response.json()


def fetch_marine():
    """Get current wave, swell and sea temperature conditions."""
    url = "https://marine-api.open-meteo.com/v1/marine"
    params = {
        "latitude": LATITUDE,
        "longitude": LONGITUDE,
        "current": "wave_height,wave_period,wave_direction,"
                   "swell_wave_height,swell_wave_period,"
                   "sea_surface_temperature",
        "length_unit": "imperial",  # wave heights in feet
        "temperature_unit": "fahrenheit",
        "timezone": "auto",
    }
    response = requests.get(url, params=params, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.json()


def fetch_tides():
    """Get predicted high and low tides for today and tomorrow."""
    url = "https://api.tidesandcurrents.noaa.gov/api/prod/datagetter"
    today = date.today()
    tomorrow = today + timedelta(days=1)
    params = {
        "product": "predictions",
        "station": NOAA_STATION_ID,
        # NOAA wants dates written as YYYYMMDD, e.g. 20261221.
        "begin_date": today.strftime("%Y%m%d"),
        "end_date": tomorrow.strftime("%Y%m%d"),
        # MLLW ("mean lower low water") is the usual zero point for tide
        # heights, the same one printed tide tables use.
        "datum": "MLLW",
        # "hilo" means only the high and low tides, not every 6 minutes.
        "interval": "hilo",
        "units": "english",
        # Local time at the station, adjusted for daylight saving.
        "time_zone": "lst_ldt",
        "format": "json",
        # NOAA asks callers to say which app is using the API.
        "application": "visibility_app",
    }
    response = requests.get(url, params=params, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    data = response.json()
    # NOAA reports some problems (like a bad station ID) inside the JSON
    # with a normal 200 status, so raise_for_status() won't catch them.
    if "error" in data:
        raise RuntimeError(f"NOAA error: {data['error']['message']}")
    return data


def print_weather(weather):
    current = weather["current"]
    units = weather["current_units"]
    print("WEATHER (Open-Meteo)")
    print(f"  Time:          {current['time']}")
    print(f"  Air temp:      {current['temperature_2m']} {units['temperature_2m']}")
    print(f"  Wind:          {current['wind_speed_10m']} {units['wind_speed_10m']}"
          f" from {current['wind_direction_10m']}°"
          f" (gusts {current['wind_gusts_10m']})")
    print(f"  Cloud cover:   {current['cloud_cover']} {units['cloud_cover']}")
    print(f"  Rain now:      {current['precipitation']} {units['precipitation']}")

    # The hourly list covers the past 3 days plus all of today, including
    # hours that haven't happened yet. The times are text like
    # "2026-12-21T08:00", so comparing them as strings works: we keep only
    # the hours at or before the current time.
    hourly = weather["hourly"]
    past_rain = [
        amount
        for time, amount in zip(hourly["time"], hourly["precipitation"])
        if time <= current["time"] and amount is not None
    ]
    print(f"  Rain, last ~72h: {sum(past_rain):.2f} inch")


def print_marine(marine):
    current = marine["current"]
    units = marine["current_units"]
    print("MARINE (Open-Meteo)")
    print(f"  Time:          {current['time']}")
    print(f"  Waves:         {current['wave_height']} {units['wave_height']}"
          f" every {current['wave_period']} s"
          f" from {current['wave_direction']}°")
    print(f"  Swell:         {current['swell_wave_height']} {units['swell_wave_height']}"
          f" every {current['swell_wave_period']} s")
    print(f"  Sea temp:      {current['sea_surface_temperature']}"
          f" {units['sea_surface_temperature']}")


def print_tides(tides):
    print(f"TIDES (NOAA station {NOAA_STATION_ID})")
    # Each prediction looks like {"t": "2026-12-21 05:42", "v": "1.83", "type": "H"}
    # t = time, v = height in feet (as text), type = H (high) or L (low).
    for prediction in tides["predictions"]:
        kind = "High" if prediction["type"] == "H" else "Low "
        print(f"  {kind}  {prediction['t']}  {float(prediction['v']):5.2f} ft")


def main():
    print(f"Conditions for {SPOT_NAME} ({LATITUDE}, {LONGITUDE})\n")
    print_weather(fetch_weather())
    print()
    print_marine(fetch_marine())
    print()
    print_tides(fetch_tides())


# This line means "only run main() when this file is run directly",
# not when another file imports it. Later steps will import the fetch
# functions from here, so this matters.
if __name__ == "__main__":
    main()
