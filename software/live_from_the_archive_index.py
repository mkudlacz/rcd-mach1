#!/usr/bin/env python3
"""Builds live_from_the_archive_index_cache.json — the show index
live_from_the_archive.py reads at startup, same shape/role as Chicago
Tape Guy's ia_index_cache.json but sourced from the broader Live Music
Archive (collection:etree) instead of the single-curator aadamjacobs
collection, filtered to a hand-picked seed of artists mined from Matt's
own real listening data (regex-mined Pocket Protest tracklists + his
actual Apple Music play counts, both cross-checked against collection:
etree for real presence — see the scoping conversation this came out of,
2026-11-09).

Per-SHOW dedup against aadamjacobs, not per-artist — a real near-miss
caught in that same conversation: artists like Mogwai have 496 etree
shows and only 6 already in Chicago Tape Guy; excluding the whole artist
because the name overlaps would throw away the other 490. So for each
seed artist, both collection:etree and collection:aadamjacobs are
queried separately, and only the specific identifiers already in
aadamjacobs are dropped from the etree result.

Deliberately NOT run automatically by live_from_the_archive.py itself —
the seed-artist roster is a slow-moving editorial choice, not something
to silently re-derive on every boot. Run this by hand to (re)build the
cache; re-run whenever the seed list changes.

Usage: python3 live_from_the_archive_index.py
"""
import json
import os
import time
import urllib.parse
import urllib.request

INDEX_CACHE_FILE = os.path.expanduser("~/live_from_the_archive_index_cache.json")

# Seed roster, locked in during scoping (2026-11-09) — see this file's own
# docstring for how it was derived. Comedy-music (not pure standup) kept
# per Matt's explicit call: "keep reggie watts and any other comedy-music
# like tenacious d etc." Weird Al / Flight of the Conchords / The Lonely
# Island / Bad Lip Reading were checked and have zero etree presence —
# not included, not an oversight.
SEED_ARTISTS = [
    "Mogwai", "Built to Spill", "Mudhoney", "Spoon", "Wire", "Calexico",
    "Minutemen", "Mission of Burma", "The Jam", "Talking Heads", "Fugazi",
    "The Fall", "The Walkmen", "Television", "Luna", "James Brown", "Nico",
    "R.E.M.", "Nirvana", "The Beatles", "Weezer", "Love", "Reggie Watts",
    "Tenacious D",
]

FIELDS = ["identifier", "title", "creator", "date", "coverage", "venue", "downloads", "addeddate"]
REQUEST_DELAY = 0.2  # be a reasonable citizen of archive.org's public API


def _search(q, rows=9999):
    url = "https://archive.org/advancedsearch.php?q=" + urllib.parse.quote(q)
    url += f"&rows={rows}&output=json"
    for f in FIELDS:
        url += f"&fl[]={f}"
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r)["response"]["docs"]


def fetch_index():
    docs = []
    print(f"Building index for {len(SEED_ARTISTS)} seed artists...")
    for artist in SEED_ARTISTS:
        try:
            etree_docs = _search(f'collection:(etree) AND creator:"{artist}"')
            time.sleep(REQUEST_DELAY)
            aj_docs = _search(f'collection:(aadamjacobs) AND creator:"{artist}"', rows=9999)
            time.sleep(REQUEST_DELAY)
        except Exception as e:
            print(f"  {artist}: FAILED ({e}) — skipping this artist, not the whole run")
            continue
        aj_ids = {d["identifier"] for d in aj_docs}
        new_docs = [d for d in etree_docs if d["identifier"] not in aj_ids]
        print(f"  {artist}: {len(etree_docs)} in Live Music Archive, "
              f"{len(aj_ids)} already in Chicago Tape Guy, {len(new_docs)} new")
        docs.extend(new_docs)

    # de-dupe across artists in case of an identical identifier surfacing
    # under more than one creator credit (a real possibility with
    # multi-artist bills) — last one wins, doesn't matter which.
    by_id = {d["identifier"]: d for d in docs}
    docs = list(by_id.values())

    tmp = INDEX_CACHE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(docs, f)
    os.replace(tmp, INDEX_CACHE_FILE)
    print(f"\nSaved {len(docs)} shows across {len(SEED_ARTISTS)} artists to {INDEX_CACHE_FILE}")
    return docs


if __name__ == "__main__":
    fetch_index()
