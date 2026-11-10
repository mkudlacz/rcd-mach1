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

# Seed roster, revised 2026-11-09 after Matt's review of the Keep/Cut/Add
# page (`live_from_the_archive_review.html`) — real exact-match + real-date
# verified counts, not raw search-hit counts (see this file's own docstring
# for why that distinction matters — it's the whole reason the original
# 24-artist list needed fixing). 11 of the original roster kept, The
# Beatles cut (only 1 real show), 26 new artists added from a full sweep
# of Matt's Pocket Protest tracklists + his entire Apple Music library
# (978 candidate names checked, not just a first-pass top-150 cut).
# Wire/Talking Heads/The Fall/Television/Luna/James Brown/Nico/R.E.M./
# Nirvana/Weezer/Love dropped entirely — zero genuine shows, their whole
# apparent presence was tribute acts and name-overlap noise (see BACKLOG.md
# for the full story). Comedy-music (not pure standup) kept per Matt's
# explicit call: "keep reggie watts and any other comedy-music like
# tenacious d etc." Weird Al / Flight of the Conchords / The Lonely
# Island / Bad Lip Reading were checked and have zero etree presence —
# not included, not an oversight. Grateful Dead is ~9,983 shows alone,
# about 6x the rest of the roster combined — a deliberate inclusion
# Matt made with that scale called out explicitly beforehand, not a
# surprise.
SEED_ARTISTS = [
    "Mogwai", "Built to Spill", "Mudhoney", "Spoon", "Calexico", "Minutemen",
    "Mission of Burma", "Fugazi", "The Walkmen", "Reggie Watts", "Tenacious D",
    "Grateful Dead", "Ween", "My Morning Jacket", "Camper Van Beethoven",
    "Meat Puppets", "Low", "Elliott Smith", "The National", "Death Cab for Cutie",
    "Andrew Bird", "The Decemberists", "fIREHOSE", "Pinback", "The Black Angels",
    "Sharon Van Etten", "Black Mountain", "Thinking Fellers Union Local 282",
    "Real Estate", "Rogue Wave", "The Sweetback Sisters", "Two Gallants",
    "Liars", "Mike Watt", "Gomez", "Butthole Surfers", "John Vanderslice",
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


def _creator_matches(doc, seed_artist):
    """Real bug found live 2026-11-09 (Matt: "Popular in the Archive
    shows aren't loading" — the actual symptom was the #1 Popular item
    having no playable tracks): archive.org's creator-field search is
    token-matched, not exact-string, so `creator:"Wire"` also matches any
    show whose creator merely CONTAINS the word "wire" — "Wood & Wire",
    "Chicken Wire Empire", "Crow Spoon Creek" for seed "Spoon", "Love
    Canon"/"Love Spirals Downwards" for seed "Love", etc. Measured scope
    on the real 2026-11-09 pull: 931 of 2493 fetched docs (37%) were
    wrong-artist contamination this way, plus 55 of those were bare IA
    artist-landing-page items (identifier/title/creator all literally
    just the artist's name, no date/venue at all) that sort straight to
    the top of Popular by raw download count — that's the item with no
    real tracks a user would hit first.

    Fix is a strict post-fetch exact-match filter, deliberately
    conservative: a `creator` that's a list (a real multi-artist-bill
    show) matches if ANY element equals the seed name exactly; a
    `creator` that's a single string matches only on an exact (trimmed,
    case-insensitive) match to the whole field — no splitting on
    commas/ampersands to catch messier tag-dump creator fields (e.g. one
    real Mogwai show had `creator: "Mogwai, post-rock, bootleg, flac"`),
    since that same splitting approach is exactly what let "Wood & Wire"
    back in for seed "Wire". Losing a handful of oddly-tagged real shows
    is the right tradeoff against letting hundreds of wrong bands back
    in — this app is specifically Matt's hand-picked roster, not
    "anything vaguely related.\""""
    seed_norm = seed_artist.strip().lower()
    creator = doc.get("creator")
    candidates = creator if isinstance(creator, list) else [creator]
    return any((c or "").strip().lower() == seed_norm for c in candidates)


# Per-artist popularity cap — Matt, 2026-11-09, right after seeing Grateful
# Dead's real count (9,981 shows, ~6x the rest of the 37-artist roster
# combined): "just give me the top 10% of the dead, by popularity, across
# their career." A plain global sort-by-downloads-then-slice, deliberately
# NOT stratified by era/year first — "across their career" means the cut
# is made over the whole catalog at once, not a fixed quota per year that
# would force in weak shows from a thin year just to hit a per-year count.
POPULARITY_CAP = {"Grateful Dead": 10}  # artist -> keep only the top N percent by downloads


def fetch_index():
    docs = []
    print(f"Building index for {len(SEED_ARTISTS)} seed artists...")
    for artist in SEED_ARTISTS:
        try:
            etree_docs_raw = _search(f'collection:(etree) AND creator:"{artist}"')
            time.sleep(REQUEST_DELAY)
            aj_docs = _search(f'collection:(aadamjacobs) AND creator:"{artist}"', rows=9999)
            time.sleep(REQUEST_DELAY)
        except Exception as e:
            print(f"  {artist}: FAILED ({e}) — skipping this artist, not the whole run")
            continue
        # Second, separate filter beyond _creator_matches(): some IA items
        # have creator EXACTLY equal to the seed artist name and still
        # aren't a real show — bare artist-landing-page items (identifier,
        # title, AND creator all literally just e.g. "Mogwai", no date at
        # all), which float to the top of Popular by raw download count
        # since that count is apparently an aggregate, not a per-recording
        # stat. Every genuine individual concert recording sampled while
        # building this has a real date; requiring one is simple and safe.
        etree_docs = [d for d in etree_docs_raw if _creator_matches(d, artist) and d.get("date")]
        rejected = len(etree_docs_raw) - len(etree_docs)
        aj_ids = {d["identifier"] for d in aj_docs}
        new_docs = [d for d in etree_docs if d["identifier"] not in aj_ids]
        cap_note = ""
        if artist in POPULARITY_CAP:
            pct = POPULARITY_CAP[artist]
            new_docs.sort(key=lambda d: d.get("downloads") or 0, reverse=True)
            keep_n = max(1, len(new_docs) * pct // 100)
            dropped = len(new_docs) - keep_n
            new_docs = new_docs[:keep_n]
            cap_note = f", capped to top {pct}% by downloads ({dropped} dropped)"
        print(f"  {artist}: {len(etree_docs_raw)} raw hits, {rejected} rejected as wrong-artist, "
              f"{len(etree_docs)} real, {len(aj_ids)} already in Chicago Tape Guy, {len(new_docs)} new{cap_note}")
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
