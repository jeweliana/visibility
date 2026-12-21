"""
Step 2: a hand-tuned water clarity score.

Run it with:  python3 clarity_score.py

The work happens in two stages, kept apart on purpose:

  1. build_inputs()  turns the raw API answers into one flat dict of plain
                     numbers, e.g. {"wave_height_ft": 5.3, "rain_24h_in": 0.1}.
  2. score_clarity() turns that dict into a score, using rules we wrote.

Why split them? When someone submits a real-life rating (step 3), we'll
save the inputs alongside it. Later, a trained model (step 5) will take the
very same dict and replace score_clarity(). So the inputs have to stand on
their own, not stay buried inside the scoring code.

Every number in score_clarity() is a guess. They're meant to be tuned once
real visibility reports come in.
"""

from datetime import datetime, timedelta

from fetch_spot import (
    LATITUDE,
    LONGITUDE,
    SPOT_NAME,
    fetch_marine,
    fetch_tides,
    fetch_weather,
)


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


def build_inputs(weather, marine, tides):
    """Pull out the numbers that might affect water clarity.

    This keeps a few numbers the hand-tuned score doesn't use (like sea
    temperature). They cost nothing to save, and the model in step 5 may
    find them useful.
    """
    current_weather = weather["current"]
    current_marine = marine["current"]

    # "Now" comes from Open-Meteo's answer, in the spot's local time.
    # NOAA's tide times are in the station's local time too, so the two
    # line up as long as the station is near the spot.
    now = datetime.fromisoformat(current_weather["time"])

    tide, tide_time = next_tide(tides, now)

    return {
        "time": current_weather["time"],
        "wave_height_ft": current_marine["wave_height"],
        "wave_period_s": current_marine["wave_period"],
        "swell_height_ft": current_marine["swell_wave_height"],
        "swell_period_s": current_marine["swell_wave_period"],
        "sea_temp_f": current_marine["sea_surface_temperature"],
        "wind_speed_mph": current_weather["wind_speed_10m"],
        "wind_gusts_mph": current_weather["wind_gusts_10m"],
        "wind_direction_deg": current_weather["wind_direction_10m"],
        "cloud_cover_pct": current_weather["cloud_cover"],
        "rain_24h_in": round(rain_since(weather, now, 24), 3),
        "rain_72h_in": round(rain_since(weather, now, 72), 3),
        # If the next tide is a high, the water is coming in right now.
        "tide_rising": tide["type"] == "H" if tide else None,
        "hours_to_next_tide": (
            round((tide_time - now).total_seconds() / 3600, 1) if tide else None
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
    """
    penalties = []  # list of (points, reason), so we can show our working

    # 1. Waves (the biggest factor). Breaking waves stir sand and silt off
    #    the bottom. Under 1 ft is no penalty; each foot above that costs
    #    8 points, up to 40.
    waves = clamp((inputs["wave_height_ft"] - 1) * 8, 0, 40)
    penalties.append((waves, f"waves {inputs['wave_height_ft']:.1f} ft"))

    # 2. Wind. Choppy water stirs up the top layer and scatters light.
    #    Up to 10 mph is fine; each mph above that costs 1.5 points, up to 20.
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
    else:
        penalties.append((0, "rising tide"))

    # 5. Clouds. They don't make the water dirtier, but less sunlight means
    #    you can't see as far. Small effect: up to 5 points.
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
    inputs = build_inputs(fetch_weather(), fetch_marine(), fetch_tides())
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
