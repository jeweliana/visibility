"""
The SQLite database: where ratings are kept.

SQLite stores a whole database in one ordinary file (visibility.db, next to
this script). There's no server to install or run: Python's built-in
sqlite3 module reads and writes the file directly.

A database holds tables. A table is like a spreadsheet: each column has a
name and a type, and each row is one record. We have one table, `ratings`,
with one row per rating someone submits.

visibility.db is listed in .gitignore. It holds real user data, which
doesn't belong in the code's history.
"""

import json
import os
import sqlite3
from pathlib import Path

from spots import SPOTS

# Path(__file__).parent is the folder this script is in, so the database
# lands in the same place no matter which folder you run Python from.
#
# os.environ holds "environment variables": settings you can pass to a
# program when starting it. Running with VISIBILITY_DB=test.db uses a
# different file, which is handy for testing without touching real ratings.
DATABASE_PATH = Path(os.environ.get(
    "VISIBILITY_DB", Path(__file__).parent / "visibility.db"))

# NULL is SQL's word for "no value". We use it for every "unknown" answer.
#
# CHECK rules make the database itself refuse bad values, e.g. a sky of
# "purple" or a visibility of 12 / 10. A NULL always passes a CHECK, which
# is exactly what we want: unknown is allowed.
#
# The three *_json columns hold the raw API answers for the 3 days before
# the rating plus that day, stored as text. That's simpler than splitting
# every hour into its own rows, and it keeps everything the APIs said, so
# step 5 can pull out whatever it needs later.
CREATE_RATINGS_TABLE = """
CREATE TABLE IF NOT EXISTS ratings (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    submitted_at      TEXT NOT NULL,     -- when the rating was entered (UTC)

    spot_id           TEXT,              -- matches an id in spots.py
    spot_name         TEXT NOT NULL,
    latitude          REAL NOT NULL,
    longitude         REAL NOT NULL,
    noaa_station_id   TEXT NOT NULL,
    observed_at       TEXT NOT NULL,     -- when they were in the water (spot's local time)

    -- What the user saw. NULL means "unknown".
    sky               TEXT CHECK (sky IN ('sunny', 'partly_cloudy', 'cloudy', 'rainy')),
    wave_min_ft       REAL CHECK (wave_min_ft >= 0),
    wave_max_ft       REAL CHECK (wave_max_ft >= wave_min_ft),
    visibility_score  REAL CHECK (visibility_score BETWEEN 0 AND 10),
    visibility_ft     REAL CHECK (visibility_ft >= 0),
    prediction_rating TEXT CHECK (prediction_rating IN ('too_high', 'about_right', 'too_low')),

    -- What we predicted for that time, and the numbers it came from.
    predicted_score   INTEGER NOT NULL,
    scoring_inputs    TEXT NOT NULL,     -- JSON

    -- Raw API answers: 3 days before through the observed day.
    weather_json      TEXT NOT NULL,
    marine_json       TEXT NOT NULL,
    tides_json        TEXT NOT NULL
)
"""

# The columns save_rating() fills in, in order. Listing them here, rather
# than taking them from whatever dict is passed in, means only these exact
# names can ever end up inside the SQL text.
RATING_COLUMNS = [
    "submitted_at", "spot_id", "spot_name", "latitude", "longitude", "noaa_station_id",
    "observed_at", "sky", "wave_min_ft", "wave_max_ft", "visibility_score",
    "visibility_ft", "prediction_rating", "predicted_score", "scoring_inputs",
    "weather_json", "marine_json", "tides_json",
]


def connect():
    """Open the database, creating the file and table the first time."""
    connection = sqlite3.connect(DATABASE_PATH)
    # Lets us read a column by name, row["sky"], instead of by position, row[7].
    connection.row_factory = sqlite3.Row
    connection.execute(CREATE_RATINGS_TABLE)
    add_spot_id_column(connection)
    return connection


def add_spot_id_column(connection):
    """Add the spot_id column to a database made before it existed.

    CREATE TABLE IF NOT EXISTS skips a table that's already there, so it
    can't add a new column to it. ALTER TABLE can. This kind of one-off
    upgrade to an existing database is called a "migration".
    """
    # PRAGMA table_info lists a table's columns, one row each.
    columns = [row["name"] for row in connection.execute("PRAGMA table_info(ratings)")]
    if "spot_id" in columns:
        return
    with connection:
        connection.execute("ALTER TABLE ratings ADD COLUMN spot_id TEXT")
        # Older ratings only stored the spot's name, so match on that.
        for spot in SPOTS:
            connection.execute(
                "UPDATE ratings SET spot_id = ? WHERE spot_name = ?",
                (spot["id"], spot["name"]),
            )


def save_rating(rating):
    """Insert one rating (a dict with every name in RATING_COLUMNS).

    Returns the new row's id.
    """
    # Dicts and lists (the API answers, the inputs) become JSON text,
    # because a database column holds a single value, not a structure.
    values = [
        json.dumps(rating[column]) if isinstance(rating[column], (dict, list))
        else rating[column]
        for column in RATING_COLUMNS
    ]

    # The ? marks are placeholders: sqlite3 slots the values in safely.
    # Never paste values into SQL text with an f-string. A value containing
    # a quote mark could break the SQL or change what it does (this is
    # called "SQL injection").
    placeholders = ", ".join("?" for _ in RATING_COLUMNS)
    sql = (f"INSERT INTO ratings ({', '.join(RATING_COLUMNS)}) "
           f"VALUES ({placeholders})")

    connection = connect()
    try:
        # "with connection" wraps the insert in a transaction: it's saved
        # (committed) if everything works, and undone if anything fails,
        # so a half-written rating can never be left behind.
        with connection:
            cursor = connection.execute(sql, values)
        return cursor.lastrowid
    finally:
        # finally runs even if there was an error, so the file is always
        # closed.
        connection.close()


def list_ratings():
    """Every rating, newest first, without the bulky raw data columns."""
    connection = connect()
    try:
        return connection.execute("""
            SELECT id, observed_at, spot_id, spot_name, sky, wave_min_ft, wave_max_ft,
                   visibility_score, visibility_ft, prediction_rating,
                   predicted_score
            FROM ratings
            ORDER BY observed_at DESC
        """).fetchall()
    finally:
        connection.close()
