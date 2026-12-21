"""
Step 4: the web app's backend, built with FastAPI.

Run it with:
    .venv/bin/uvicorn app:app --reload --port 8040
then open http://127.0.0.1:8040 in your browser.

(Port 8040, not uvicorn's usual 8000, because another project on this Mac
runs in Docker on 8000. Use 127.0.0.1 rather than "localhost": on this Mac
"localhost" can lead to a different program.)

(uvicorn is the web server: it listens for browser requests and hands them
to FastAPI. "app:app" means "the variable `app` in the file app.py".
--reload restarts the server whenever you save a code change.)

The backend does four jobs:

  GET  /                 sends the page (static/index.html)
  GET  /api/spots        every spot with its current score, for the map
  GET  /api/spots/{id}   one spot in full: now, next 48 hours, tides, rain
  POST /api/ratings      saves a rating someone sent from the form

Addresses starting with /api/ return data (JSON) for the page's JavaScript
to use, rather than pages for people to read. That split is common: the
backend handles data, the browser handles showing it.
"""

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from forecast import build_forecast
from ratings import check_when, record_rating
from history import spot_now
from spots import SPOTS, SPOTS_BY_ID

STATIC_FOLDER = Path(__file__).parent / "static"

app = FastAPI(title="Visibility")

# Serve every file in static/ at /static/..., e.g. static/app.js at
# /static/app.js. These are sent to the browser as they are.
app.mount("/static", StaticFiles(directory=STATIC_FOLDER), name="static")


# ---------------------------------------------------------------------------
# Scores for the map
# ---------------------------------------------------------------------------

# Building a spot's forecast takes four API calls, which is slow, and
# conditions don't change minute to minute. So we remember each spot's
# forecast for a while and reuse it. Remembering results like this is called
# a "cache". It lives in memory, so it empties whenever the server restarts.
#
# The map and the spot page both read from this one cache, so after the map
# loads, opening a spot is instant.
CACHE_SECONDS = 30 * 60
forecast_cache = {}  # spot id -> (time it was fetched, forecast)


def cached_forecast(spot):
    saved = forecast_cache.get(spot["id"])
    # time.monotonic() is a clock that only ever counts up, which makes it
    # the safe choice for measuring how much time has passed.
    if saved and time.monotonic() - saved[0] < CACHE_SECONDS:
        return saved[1]
    forecast = build_forecast(spot)
    forecast_cache[spot["id"]] = (time.monotonic(), forecast)
    return forecast


@app.get("/")
def home():
    return FileResponse(STATIC_FOLDER / "index.html")


# The @app.get(...) line above a function is a "decorator": it tells
# FastAPI "when a browser asks for this address, run this function". FastAPI
# turns whatever the function returns into JSON.
@app.get("/api/spots")
def get_spots():
    # Fetching one spot means waiting on three APIs, about 3 seconds. One
    # after another, four spots took 12 seconds. A "thread pool" runs the
    # spots at the same time instead, so it takes about as long as the
    # slowest one. That's safe here because each spot's work is separate.
    with ThreadPoolExecutor() as pool:
        return list(pool.map(spot_summary, SPOTS))


def spot_summary(spot):
    """One spot's entry for the map: where it is and its current score."""
    entry = {
        "id": spot["id"],
        "name": spot["name"],
        "latitude": spot["latitude"],
        "longitude": spot["longitude"],
    }
    try:
        now = cached_forecast(spot)["now"]
    except Exception as error:
        # If one spot's data can't be fetched, still show the others.
        entry["error"] = str(error)
    else:
        entry["score"] = now["score"]
        entry["label"] = now["label"]
        entry["time"] = now["time"]
    return entry


# {spot_id} in the address is a "path parameter": for /api/spots/lanikai,
# FastAPI calls this function with spot_id="lanikai".
@app.get("/api/spots/{spot_id}")
def get_spot(spot_id: str):
    spot = SPOTS_BY_ID.get(spot_id)
    if spot is None:
        raise HTTPException(status_code=404, detail="Unknown spot.")
    try:
        return cached_forecast(spot)
    except Exception as error:
        raise HTTPException(status_code=502,
                            detail=f"Couldn't look up conditions: {error}")


# ---------------------------------------------------------------------------
# Saving ratings
# ---------------------------------------------------------------------------

class RatingIn(BaseModel):
    """What the rating form sends. FastAPI checks it before our code runs.

    This is a Pydantic "model": a class that describes the shape of some
    data. Each line is a field, its type, and its default. When a request
    arrives, FastAPI reads the JSON and checks it against this. A wrong
    type, a sky of "purple", or a visibility of 12 gets an error reply
    (status 422) without reaching record_rating().

    `| None = None` means the field may be missing or null: that's
    "unknown". Literal[...] means "only one of these exact values".
    Field(ge=0, le=10) means "greater than or equal to 0, less than or
    equal to 10".
    """

    spot_id: str
    # The browser sends local time at the spot, e.g. "2026-12-21T09:30".
    # Missing means now.
    observed_at: datetime | None = None
    sky: Literal["sunny", "partly_cloudy", "cloudy", "rainy"] | None = None
    wave_min_ft: float | None = Field(default=None, ge=0, le=60)
    wave_max_ft: float | None = Field(default=None, ge=0, le=60)
    visibility_score: float | None = Field(default=None, ge=0, le=10)
    visibility_ft: float | None = Field(default=None, ge=0, le=300)
    prediction_rating: Literal["too_high", "about_right", "too_low"] | None = None


@app.post("/api/ratings")
def create_rating(rating: RatingIn):
    spot = SPOTS_BY_ID.get(rating.spot_id)
    if spot is None:
        # HTTPException sends an error reply. 404 means "not found".
        raise HTTPException(status_code=404, detail="Unknown spot.")

    when = rating.observed_at or spot_now(spot)
    if when.tzinfo is not None:
        # If a time arrives with a time zone attached, convert it to the
        # spot's local time and drop the label, to match everything else.
        when = when.astimezone(ZoneInfo(spot["timezone"])).replace(tzinfo=None)
    problem = check_when(spot, when)
    if problem:
        raise HTTPException(status_code=422, detail=problem)

    wave_min, wave_max = rating.wave_min_ft, rating.wave_max_ft
    # If only one wave number was given, treat it as an exact height.
    if wave_min is None:
        wave_min = wave_max
    if wave_max is None:
        wave_max = wave_min
    if wave_min is not None and wave_min > wave_max:
        raise HTTPException(status_code=422,
                            detail="The smaller wave height should come first.")

    try:
        rating_id, result = record_rating(spot, when, {
            "sky": rating.sky,
            "wave_min_ft": wave_min,
            "wave_max_ft": wave_max,
            "visibility_score": rating.visibility_score,
            "visibility_ft": rating.visibility_ft,
            "prediction_rating": rating.prediction_rating,
        })
    except Exception as error:
        # 502 means "something this server depends on failed": here, one of
        # the weather or tide APIs.
        raise HTTPException(status_code=502,
                            detail=f"Couldn't look up conditions: {error}")

    return {
        "id": rating_id,
        "observed_at": when.strftime("%Y-%m-%dT%H:%M"),
        "score": result["score"],
        "label": result["label"],
    }
