"""
Step 2: a hand-tuned water clarity score.

Run it with:  python3 clarity_score.py     (scores every spot in spots.py)

The work happens in two stages, kept apart on purpose:

  1. build_inputs()  turns the raw API answers into one flat dict of plain
                     numbers, e.g. {"wave_height_ft": 5.3, "rain_24h_in": 0.1}.
  2. score_clarity() turns that dict into a score, using rules we wrote.

Why split them? When someone submits a real-life rating (step 3), we
save the inputs alongside it. Later, a trained model (step 5) will take the
very same dict and replace score_clarity(). So the inputs have to stand on
their own, not stay buried inside the scoring code.

Every number in score_clarity() is a guess. They're meant to be tuned once
real visibility reports come in.
"""

from datetime import datetime, timedelta

from history import fetch_history, spot_now
from spots import SPOTS


def clamp(value, low, high):
    """Keep value between low and high. clamp(50, 0, 40) -> 40."""
    return max(low, min(value, high))


# ---------------------------------------------------------------------------
# Stage 1: raw API answers -> flat dict of numbers
# ---------------------------------------------------------------------------

def rain_since(weather, now, hours):
    """Add up the hourly rain that fell in the last `hours` hours."""
    start = now - timedelta(hours=hours)
    total = 0.0
    for time_text, amount in zip(weather["hourly"]["time"],
                                 weather["hourly"]["precipitation"]):
        # fromisoformat turns text like "2026-12-21T08:00" into a datetime,
        # which we can compare and subtract (strings can't be subtracted).
        hour = datetime.fromisoformat(time_text)
        if start < hour <= now and amount is not None:
            total += amount
    return total


def next_tide(tides, now):
    """Return the first high or low tide after `now`, or None."""
    for prediction in tides["predictions"]:
        # NOAA writes "2026-12-21 09:34" with a space; fromisoformat
        # handles that too.
        when = datetime.fromisoformat(prediction["t"])
        if when > now:
            return prediction, when
    return None, None


def hourly_value(data, variable, when):
    """Look up one variable at the hour `when` falls in.

    Open-Meteo's hourly data is two parallel lists: a list of times and,
    for each variable, a list of values in the same order. So we find the
    position of our hour in the times list, then read the value at that
    same position. 10:40 reads the 10:00 value.
    """
    hour_text = when.strftime("%Y-%m-%dT%H:00")
    times = data["hourly"]["time"]
    if hour_text not in times:
        raise ValueError(f"No data for {hour_text}; was the right day fetched?")
    return data["hourly"][variable][times.index(hour_text)]


def build_inputs(history, when):
    """Pull out the numbers that might affect water clarity at `when`.

    `history` is what fetch_history() returns: hourly weather and marine
    data plus tides, all in the spot's local time. `when` is a local time
    in that range.

    This keeps a few numbers the hand-tuned score doesn't use (like sea
    temperature). They cost nothing to save, and the model in step 5 may
    find them useful.
    """
    weather = history["weather"]
    marine = history["marine"]
    tide, tide_time = next_tide(history["tides"], when)

    return {
        "time": when.strftime("%Y-%m-%dT%H:%M"),
        "wave_height_ft": hourly_value(marine, "wave_height", when),
        "wave_period_s": hourly_value(marine, "wave_period", when),
        "wave_direction_deg": hourly_value(marine, "wave_direction", when),
        "swell_height_ft": hourly_value(marine, "swell_wave_height", when),
        "swell_period_s": hourly_value(marine, "swell_wave_period", when),
        "sea_temp_f": hourly_value(marine, "sea_surface_temperature", when),
        "wind_speed_mph": hourly_value(weather, "wind_speed_10m", when),
        "wind_gusts_mph": hourly_value(weather, "wind_gusts_10m", when),
        "wind_direction_deg": hourly_value(weather, "wind_direction_10m", when),
        "cloud_cover_pct": hourly_value(weather, "cloud_cover", when),
        "rain_24h_in": round(rain_since(weather, when, 24), 3),
        "rain_72h_in": round(rain_since(weather, when, 72), 3),
        # If the next tide is a high, the water is coming in right now.
        "tide_rising": tide["type"] == "H" if tide else None,
        "hours_to_next_tide": (
            round((tide_time - when).total_seconds() / 3600, 1) if tide else None
        ),
    }


# ---------------------------------------------------------------------------
# Stage 2: flat dict of numbers -> score
# ---------------------------------------------------------------------------

