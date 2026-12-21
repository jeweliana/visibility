"""
Real-life visibility ratings: saving them, plus a terminal way to enter them.

Run it with:
    python3 ratings.py         answer a few questions and save a rating
    python3 ratings.py list    show the ratings saved so far

Ratings from the website go to a Google Form instead (see static/config.js).
This script is for entering ratings on your own computer, into the local
SQLite database.

Every answer except the spot and the time can be left blank, which means
"unknown".

Saving a rating fetches the conditions for the 3 days before that day plus
the day itself, works out what our score was at that time, and saves all of
it together. Nothing is saved without a rating.
"""

import sys
from datetime import datetime, timedelta, timezone

from clarity_score import build_inputs, score_clarity
from database import list_ratings, save_rating
from history import MAX_DAYS_AGO, fetch_history, spot_now
from spots import SPOTS

UNKNOWN_WORDS = {"", "unknown", "u", "?"}

SKY_CHOICES = {
    "sunny": "Sunny",
    "partly_cloudy": "Partly cloudy",
    "cloudy": "Cloudy",
    "rainy": "Rainy",
}

PREDICTION_CHOICES = {
    "too_high": "Too high (water was worse)",
    "about_right": "About right",
    "too_low": "Too low (water was better)",
}


# ---------------------------------------------------------------------------
# Saving (shared by the terminal and the website)
# ---------------------------------------------------------------------------

def check_when(spot, when):
    """Return a problem with the rating's time as text, or None if it's fine."""
    now = spot_now(spot)
    if when > now:
        return "That time is in the future."
    if when < now - timedelta(days=MAX_DAYS_AGO):
        return f"That's too long ago: we can only look up the last {MAX_DAYS_AGO} days."
    return None


def record_rating(spot, when, answers):
    """Look up the conditions at `when`, score them, and save the rating.

    `answers` is a dict with the user's answers: sky, wave_min_ft,
    wave_max_ft, visibility_score, visibility_ft, prediction_rating. Any of
    them can be None (unknown).

    Returns (new rating id, the score_clarity() result for that time).
    """
    history = fetch_history(spot, when.date())
    inputs = build_inputs(history, when)
    result = score_clarity(inputs)

    rating_id = save_rating({
        # Stored in UTC so it means the same thing wherever the server is.
        "submitted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "spot_id": spot["id"],
        "spot_name": spot["name"],
        "latitude": spot["latitude"],
        "longitude": spot["longitude"],
        "noaa_station_id": spot["noaa_station_id"],
        "observed_at": when.strftime("%Y-%m-%dT%H:%M"),
        "sky": answers["sky"],
        "wave_min_ft": answers["wave_min_ft"],
        "wave_max_ft": answers["wave_max_ft"],
        "visibility_score": answers["visibility_score"],
        "visibility_ft": answers["visibility_ft"],
        "prediction_rating": answers["prediction_rating"],
        "predicted_score": result["score"],
        "scoring_inputs": inputs,
        "weather_json": history["weather"],
        "marine_json": history["marine"],
        "tides_json": history["tides"],
    })
    return rating_id, result


# ---------------------------------------------------------------------------
# Asking questions in the terminal. Each ask_* function keeps asking until it
# gets an answer it can use, then returns it, or None for unknown.
# ---------------------------------------------------------------------------

def ask_spot():
    """Pick a spot by number. This one can't be unknown."""
    print("Which spot?")
    for number, spot in enumerate(SPOTS, start=1):
        print(f"  {number}. {spot['name']}")
    while True:
        answer = input("  Number: ").strip()
        if answer.isdigit() and 1 <= int(answer) <= len(SPOTS):
            return SPOTS[int(answer) - 1]
        print(f"  Please enter 1 to {len(SPOTS)}.")


def ask_when(spot):
    """When were they in the water? Blank means right now."""
    now = spot_now(spot)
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
        problem = check_when(spot, when)
        if problem:
            print(f"  {problem}")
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
# Terminal commands
# ---------------------------------------------------------------------------

def submit_rating():
    print("Rate the water. Leave anything blank if unsure.\n")

    spot = ask_spot()
    when = ask_when(spot)
    sky = ask_choice("What was the sky like?", SKY_CHOICES)
    wave_min, wave_max = ask_wave_range()
    visibility_score = ask_number("Visibility out of 10, e.g. 7.5", 0, 10)
    visibility_ft = ask_number("How many feet could you see?", 0, 300)
    prediction_rating = ask_choice(
        "Compared with what you saw, our score was:", PREDICTION_CHOICES)

    # All questions are answered before we look anything up, so the slow
    # part (calling the APIs) happens once, at the end.
    print("\nLooking up the conditions for that time and saving...")
    rating_id, result = record_rating(spot, when, {
        "sky": sky,
        "wave_min_ft": wave_min,
        "wave_max_ft": wave_max,
        "visibility_score": visibility_score,
        "visibility_ft": visibility_ft,
        "prediction_rating": prediction_rating,
    })
    print(f"Saved rating #{rating_id}. Our score for {when:%Y-%m-%d %H:%M} "
          f"was {result['score']} / 100 ({result['label']}). Thank you!")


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
