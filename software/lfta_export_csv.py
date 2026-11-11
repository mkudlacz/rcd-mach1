#!/usr/bin/env python3
"""Pull Live from the Archive's real index cache off the Pi and write it out
as a CSV — one row per show, same fields the app itself reads (core data,
not a re-derived summary). Run from the Mac, not the Pi.

Usage: python3 lfta_export_csv.py [output_path]
Default output: ~/Desktop/live_from_the_archive_shows.csv
Authenticates with your SSH key; without one, scp prompts for the password.
"""
import sys
import os
import csv
import json
import subprocess
import tempfile

PI_HOST = "rcd_admin@rcd-mach1.local"
REMOTE_INDEX_PATH = "/home/rcd_admin/live_from_the_archive_index_cache.json"
FIELDS = ["creator", "title", "date", "venue", "coverage", "downloads", "identifier", "addeddate"]


def fetch_index(local_path):
    result = subprocess.run(
        ["scp", f"{PI_HOST}:{REMOTE_INDEX_PATH}", local_path],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        print("Failed to pull the index cache from the Pi:", result.stderr.strip(), file=sys.stderr)
        sys.exit(1)


def main():
    out_path = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/Desktop/live_from_the_archive_shows.csv")

    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tmp:
        tmp_path = tmp.name
    try:
        fetch_index(tmp_path)
        with open(tmp_path) as f:
            shows = json.load(f)
    finally:
        os.unlink(tmp_path)

    shows.sort(key=lambda s: (s.get("creator") or "", s.get("date") or ""))

    with open(out_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        for s in shows:
            w.writerow(s)

    artists = {s.get("creator") for s in shows}
    print(f"Wrote {len(shows)} rows ({len(artists)} artists) to {out_path}")


if __name__ == "__main__":
    main()