def score_clarity(inputs):
    """Score clarity from 0 (murky) to 100 (crystal clear).

    Start at 100 and subtract a penalty for each thing that clouds the
    water. Each penalty has a cap, so one bad factor can't take the score
    below zero all by itself.

    If an API had no value for something (None), that factor gets no
    penalty and the reason says "no data", rather than crashing.

    Each penalty is a dict like
        {"factor": "waves", "points": 34.0, "max": 40, "reason": "waves 5.2 ft"}
    The factor name lets the web page give each one its own section, and
    "max" lets it show how much of its cap a factor is using.
    """
    penalties = []  # so we can show our working

    def add(factor, points, cap, reason):
        penalties.append({"factor": factor, "points": round(points, 1),
                          "max": cap, "reason": reason})

    # 1. Waves (the biggest factor). Breaking waves stir sand and silt off
    #    the bottom. Under 1 ft is no penalty; each foot above that costs
    #    8 points, up to 40.
    if inputs["wave_height_ft"] is None:
        add("waves", 0, 40, "waves: no data")
    else:
        waves = clamp((inputs["wave_height_ft"] - 1) * 8, 0, 40)
        add("waves", waves, 40, f"waves {inputs['wave_height_ft']:.1f} ft")

    # 2. Wind. Choppy water stirs up the top layer and scatters light.
    #    Up to 10 mph is fine; each mph above that costs 1.5 points, up to 20.
    if inputs["wind_speed_mph"] is None:
        add("wind", 0, 20, "wind: no data")
    else:
        wind = clamp((inputs["wind_speed_mph"] - 10) * 1.5, 0, 20)
        add("wind", wind, 20, f"wind {inputs['wind_speed_mph']:.0f} mph")

    # 3. Recent rain. Runoff carries dirt into the water, and the effect
    #    fades over a few days. Rain in the last 24h counts twice: once on
    #    its own, and again inside the 72h total. Each "weighted inch" costs
    #    15 points, up to 30.
    weighted_rain = inputs["rain_24h_in"] + inputs["rain_72h_in"]
    rain = clamp(weighted_rain * 15, 0, 30)
    add("rain", rain, 30, f"rain {inputs['rain_24h_in']:.2f} in (24h), "
                          f"{inputs['rain_72h_in']:.2f} in (72h)")

    # 4. Tide. A rising tide pushes clean offshore water in; a falling tide
    #    drains murkier water from the shallows out over the reef.
    if inputs["tide_rising"] is False:
        add("tide", 5, 5, "falling tide")
    elif inputs["tide_rising"] is True:
        add("tide", 0, 5, "rising tide")
    else:
        add("tide", 0, 5, "tide: no data")

    # 5. Clouds. They don't make the water dirtier, but less sunlight means
    #    you can't see as far. Small effect: up to 5 points.
    if inputs["cloud_cover_pct"] is None:
        add("clouds", 0, 5, "cloud cover: no data")
    else:
        clouds = inputs["cloud_cover_pct"] / 100 * 5
        add("clouds", clouds, 5, f"cloud cover {inputs['cloud_cover_pct']}%")

    score = clamp(100 - sum(p["points"] for p in penalties), 0, 100)

    return {
        "score": round(score),
        "label": score_to_label(score),
        "penalties": penalties,
    }


def score_to_label(score):
    if score >= 80:
        return "Excellent"
    if score >= 60:
        return "Good"
    if score >= 40:
        return "Fair"
    return "Poor"


def score_spot_now(spot):
    """Fetch a spot's conditions and score them for right now.

    Returns the score_clarity() result plus the inputs it was worked out
    from. The web app (app.py) uses this for the map.
    """
    now = spot_now(spot)
    inputs = build_inputs(fetch_history(spot, now.date()), now)
    return {**score_clarity(inputs), "inputs": inputs}


def print_spot(spot):
    result = score_spot_now(spot)
    inputs = result["inputs"]

    print(f"Clarity for {spot['name']} ({spot['latitude']}, {spot['longitude']})")
    print(f"at {inputs['time']}\n")

    print("Inputs:")
    for name, value in inputs.items():
        print(f"  {name:20} {value}")

    print("\nPenalties:")
    for penalty in result["penalties"]:
        print(f"  -{penalty['points']:5.1f}  {penalty['reason']}")

    # No distance in feet: we have no real data yet to turn a score into
    # feet. That waits until users have submitted ratings.
    print(f"\nScore: {result['score']} / 100  ({result['label']})")


def main():
    for spot in SPOTS:
        print_spot(spot)
        print("\n" + "-" * 60 + "\n")


if __name__ == "__main__":
    main()
