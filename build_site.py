"""
Build the website as plain files, ready for GitHub Pages.

Run it with:  python3 build_site.py
Preview it:   python3 -m http.server 8040 --directory _site
              then open http://127.0.0.1:8040

GitHub Pages can only host fixed files (HTML, JavaScript, CSS, data); it
can't run Python. So instead of a server working out scores when someone
visits, this script works them out ahead of time and saves them as data
files the page reads:

  _site/                   everything in static/, copied as is
  _site/data/spots.json    every spot with its current score, for the map
  _site/data/spots/<id>.json   one spot in full: now, next 48 hours, tides, rain

A GitHub Action (.github/workflows/publish.yml) runs this every hour and
publishes _site/, so the scores online are never more than about an hour
old. _site/ is in .gitignore: it's rebuilt every time, not kept in git.
"""

import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from forecast import build_forecast
from spots import SPOTS

HERE = Path(__file__).parent
OUTPUT = HERE / "_site"


def try_forecast(spot):
    """Build one spot's forecast. Returns (forecast, None) or (None, error text)."""
    try:
        return build_forecast(spot), None
    except Exception as error:
        return None, str(error)


def write_json(path, data):
    # separators=(",", ":") leaves out spaces, making the files smaller.
    path.write_text(json.dumps(data, separators=(",", ":")))


def main():
    # Start from a clean copy of the page's files.
    if OUTPUT.exists():
        shutil.rmtree(OUTPUT)
    shutil.copytree(HERE / "static", OUTPUT)
    spot_folder = OUTPUT / "data" / "spots"
    spot_folder.mkdir(parents=True)

    # Fetch several spots at the same time with a "thread pool". One after
    # another takes about 3 seconds per spot. max_workers=3 means at most 3
    # spots at once: Open-Meteo's free service turns away callers who send
    # too many requests at the same moment ("Too many concurrent requests").
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(try_forecast, SPOTS))

    summaries = []
    for spot, (forecast, error) in zip(SPOTS, results):
        summary = {key: spot[key] for key in ("id", "name", "latitude", "longitude", "timezone")}
        # Most spots don't set label_side, so .get() falls back to "right".
        summary["label_side"] = spot.get("label_side", "right")
        if error:
            # One spot failing shouldn't take the others down with it.
            summary["error"] = error
            print(f"  {spot['id']}: FAILED ({error})")
        else:
            now = forecast["now"]
            summary.update(score=now["score"], label=now["label"], time=now["time"])
            write_json(spot_folder / f"{spot['id']}.json", forecast)
            print(f"  {spot['id']}: {now['score']} ({now['label']})")
        summaries.append(summary)

    write_json(OUTPUT / "data" / "spots.json", summaries)

    # If every spot failed (say an API is down), stop with an error. The
    # GitHub Action then skips publishing, and the last good site stays up
    # instead of being replaced by an empty one.
    if all("error" in summary for summary in summaries):
        sys.exit("Every spot failed; not publishing.")
    print(f"Built {OUTPUT}")


if __name__ == "__main__":
    main()
