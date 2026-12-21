"""
Step 3: submit a real-life visibility rating from the terminal.

Run it with:
    python3 ratings.py         answer a few questions and save a rating
    python3 ratings.py list    show the ratings saved so far

Every question except "when" can be left blank, which means "unknown".

Saving a rating also fetches the conditions for the 3 days before that day
plus the day itself, works out what our score would have said at that
time, and saves all of it together. Nothing is saved without a rating.

This is a stand-in for the web form in step 4. The questions and the
saving work the same way; only the way people answer will change.
"""

import sys
from datetime import datetime, timedelta, timezone

from clarity_score import build_inputs, score_clarity
from database import list_ratings, save_rating
from fetch_spot import LATITUDE, LONGITUDE, NOAA_STATION_ID, SPOT_NAME
from history import MAX_DAYS_AGO, fetch_history, spot_now

UNKNOWN_WORDS = {"", "unknown", "u", "?"}


# ---------------------------------------------------------------------------
# Asking questions. Each ask_* function keeps asking until it gets an
# answer it can use, then returns it, or None for unknown.
# ---------------------------------------------------------------------------

def ask_when():
    """When were they in the water? Blank means right now."""
    now = spot_now()
    oldest = now - timedelta(days=MAX_DAYS_AGO)
    while True:
        answer = input(f"When were you in the water? (YYYY-MM-DD HH:MM, "
                       f"spot's local time, blank = now {now:%Y-%m-%d %H:%M}): ")
        answer = answer.strip()
        if answer == "":
            return now
        try:
            # strptime ("string parse time") reads text in the given
            # pattern. It raises ValueError if the text doesn't fit.
            when = datetime.strptime(answer, "%Y-%m-%d %H:%M")
        except ValueError:
            print("  Please use the form 2026-12-21 09:30.")
            continue
        if when > now:
            print("  That's in the future.")
        elif when < oldest:
            print(f"  That's too long ago: we can only look up the last "
                  f"{MAX_DAYS_AGO} days.")
        else:
            return when


def ask_choice(question, choices):
    """Pick one option by number. `choices` maps stored value -> label."""
    values = list(choices)
    print(question)
    for number, value in enumerate(values, start=1):
        print(f"  {number}. {choices[value]}")
    while True:
        answer = input("  Number (blank = unknown): ").strip().lower()
        if answer in UNKNOWN_WORDS:
            return None
        if answer.isdigit() and 1 <= int(answer) <= len(values):
            return values[int(answer) - 1]
        print(f"  Please enter 1 to {len(values)}, or leave it blank.")


def ask_number(question, low, high):
    """A number between low and high, decimals allowed."""
    while True:
        answer = input(f"{question} (blank = unknown): ").strip().lower()
        if answer in UNKNOWN_WORDS:
            return None
        try:
            number = float(answer)
        except ValueError:
            print("  Please enter a number, like 7.5.")
            continue
        if low <= number <= high:
            return number
        print(f"  Please enter a number from {low} to {high}.")


def ask_wave_range():
    """Wave height as "2-3" or a single "2". Returns (min, max)."""
    while True:
        answer = input("Wave height in ft, e.g. 2-3 or 2 "
                       "(blank = unknown): ").strip().lower()
        if answer in UNKNOWN_WORDS:
            return None, None
        # "2-3" splits into ["2", "3"]; "2" splits into just ["2"].
        parts = answer.split("-")
        try:
            numbers = [float(part) for part in parts]
        except ValueError:
            numbers = []
        if len(numbers) == 1:
            numbers = numbers * 2  # "2" means 2 to 2
        if len(numbers) == 2 and 0 <= numbers[0] <= numbers[1] <= 60:
            return numbers[0], numbers[1]
        print("  Please enter something like 2-3 (smaller number first).")


# ---------------------------------------------------------------------------
# Submitting and listing
# ---------------------------------------------------------------------------

def submit_rating():
    print(f"Rate the water at {SPOT_NAME}. Leave anything blank if unsure.\n")

    when = ask_when()
    sky = ask_choice("What was the sky like?", {
        "sunny": "Sunny",
        "partly_cloudy": "Partly cloudy",
        "cloudy": "Cloudy",
        "rainy": "Rainy",
    })
    wave_min, wave_max = ask_wave_range()
    visibility_score = ask_number("Visibility out of 10, e.g. 7.5", 0, 10)
    visibility_ft = ask_number("How many feet could you see?", 0, 300)

    # Only now do we show our prediction. If people saw it first, it might
    # nudge what they report about the water, and we want their own view.
    print("\nLooking up the conditions for that time...")
    history = fetch_history(when.date())
    inputs = build_inputs(history, when)
    result = score_clarity(inputs)
    print(f"Our score for {when:%Y-%m-%d %H:%M} was "
          f"{result['score']} / 100 ({result['label']}).\n")

    prediction_rating = ask_choice("Compared with what you saw, our score was:", {
        "too_high": "Too high (water was worse)",
        "about_right": "About right",
        "too_low": "Too low (water was better)",
    })

    rating_id = save_rating({
        # Stored in UTC so it means the same thing wherever the server is.
        "submitted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "spot_name": SPOT_NAME,
        "latitude": LATITUDE,
        "longitude": LONGITUDE,
        "noaa_station_id": NOAA_STATION_ID,
        "observed_at": when.strftime("%Y-%m-%dT%H:%M"),
        "sky": sky,
        "wave_min_ft": wave_min,
        "wave_max_ft": wave_max,
        "visibility_score": visibility_score,
        "visibility_ft": visibility_ft,
        "prediction_rating": prediction_rating,
        "predicted_score": result["score"],
        "scoring_inputs": inputs,
        "weather_json": history["weather"],
        "marine_json": history["marine"],
        "tides_json": history["tides"],
    })
    print(f"\nSaved rating #{rating_id}. Thank you!")


def show(value, unit=""):
    """Print None as "unknown" and anything else with its unit."""
    return "unknown" if value is None else f"{value:g}{unit}"


def print_ratings():
    rows = list_ratings()
    if not rows:
        print("No ratings yet. Add one with: python3 ratings.py")
        return
    for row in rows:
        if row["wave_min_ft"] is None:
            waves = "unknown"
        else:
            waves = f"{row['wave_min_ft']:g}-{row['wave_max_ft']:g} ft"
        print(f"#{row['id']}  {row['observed_at']}  {row['spot_name']}")
        print(f"    sky {row['sky'] or 'unknown'}, waves {waves}, "
              f"visibility {show(row['visibility_score'], '/10')} and "
              f"{show(row['visibility_ft'], ' ft')}")
        print(f"    we scored {row['predicted_score']}/100, they said: "
              f"{row['prediction_rating'] or 'unknown'}")


if __name__ == "__main__":
    # sys.argv is the list of words typed after "python3": ["ratings.py",
    # "list"] for "python3 ratings.py list".
    if sys.argv[1:] == ["list"]:
        print_ratings()
    else:
        submit_rating()
