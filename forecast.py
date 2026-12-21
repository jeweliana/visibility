"""
Everything a spot's page shows: the score right now, a score for each of the
next 48 hours, the tide curve, and rain by day.

It reuses the same pieces as ratings: fetch_history() for the data and
build_inputs() + score_clarity() for each hour. So an hour on the forecast
is scored exactly the way a rating for that hour would be.
"""

import math
from datetime import datetime, timedelta

from clarity_score import build_inputs, hourly_value, score_clarity
from history import DAYS_BEFORE, fetch_history, spot_now
from spots import conditions_spot

HOURS_AHEAD = 48
# Fetch today plus 2 more days, so "48 hours from now" always fits.
DAYS_AHEAD = 2


def to_text(when):
    """A datetime as text like "2026-12-21T09:00", the format used throughout."""
    return when.strftime("%Y-%m-%dT%H:%M")


def build_forecast(spot):
    now = spot_now(spot)
    today = now.date()
    history = fetch_history(spot, today, days_after=DAYS_AHEAD)

    # Right now, to the minute.
    now_inputs = build_inputs(history, now)
    now_result = score_clarity(now_inputs)

    # The next 48 hours, starting at the top of the current hour.
    first_hour = now.replace(minute=0)
    last_hour = first_hour + timedelta(hours=HOURS_AHEAD)
    hours = []
    for step in range(HOURS_AHEAD + 1):
        when = first_hour + timedelta(hours=step)
        inputs = build_inputs(history, when)
        result = score_clarity(inputs)
        hours.append({
            # ** copies every key from inputs into this new dict.
            **inputs,
            "rain_in": hourly_value(history["weather"], "precipitation", when),
            "score": result["score"],
            "label": result["label"],
        })

    source = conditions_spot(spot)
    return {
        "spot": spot,
        # Name of the spot whose conditions were used, if it isn't this one,
        # so the page can say so. None becomes null in the JSON file.
        "conditions_from": source["name"] if source is not spot else None,
        "now": {
            "time": to_text(now),
            "score": now_result["score"],
            "label": now_result["label"],
            "penalties": now_result["penalties"],
            "inputs": now_inputs,
        },
        "hours": hours,
        "tide_curve": tide_curve(history["tides"], first_hour, last_hour),
        "tide_events": tide_events(history["tides"], first_hour, last_hour),
        "rain_days": rain_by_day(history["weather"], today),
    }


def tide_curve(tides, start, end):
    """The tide height every hour from start to end, for the tide chart.

    NOAA only gives hour-by-hour heights for its main stations; smaller
    ones (like Haleiwa) only have the highs and lows. So we draw the curve
    from the highs and lows, which works everywhere: between a high and
    the next low, the water falls along half of a cosine wave, slowly at
    first, fastest in the middle, slowly again at the end.
    """
    events = [(datetime.fromisoformat(p["t"]), float(p["v"]))
              for p in tides["predictions"]]
    curve = []
    when = start
    while when <= end:
        # Find the high/low just before `when` and the one just after it.
        # zip(events, events[1:]) pairs each event with the next one.
        for (time_a, height_a), (time_b, height_b) in zip(events, events[1:]):
            if time_a <= when <= time_b:
                fraction = (when - time_a) / (time_b - time_a)  # 0 to 1
                eased = (1 - math.cos(math.pi * fraction)) / 2  # 0 to 1, curved
                height = height_a + (height_b - height_a) * eased
                curve.append({"time": to_text(when), "height_ft": round(height, 2)})
                break
        when += timedelta(hours=1)
    return curve


def tide_events(tides, start, end):
    """The highs and lows between start and end."""
    events = []
    for prediction in tides["predictions"]:
        when = datetime.fromisoformat(prediction["t"])
        if start <= when <= end:
            events.append({
                "time": to_text(when),
                "type": "high" if prediction["type"] == "H" else "low",
                "height_ft": float(prediction["v"]),
            })
    return events


def rain_by_day(weather, today):
    """Total rain for each day: the 3 days before today, today, and 2 ahead.

    Days after today are forecasts, and today is part measured, part
    forecast, so each day says which it is.
    """
    totals = {}  # "2026-12-21" -> inches
    for time_text, amount in zip(weather["hourly"]["time"],
                                 weather["hourly"]["precipitation"]):
        day = time_text[:10]  # the first 10 characters are the date
        totals[day] = totals.get(day, 0) + (amount or 0)

    days = []
    for offset in range(-DAYS_BEFORE, DAYS_AHEAD + 1):
        day = today + timedelta(days=offset)
        days.append({
            "date": day.isoformat(),
            "rain_in": round(totals.get(day.isoformat(), 0), 2),
            "kind": "past" if offset < 0 else "today" if offset == 0 else "forecast",
        })
    return days
