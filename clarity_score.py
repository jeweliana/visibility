"""
Step 2: a hand-tuned water clarity score.

Run it with:  python3 clarity_score.py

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

from fetch_spot import LATITUDE, LONGITUDE, SPOT_NAME
from history import fetch_history, spot_now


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
    """
    penalties = []  # list of (points, reason), so we can show our working

    needed = ["wave_height_ft", "wind_speed_mph", "cloud_cover_pct"]
    missing = [name for name in needed if inputs[name] is None]
    for name in missing:
        penalties.append((0, f"{name}: no data"))

    # 1. Waves (the biggest factor). Breaking waves stir sand and silt off
    #    the bottom. Under 1 ft is no penalty; each foot above that costs
    #    8 points, up to 40.
    if "wave_height_ft" not in missing:
        waves = clamp((inputs["wave_height_ft"] - 1) * 8, 0, 40)
        penalties.append((waves, f"waves {inputs['wave_height_ft']:.1f} ft"))

    # 2. Wind. Choppy water stirs up the top layer and scatters light.
    #    Up to 10 mph is fine; each mph above that costs 1.5 points, up to 20.
    if "wind_speed_mph" not in missing:
        wind = clamp((inputs["wind_speed_mph"] - 10) * 1.5, 0, 20)
        penalties.append((wind, f"wind {inputs['wind_speed_mph']:.0f} mph"))

    # 3. Recent rain. Runoff carries dirt into the water, and the effect
    #    fades over a few days. Rain in the last 24h counts twice: once on
    #    its own, and again inside the 72h total. Each "weighted inch" costs
    #    15 points, up to 30.
    weighted_rain = inputs["rain_24h_in"] + inputs["rain_72h_in"]
    rain = clamp(weighted_rain * 15, 0, 30)
    penalties.append((rain, f"rain {inputs['rain_24h_in']:.2f} in (24h), "
                            f"{inputs['rain_72h_in']:.2f} in (72h)"))

    # 4. Tide. A rising tide pushes clean offshore water in; a falling tide
    #    drains murkier water from the shallows out over the reef.
    if inputs["tide_rising"] is False:
        penalties.append((5, "falling tide"))
    elif inputs["tide_rising"] is True:
        penalties.append((0, "rising tide"))
    else:
        penalties.append((0, "tide: no data"))

    # 5. Clouds. They don't make the water dirtier, but less sunlight means
    #    you can't see as far. Small effect: up to 5 points.
    if "cloud_cover_pct" not in missing:
        clouds = inputs["cloud_cover_pct"] / 100 * 5
        penalties.append((clouds, f"cloud cover {inputs['cloud_cover_pct']}%"))

    score = clamp(100 - sum(points for points, _ in penalties), 0, 100)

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


def main():
    now = spot_now()
    inputs = build_inputs(fetch_history(now.date()), now)
    result = score_clarity(inputs)

    print(f"Clarity for {SPOT_NAME} ({LATITUDE}, {LONGITUDE})")
    print(f"at {inputs['time']}\n")

    print("Inputs:")
    for name, value in inputs.items():
        print(f"  {name:20} {value}")

    print("\nPenalties:")
    for points, reason in result["penalties"]:
        print(f"  -{points:5.1f}  {reason}")

    # No distance in feet: we have no real data yet to turn a score into
    # feet. That waits until users have submitted ratings.
    print(f"\nScore: {result['score']} / 100  ({result['label']})")


if __name__ == "__main__":
    main()
