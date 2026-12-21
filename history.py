"""
Fetch hour-by-hour conditions for a stretch of days, for one spot.

Every function takes a `spot`: one of the dicts in spots.py.

fetch_spot.py asks the APIs "what's it like right now?". A rating can be
about any time in the last few months, so here we ask "what was it like,
hour by hour, from 3 days before that day through the end of it?". That's
the data we save with each rating, and what the score is worked out from.

All times in and out of this file are the spot's local time, with no time
zone attached (Python calls these "naive" datetimes). Keeping one zone
everywhere means times from different APIs can be compared directly.
"""

import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

from fetch_spot import TIMEOUT_SECONDS
from spots import conditions_spot

# How many days of conditions before the rated day to fetch and save.
DAYS_BEFORE = 3

# Open-Meteo's free forecast API only keeps about 3 months of past data.
MAX_DAYS_AGO = 90

WEATHER_VARIABLES = [
    "temperature_2m",
    "precipitation",
    "cloud_cover",
    "wind_speed_10m",
    "wind_direction_10m",
    "wind_gusts_10m",
]

MARINE_VARIABLES = [
    "wave_height",
    "wave_period",
    "wave_direction",
    "swell_wave_height",
    "swell_wave_period",
    "sea_surface_temperature",
]


def spot_now(spot):
    """The current time at the spot, rounded down to the minute.

    Uses the spot's time zone, so "now" means now at the beach, not
    wherever the computer running this happens to be.
    """
    now = datetime.now(ZoneInfo(spot["timezone"]))
    # Drop the time zone label so it compares cleanly with API times,
    # which are already in local time but carry no label.
    return now.replace(tzinfo=None, second=0, microsecond=0)


def get_open_meteo(url, params):
    """Call an Open-Meteo API and return its JSON answer.

    When Open-Meteo rejects a request (for example, a date too far back),
    it sends {"error": true, "reason": "..."}. We show that reason, because
    a bare "400 Bad Request" doesn't tell you what went wrong.
    If it says we're sending too much (status 429), we wait and retry.
    """
    # Status 429 means "too many requests, slow down". It's temporary, so
    # wait a little and try again (2 seconds, then 4) before giving up.
    for wait_seconds in (2, 4, None):
        response = requests.get(url, params=params, timeout=TIMEOUT_SECONDS)
        if response.status_code != 429 or wait_seconds is None:
            break
        time.sleep(wait_seconds)
    data = response.json()
    if response.status_code != 200:
        raise RuntimeError(f"Open-Meteo error: {data.get('reason', data)}")
    return data


def fetch_weather_range(spot, start, end):
    """Hourly weather from the start date through the end date."""
    return get_open_meteo("https://api.open-meteo.com/v1/forecast", {
        "latitude": spot["latitude"],
        "longitude": spot["longitude"],
        # A list joined with commas, e.g. "temperature_2m,precipitation,..."
        "hourly": ",".join(WEATHER_VARIABLES),
        # Dates as "2026-12-21". isoformat() writes them that way.
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "wind_speed_unit": "mph",
        "temperature_unit": "fahrenheit",
        "precipitation_unit": "inch",
        "timezone": spot["timezone"],
    })


def fetch_marine_range(spot, start, end):
    """Hourly waves, swell and sea temperature, start through end."""
    return get_open_meteo("https://marine-api.open-meteo.com/v1/marine", {
        "latitude": spot["latitude"],
        "longitude": spot["longitude"],
        "hourly": ",".join(MARINE_VARIABLES),
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "length_unit": "imperial",
        "temperature_unit": "fahrenheit",
        "timezone": spot["timezone"],
    })


def fetch_tides_range(spot, start, end):
    """High and low tides, start through end (same settings as step 1)."""
    response = requests.get(
        "https://api.tidesandcurrents.noaa.gov/api/prod/datagetter",
        params={
            "product": "predictions",
            "station": spot["noaa_station_id"],
            "begin_date": start.strftime("%Y%m%d"),
            "end_date": end.strftime("%Y%m%d"),
            "datum": "MLLW",
            "interval": "hilo",
            "units": "english",
            "time_zone": "lst_ldt",
            "format": "json",
            "application": "visibility_app",
        },
        timeout=TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    data = response.json()
    if "error" in data:
        raise RuntimeError(f"NOAA error: {data['error']['message']}")
    return data


def fetch_history(spot, day, days_after=0):
    """Hourly conditions at `spot` around `day` (a date).

    Weather and marine: from DAYS_BEFORE days earlier through the end of
    `day`, plus `days_after` more days of forecast. A rating uses 0; the
    spot page uses 2 to show the next 48 hours. Tides go one day further,
    so even the last hour can find "the next tide".

    A spot with conditions_from (see spots.py) gets the other spot's data.
    Doing that here means the page's scores and saved ratings both use it.
    """
    spot = conditions_spot(spot)
    start = day - timedelta(days=DAYS_BEFORE)
    end = day + timedelta(days=days_after)
    return {
        "weather": fetch_weather_range(spot, start, end),
        "marine": fetch_marine_range(spot, start, end),
        "tides": fetch_tides_range(spot, start, end + timedelta(days=1)),
    }
