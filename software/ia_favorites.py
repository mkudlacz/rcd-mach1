#!/usr/bin/env python3
"""Browse Matt's favorited Internet Archive concerts (No Tape Left Behind /
aadamjacobs collection) in an iPod-style column view: Browse encoder scrolls
artists, press drills into that artist's years, press again into that
year's shows, press again starts playing that show one track at a time.
Once a show is playing, turning Browse skips directly to the next/previous
track (no press needed) and the screen shows "Track N of M" instead of a
cycling animation. A separate dedicated Back button (its own encoder's SW
terminal, GPIO24 — moved off the WM8960 HAT's spare GPIO17 pin, 2026-09-20)
backs out a level — Tracks to Shows to Years to Artists.
Volume's mute is disabled for now since that encoder's VCC still isn't
wired (noisy without it). Real artist/venue/artwork pulled live from IA's
own metadata API — nothing here is invented. Not the real app — a bring-up
test."""
import sys
import os
import re
import json
import math
import random
import time
import datetime
import urllib.request
import subprocess
import threading
import traceback
import http.server
sys.path.append('/home/rcd_admin/LCD_Module_RPI_code/RaspberryPi/python')
from lib import LCD_2inch
from PIL import Image, ImageDraw, ImageFont
from gpiozero import RotaryEncoder, Button
from signal import pause
import signal

_SOFTWARE_DIR = os.path.dirname(os.path.abspath(__file__))

# Structured logging (Matt 2026-09-19: "what do we want the logs to
# capture") — one JSON object per line, readable in a terminal/tail and
# reliably parseable by another script later. Same pattern as
# station_browser.py — see that file's comment for the full reasoning.
current_input_source = "system"


def log_event(event, **fields):
    entry = {
        "ts": datetime.datetime.now().isoformat(timespec="seconds"),
        "event": event,
        "source": current_input_source,
        **fields,
    }
    print(json.dumps(entry))

# Favorited concert IDs live in ia_favorite_shows.json (next to this
# script), not hardcoded here — same pattern as station_browser.py's
# stations.json, for the same reason: easy to edit without touching code,
# no drift risk from a giant inline literal (Matt 2026-09-16). Deliberately
# NOT named favorites.json — station_browser.py already owns that filename
# for its own starred-stations list, and the two scripts share a working
# directory; a same-named file here silently clobbered it once already.
FAVORITES_PATH = os.path.join(_SOFTWARE_DIR, "ia_favorite_shows.json")
with open(FAVORITES_PATH) as f:
    FAVORITE_IDS = json.load(f)

# A SEPARATE, on-device-built favorites list — starred while playing, like
# Pocket Protest's own Favorites (core.py's Favorites class), not the
# curated read-only list just above. Named "starred" internally (matching
# station_browser.py's own precedent for this exact feature) specifically
# so it doesn't collide with FAVORITES_PATH/FAVORITE_IDS above, which mean
# something different — the same filename-collision class of bug already
# hit once for real this project (see the FAVORITES_PATH comment) is why
# this isn't just "favorites2.json" or similar. Matt, 2026-09-24: rename
# the old "Favorites" treetop item to "Artists" (that's what it actually
# is) and give this new mechanism the "Favorites" label instead.
STARRED_PATH = os.path.join(_SOFTWARE_DIR, "ia_favorites_starred.json")


def load_starred():
    try:
        with open(STARRED_PATH) as f:
            return set(json.load(f))
    except Exception:
        return set()


def save_starred():
    try:
        with open(STARRED_PATH, "w") as f:
            json.dump(sorted(STARRED_IDS), f)
    except Exception as e:
        print("Warning: could not write ia_favorites_starred.json:", e)


STARRED_IDS = load_starred()


def is_starred(identifier):
    return identifier in STARRED_IDS


# Device-local play count, separate from IA's own global "downloads" stat
# already fetched per show (see FAVORITES_PATH/advancedsearch.php above) —
# Matt, 2026-10-24: "add playcount to the ticker. keep the count of plays
# from all IA users, but then add [an]other count of plays on the device.
# e.g., XXX plays (all) and YYY plays (you)." Counted per show (once per
# play_show() call, not per track within it), matching what IA's own
# "downloads" stat actually measures — apples to apples.
PLAY_COUNTS_PATH = os.path.join(_SOFTWARE_DIR, "ia_play_counts.json")


def load_play_counts():
    try:
        with open(PLAY_COUNTS_PATH) as f:
            return json.load(f)
    except Exception:
        return {}


def save_play_counts():
    try:
        with open(PLAY_COUNTS_PATH, "w") as f:
            json.dump(PLAY_COUNTS, f)
    except Exception as e:
        print("Warning: could not write ia_play_counts.json:", e)


PLAY_COUNTS = load_play_counts()


def record_play(identifier):
    PLAY_COUNTS[identifier] = PLAY_COUNTS.get(identifier, 0) + 1
    save_play_counts()


# "Recently played" at the treetop root, browser-history style — Matt,
# 2026-10-31: "recently played as a list at the root of every app...
# this is not analytics as much as it is browser history. simple, sorted
# from most recent to least recent... if something was played multiple
# times, make it unique and place it in the list based on last played."
# One timestamp per show, overwritten on every play — not a count (that's
# PLAY_COUNTS above, a separate, already-shipped feature) and not a log
# of every play event.
RECENTLY_PLAYED_PATH = os.path.join(_SOFTWARE_DIR, "ia_recently_played.json")


def load_recently_played():
    try:
        with open(RECENTLY_PLAYED_PATH) as f:
            return json.load(f)
    except Exception:
        return {}


def save_recently_played():
    try:
        with open(RECENTLY_PLAYED_PATH, "w") as f:
            json.dump(RECENTLY_PLAYED, f)
    except Exception as e:
        print("Warning: could not write ia_recently_played.json:", e)


RECENTLY_PLAYED = load_recently_played()


def record_show_played(identifier):
    RECENTLY_PLAYED[identifier] = time.time()
    save_recently_played()


# Tape-deck sound cues (Matt, 2026-11-01: "every time you started a show...
# you heard [a tape being inserted]... every time you stopped a show (or
# the last track concluded) it played [a tape deck's door being opened]...
# quick and unobtrusive... it will just happen and not change any part of
# what they've selected"). Both clips are ~1.1s. Fire-and-forget, same
# convention as launcher_server.py's boot chime — a separate mpg123
# process, never tracked in current_proc/watch_track()'s state machine, so
# it can't interfere with resume points, natural-end detection, or
# anything else that cares what's "really" playing.
TAPE_START_PATH = os.path.join(_SOFTWARE_DIR, "ctg_tape_start.mp3")
TAPE_END_PATH = os.path.join(_SOFTWARE_DIR, "ctg_tape_end.mp3")


def play_tape_sound(path):
    """Fire-and-forget, but still reaped — confirmed live the first
    version left a zombie `[mpg123] <defunct>` process behind every
    single time (Popen() with nothing ever calling .wait()/.poll() on
    it doesn't collect the exit status once the ~1.1s clip finishes).
    One zombie is nothing, but this fires on every show start/end, not
    once per boot like launcher_server.py's boot chime — a real
    listening session would accumulate dozens. A tiny daemon thread
    just to wait() it keeps this fully non-blocking for the caller
    while still cleaning up after itself."""
    if not os.path.exists(path):
        return
    proc = subprocess.Popen(["mpg123", "-q", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    threading.Thread(target=proc.wait, daemon=True).start()


def recently_played_shows():
    all_shows = {d["identifier"]: d for shows in artists.values() for d in shows}
    ids = sorted(RECENTLY_PLAYED, key=RECENTLY_PLAYED.get, reverse=True)
    return [all_shows[i] for i in ids if i in all_shows]


# "Shows you starred but never finished" — Matt, 2026-10-24, one of three
# simple heuristics he asked for across the project ("love all of the
# simple heuristics. let's do all of them" — scoped to this app only,
# "don't implement that for the other two apps"). A show counts as
# finished when its *last* track ends on its own (see watch_track()'s
# should_advance check below) — not when the user just stops listening or
# backs out mid-show, which leaves nothing recorded here at all, same as
# "never played" would.
COMPLETED_SHOWS_PATH = os.path.join(_SOFTWARE_DIR, "ia_completed_shows.json")


def load_completed_shows():
    try:
        with open(COMPLETED_SHOWS_PATH) as f:
            return set(json.load(f))
    except Exception:
        return set()


def save_completed_shows():
    try:
        with open(COMPLETED_SHOWS_PATH, "w") as f:
            json.dump(sorted(COMPLETED_SHOW_IDS), f)
    except Exception as e:
        print("Warning: could not write ia_completed_shows.json:", e)


COMPLETED_SHOW_IDS = load_completed_shows()


def record_show_completed(identifier):
    if identifier not in COMPLETED_SHOW_IDS:
        COMPLETED_SHOW_IDS.add(identifier)
        save_completed_shows()


def unfinished_favorites_shows():
    return [d for d in starred_shows() if d["identifier"] not in COMPLETED_SHOW_IDS]


# Resume points — {show identifier: track index} for a show you stepped
# away from mid-play (Matt, 2026-10-05: "it could just return the user to
# the beginning of the track that was playing"). Restored 2026-10-31
# after being stripped 2026-10-05 — Matt: "bring chicago tape guy back."
# Simpler than Pocket Protest's elapsed-seconds version since there's no
# in-track seek here — just remember which track, then play_track()
# starts a fresh mpg123 process on that track directly. That also means
# none of Pocket Protest's mpv-IPC seek races apply here at all — no
# socket, no async confirmation, nothing to retry.
RESUME_PATH = os.path.join(_SOFTWARE_DIR, "ia_favorites_resume.json")


def load_resume_points():
    try:
        with open(RESUME_PATH) as f:
            return json.load(f)
    except Exception:
        return {}


def save_resume_points():
    try:
        tmp = RESUME_PATH + ".tmp"
        with open(tmp, "w") as f:
            json.dump(RESUME_POINTS, f)
        os.replace(tmp, RESUME_PATH)
    except Exception as e:
        print("Warning: could not write ia_favorites_resume.json:", e)


RESUME_POINTS = load_resume_points()

# Real bug found 2026-10-05 (Matt: "chicago tape guy hangs when you return
# to a show with play data — the whole list is frozen"): play_track() —
# called on *every single detent* while turning Browse to skip through a
# show's tracks, the app's core "scroll to skip" interaction — used to
# call set_resume_point() synchronously, writing to disk, *while holding
# playback_lock*, the same lock watch_track()'s background thread needs.
# Spin the dial through a 20+ track show and every detent queued a real
# SD-card write behind that lock — not a true deadlock, but a worsening
# backlog of lock waits that reads exactly like "frozen, can't do
# anything." Fixed by debouncing the actual disk write off the hot path
# entirely: the in-memory dict updates instantly (so get/has_resume_point
# are always correct immediately), but the write to disk only fires
# after RESUME_SAVE_DEBOUNCE seconds of no further track changes, on its
# own thread, never inside playback_lock.
RESUME_SAVE_DEBOUNCE = 2.0
_resume_save_timer = None


def _flush_resume_save():
    global _resume_save_timer
    _resume_save_timer = None
    save_resume_points()


def set_resume_point(identifier, track_index, total_tracks):
    global _resume_save_timer
    RESUME_POINTS[identifier] = {"track": track_index, "of": total_tracks}
    if _resume_save_timer is not None:
        _resume_save_timer.cancel()
    _resume_save_timer = threading.Timer(RESUME_SAVE_DEBOUNCE, _flush_resume_save)
    _resume_save_timer.daemon = True
    _resume_save_timer.start()


def get_resume_point(identifier):
    """Returns the track index to resume at, or None. RESUME_POINTS
    stores {"track": idx, "of": total_tracks} per show — tolerates a
    bare int too (the original 2026-10-05 format, briefly also what
    2026-10-31's restoration first used again before this same-day
    follow-up) so a leftover old-format entry on disk doesn't crash."""
    point = RESUME_POINTS.get(identifier)
    if point is None:
        return None
    return point["track"] if isinstance(point, dict) else point


def resume_fraction(identifier):
    """0-1 progress for the visual cue on a show row — same proportional
    sliver Pocket Protest's own resume indicator uses, added 2026-10-31
    (Matt: "why not just use the same indicator as in TIIAP and show a
    yellow progress line that is scaled to x of y tracks"). Unlike Pocket
    Protest, which already has duration_seconds for every episode in its
    static episodes.json, a show's total track count here isn't known
    without fetching its metadata — but set_resume_point() captures it
    for free at the moment it's called (len(current_tracks) is already
    in hand), so no extra per-row fetch is needed to size this."""
    point = RESUME_POINTS.get(identifier)
    if not isinstance(point, dict):
        return None  # bare-int legacy entry — no "of" to compute a fraction from
    total = point.get("of")
    if not total:
        return None
    return max(0.0, min(1.0, point["track"] / total))


def clear_resume_point(identifier):
    """Not debounced — this only fires once per full show completion
    (watch_track() reaching the real end with nothing queued after it),
    nowhere near the hot per-detent path set_resume_point() is on, so an
    immediate write costs nothing. Also cancels any pending debounced
    save so a delayed write can't resurrect a track index for a show
    that just legitimately finished."""
    global _resume_save_timer
    if _resume_save_timer is not None:
        _resume_save_timer.cancel()
        _resume_save_timer = None
    if identifier in RESUME_POINTS:
        del RESUME_POINTS[identifier]
    save_resume_points()


def toggle_starred(identifier):
    if identifier in STARRED_IDS:
        STARRED_IDS.discard(identifier)
        save_starred()
        return False
    STARRED_IDS.add(identifier)
    save_starred()
    return True


def starred_shows():
    all_shows = [d for shows in artists.values() for d in shows]
    return sorted((d for d in all_shows if d["identifier"] in STARRED_IDS), key=lambda d: d.get("date") or "")


def artist_of(d):
    artist = d.get("creator") or "Unknown Artist"
    return artist[0] if isinstance(artist, list) else artist


# Discover, 2026-09-24 — four flat lists over the SAME curated set
# (artists.values(), not the full IA collection — that full-collection
# version is a real, separately-scoped idea, deliberately held for later,
# see project memory) — each one small enough to actually browse with a
# rotary encoder. Real thresholds, not guesses: pulled live against the
# actual 415-show curated set before picking these.
POPULAR_PERCENTILE = 20  # top 20% by downloads ≈ 83 shows (≥2,715 downloads) on the real data
NEW_WINDOW_DAYS = 90     # ≈90 shows on the real data — comparable size to Popular


def today_in_archive_shows():
    today = datetime.date.today()
    key = f"{today.month:02d}-{today.day:02d}"
    all_shows = [d for shows in artists.values() for d in shows]
    return sorted((d for d in all_shows if (d.get("date") or "")[5:10] == key), key=lambda d: d.get("date") or "")


def popular_shows():
    all_shows = [d for shows in artists.values() for d in shows]
    ranked = sorted(all_shows, key=lambda d: d.get("downloads") or 0, reverse=True)
    n = max(1, len(ranked) * POPULAR_PERCENTILE // 100)
    return ranked[:n]


def new_to_archive_shows():
    all_shows = [d for shows in artists.values() for d in shows]
    dated = [d for d in all_shows if d.get("addeddate")]
    if not dated:
        return []
    latest = max(d["addeddate"][:10] for d in dated)
    cutoff = (datetime.date.fromisoformat(latest) - datetime.timedelta(days=NEW_WINDOW_DAYS)).isoformat()
    return sorted((d for d in dated if d["addeddate"][:10] >= cutoff), key=lambda d: d["addeddate"], reverse=True)


def mmddyy(date_key):
    """'2026-06-14' -> '06/14/26' — Matt, 2026-09-24, for the New-to-the-
    Archive date submenu and its breadcrumb."""
    try:
        d = datetime.date.fromisoformat(date_key)
        return d.strftime("%m/%d/%y")
    except Exception:
        return date_key


def new_to_archive_dates():
    """Distinct addeddate values (YYYY-MM-DD) within the New window, most
    recent first — new_to_archive_shows() is already sorted that way, so
    this just de-dupes in place rather than re-sorting."""
    seen = []
    for d in new_to_archive_shows():
        key = d["addeddate"][:10]
        if key not in seen:
            seen.append(key)
    return seen


def new_to_archive_shows_for_date(date_key):
    return [d for d in new_to_archive_shows() if d["addeddate"][:10] == date_key]


def based_on_favs_shows():
    """More shows by artists you've already starred, excluding the
    starred shows themselves — the only "recommendation" signal available
    from a single hand-curated collection with no cross-user data."""
    starred = starred_shows()
    fav_artists = {artist_of(d) for d in starred}
    starred_ids = {d["identifier"] for d in starred}
    all_shows = [d for shows in artists.values() for d in shows]
    result = [d for d in all_shows if d["identifier"] not in starred_ids and artist_of(d) in fav_artists]
    return sorted(result, key=lambda d: d.get("date") or "")


# key -> (menu label, list-builder). "today" is inserted conditionally by
# discover_menu_kinds() below (per Matt, 2026-09-24: suppress it entirely
# on days with nothing, rather than show an empty "(empty)" screen for
# what would usually be a 0-1 item list on this curated set's real date
# spread) — its position in *this* dict doesn't matter, only the order
# discover_menu_kinds() returns.
FLAT_LISTS = {
    "starred": ("Favorites", starred_shows),
    "today": ("Today in the Archive", today_in_archive_shows),
    "popular": ("Popular in the Archive", popular_shows),
    "new": ("New to the Archive", new_to_archive_shows),
    "based_on_favs": ("Based on Your Favs", based_on_favs_shows),
    "unfinished_favs": ("Unfinished Favorites", unfinished_favorites_shows),
    "recently_played": ("Recently Played", recently_played_shows),
}


def discover_menu_kinds():
    """Order is Matt's own call, 2026-09-24: Based on Your Favs, Today (if
    any), Popular, New. Unfinished Favorites added 2026-10-24 right after
    Based on Your Favs — both are favorites-derived, so they sit together;
    suppressed when empty, same "don't show an empty list" rule Today
    already follows (every starred show finished, or nothing starred yet,
    are both common early/steady states, not exceptions worth a blank
    screen)."""
    kinds = ["based_on_favs"]
    if unfinished_favorites_shows():
        kinds.append("unfinished_favs")
    if today_in_archive_shows():
        kinds.append("today")
    kinds += ["popular", "new"]
    return kinds


CACHE_DIR = os.path.expanduser("~/ia_art_cache")
os.makedirs(CACHE_DIR, exist_ok=True)

INDEX_CACHE_FILE = os.path.expanduser("~/ia_index_cache.json")
INDEX_CACHE_MAX_AGE = 7 * 24 * 3600  # refresh weekly; the collection grows over time

VENUE_CACHE_FILE = os.path.expanduser("~/ia_venue_cache.json")  # permanent — see build_venue_cache()

# Historical weather for a show's date, and "on this day" Chicago history —
# same two data sources NTLB's "On This Date" section uses (app.js,
# fetchDayContext). Both permanent caches, same reasoning as the venue
# cache: a date in the past isn't going to change.
DAY_WEATHER_CACHE_FILE = os.path.expanduser("~/ia_day_weather_cache.json")
_day_weather_cache = {}
if os.path.exists(DAY_WEATHER_CACHE_FILE):
    with open(DAY_WEATHER_CACHE_FILE) as f:
        _day_weather_cache = json.load(f)

with open(os.path.join(_SOFTWARE_DIR, "chicago-history.json")) as f:
    CHICAGO_HISTORY = json.load(f)

# Same WMO weather-code table station_browser.py already uses and has
# proven against real data — not re-derived.
WEATHER_CODE_TEXT = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Dense drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow",
    80: "Rain showers", 81: "Rain showers", 82: "Violent showers",
    95: "Thunderstorm",
}


def ensure_day_weather_fresh(date_key):
    """Non-blocking, same pattern as station_browser.py's own
    ensure_weather_fresh — kick off a background fetch and return
    immediately; the view shows a loading placeholder until the cache
    actually has this date."""
    if date_key not in _day_weather_cache:
        threading.Thread(target=fetch_day_weather, args=(date_key,), daemon=True).start()


def fetch_day_weather(date_key):
    """Historical weather for one date — Open-Meteo's *archive* API, not
    the forecast API station_browser.py's own weather widget uses, since
    this needs a specific date in the past rather than "now". Same fixed
    Chicago coordinate NTLB's own call uses. Permanent cache; only ever
    hits the network for a date not seen before."""
    if date_key in _day_weather_cache:
        return _day_weather_cache[date_key]
    result = None
    try:
        url = (
            "https://archive-api.open-meteo.com/v1/archive"
            f"?latitude=41.8781&longitude=-87.6298&start_date={date_key}&end_date={date_key}"
            "&daily=temperature_2m_max,weathercode,sunset&timezone=America%2FChicago&temperature_unit=fahrenheit"
        )
        with urllib.request.urlopen(url, timeout=15) as r:
            data = json.load(r)
        hi = data["daily"]["temperature_2m_max"][0]
        if hi is not None:
            code = data["daily"]["weathercode"][0]
            condition = WEATHER_CODE_TEXT.get(code, "—")
            sunset_dt = datetime.datetime.fromisoformat(data["daily"]["sunset"][0])
            sunset_str = sunset_dt.strftime("%I:%M %p").lstrip("0")
            result = {"temp": f"{round(hi)}°F", "condition": condition, "sunset": sunset_str}
    except Exception as e:
        print(f"Day-weather fetch failed for {date_key}: {e}")
    _day_weather_cache[date_key] = result
    try:
        with open(DAY_WEATHER_CACHE_FILE, "w") as f:
            json.dump(_day_weather_cache, f)
    except Exception as e:
        print("Warning: could not write day-weather cache:", e)
    return result


def chicago_history_for(date_key):
    """chicago-history.json entries are lists (a date can have >1 entry) —
    NTLB just joins them; here, one per cycle is plenty for a small
    screen, so the first entry only, with its leading "YYYY · " trimmed
    the same way NTLB's own rendering does."""
    entries = CHICAGO_HISTORY.get(date_key)
    if not entries:
        return None
    entry = entries[0] if isinstance(entries, list) else entries
    return re.sub(r"^\d{4}\s*·\s*", "", entry)

# Venue -> Chicago neighborhood data, straight from the NTLB web app
# (Internetarchiveplayer/js/chibar-venues.json, venue-overrides.json) — not
# reimplemented, the actual same files, kept next to this script.
with open(os.path.join(_SOFTWARE_DIR, "chibar-venues.json")) as f:
    _CHIBAR_RAW = json.load(f)
with open(os.path.join(_SOFTWARE_DIR, "venue-overrides.json")) as f:
    VENUE_OVERRIDES = json.load(f)

# NTLB excludes these non-neighborhood buckets from the scraped data —
# same SKIP set as app.js's own loader.
_CHIBAR_SKIP = {"Gone But Not Forgotten", "South Side", "Suburbs", "Beyond"}
CHIBAR = {k: v for k, v in _CHIBAR_RAW.items() if v.get("neighborhood") not in _CHIBAR_SKIP}


def normalize_venue_name(name):
    """Direct port of NTLB's own normalizeVenueName (app.js) — same
    normalization, so the same lookup keys match."""
    name = (name or "").lower()
    name = re.sub(r"^the\s+", "", name)
    name = re.sub(r"['‘’\"\.,:;!&\-]", "", name)
    name = re.sub(r"\s+", " ", name)
    return name.strip()


def get_venue_neighborhood(venue_name):
    """Direct port of NTLB's own getVenueNeighborhood (app.js): hand-
    curated overrides first, then exact match, then a starts-with fuzzy
    match (guarded to keys of at least 5 chars to avoid short-key false
    positives, e.g. "Metro" -> "Metropolis")."""
    key = normalize_venue_name(venue_name)
    if not key:
        return None
    if key in VENUE_OVERRIDES:
        return VENUE_OVERRIDES[key]["neighborhood"]
    if key in CHIBAR:
        return CHIBAR[key]["neighborhood"]
    if len(key) >= 5:
        for k, v in VENUE_OVERRIDES.items():
            if k.startswith(key) or key.startswith(k):
                return v["neighborhood"]
        for k, v in CHIBAR.items():
            if k.startswith(key) or key.startswith(k):
                return v["neighborhood"]
    return None

FONT_PATH = '/home/rcd_admin/LCD_Module_RPI_code/RaspberryPi/python/Font/Inter.ttf'
GOLD = (201, 162, 39)
ORANGE = (214, 122, 40)  # same value as station_browser.py's LIVE_ORANGE — re-added 2026-09-13 for the
                          # progress box's "N of M" label, matching how station_browser.py uses orange
NOW_PLAYING_BAND = (51, 51, 51)  # "80% grey" (print convention: 80% black) — replaces the orange band, 2026-09-13
DIM = (140, 140, 140)
FAINT = (90, 90, 90)
WHITE = (235, 235, 235)
BG = (17, 17, 17)
BORDER_COLOR = (48, 44, 34)
WIDGET_BORDER_COLOR = (50, 50, 50)  # same as station_browser.py's widget boxes
SCREEN_W = 320  # landscape card width — 2" panel (240x320 native portrait), was 280 on the 1.69" (240x280)
PAD = 22
BORDER_INSET = 8

# Breadcrumb — ported from station_browser.py verbatim (same PAD, same
# constants), added to Now Playing 2026-09-23 per Matt. Carries "N of M"
# off the progress bar (that label moves here once the bar itself is
# replaced with pocket_protest.py's design, which has no text on the bar).
BREADCRUMB_Y = PAD
NAV_LEFT_PAD = PAD + 8
DIVIDER_Y = BREADCRUMB_Y + 17
BREADCRUMB_ALPHA = 0.7
font_banner = None  # set lazily — get_font()/inter() isn't defined yet at this point in the file


def dim(color, alpha):
    """Blend `color` toward BG at `alpha` opacity — ported verbatim from
    station_browser.py's dim(), same reason: PIL draws flat RGB, no real
    alpha, so a dimmed color is just precomputed as a mix with BG."""
    return tuple(int(c * alpha + bg * (1 - alpha)) for c, bg in zip(color, BG))


def draw_breadcrumb(draw, segments, y_offset=0):
    """Ported from station_browser.py's draw_now_playing_breadcrumb: every
    segment but the last in dimmed grey, the last in dimmed gold. y_offset
    shifts the whole row — Now Playing centers its whole block vertically
    inside the frame (2026-09-23), 0 for every other caller."""
    global font_banner
    if font_banner is None:
        font_banner = get_font(12, weight=700)
    breadcrumb_y = BREADCRUMB_Y + y_offset
    divider_y = DIVIDER_Y + y_offset
    cx = NAV_LEFT_PAD
    for i, seg in enumerate(segments):
        if not seg:
            continue
        is_last = i == len(segments) - 1
        fill = dim(GOLD, BREADCRUMB_ALPHA) if is_last else dim(DIM, BREADCRUMB_ALPHA)
        draw.text((cx, breadcrumb_y), seg, font=font_banner, fill=fill)
        cx += draw.textlength(seg, font=font_banner)
        if not is_last:
            draw.text((cx, breadcrumb_y), "  |  ", font=font_banner, fill=dim((60, 60, 60), BREADCRUMB_ALPHA))
            cx += draw.textlength("  |  ", font=font_banner)
    draw.line([(PAD, divider_y), (SCREEN_W - PAD, divider_y)], fill=BORDER_COLOR, width=1)


def format_clock(seconds):
    seconds = max(0, int(seconds or 0))
    m, s = divmod(seconds, 60)
    return f"{m}:{s:02d}"


def draw_progress_bar(draw, box_top, box_h, frac, remaining_label, paused=False):
    """Same design as pocket_protest.py's draw_progress_bar (render.py) —
    GOLD fill over NOW_PLAYING_BAND grey, no separate playhead marker, time
    remaining as grey text right-justified inside the bar. Ported 2026-09-23
    per Matt: "replaces the current progress bar with the same design".
    paused=True turns the fill the same DIM grey as the time-remaining label,
    exactly as pocket_protest.py's does (2026-09-30)."""
    bar_left, bar_right = PAD, SCREEN_W - PAD
    bar_bottom = box_top + box_h
    draw.rounded_rectangle([(bar_left, box_top), (bar_right, bar_bottom)], radius=box_h // 2, fill=NOW_PLAYING_BAND)
    fill_right = bar_left + frac * (bar_right - bar_left)
    if frac > 0:
        draw.rounded_rectangle([(bar_left, box_top), (fill_right, bar_bottom)], radius=box_h // 2,
                               fill=DIM if paused else GOLD)

    label_font = get_font(11, weight=600)
    label_w = draw.textlength(remaining_label, font=label_font)
    label_h = line_height(label_font)
    inset = 8
    draw.text((bar_right - inset - label_w, box_top + (box_h - label_h) / 2),
              remaining_label, font=label_font, fill=DIM)


TAPE_HUB_R = 18  # was 9 — Matt, 2026-09-24: "the hub sizes are too small clearly"
TAPE_MAX_R = 46
TAPE_SPINDLE_R = 10       # the smaller, whiter inner circle the teeth ring
TAPE_TOOTH_COUNT = 3
TAPE_TOOTH_LEN = 5        # how far a tooth pokes past the spindle, must stay inside TAPE_HUB_R
TAPE_TOOTH_WIDTH = 3
TAPE_SPIN_DEG_PER_SEC = 6  # baseline rate for an all-the-way-empty reel (r=TAPE_HUB_R) — see _reel_angular_velocity
TAPE_SPIN_MAX_DT = 2.0  # clamp a long gap between draws so unpausing/resuming never shows a catch-up jump

_reel_angle_left = 0.0
_reel_angle_right = 0.0
_reel_last_tick = None


def _reel_angular_velocity(side_frac):
    """Degrees/sec for a reel whose tape-covered share of the total is
    side_frac (0=empty hub only, 1=full). Real cassette physics: linear
    tape speed past the playback head is constant, so angular velocity is
    inversely proportional to the reel's current radius — a nearly-empty
    reel spins visibly faster than a nearly-full one. Matt, 2026-10-04:
    "make the rotation of the hub more consistent with the speed of an
    actual cassette tape." Calibrated so an empty reel (r=TAPE_HUB_R) spins
    at exactly TAPE_SPIN_DEG_PER_SEC, same visual speed as before this
    change for the extreme case; a full reel spins slower in proportion."""
    r = math.sqrt(TAPE_HUB_R ** 2 + side_frac * (TAPE_MAX_R ** 2 - TAPE_HUB_R ** 2))
    return TAPE_SPIN_DEG_PER_SEC * TAPE_HUB_R / r


def draw_tape_reels(draw, cx_left, cx_right, cy, frac):
    """Reel-to-reel homage (Matt, 2026-09-24): show progress through the
    WHOLE show — not the current track's own position, that's what the
    bottom slider is for — as tape migrating from a left supply reel to a
    right take-up reel. frac = completed-tracks / total, so both circles
    only actually change size once per track boundary (current_track_index
    ticking over), even though this draws on every progress-bar redraw —
    same value in, same pixels out, no real flicker cost either way.

    Physically-plausible sizing: a constant hub radius (TAPE_HUB_R, the
    spindle, always visible even on an "empty" reel) plus a tape-covered
    outer radius whose *area* (not radius) scales with that reel's share
    of the total tape — area, not radius, is what's conserved as tape
    winds from one reel to the other. Drawn low-alpha and BEFORE the text
    lines so title/date text stays fully readable on top, same trick as
    station_browser.py's dim().

    Sprocket detail (2026-09-24, per Matt's real-cassette reference photo):
    a smaller, brighter spindle circle sits inside the static hub disc,
    with TAPE_TOOTH_COUNT small radial teeth — this inner assembly slowly
    spins counter-clockwise, tied to wall-clock time (so it only visibly
    turns while draw_tracks_view is actually being called, i.e. while
    something's playing — same once-a-second tick as everything else
    here). The outer hub disc itself stays static, only the spindle+teeth
    rotate, matching a real cassette's drive-pin sprocket spinning inside
    an otherwise-still reel hub."""
    outer_color = dim(DIM, 0.20)  # 0.14 -> 0.24 -> 0.20 — Matt, 2026-09-24: "reduce opacity ... slightly"
    # Hub (the ring) now takes the spindle's old darker tone; the spindle
    # itself (the part that actually spins) goes nearly invisible against
    # BG — Matt, 2026-09-24: "almost the same black as the background,
    # maybe 5-10% difference," "turn the original hub into the current
    # color of the inner circle." Teeth inherit spindle_color below, so
    # they go just as subtle.
    hub_color = dim(DIM, 0.30)
    spindle_color = dim(WHITE, 0.08)  # near-invisible but not flush with BG — the flush version made the teeth disappear too, rolled back 2026-09-24
    # Negative rate: with screen y pointing down, an *increasing* angle in
    # the cos/sin formula below reads as clockwise on screen — so counting
    # down is what actually looks counter-clockwise. Confirmed by rendering
    # consecutive frames and checking tooth motion, not just derived.
    #
    # Each reel keeps its own persistent angle (physically-accurate speeds
    # differ per side once frac != 0.5) and advances it by real elapsed
    # time since the last draw — frozen entirely while paused, so the tape
    # visibly "stops" instead of just slowing with the rest of the UI.
    # Matt, 2026-10-04: "make the rotation 'stop' when playback is paused."
    # _reel_last_tick is refreshed every call regardless of pause state, so
    # the first draw after unpausing sees a normal small dt, not one big
    # catch-up jump covering the whole paused duration.
    global _reel_angle_left, _reel_angle_right, _reel_last_tick
    now = time.time()
    if _reel_last_tick is not None and not paused:
        dt = max(0.0, min(now - _reel_last_tick, TAPE_SPIN_MAX_DT))
        _reel_angle_left = (_reel_angle_left - _reel_angular_velocity(1 - frac) * dt) % 360
        _reel_angle_right = (_reel_angle_right - _reel_angular_velocity(frac) * dt) % 360
    _reel_last_tick = now

    for cx, side_frac, spin_angle in ((cx_left, 1 - frac, _reel_angle_left), (cx_right, frac, _reel_angle_right)):
        r = math.sqrt(TAPE_HUB_R ** 2 + side_frac * (TAPE_MAX_R ** 2 - TAPE_HUB_R ** 2))
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=outer_color)
        draw.ellipse([cx - TAPE_HUB_R, cy - TAPE_HUB_R, cx + TAPE_HUB_R, cy + TAPE_HUB_R], fill=hub_color)
        draw.ellipse([cx - TAPE_SPINDLE_R, cy - TAPE_SPINDLE_R, cx + TAPE_SPINDLE_R, cy + TAPE_SPINDLE_R], fill=spindle_color)
        for i in range(TAPE_TOOTH_COUNT):
            a = math.radians(spin_angle + i * (360 / TAPE_TOOTH_COUNT))
            x0, y0 = cx + TAPE_SPINDLE_R * math.cos(a), cy + TAPE_SPINDLE_R * math.sin(a)
            x1, y1 = cx + (TAPE_SPINDLE_R + TAPE_TOOTH_LEN) * math.cos(a), cy + (TAPE_SPINDLE_R + TAPE_TOOTH_LEN) * math.sin(a)
            draw.line([(x0, y0), (x1, y1)], fill=spindle_color, width=TAPE_TOOTH_WIDTH)


def draw_frame_border(draw):
    draw.rounded_rectangle(
        [(BORDER_INSET, BORDER_INSET), (SCREEN_W - BORDER_INSET, 240 - BORDER_INSET)],
        radius=14, outline=BORDER_COLOR, width=2,
    )


def inter(size, weight=400, opsz=32):
    font = ImageFont.truetype(FONT_PATH, size)
    try:
        font.set_variation_by_axes([opsz, weight])
    except Exception:
        pass
    return font


font_title = inter(24, weight=800)
font_item_sel = inter(19, weight=600)
font_item = inter(19, weight=400)
font_meta = inter(14, weight=400)
font_np_date_small = inter(16, weight=600)
font_np_giant = inter(40, weight=800)
font_np_date_big = inter(34, weight=700)

_font_cache = {}


def get_font(size, weight=800):
    key = (size, weight)
    if key not in _font_cache:
        _font_cache[key] = inter(size, weight=weight)
    return _font_cache[key]


def fit_text(draw, text, max_width, max_size, min_size, weight=800, step=2):
    """Shrink font size until the rendered text fits max_width — same
    shrink-to-fit idea as the web app's own 'Time Travel' bill-card CSS
    (which does this with actual DOM measurement), just done against PIL's
    text metrics instead. Font objects are cached so repeated sizes
    (the common case — most text doesn't change every frame) don't reload
    the TTF each time."""
    size = max_size
    while size > min_size:
        font = get_font(size, weight)
        if draw.textlength(text, font=font) <= max_width:
            return font
        size -= step
    return get_font(min_size, weight)


def line_height(font):
    ascent, descent = font.getmetrics()
    return ascent + descent


def truncate_to_width(draw, text, font, max_width):
    """Pixel-measured truncation with an ellipsis, not a guessed character
    count — needed once Shows-list rows went from a plain date to
    date+venue (much more length variance than a fixed slice handles well
    for both that and artist names in the same list)."""
    if draw.textlength(text, font=font) <= max_width:
        return text
    while text and draw.textlength(text + "…", font=font) > max_width:
        text = text[:-1]
    return text + "…" if text else ""


def format_date_pretty(date_str):
    """'2026-03-05...' -> 'Wed, Mar 5, 2026' — full date with 3-char
    weekday, only used on Now Playing (Matt 2026-09-13: "only add this
    attribute here") — the Shows list uses the separate, year-less
    format_date_short below, unaffected by this."""
    try:
        d = datetime.datetime.strptime((date_str or "")[:10], "%Y-%m-%d")
        return f"{d.strftime('%a')}, {d.strftime('%b')} {d.day}, {d.year}"
    except Exception:
        return (date_str or "")[:10]


def format_date_short(date_str):
    """'2026-03-05...' -> 'Mar 5' — no year, for the Shows list, where the
    year's already shown once in the header (Artist · Year) — repeating
    it on every row would be redundant (Matt 2026-09-13)."""
    try:
        d = datetime.datetime.strptime((date_str or "")[:10], "%Y-%m-%d")
        return f"{d.strftime('%b')} {d.day}"
    except Exception:
        return (date_str or "")[:10]

BACKLIGHT_ON_DUTY = 70  # bumped from 50, Matt 2026-09-20 — auto-sleep after idle frees up
                         # real battery headroom to spend on brightness while actually on

disp = LCD_2inch.LCD_2inch()
disp.Init()
disp.clear()
disp.bl_DutyCycle(BACKLIGHT_ON_DUTY)
# Must exist before mirror.wrap() below — its should_push lambda reads this
# by name, and show() can fire as early as build_venue_cache()'s progress
# bar during startup, well before the rest of this file's backlight-sleep
# section (further down) would otherwise define it.
backlight_asleep = False
backlight_timer = None
backlight_wake_until = 0.0
import mirror
disp = mirror.wrap(disp, should_push=lambda: not backlight_asleep)


def show(canvas):
    """The single choke point every draw_*() calls instead of
    disp.ShowImage(canvas.rotate(90, expand=True)) directly. The real
    hardware push is skipped while the backlight's asleep (mirror.py's
    should_push gate), but mirror.png always gets written regardless —
    so the mirror page stays live even while the physical screen is
    dark. Same pattern as station_browser.py (Matt 2026-09-19)."""
    disp.ShowImage(canvas.rotate(90, expand=True))

print("Fetching your favorites' metadata from Internet Archive...")


def fetch_index():
    if os.path.exists(INDEX_CACHE_FILE):
        age = time.time() - os.path.getmtime(INDEX_CACHE_FILE)
        if age < INDEX_CACHE_MAX_AGE:
            print(f"Using cached collection index ({age / 3600:.1f}h old).")
            with open(INDEX_CACHE_FILE) as f:
                return json.load(f)
        print("Cached index is older than a week, refreshing...")

    url = ("https://archive.org/advancedsearch.php?q=collection:aadamjacobs"
           "&fl[]=identifier&fl[]=title&fl[]=creator&fl[]=date&fl[]=coverage&fl[]=downloads&fl[]=addeddate"
           "&rows=9999&output=json")
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            data = json.load(r)
        docs = data["response"]["docs"]
    except Exception as e:
        if os.path.exists(INDEX_CACHE_FILE):
            print(f"Fetch failed ({e}), falling back to stale cache.")
            with open(INDEX_CACHE_FILE) as f:
                return json.load(f)
        raise

    try:
        with open(INDEX_CACHE_FILE, "w") as f:
            json.dump(docs, f)
    except Exception as e:
        print("Warning: could not write index cache:", e)
    return docs


docs = fetch_index()
by_id = {d["identifier"]: d for d in docs}

artists = {}
missing = 0
for fid in FAVORITE_IDS:
    d = by_id.get(fid)
    if not d:
        missing += 1
        continue
    artist = d.get("creator") or "Unknown Artist"
    if isinstance(artist, list):
        artist = artist[0]
    artists.setdefault(artist, []).append(d)

ARTIST_NAMES = sorted(artists.keys(), key=str.lower)
for name in ARTIST_NAMES:
    artists[name].sort(key=lambda d: d.get("date", ""))

print(f"Loaded {len(ARTIST_NAMES)} artists, {sum(len(v) for v in artists.values())} shows "
      f"({missing} favorited IDs not found in the collection index).")


def artist_letters():
    """Distinct leading letters across ARTIST_NAMES, A-Z order — a name
    starting with anything else (a digit, punctuation) buckets under '#',
    though nothing in the real curated set actually needs it today."""
    def letter_of(name):
        return name[0].upper() if name[0].isalpha() else "#"
    return sorted({letter_of(n) for n in ARTIST_NAMES})


def artists_for_letter(letter):
    def letter_of(name):
        return name[0].upper() if name[0].isalpha() else "#"
    return [n for n in ARTIST_NAMES if letter_of(n) == letter]

LEVEL_TREETOP = -1  # BROWSE landing page, added 2026-09-24 — matches
                     # station_browser.py's / Pocket Protest's own top-level
                     # "BROWSE" menu convention (see their MODES/TREETOP_ITEMS
                     # + a plain "BROWSE" title). This app used to drop
                     # straight into Artists with nothing above it.
# "Favorites" used to be this list's one label pointing at the Artists
# hierarchy — Matt, 2026-09-24: that's not what it actually is, rename it
# to "All Artists", give "Favorites" to the real on-device-starred list,
# and add "Discover" and "Shuffle All" alongside both. Order is Matt's
# own call, 2026-09-24 — Discover leads since it's the most-used entry
# point once it exists; "Queue" is a planned future fifth item, not built
# yet. "Shuffle" -> "Shuffle All" same day, to read clearly distinct from
# Favorites' own local Shuffle sentinel (which shuffles just the starred
# shows, not everything).
TREETOP_ITEMS = ["Discover", "All Artists", "Shuffle All", "Favorites", "Recently Played"]


def now_playing_label():
    """'Now Playing: Artist · Mon Day Year · Venue' — deliberately NOT the
    full show_row_label() (no track title, no play count): Matt, 2026-09-24,
    "the song titles are just too long and not useful really given how
    quickly the thing puts the backlight to sleep." Venue skipped if
    SHOW_VENUES has nothing for this show, same as show_row_label()."""
    d = selected_show
    parts = [artist_of(d), format_date_list(d.get("date"))]
    venue = SHOW_VENUES.get(d["identifier"])
    if venue:
        parts.append(venue)
    return "Now Playing: " + " · ".join(parts)


def treetop_items():
    """TREETOP_ITEMS plus a trailing "Now Playing" row, only while
    something's actually playing (Matt, 2026-09-24) — replaces the old
    "Playing: X" footer shown while browsing; that disappears entirely in
    favor of this one place to check what's playing."""
    if current_proc is not None and selected_show is not None:
        return TREETOP_ITEMS + ["Now Playing"]
    return TREETOP_ITEMS


LEVEL_ARTISTS = 0
LEVEL_YEARS = 1     # new tier, 2026-09-13: which years an artist has shows in
LEVEL_SHOWS = 2
LEVEL_TRACKS = 3
LEVEL_DISCOVER_MENU = 4    # Based on Your Favs/Today/Popular/New, added 2026-09-24
LEVEL_FLAT_LIST = 5        # whichever FLAT_LISTS entry is active (Favorites or a Discover kind)
LEVEL_ARTIST_LETTERS = 6   # A/B/C/... index in front of All Artists, added 2026-09-24
LEVEL_NEW_DATES = 7        # date-added submenu in front of New to the Archive, added 2026-09-24
# Where Back from LEVEL_FLAT_LIST returns to — Favorites hangs directly off
# the treetop, the four Discover kinds hang off the Discover menu. "new" is
# handled as a special case (-> LEVEL_NEW_DATES) before this is consulted.
FLAT_LIST_PARENT = {
    "starred": LEVEL_TREETOP,
    "today": LEVEL_DISCOVER_MENU,
    "popular": LEVEL_DISCOVER_MENU,
    "new": LEVEL_DISCOVER_MENU,
    "based_on_favs": LEVEL_DISCOVER_MENU,
    "unfinished_favs": LEVEL_DISCOVER_MENU,
    "recently_played": LEVEL_TREETOP,
}
level = LEVEL_TREETOP
active_flat_list = None  # key into FLAT_LISTS, set whenever level == LEVEL_FLAT_LIST
active_artist_letter = None  # set whenever level == LEVEL_ARTISTS, via LEVEL_ARTIST_LETTERS
active_new_date = None       # set whenever active_flat_list == "new", the YYYY-MM-DD chosen
# Which FLAT_LISTS key (or None) a LEVEL_TRACKS session was entered from —
# so Back from Now Playing returns to the right flat list instead of
# always assuming the nested Artist/Year/Shows path.
came_from_flat_list = None
# Shuffle (the treetop item) has no list screen of its own to return to
# (it picks-and-plays in one step, per Matt: "pics a show from All
# Artists and starts playing it") — checked before came_from_flat_list so
# Back goes straight to the treetop instead.
came_from_shuffle = False
# A real multi-show queue, added 2026-09-24 for "Play All"/local Shuffle
# (Favorites' own shuffle-everything, distinct from the treetop Shuffle
# above) — the remaining shows to auto-advance through once the current
# one's last track ends; see watch_track(). queue_label drives the
# breadcrumb ("Play All | N of M") while a queue is active. Both cleared
# by any *manual* show selection — only Play All/Shuffle set them.
active_queue = []
queue_label = None
PLAY_ALL_SENTINEL = {"_sentinel": "play_all"}  # synthetic first row, same idiom as station_browser.py's
SHUFFLE_SENTINEL = {"_sentinel": "shuffle"}    # synthetic second row, Favorites list only
selected_artist = None
selected_year = None       # which year, within selected_artist, Shows is currently scoped to
selected_show = None       # the doc currently playing/browsing tracks of
playing_artist = None      # the artist that actually owns selected_show — survives
                            # selected_artist getting cleared by backing out further
playing_year = None        # same idea, for selected_year
current_tracks = []        # [{"title":, "url":}, ...] for selected_show
current_venue = None       # best-effort parse, see extract_venue()
current_proc = None
# Set True the instant shutdown begins (remote_kill, or the KeyboardInterrupt
# handler at the bottom) and checked by every background thread/timer before
# it does anything that touches the display or spawns a process. Without
# this, a real bug confirmed live 2026-09-13: watch_track()'s auto-advance
# could fire *during* shutdown, after stop_playback() had already run, and
# spawn a brand new mpg123 that nothing was left to clean up — an actual
# orphaned, still-playing process surviving the app's own exit.
shutting_down = False
# Guards the stop-old/start-new sequence in play_track(). Without it, a manual
# skip (rotate the Browse encoder) and the auto-advance watcher below both
# calling play_track() at nearly the same moment can each spawn their own
# mpg123 process — the same "two streams at once" race fixed in
# station_browser.py. Serializing here means the second call always waits
# for the first's old track to actually stop first.
playback_lock = threading.Lock()
# station_browser.py already learned the hard way that a shared SPI display
# touched by multiple independent timers/threads corrupts frames if
# unsynchronized — this file never got that same fix retrofitted, and the
# track-title scroll ticker below is the fastest-redrawing timer this file
# has had, so it can't go in without this.
display_lock = threading.Lock()

browse_enc = RotaryEncoder(5, 6, max_steps=0)
browse_btn = Button(12, bounce_time=0.1)

# WM8960 HAT's spare "Custom buttons" pin (GPIO17 / physical pin 11) — a real
# dedicated Back button, not a timing hack on Browse's own click anymore.
# hold_time=HOLD_TIME (added 2026-10-05) drives the long-press-to-System-
# Selector gesture — see _on_back_held below; this app never had it wired
# before now (unlike station_browser.py, which already had its own).
HOLD_TIME = 0.6  # same long-press threshold as pocket_protest.py / station_browser.py — moved up from near vol_btn so back_btn can use it too
back_btn = Button(24, bounce_time=0.15, hold_time=HOLD_TIME)  # moved from GPIO17 to a dedicated encoder's
                                          # SW terminal, Matt 2026-09-20 — GND+SW only,
                                          # no CLK/DT wired (rotation unused for Back)

vol_enc = RotaryEncoder(13, 16, max_steps=0)
vol_btn = Button(26, bounce_time=0.15, hold_time=HOLD_TIME)

# Shared across all 3 content apps (they live flat in the same directory
# on the Pi) — Matt, 2026-10-10: "let volume be tracked such that it's
# set point is logged when changed from the default and then have it
# remain that setting even if an app is switched or the system is
# rebooted." Mute deliberately isn't part of this: every launch still
# starts unmuted (see toggle_mute() below, which never writes here).
VOLUME_STATE_PATH = os.path.join(_SOFTWARE_DIR, "volume_state.json")


def save_volume_state(vol):
    tmp = VOLUME_STATE_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"volume": vol}, f)
    os.replace(tmp, VOLUME_STATE_PATH)  # atomic, same pattern as station_browser_last.json


try:
    with open(VOLUME_STATE_PATH) as f:
        volume = json.load(f).get("volume", 50)
except (FileNotFoundError, json.JSONDecodeError):
    volume = 50  # logical scale default — same real loudness as the old raw-75 default

muted = False
pre_mute_volume = volume
overlay_active = False
overlay_timer = None


def artist_years(artist):
    return sorted({(d.get("date") or "")[:4] for d in artists.get(artist, []) if d.get("date")})


def shows_for_year(artist, year):
    return [d for d in artists.get(artist, []) if (d.get("date") or "")[:4] == year]


def current_list():
    if level == LEVEL_TREETOP:
        return treetop_items()
    if level == LEVEL_DISCOVER_MENU:
        return discover_menu_kinds()
    if level == LEVEL_ARTIST_LETTERS:
        return artist_letters()
    if level == LEVEL_ARTISTS:
        return artists_for_letter(active_artist_letter) if active_artist_letter else ARTIST_NAMES
    if level == LEVEL_YEARS:
        years = artist_years(selected_artist)
        return ([PLAY_ALL_SENTINEL] + years) if len(years) > 1 else years
    if level == LEVEL_SHOWS:
        shows = shows_for_year(selected_artist, selected_year)
        return ([PLAY_ALL_SENTINEL] + shows) if len(shows) > 1 else shows
    if level == LEVEL_NEW_DATES:
        return new_to_archive_dates()
    if level == LEVEL_FLAT_LIST:
        if active_flat_list == "new":
            items = new_to_archive_shows_for_date(active_new_date)
        else:
            items = FLAT_LISTS[active_flat_list][1]()
        if active_flat_list == "starred" and len(items) > 1:
            items = [PLAY_ALL_SENTINEL, SHUFFLE_SENTINEL] + items
        return items
    return current_tracks


def current_index():
    items = current_list()
    return browse_enc.steps % len(items) if items else 0


def get_artwork(identifier, size=(90, 90)):
    path = os.path.join(CACHE_DIR, identifier + ".jpg")
    if not os.path.exists(path):
        try:
            urllib.request.urlretrieve(f"https://archive.org/services/img/{identifier}", path)
        except Exception:
            return None
    try:
        return Image.open(path).convert("RGB").resize(size)
    except Exception:
        return None


def fetch_show_metadata(identifier):
    with urllib.request.urlopen(f"https://archive.org/metadata/{identifier}", timeout=30) as r:
        return json.load(r)


def parse_duration(length):
    """IA's file 'length' field is a "MM:SS" string on every real sample
    checked 2026-09-13 (a mix of shows/uploaders) — handles "H:MM:SS" too
    since that's a real IA convention on longer files elsewhere in the
    archive, and a bare-seconds numeric value as a last-resort fallback,
    given how much format variance this collection's metadata has already
    shown (see extract_venue's header_lines). None if unparseable/missing
    — the time progress bar just shows nothing rather than guessing."""
    if not length:
        return None
    try:
        parts = [float(p) for p in str(length).split(":")]
        seconds = 0.0
        for p in parts:
            seconds = seconds * 60 + p
        return seconds
    except (ValueError, TypeError):
        return None


def track_sort_key(f):
    """Real bug, confirmed live 2026-09-13 against an actual 11-track
    show: IA's 'track' field is a *string* ('1', '2', ... '10', '11'), and
    the old code sorted on it directly — string sort puts '10' and '11'
    right after '1', before '2', so track 10 ("Felo de Se") played as
    "track 2 of 11" and track 11 ("Powder") as "track 3 of 11". Parses to
    an actual int for real numeric order; a (0, n) vs (1, name) tag keeps
    numeric-track and no-track-field files each internally sortable
    without ever comparing an int to a string. Also handles a "N/total"
    track field (a real IA convention elsewhere in the archive, not seen
    on this collection's files so far, but cheap to handle defensively)."""
    track = f.get("track")
    if track:
        try:
            return (0, int(str(track).split("/")[0]))
        except (ValueError, TypeError):
            pass
    return (1, f.get("name") or "")


def extract_tracks(identifier, meta):
    files = meta.get("files", [])
    mp3s = [f for f in files if f.get("format") == "VBR MP3" and f.get("source") == "derivative"]
    if not mp3s:
        mp3s = [f for f in files if f.get("format") == "Flac" and f.get("source") == "original"]
    mp3s.sort(key=track_sort_key)
    return [
        {
            "title": f.get("title") or os.path.splitext(f["name"])[0],
            "url": f"https://archive.org/download/{identifier}/{f['name']}",
            "duration": parse_duration(f.get("length")),
        }
        for f in mp3s
    ]


def strip_tags(html):
    """<br/>, <br>, etc. inside a div's own content — the raw regex below
    only cares about div *boundaries*, so a div whose entire content is
    just a formatting tag (a blank spacer line in the original HTML) was
    surviving as a non-empty "candidate" string like the literal text
    "<br />", not being filtered out as blank. Confirmed 2026-09-13 from a
    real screenshot showing exactly that leaking into the venue line."""
    return re.sub(r"<[^>]+>", "", html).strip()


def header_lines(desc):
    """The artist/date/venue/city header block is written in genuinely
    inconsistent formats across this hand-curated, multi-decade,
    multi-contributor collection — confirmed 2026-09-13 by pulling real
    metadata for ~10 shows across different uploaders/eras. Three real
    conventions exist: (1) each field wrapped in its own <div>, always as
    the very first thing in the description; (2) fields separated by plain
    <br /> tags with no <div> wrapping at all; (3) fields separated by
    plain newlines with no HTML at all. The old version of this function
    only handled (1), which is why a description using (2) — <br />-only —
    leaked a literal '<br />' into the venue line: it was reading *later*,
    unrelated <div>-wrapped setlist entries instead, not the header.

    The <div> convention is only trusted when the description *starts*
    with a <div> — that's the one reliable signal that divs found anywhere
    later (which are often just the setlist track list, also <div>-wrapped)
    aren't being mistaken for header fields."""
    if desc.lstrip().startswith("<div>"):
        lines = [strip_tags(d) for d in re.findall(r"<div>(.*?)</div>", desc, re.DOTALL)]
    else:
        lines = [strip_tags(l) for l in re.sub(r"<br\s*/?>", "\n", desc).split("\n")]
    return [l for l in lines if l]


def extract_venue(meta):
    """Real venue names live in 'description' — see header_lines() for the
    real format variance. Once normalized to a line list, venue is
    empirically the 3rd header line (Artist, Date, Venue, [City, State]...)
    across every format convention observed. Not 100% consistent (a few
    records have a recording-equipment note in that slot instead, or omit
    a field) — the comma/"recording" guard below is a best-effort check
    against the known contamination cases, not a guarantee.

    Two fallbacks below, tried in order when the header-line approach
    doesn't yield anything: (1) at least one record (a Hüsker Dü show)
    crams everything into one combined line like "Hüsker Dü — The West
    End, Chicago IL, 16 Jun 1984" — venue is between the dash and the
    first comma there. (2) NTLB's own web app (Internetarchiveplayer/js/
    app.js, extractVenueName) parses "live at <venue>" out of the show
    title when description-parsing comes up empty — not literally the
    same underlying field (this collection's 'coverage' field is city,
    not venue, so NTLB's own coverage-first check doesn't apply here), but
    the title-regex fallback is a real second signal worth reusing."""
    desc = (meta.get("metadata", {}) or {}).get("description") or ""
    lines = header_lines(desc)

    if lines:
        m = re.match(r"^[^—\-\n]+[—\-]\s*([^,]+),", lines[0])
        if m:
            return m.group(1).strip()

    if len(lines) >= 3:
        candidate = lines[2]
        if "," not in candidate and "recording" not in candidate.lower():
            return candidate

    title = (meta.get("metadata", {}) or {}).get("title") or ""
    m = re.search(r"(?:live\s+)?at\s+([^,\d\(\[]+?)(?:\s+on\s+|\s+\d{4}|\s*[,\(\[\-]|$)", title, re.IGNORECASE)
    if m:
        return m.group(1).strip()
    return None


def draw_loading_progress(done, total, label="Loading venue data…"):
    """Same visual language as the Now Playing time bar below — grey
    wiping in over black — used here too so there's one consistent
    "progress" idiom in the app rather than a different bar style per
    screen."""
    with display_lock:
        canvas = Image.new("RGB", (SCREEN_W, 240), BG)
        draw = ImageDraw.Draw(canvas)
        draw_frame_border(draw)

        label_font = get_font(18, weight=600)
        label_w = draw.textlength(label, font=label_font)
        draw.text(((SCREEN_W - label_w) / 2, 96), label, font=label_font, fill=WHITE)

        bar_left, bar_right = BORDER_INSET + 20, SCREEN_W - BORDER_INSET - 20
        bar_top, bar_bottom = 132, 152
        draw.rectangle([(bar_left, bar_top), (bar_right, bar_bottom)], fill=(0, 0, 0))
        frac = (done / total) if total else 0
        if frac > 0:
            fill_right = bar_left + frac * (bar_right - bar_left)
            draw.rectangle([(bar_left, bar_top), (fill_right, bar_bottom)], fill=NOW_PLAYING_BAND)

        count_label = f"{done} / {total}"
        count_font = get_font(14, weight=500)
        count_w = draw.textlength(count_label, font=count_font)
        draw.text(((SCREEN_W - count_w) / 2, bar_bottom + 12), count_label, font=count_font, fill=DIM)

        show(canvas)


def build_venue_cache():
    """Precompute venue for every favorited show up front, so the Shows
    list can display it without a metadata fetch per row. Unlike the
    collection index cache above, this data doesn't go stale — a 1986
    concert's venue isn't going to change between now and next week — so
    there's no weekly refresh here at all (an earlier version of this
    copied that cadence from the index cache without actually checking
    whether it applied; it doesn't, per Matt 2026-09-13). This is a
    permanent, incrementally-filled cache: already-known venues are never
    re-fetched, so the real cost — one IA metadata fetch per show, ~350 of
    them — only happens once, ever, on the very first run (or whenever a
    new identifier shows up in FAVORITE_IDS that isn't in the cache yet).
    The old age-gated version had a real bug on top of the unnecessary
    weekly cost: it returned the cache immediately whenever it was still
    "fresh," skipping the check for newly-added favorites entirely until
    the cache next went stale — this version always checks for anything
    missing, every run, which is also just correct rather than a tradeoff."""
    cache = {}
    if os.path.exists(VENUE_CACHE_FILE):
        with open(VENUE_CACHE_FILE) as f:
            cache = json.load(f)

    all_shows = [d for shows in artists.values() for d in shows]
    missing = [d for d in all_shows if d["identifier"] not in cache]
    if missing:
        print(f"Resolving venues for {len(missing)} new/uncached shows...")
    for i, d in enumerate(missing):
        identifier = d["identifier"]
        try:
            meta = fetch_show_metadata(identifier)
            cache[identifier] = extract_venue(meta)
        except Exception as e:
            print(f"  Venue fetch failed for {identifier}: {e}")
            cache[identifier] = None
        draw_loading_progress(i + 1, len(missing))
        if (i + 1) % 25 == 0:
            print(f"  ...{i + 1}/{len(missing)}")

    if not missing:
        return cache
    try:
        with open(VENUE_CACHE_FILE, "w") as f:
            json.dump(cache, f)
    except Exception as e:
        print("Warning: could not write venue cache:", e)
    return cache


SHOW_VENUES = build_venue_cache()


def format_date_list(date_str):
    """'2026-03-05...' -> 'Mar 5 2026' — no comma, matches Pocket
    Protest's own list-row date convention (Matt, 2026-09-24: "carry over
    the style from the podcast app")."""
    try:
        d = datetime.datetime.strptime((date_str or "")[:10], "%Y-%m-%d")
        return f"{d.strftime('%b')} {d.day} {d.year}"
    except Exception:
        return (date_str or "")[:10]


def show_row_label(d):
    """Unified list-row format for a show, wherever one appears in a list
    (Shows-under-one-artist, Favorites, any Discover list) — replaces the
    old separate show_label()/flat_list_row_label() split. Matt,
    2026-09-24: "[heart if favorited] Artist · MON DAY YEAR · VENUE ·
    [Play count]" — middle dot, not pipe, per the cross-app list-view
    convention (2026-09-24, updated same day: originally scoped to
    "flowing descriptive" text only, Matt then extended it to all list
    views including this one). Venue is skipped rather than left as a
    blank dangling separator on the (rare) show SHOW_VENUES has nothing
    for."""
    heart = "♥ " if is_starred(d["identifier"]) else ""
    parts = [artist_of(d), format_date_list(d.get("date"))]
    venue = SHOW_VENUES.get(d["identifier"])
    if venue:
        parts.append(venue)
    parts.append(f"{(d.get('downloads') or 0):,} plays")
    return heart + " · ".join(parts)


def draw_list():
    """iPod/macOS-column-view style, per Matt 2026-09-13: a light
    separator between each row, and the highlighted row set apart with a
    bigger font (+~20%), a gold fill behind it, and scrolling instead of
    truncating if it doesn't fit — mirroring the same draw_marquee_line
    treatment Now Playing's text already gets, just applied to whichever
    row is currently selected instead of a fixed set of lines. Separators
    are drawn first, the highlight fill on top of them (so the highlight
    reads as sitting above the list, not notched by a separator line
    showing through its own bottom edge — a real bug caught live), then
    each row's text last, vertically centered in its own row height."""
    if shutting_down:
        return  # don't touch the display once module_exit() may already be tearing it down
    items = current_list()
    idx = current_index()  # safe on an empty list — current_index() itself guards that
    with display_lock:
        canvas = Image.new("RGB", (SCREEN_W, 240), BG)
        draw = ImageDraw.Draw(canvas)
        draw_frame_border(draw)

        if level == LEVEL_TREETOP:
            title = "Chicago Tape Guy"  # the app's own name, mixed case (Matt, 2026-10-05) — was "BROWSE"
        elif level == LEVEL_DISCOVER_MENU:
            title = "DISCOVER"
        elif level == LEVEL_ARTIST_LETTERS:
            title = "ALL ARTISTS"
        elif level == LEVEL_ARTISTS:
            title = active_artist_letter or "ALL ARTISTS"
        elif level == LEVEL_YEARS:
            title = selected_artist.upper()
        elif level == LEVEL_NEW_DATES:
            title = FLAT_LISTS["new"][0].upper()
        elif level == LEVEL_FLAT_LIST:
            title = FLAT_LISTS[active_flat_list][0].upper()
        else:
            title = f"{selected_artist.upper()} · {selected_year}"
        draw.text((PAD, PAD), title[:26], font=font_title, fill=GOLD)

        if not items:
            # Real, easily-reachable case now that Favorites starts empty —
            # used to just leave the previous screen's stale pixels on the
            # LCD (the whole function returned before drawing anything at
            # all), caught live 2026-09-24 testing an empty Favorites list.
            draw.text((PAD, 100), "(empty)", font=get_font(18, weight=500), fill=DIM)
            show(canvas)
            return

        row_h = 28
        # 6, not 5 (Matt, 2026-10-31: "Now playing drifted off of the list
        # on root. Can't we fit that row in the open space at the bottom
        # of the page 1 list?") — adding Recently Played to the treetop
        # the same day grew it to 6 entries once something's playing
        # (TREETOP_ITEMS + the conditional trailing "Now Playing" row),
        # overflowing the old 5-row window into a second scroll page. 6
        # rows at this row_h genuinely fit the screen: list_top(58) +
        # 6*row_h(28) = 226, inside the border at 232 (BORDER_INSET=8).
        visible = 6
        start = max(0, min(idx - visible // 2, max(0, len(items) - visible)))
        list_top = 58
        inner_w = SCREEN_W - 2 * PAD

        rows = list(range(start, min(len(items), start + visible)))

        for row in range(len(rows) - 1):
            row_y = list_top + row * row_h
            draw.line([(PAD, row_y + row_h), (SCREEN_W - PAD, row_y + row_h)], fill=(40, 40, 40), width=1)

        for row, i in enumerate(rows):
            is_sel = (i == idx)
            row_y = list_top + row * row_h
            if items[i] is PLAY_ALL_SENTINEL:
                label = "▶  Play All"
            elif items[i] is SHUFFLE_SENTINEL:
                label = "↻  Shuffle"
            elif level == LEVEL_TREETOP and items[i] == "Now Playing":
                label = now_playing_label()
            elif level in (LEVEL_SHOWS, LEVEL_FLAT_LIST):
                label = show_row_label(items[i])
            elif level == LEVEL_DISCOVER_MENU:
                label = FLAT_LISTS[items[i]][0]
            elif level == LEVEL_NEW_DATES:
                label = mmddyy(items[i])
            else:
                label = items[i]

            is_now_playing_row = level == LEVEL_TREETOP and items[i] == "Now Playing"
            if is_sel:
                draw.rectangle([(PAD - 4, row_y), (SCREEN_W - PAD + 4, row_y + row_h)], fill=GOLD)
                font = get_font(23, weight=600)
                text_y = row_y + (row_h - line_height(font)) / 2
                draw_marquee_line(canvas, draw, label, font, text_y, BG, PAD, inner_w, key="list_row")
            elif is_now_playing_row:
                # Set off from other rows at rest even when not the
                # selected one — bold gold text on the standard grey band,
                # rather than the dim-gold fill from the previous pass
                # (Matt, 2026-09-24: "I don't like the change... roll
                # that back"). Always marquees, not just when selected,
                # with a near-zero hold so it starts moving almost
                # immediately — the backlight sleeps quickly, per Matt,
                # so there's no time to spare on the usual 4s pause.
                draw.rectangle([(PAD - 4, row_y), (SCREEN_W - PAD + 4, row_y + row_h)], fill=NOW_PLAYING_BAND)
                font = get_font(19, weight=700)
                text_y = row_y + (row_h - line_height(font)) / 2
                draw_marquee_line(canvas, draw, label, font, text_y, GOLD, PAD, inner_w,
                                   key="list_row_now_playing", hold_seconds=NOW_PLAYING_ROW_HOLD_SECONDS)
            else:
                text_y = row_y + (row_h - line_height(font_item)) / 2
                label = truncate_to_width(draw, label, font_item, inner_w)
                draw.text((PAD, text_y), label, font=font_item, fill=DIM)
                # Resume-progress indicator — a thin gold sliver along the
                # bottom of the row, same visual language as Pocket
                # Protest's own resume cue (Matt, 2026-10-31: "use the
                # same indicator as in TIIAP and show a yellow progress
                # line that is scaled to x of y tracks"). Was a plain
                # dot at first restoration earlier the same day — a show's
                # total track count isn't known for a row the user hasn't
                # opened without fetching its metadata, but
                # set_resume_point() already captures it for free at save
                # time (len(current_tracks) is in hand right there), so
                # resume_fraction() needs no extra per-row fetch. Guarded
                # against the Play All/Shuffle sentinel rows, which have
                # no "identifier" to look up.
                is_real_show = items[i] is not PLAY_ALL_SENTINEL and items[i] is not SHUFFLE_SENTINEL
                if level in (LEVEL_SHOWS, LEVEL_FLAT_LIST) and is_real_show:
                    frac = resume_fraction(items[i]["identifier"])
                    if frac is not None:
                        bar_y = row_y + row_h - 2
                        draw.line([(PAD, bar_y), (PAD + frac * inner_w, bar_y)], fill=GOLD, width=2)

        # No more "press to select" / "Playing: X" footer at all here
        # (Matt, 2026-09-24: "get rid of all of the 'press to select'
        # notifications... in all apps") — the row below draws nothing.

        show(canvas)


TRACK_SCROLL_INTERVAL = 0.08  # redraw cadence for smooth animation — separate from MARQUEE_SPEED below,
                               # which controls how fast text actually moves per redraw
track_scroll_timer = None
# Set by draw_marquee_line() each time it actually needs to scroll something
# on the current draw, and checked right after that draw to decide whether
# to keep ticking — self-terminating without needing to guess in advance
# whether anything on a given screen needs it. Works the same way whether
# it's the Now Playing block or a highlighted list row that's scrolling.
_scroll_needed_this_draw = False


def tick_track_scroll():
    global track_scroll_timer, _scroll_needed_this_draw
    _scroll_needed_this_draw = False
    try:
        if not overlay_active:
            if level == LEVEL_TRACKS:
                draw_tracks_view()
            else:
                draw_list()
    except Exception:
        # A draw blowing up here must not leave track_scroll_timer stuck
        # non-None forever — _scroll_needed_this_draw is already False
        # above, so falling through still lets the self-terminate branch
        # below reset the timer and let ensure_track_scroll_running()
        # recreate it next time something actually needs to scroll.
        log_event("tick_track_scroll_error", error=traceback.format_exc())
    if not _scroll_needed_this_draw:
        track_scroll_timer = None  # nothing scrolling right now — stop until something needs it again
        return
    track_scroll_timer = threading.Timer(TRACK_SCROLL_INTERVAL, tick_track_scroll)
    track_scroll_timer.daemon = True
    track_scroll_timer.start()


def ensure_track_scroll_running():
    global track_scroll_timer, _scroll_needed_this_draw
    _scroll_needed_this_draw = True
    if track_scroll_timer is None:
        track_scroll_timer = threading.Timer(TRACK_SCROLL_INTERVAL, tick_track_scroll)
        track_scroll_timer.daemon = True
        track_scroll_timer.start()


PROGRESS_TICK_INTERVAL = 1.0  # a progress bar doesn't need the marquee's 80ms — once a second reads as smooth
track_start_time = None
progress_timer = None

# Pause (Matt, 2026-09-30: long-press Volume, same gesture as Pocket Protest).
# mpg123 has no IPC channel here the way Pocket Protest's mpv does, so pause
# is SIGSTOP/SIGCONT on the process — it simply stops decoding and holds its
# place. The progress bar runs on wall-clock time (see track_start_time), so
# it has to net out time spent paused or it would keep advancing while
# silent; same accumulate-then-subtract approach as core.py's Player.
paused = False
pause_started_at = None
accumulated_pause = 0.0


def track_elapsed():
    """Seconds of the current track actually played, excluding paused time."""
    if track_start_time is None:
        return 0.0
    now = pause_started_at if (paused and pause_started_at is not None) else time.time()
    return max(0.0, now - track_start_time - accumulated_pause)


def tick_progress():
    global progress_timer
    if level != LEVEL_TRACKS or current_proc is None:
        progress_timer = None  # self-terminating, same pattern as tick_track_scroll
        return
    try:
        if not overlay_active:
            draw_tracks_view()
    except Exception:
        # Must still re-arm below even on a draw failure, else progress_timer
        # stays pointed at a dead Timer forever and ensure_progress_timer_running()
        # never recreates it (same bug class found live in pocket_protest.py,
        # Matt 2026-11-13 — the Now Playing bar froze solid while audio kept playing).
        log_event("tick_progress_error", error=traceback.format_exc())
    progress_timer = threading.Timer(PROGRESS_TICK_INTERVAL, tick_progress)
    progress_timer.daemon = True
    progress_timer.start()


# Weather/history row — a slow, gentle "hold, then slide fully off to the
# left, then swap to the next piece" animation, not a scroll-and-loop
# marquee (Matt 2026-09-13: "soothing... like a screensaver"). Module-level
# state, not a per-key dict like draw_marquee_line's — there's only ever
# one of these rows on screen.
CONTEXT_HOLD_SECONDS = 6.0  # a little more breathing room, now that there are three pieces cycling
CONTEXT_SLIDE_SPEED = 18  # px/second — slower still, per Matt 2026-09-13 ("kind of calming")
CONTEXT_TICK_INTERVAL = 0.1
context_phase = "hold"
context_phase_start = 0.0
context_fragment_index = 0
context_ticker_timer = None


def tick_context():
    global context_ticker_timer
    if shutting_down:
        return  # don't reschedule or draw once shutdown's begun — see shutting_down's own comment
    try:
        if level == LEVEL_TRACKS and not overlay_active:
            draw_tracks_view()
    except Exception:
        log_event("tick_context_error", error=traceback.format_exc())
    context_ticker_timer = threading.Timer(CONTEXT_TICK_INTERVAL, tick_context)
    context_ticker_timer.daemon = True
    context_ticker_timer.start()


def ensure_context_ticker_running():
    global context_ticker_timer
    if context_ticker_timer is None:
        context_ticker_timer = threading.Timer(CONTEXT_TICK_INTERVAL, tick_context)
        context_ticker_timer.daemon = True
        context_ticker_timer.start()


def draw_context_row(canvas, draw, fragments, y, font, color, box_left, box_width):
    """Holds the current fragment still, then slides it fully off-screen
    to the left before swapping to the next one and holding again — a
    one-way exit, not the loop-back marquee draw_marquee_line does for
    other lines. A fragment wider than the box just gets progressively
    revealed as it slides through and off, rather than needing a separate
    "does it fit" branch — the same motion handles both cases."""
    global context_phase, context_phase_start, context_fragment_index
    if not fragments:
        return
    context_fragment_index %= len(fragments)
    text = fragments[context_fragment_index]
    text_w = max(1, int(draw.textlength(text, font=font)))
    h = line_height(font)
    now = time.time()

    if context_phase == "hold":
        offset = 0
        if now - context_phase_start >= CONTEXT_HOLD_SECONDS:
            context_phase = "slide"
            context_phase_start = now
    else:
        offset = (now - context_phase_start) * CONTEXT_SLIDE_SPEED
        if offset >= text_w:
            context_fragment_index = (context_fragment_index + 1) % len(fragments)
            context_phase = "hold"
            context_phase_start = now
            offset = 0

    ensure_context_ticker_running()
    # RGBA/transparent + mask-paste, same fix and same reason as
    # draw_marquee_line above — this row redraws on every tick regardless
    # of hold/slide phase, so its old opaque-BG window was the main thing
    # actually erasing the tape reels behind it.
    text_img = Image.new("RGBA", (text_w, h), (0, 0, 0, 0))
    ImageDraw.Draw(text_img).text((0, 0), text, font=font, fill=(*color, 255))
    window = Image.new("RGBA", (box_width, h), (0, 0, 0, 0))
    window.paste(text_img, (-int(offset), 0))  # PIL clips automatically past either edge
    canvas.paste(window, (box_left, int(y)), window)


def ensure_progress_timer_running():
    global progress_timer
    if progress_timer is None:
        progress_timer = threading.Timer(PROGRESS_TICK_INTERVAL, tick_progress)
        progress_timer.daemon = True
        progress_timer.start()


MARQUEE_HOLD_SECONDS = 4.0  # how long a line sits still — both before its first scroll and again every
                             # time it loops back to the start, so a fast-cycling screen doesn't feel
                             # "too hyper" with text constantly in motion (Matt 2026-09-13)
MARQUEE_SPEED = 24  # px/second — slower than an earlier version (~50px/s), same complaint
NOW_PLAYING_ROW_HOLD_SECONDS = 0.3  # near-immediate — Matt, 2026-09-24: "should begin scrolling
                                      # almost immediately to orient the user" (the backlight sleeps fast)
_marquee_state = {}  # key -> {"text", "phase", "phase_start"} — per-line hold<->scroll state machine, so
                      # four lines on Now Playing or a rapidly-changing list row don't stomp on each other


def draw_marquee_line(canvas, draw, text, font, y, color, box_left, box_width, key="default", hold_seconds=MARQUEE_HOLD_SECONDS):
    """Long lines scroll instead of shrinking — shrinking to fit makes
    text illegibly small; this keeps it readable at a fixed size and lets
    it loop across the width instead. Renders the text onto its own
    transparent strip plus one blank gap, then pastes a scrolling
    box_width-wide window of it, wrapping the window across the strip's
    loop point for a seamless repeat instead of a jump. The strip/window
    are RGBA with a fully transparent fill and only the glyphs opaque,
    composited onto the canvas via its own alpha as the paste mask — so
    this only ever touches the actual text pixels, leaving whatever's
    already on canvas (a gold highlight rect, the tape reels) showing
    through everywhere else. (Was an opaque flat-color strip with a `bg`
    param the caller had to match to whatever was behind the line — real
    bug, Matt 2026-09-24: "the background on the scroll rows are covering
    them up," caught once the tape reels needed to show through here.)
    `key` identifies which line this is (e.g. "artist", "list_row") so
    each line's hold/scroll state is tracked independently. Two phases
    per key: hold (static, MARQUEE_HOLD_SECONDS) and scroll (moving at
    MARQUEE_SPEED until one full pass completes, then back to hold) —
    not a continuous loop, so it reads as "read, then a glance of motion,
    then read again" rather than constant movement."""
    text_w = max(1, int(draw.textlength(text, font=font)))
    h = line_height(font)
    if text_w <= box_width:
        draw.text((box_left, y), text, font=font, fill=color)
        _marquee_state.pop(key, None)
        return

    now = time.time()
    state = _marquee_state.get(key)
    if state is None or state["text"] != text:
        state = {"text": text, "phase": "hold", "phase_start": now}
        _marquee_state[key] = state

    ensure_track_scroll_running()
    gap_px = box_width // 2
    period = text_w + gap_px

    if state["phase"] == "hold":
        offset = 0
        if now - state["phase_start"] >= hold_seconds:
            state["phase"] = "scroll"
            state["phase_start"] = now
    else:
        offset = int((now - state["phase_start"]) * MARQUEE_SPEED)
        if offset >= period:
            state["phase"] = "hold"
            state["phase_start"] = now
            offset = 0

    strip = Image.new("RGBA", (period, h), (0, 0, 0, 0))
    ImageDraw.Draw(strip).text((0, 0), text, font=font, fill=(*color, 255))
    window = Image.new("RGBA", (box_width, h), (0, 0, 0, 0))
    part1 = strip.crop((offset, 0, min(offset + box_width, period), h))
    window.paste(part1, (0, 0))
    if part1.width < box_width:
        part2 = strip.crop((0, 0, box_width - part1.width, h))
        window.paste(part2, (part1.width, 0))
    canvas.paste(window, (box_left, int(y)), window)




def day_context_fragments(date_key):
    """Play count (from IA's own stats, same bulk index fetch that
    already builds the collection index — no extra network cost), then
    weather as one combined line (temp · condition · Sunset at time),
    then history as its own separate one — draw_context_row's hold/slide
    animation provides the pacing between them, so no blank frames are
    needed here. Built fresh every draw rather than fixed per-show, since
    weather can finish loading between ticks."""
    fragments = []
    downloads = selected_show.get("downloads") if selected_show else None
    your_plays = PLAY_COUNTS.get(selected_show["identifier"], 0) if selected_show else 0
    play_parts = []
    if downloads:
        try:
            play_parts.append(f"{int(downloads):,} plays (all)")
        except (ValueError, TypeError):
            pass
    if your_plays:
        play_parts.append(f"{your_plays} play{'s' if your_plays != 1 else ''} (you)")
    if play_parts:
        fragments.append(" · ".join(play_parts))
    ensure_day_weather_fresh(date_key)
    weather = _day_weather_cache.get(date_key)
    if weather:
        fragments.append(f"{weather['temp']} · {weather['condition']} · Sunset at {weather['sunset']}")
    history = chicago_history_for(date_key)
    if history:
        fragments.append(history)
    return fragments


def draw_tracks_view():
    """Breadcrumb (year | N of M), then left-justified stacked text (artist
    / song title / date+venue combined / cycling weather-history fragment),
    a divider, then a short progress bar — same design as pocket_protest.py's
    (GOLD fill, remaining time inside, no separate marker). Date and venue
    share one line as "Fri, Sep 30, 1994 · Double Door" (2026-09-23,
    dropping the neighborhood suffix that used to ride with venue) — fewer
    rows reads less crowded than splitting them, per Matt. The whole block
    (breadcrumb through the bottom of the bar) is centered vertically
    inside the frame, same two-pass approach as pocket_protest.py's Now
    Playing: measure the natural (unshifted) height first with pure
    arithmetic, then one real drawing pass with a uniform y_offset — never
    call draw_marquee_line/draw_context_row more than once, they have real
    side effects (scroll-animation state, pixels already pasted) that would
    double up in a "trial" pass. Turning the Browse encoder skips tracks
    directly."""
    if shutting_down:
        return  # don't touch the display once module_exit() may already be tearing it down
    d = selected_show
    if d is None or not current_tracks:
        return
    idx = current_index()
    date_key = (d.get("date") or "")[:10]
    with display_lock:
        canvas = Image.new("RGB", (SCREEN_W, 240), BG)
        draw = ImageDraw.Draw(canvas)
        draw_frame_border(draw)

        artist = d.get("creator") or "Unknown Artist"
        if isinstance(artist, list):
            artist = artist[0]
        inner_w = SCREEN_W - 2 * PAD

        date_str = format_date_pretty(d.get("date"))
        venue_str = current_venue or ""
        date_venue_line = f"{date_str} · {venue_str}" if (date_str and venue_str) else (date_str or venue_str)

        lines = [
            ("artist", artist, get_font(38, weight=800), GOLD),
            ("title", current_tracks[idx]["title"], get_font(24, weight=600), WHITE),
            ("date_venue", date_venue_line, get_font(16, weight=500), DIM),
        ]
        gap = 4
        context_font = get_font(14, weight=500)

        # ---- pass 1: pure arithmetic, no drawing — measure the natural layout ----
        y = DIVIDER_Y + 8
        for _key, _text, font, _color in lines:
            y += line_height(font) + gap
        y += line_height(context_font) + gap
        # No divider here (Matt, 2026-09-23: "do we need the line above the
        # slider?") — one tightened gap instead of two paddings either side
        # of a line that wasn't earning its keep.
        box_top = y + 8
        box_h = min(20, (232 - BORDER_INSET) - box_top)
        natural_bottom = box_top + box_h

        available_h = (240 - BORDER_INSET) - BORDER_INSET
        # Content's true top edge is BREADCRUMB_Y, not BORDER_INSET — BREADCRUMB_Y
        # already carries its own fixed gap from the frame edge (PAD, here),
        # independent of centering. Measuring height from BORDER_INSET instead
        # double-counts that gap as "content" and throws the two margins off
        # by exactly that amount (real bug, caught live 2026-09-23: 26px top vs
        # 12px bottom instead of matching).
        content_height = natural_bottom - BREADCRUMB_Y
        desired_top = BORDER_INSET + (available_h - content_height) / 2
        y_offset = max(0, desired_top - BREADCRUMB_Y)

        # ---- pass 2: the real drawing, every y shifted by y_offset ----
        # Any single-level Browse entry (Favorites, a Discover kind,
        # Shuffle, or an active Play All/Shuffle queue — Artists doesn't
        # count, it's Letter/Artist/Year/Shows) gets "[label] | N of M"
        # instead of the year (Matt, 2026-09-24). "New to the Archive"
        # gets a third segment, the chosen date.
        if queue_label is not None:
            breadcrumb_segments = [queue_label, f"{idx + 1} of {len(current_tracks)}"]
        elif came_from_shuffle:
            breadcrumb_segments = ["Shuffle All", f"{idx + 1} of {len(current_tracks)}"]
        elif came_from_flat_list == "new":
            breadcrumb_segments = [FLAT_LISTS["new"][0], mmddyy(active_new_date), f"{idx + 1} of {len(current_tracks)}"]
        elif came_from_flat_list is not None:
            breadcrumb_segments = [FLAT_LISTS[came_from_flat_list][0], f"{idx + 1} of {len(current_tracks)}"]
        else:
            breadcrumb_segments = [str(selected_year) if selected_year else "", f"{idx + 1} of {len(current_tracks)}"]
        draw_breadcrumb(draw, breadcrumb_segments, y_offset=y_offset)

        # Favorite heart, right-justified in the breadcrumb row — same
        # placement/sizing/color logic as Pocket Protest's render.py
        # (Matt, 2026-09-24: "implemented exactly like that in the podcast
        # app"). Toggled by pressing Browse while a show plays (see
        # on_browse_pressed's LEVEL_TRACKS branch).
        is_fav = is_starred(d["identifier"])
        heart_char = "♥" if is_fav else "♡"
        heart_font = get_font(16, weight=700 if is_fav else 400)
        heart_color = GOLD if is_fav else DIM
        heart_w = draw.textlength(heart_char, font=heart_font)
        draw.text((SCREEN_W - PAD - heart_w, BREADCRUMB_Y + y_offset - 2), heart_char, font=heart_font, fill=heart_color)

        # Tape reels drawn behind the title/date-venue rows, before any text
        # so the text stays fully legible on top — pure arithmetic re-walk
        # of `lines`' row positions (no drawing), same reason pass 1 above
        # doesn't call the real draw functions twice.
        _y = DIVIDER_Y + 8 + y_offset
        _row_top = {}
        _row_bottom = {}
        for key, _text, font, _color in lines:
            _row_top[key] = _y
            _row_bottom[key] = _y + line_height(font)
            _y += line_height(font) + gap
        # Centered on the artist/title row boundary (+12px down — sat too
        # close to that boundary, Matt 2026-09-24: "a little high, give it
        # more margin at the top"), cx's symmetric about the card's
        # horizontal center rather than independently-tuned PAD offsets —
        # the old PAD+65 / SCREEN_W-PAD-85 pair wasn't actually symmetric
        # (73px vs 53px from center), which read as uneven edge margins.
        reel_cy = (_row_bottom["artist"] + _row_top["title"]) / 2 + 12
        reel_half_span = 63
        reel_cx_left = SCREEN_W / 2 - reel_half_span
        reel_cx_right = SCREEN_W / 2 + reel_half_span
        reel_frac = idx / len(current_tracks)
        draw_tape_reels(draw, reel_cx_left, reel_cx_right, reel_cy, reel_frac)

        y = DIVIDER_Y + 8 + y_offset
        for key, text, font, color in lines:
            if not text:
                y += line_height(font) + gap
                continue
            draw_marquee_line(canvas, draw, text, font, y, color, PAD, inner_w, key=key)
            y += line_height(font) + gap

        draw_context_row(canvas, draw, day_context_fragments(date_key), y, context_font, DIM, PAD, inner_w)
        y += line_height(context_font) + gap

        box_top = y + 8
        duration = current_tracks[idx].get("duration")
        frac = 0.0
        elapsed = 0.0
        if duration and track_start_time is not None:
            elapsed = track_elapsed()
            frac = max(0.0, min(1.0, elapsed / duration))
        remaining = max(0, (duration or 0) - elapsed)
        draw_progress_bar(draw, box_top, box_h, frac, format_clock(remaining), paused=paused)

        show(canvas)


def stop_playback():
    global current_proc, paused
    if current_proc is not None:
        if paused:
            # A SIGSTOPped process won't act on SIGTERM until it's resumed
            # (it'd sit through the full wait timeout, then get SIGKILLed).
            try:
                os.kill(current_proc.pid, signal.SIGCONT)
            except ProcessLookupError:
                pass
            paused = False
        current_proc.terminate()
        try:
            current_proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            # A stuck/misbehaving mpg123 not responding to terminate() — force it,
            # rather than leaving a real runaway process behind (confirmed live
            # 2026-09-13: this is exactly the failure mode that left one playing
            # after the app had already exited).
            current_proc.kill()
            current_proc.wait()
        current_proc = None


current_track_index = 0
IDLE_REVERT_SECONDS = 8
idle_revert_timer = None


def cancel_idle_revert():
    global idle_revert_timer
    if idle_revert_timer is not None:
        idle_revert_timer.cancel()
        idle_revert_timer = None


def revert_to_now_playing():
    global level, selected_artist, selected_year, idle_revert_timer
    idle_revert_timer = None
    if current_proc is not None and selected_show is not None:
        level = LEVEL_TRACKS
        selected_artist = playing_artist  # restore, in case backing out cleared it
        selected_year = playing_year
        browse_enc.steps = current_track_index
        draw_tracks_view()


def arm_idle_revert():
    global idle_revert_timer
    cancel_idle_revert()
    if current_proc is not None and level != LEVEL_TRACKS:
        idle_revert_timer = threading.Timer(IDLE_REVERT_SECONDS, revert_to_now_playing)
        idle_revert_timer.daemon = True
        idle_revert_timer.start()


def render():
    """Redraws whatever's currently supposed to be on screen, for
    wake_backlight() to call — this app doesn't otherwise have a single
    dispatcher the way station_browser.py's render() is, each handler
    just calls draw_list()/draw_tracks_view() directly."""
    if level == LEVEL_TRACKS:
        draw_tracks_view()
    else:
        draw_list()


# Backlight sleep, same design as station_browser.py's (Matt 2026-09-19):
# a sliding grace window swallows every pulse of one physical gesture
# (cheap rotary encoders fire when_rotated more than once per detent) —
# every swallowed pulse pushes the window further out, so as long as
# pulses keep arriving faster than the gap, it's still "one gesture,"
# however long it actually runs.
#
# An earlier version also snapshotted (level, artist, year, show, dial
# position, track index, volume, mute) on sleep and force-restored it on
# wake, as an extra backstop. Real bug, found live 2026-09-19: that can't
# distinguish "the waking gesture's own stray pulses" from "a legitimate
# change made through the mirror's remote controls while asleep" — it
# reverted both, discarding real state changes (e.g. tracks the app kept
# advancing through on its own) made during however long the screen had
# been dark. Removed — the sliding window alone already does the one job
# that was actually needed.
BACKLIGHT_SLEEP_SECONDS = 30
BACKLIGHT_WAKE_GRACE = 0.3
# backlight_asleep/backlight_timer/backlight_wake_until moved up near the
# mirror.wrap() call (see there) — real crash, 2026-09-20: build_venue_cache()
# calls show() during startup, well before module-level code reached this
# point, and mirror.wrap()'s should_push lambda reads backlight_asleep by
# name — NameError the first time a progress-bar draw fired during caching.


def cancel_backlight_sleep():
    global backlight_timer
    if backlight_timer is not None:
        backlight_timer.cancel()
        backlight_timer = None


def sleep_backlight():
    global backlight_asleep, backlight_timer
    backlight_timer = None
    backlight_asleep = True
    disp.bl_DutyCycle(0)
    log_event("backlight_sleep", level=level, show=selected_show)


def arm_backlight_sleep():
    global backlight_timer
    cancel_backlight_sleep()
    backlight_timer = threading.Timer(BACKLIGHT_SLEEP_SECONDS, sleep_backlight)
    backlight_timer.daemon = True
    backlight_timer.start()


def wake_backlight():
    """Wakes the backlight and re-renders whatever is currently, actually
    true — not a stale snapshot from whenever it fell asleep (Matt
    2026-09-19). mirror.py's should_push gate is what keeps the physical
    SPI push off while asleep; this is only responsible for the
    backlight duty cycle, the timer, and one more thing:

    gpiozero's RotaryEncoder updates browse_enc.steps on every raw
    electrical pulse, from inside the library itself, regardless of
    whether wake_or()'s swallow logic ever calls the real action. So a
    swallowed wake gesture still silently moves the dial position even
    though play_track() correctly never fired — found live: waking by
    turning the dial while a track played visually "advanced" the
    tracks view to a different track, while the audio (correctly)
    never changed, because draw_tracks_view() trusts browse_enc.steps
    to say what's playing. Fix: resync it to the real playing track
    before rendering, freshly computed from current_track_index (not a
    snapshot), so it's correct even if something changed via remote
    control while asleep."""
    global backlight_asleep, backlight_wake_until
    backlight_asleep = False
    backlight_wake_until = time.time() + BACKLIGHT_WAKE_GRACE
    if level == LEVEL_TRACKS:
        browse_enc.steps = current_track_index
    disp.bl_DutyCycle(BACKLIGHT_ON_DUTY)
    render()
    arm_backlight_sleep()
    log_event("backlight_wake", level=level, show=selected_show)


def wake_or(action):
    """Every real input handler routes through here instead of being
    wired to its action directly — see station_browser.py's wake_or()
    for the full reasoning. back_btn's long-press (System Selector
    hand-off) and vol_btn's long-press (pause) both skip this wrapper
    deliberately — see their own held/released handlers below for why."""
    global backlight_wake_until, current_input_source
    if backlight_asleep:
        wake_backlight()
    elif time.time() < backlight_wake_until:
        backlight_wake_until = time.time() + BACKLIGHT_WAKE_GRACE
    else:
        current_input_source = "physical"
        action()
        current_input_source = "system"
        arm_backlight_sleep()


def watch_track(proc, idx):
    """Waits for the process to exit and — if it's still the current one
    and wasn't superseded by a manual skip — advances to the next track.
    This is what was missing before: nothing watched for a track actually
    ending, so playback just stopped after whichever track was current.
    (This used to also watch stdout for mpg123's format-lock line to
    drive a Loading…/Playing Now status — removed 2026-09-13 along with
    that status line, since the progress box staying at zero fill already
    implies "not playing yet" without needing its own indicator.)

    The current_proc check below has to happen under playback_lock, not
    just read bare — a real bug, confirmed live 2026-09-13: pressing skip
    while a track's own watcher was independently waking up on that same
    track's natural end raced this check against play_track()'s own
    reassignment of current_proc, and lost — the watcher would still see
    itself as "current" and advance too, on top of the manual skip's own
    advance. That's exactly what cascaded through an entire setlist in
    Matt's report: each track played twice before moving on, all the way
    to the end. play_track() already serializes its own critical section
    under this same lock; this check needed to join that serialization,
    not just race alongside it.

    Extended 2026-09-24 for Play All/Shuffle: when a show's *last* track
    ends and a queue is active (active_queue non-empty — set by
    start_queue()), pop the next show and hand off to play_show() instead
    of just stopping. active_queue.pop(0) is a mutation, not a rebind, so
    it's safe from inside this same locked section without a `global`
    declaration — and computing it here (not after releasing the lock)
    keeps it in the same serialized check as should_advance, for the same
    reason that check itself has to be lock-protected."""
    global level
    proc.wait()
    if shutting_down:
        return  # app is on its way out — don't spawn a new process behind its back
    with playback_lock:
        if current_proc is not proc:
            return  # superseded by a manual skip or a new show — not this watcher's call anymore
        should_advance = idx + 1 < len(current_tracks)
        # The show just reached its own natural end (last track, not a
        # manual skip — see record_show_completed()'s docstring above).
        finished_identifier = selected_show["identifier"] if not should_advance and selected_show else None
        next_queued_show = active_queue.pop(0) if not should_advance and active_queue else None
    if shutting_down:
        return
    if finished_identifier is not None:
        # The show genuinely ended here — last track, nothing queued after
        # it — so its resume point is stale rather than useful; clear it
        # now, outside the lock (same as record_show_completed() above,
        # neither is on the hot per-detent path set_resume_point() is on).
        clear_resume_point(finished_identifier)
    if should_advance:
        play_track(idx + 1)
    elif next_queued_show is not None:
        play_show(next_queued_show)
    elif finished_identifier is not None:
        # A show ending on its own, with no Play All/Shuffle queue behind
        # it, used to just silently stop — no logic for it at all (Matt,
        # 2026-10-31: "there seems to be no logic for when a show ends. I
        # think it should go back to root... as if a tape had ended").
        # Lands on the treetop specifically, not wherever Back would
        # return to — a tape ending and pressing Back are different
        # gestures; this one goes all the way home.
        #
        # Real bug found 2026-11-01 (Matt: "just finished an Air Miami
        # show... sitting at a completed track view, not returning to
        # root"): this originally just set level and rendered, without
        # calling stop_playback() first — current_proc was left holding a
        # stale reference to the already-exited mpg123 process (exiting on
        # its own doesn't make the variable None; only stop_playback()
        # does that). arm_idle_revert() below unconditionally re-arms
        # whenever current_proc is not None, and 8 seconds later its timer
        # (revert_to_now_playing(), built for "the user briefly browsed
        # away from an ACTIVELY playing show") fired, saw that same stale
        # non-None current_proc, and snapped level straight back to
        # LEVEL_TRACKS — undoing this block every single time, silently,
        # with nothing logged. stop_playback() here is a no-op on the
        # process itself (already exited) but correctly clears current_proc
        # to None, which both stops idle-revert from re-arming at all and
        # correctly drops the treetop's "Now Playing" row, since nothing
        # actually is anymore.
        stop_playback()
        play_tape_sound(TAPE_END_PATH)
        level = LEVEL_TREETOP
        browse_enc.steps = 0
        draw_list()
        arm_idle_revert()


def play_track(idx):
    global current_proc, current_track_index, track_start_time, paused, pause_started_at, accumulated_pause
    if shutting_down:
        return  # defense-in-depth alongside watch_track()'s own check — see shutting_down above
    with playback_lock:
        cancel_idle_revert()
        stop_playback()
        current_track_index = idx
        browse_enc.steps = idx  # keep dial position in sync — watch_track()'s auto-advance only updated
                                 # current_track_index before, leaving browse_enc.steps stale, so
                                 # draw_tracks_view()'s current_index()-derived idx (title, N of M,
                                 # progress-bar duration) kept showing the *previous* track after any
                                 # natural track-end advance. Confirmed live by Matt 2026-09-13.
        # (the title's marquee resets itself automatically — draw_marquee_line's
        # per-key state machine notices the text changed and starts a fresh hold)
        track_start_time = time.time()  # wall-clock elapsed, not mpg123-reported; pause time is netted out by track_elapsed()
        paused = False  # a new track always starts playing, even if the last one was paused
        pause_started_at = None
        accumulated_pause = 0.0
        if selected_show is not None:
            set_resume_point(selected_show["identifier"], idx, len(current_tracks))
        log_event("track_change", track=idx + 1, of=len(current_tracks), title=current_tracks[idx]["title"], show=selected_show)
        current_proc = subprocess.Popen(["mpg123", "-q", current_tracks[idx]["url"]])
        threading.Thread(target=watch_track, args=(current_proc, idx), daemon=True).start()
    ensure_progress_timer_running()
    if not overlay_active:
        draw_tracks_view()


def play_show(d):
    """Deliberately does NOT stop the currently-playing show up front —
    a real bug, confirmed live 2026-09-13: that early stop_playback() call
    wasn't protected by playback_lock, and could race the old show's own
    watch_track() (naturally advancing while this function's network
    fetch was still in flight) — the old show would keep playing its
    *own* next track during the fetch, then get abruptly cut off once
    this function reached play_track(0), producing exactly the "playing
    both shows on top of each other" Matt reported. Letting the old show
    keep playing normally during the fetch, then handing the whole stop-
    old/start-new transition to play_track(0) at the end — which already
    serializes correctly under playback_lock — closes the race by
    construction instead of adding more locking here."""
    global selected_show, playing_artist, playing_year, current_tracks, current_venue, level
    global context_fragment_index, context_phase, context_phase_start
    print(f"Loading tracks for {d.get('title')}...")
    try:
        meta = fetch_show_metadata(d["identifier"])
        tracks = extract_tracks(d["identifier"], meta)
        venue = extract_venue(meta)
    except Exception as e:
        print("Failed to load tracks:", e)
        return
    if not tracks:
        print("No playable tracks found for this show.")
        return
    if selected_show is not None and selected_show["identifier"] != d["identifier"]:
        # A different show was already playing — it's being swapped out
        # for this one, so it gets the "stopped" cue too, not just a
        # natural track-12-of-12 ending.
        play_tape_sound(TAPE_END_PATH)
    play_tape_sound(TAPE_START_PATH)
    selected_show = d
    playing_artist = selected_artist
    playing_year = selected_year
    current_tracks = tracks
    current_venue = venue
    level = LEVEL_TRACKS
    record_play(d["identifier"])
    record_show_played(d["identifier"])

    date_key = (d.get("date") or "")[:10]
    context_fragment_index = 0
    context_phase = "hold"
    context_phase_start = time.time()
    ensure_day_weather_fresh(date_key)

    resume_idx = get_resume_point(d["identifier"])
    start_idx = resume_idx if resume_idx is not None and resume_idx < len(tracks) else 0
    browse_enc.steps = start_idx
    play_track(start_idx)


def on_rotate():
    if level == LEVEL_TRACKS:
        play_track(current_index())
    else:
        draw_list()
        arm_idle_revert()


def start_queue(shows, label):
    """Common entry point for every "Play All"/Shuffle sentinel — shows is
    the full ordered (or already-shuffled) list to play through; the
    first show starts immediately, the rest become active_queue for
    watch_track() to auto-advance into once each show's last track ends."""
    global active_queue, queue_label, came_from_flat_list, came_from_shuffle
    came_from_flat_list = None
    came_from_shuffle = False
    queue_label = label
    active_queue = list(shows[1:])
    play_show(shows[0])


def on_browse_pressed():
    global level, selected_artist, selected_year, active_flat_list, active_artist_letter
    global active_new_date, came_from_flat_list, came_from_shuffle, active_queue, queue_label
    if level == LEVEL_TREETOP:
        choice = treetop_items()[current_index()]
        if choice == "Now Playing":
            # Reuses revert_to_now_playing() rather than a bare level
            # flip — selected_artist/selected_year may have drifted from
            # what's actually playing if the user backed out further and
            # browsed elsewhere before hitting this row, and that
            # function already exists specifically to restore them from
            # playing_artist/playing_year. came_from_flat_list/
            # came_from_shuffle/queue_label are untouched either way, so
            # Back from here still returns wherever this session actually
            # started (2026-09-24).
            revert_to_now_playing()
            return
        if choice == "Shuffle All":
            # Picks-and-plays ONE show in one step — no intermediate list
            # screen, no queue, per Matt: "pics a show from All Artists
            # and starts playing it." Distinct from Favorites' own local
            # Shuffle sentinel below, which DOES queue through everything.
            active_queue = []
            queue_label = None
            came_from_shuffle = True
            came_from_flat_list = None
            all_shows = [d for shows in artists.values() for d in shows]
            play_show(random.choice(all_shows))
            return
        if choice == "All Artists":
            level = LEVEL_ARTIST_LETTERS
        elif choice == "Discover":
            level = LEVEL_DISCOVER_MENU
        elif choice == "Favorites":
            active_flat_list = "starred"
            level = LEVEL_FLAT_LIST
        else:  # "Recently Played"
            active_flat_list = "recently_played"
            level = LEVEL_FLAT_LIST
        browse_enc.steps = 0
        draw_list()
        arm_idle_revert()
    elif level == LEVEL_DISCOVER_MENU:
        choice = discover_menu_kinds()[current_index()]
        if choice == "new":
            level = LEVEL_NEW_DATES
        else:
            active_flat_list = choice
            level = LEVEL_FLAT_LIST
        browse_enc.steps = 0
        draw_list()
        arm_idle_revert()
    elif level == LEVEL_NEW_DATES:
        active_new_date = new_to_archive_dates()[current_index()]
        active_flat_list = "new"
        level = LEVEL_FLAT_LIST
        browse_enc.steps = 0
        draw_list()
        arm_idle_revert()
    elif level == LEVEL_ARTIST_LETTERS:
        active_artist_letter = artist_letters()[current_index()]
        level = LEVEL_ARTISTS
        browse_enc.steps = 0
        draw_list()
        arm_idle_revert()
    elif level == LEVEL_ARTISTS:
        selected_artist = current_list()[current_index()]
        level = LEVEL_YEARS
        browse_enc.steps = 0
        draw_list()
        arm_idle_revert()
    elif level == LEVEL_YEARS:
        choice = current_list()[current_index()]
        if choice is PLAY_ALL_SENTINEL:
            start_queue(list(artists[selected_artist]), "Play All")  # already date-sorted ascending
            return
        selected_year = choice
        level = LEVEL_SHOWS
        browse_enc.steps = 0
        draw_list()
        arm_idle_revert()
    elif level == LEVEL_SHOWS:
        choice = current_list()[current_index()]
        if choice is PLAY_ALL_SENTINEL:
            start_queue(shows_for_year(selected_artist, selected_year), "Play All")
            return
        came_from_flat_list = None
        came_from_shuffle = False
        active_queue = []
        queue_label = None
        play_show(choice)
    elif level == LEVEL_FLAT_LIST:
        choice = current_list()[current_index()]
        if choice is PLAY_ALL_SENTINEL:
            start_queue(starred_shows(), "Play All")
            return
        if choice is SHUFFLE_SENTINEL:
            shuffled = starred_shows()
            random.shuffle(shuffled)
            start_queue(shuffled, "Shuffle")
            return
        came_from_flat_list = active_flat_list
        came_from_shuffle = False
        active_queue = []
        queue_label = None
        play_show(choice)
    elif level == LEVEL_TRACKS:
        # Favorite-toggle the currently playing show — same gesture and
        # meaning as Pocket Protest's own Browse-while-playing (Matt,
        # 2026-09-24: "implemented exactly like that in the podcast app").
        if selected_show is not None:
            added = toggle_starred(selected_show["identifier"])
            log_event("favorite_toggle", show=selected_show.get("identifier"), added=added)
            draw_tracks_view()


def on_back_pressed():
    global level, selected_artist, selected_year
    if level == LEVEL_TRACKS:
        # Return to whichever flat list this Now Playing session actually
        # came from (came_from_flat_list, set in on_browse_pressed) — used
        # to always assume Shows, which was wrong once Favorites became a
        # second way to reach LEVEL_TRACKS (2026-09-24), then wrong again
        # once Discover's four flat lists became more ways still. Shuffle
        # (treetop) and any active Play All/Shuffle queue have no single
        # list of their own to return to — straight to the treetop.
        if came_from_shuffle or queue_label is not None:
            level = LEVEL_TREETOP
            browse_enc.steps = TREETOP_ITEMS.index("Shuffle All" if came_from_shuffle else "All Artists")
            draw_list()
            arm_idle_revert()
            return
        if came_from_flat_list is not None:
            level = LEVEL_FLAT_LIST
        else:
            level = LEVEL_SHOWS
        # current_list() here (not a hand-rebuilt raw list) so the index
        # lands correctly against whatever's actually DISPLAYED — Shows and
        # the starred flat list both get a Play All (and Shuffle) sentinel
        # prepended when there's more than one real item, which would
        # throw a raw list's index off by one or two.
        shows = current_list()
        browse_enc.steps = shows.index(selected_show) if selected_show in shows else 0
        draw_list()
        arm_idle_revert()
    elif level == LEVEL_FLAT_LIST:
        if active_flat_list == "new":
            level = LEVEL_NEW_DATES
            dates = new_to_archive_dates()
            browse_enc.steps = dates.index(active_new_date) if active_new_date in dates else 0
        else:
            parent = FLAT_LIST_PARENT[active_flat_list]
            level = parent
            if parent == LEVEL_TREETOP:
                # Was hardcoded to "Favorites" — the only LEVEL_TREETOP-
                # parented flat list until "recently_played" joined it
                # here 2026-10-31. Fixed to resolve whichever one is
                # actually active via its own FLAT_LISTS label, which
                # always matches its TREETOP_ITEMS entry verbatim
                # ("Favorites", "Recently Played").
                browse_enc.steps = TREETOP_ITEMS.index(FLAT_LISTS[active_flat_list][0])
            else:
                kinds = discover_menu_kinds()
                browse_enc.steps = kinds.index(active_flat_list) if active_flat_list in kinds else 0
        draw_list()
        arm_idle_revert()
    elif level == LEVEL_NEW_DATES:
        level = LEVEL_DISCOVER_MENU
        kinds = discover_menu_kinds()
        browse_enc.steps = kinds.index("new") if "new" in kinds else 0
        draw_list()
        arm_idle_revert()
    elif level == LEVEL_DISCOVER_MENU:
        level = LEVEL_TREETOP
        browse_enc.steps = TREETOP_ITEMS.index("Discover")
        draw_list()
        arm_idle_revert()
    elif level == LEVEL_SHOWS:
        prev_year = selected_year
        level = LEVEL_YEARS
        selected_year = None
        years = current_list()  # via current_list(), not a raw list — see the LEVEL_TRACKS branch above
        browse_enc.steps = years.index(prev_year) if prev_year in years else 0
        draw_list()
        arm_idle_revert()
    elif level == LEVEL_YEARS:
        prev_artist = selected_artist
        level = LEVEL_ARTISTS
        selected_artist = None
        names = artists_for_letter(active_artist_letter) if active_artist_letter else ARTIST_NAMES
        browse_enc.steps = names.index(prev_artist) if prev_artist in names else 0
        draw_list()
        arm_idle_revert()
    elif level == LEVEL_ARTISTS:
        level = LEVEL_ARTIST_LETTERS
        letters = artist_letters()
        browse_enc.steps = letters.index(active_artist_letter) if active_artist_letter in letters else 0
        draw_list()
        arm_idle_revert()
    elif level == LEVEL_ARTIST_LETTERS:
        level = LEVEL_TREETOP
        browse_enc.steps = TREETOP_ITEMS.index("All Artists")
        draw_list()
        arm_idle_revert()
    # LEVEL_TREETOP: already at the top, no-op
    else:
        arm_idle_revert()


def show_overlay(line1, line2, revert_after=1.5, draw_fn=None):
    """draw_fn, if given, replaces the default line1/line2 text layout —
    used by the volume panel below without duplicating the revert-timer
    plumbing every overlay needs."""
    global overlay_timer, overlay_active
    if shutting_down:
        return  # don't touch the display once module_exit() may already be tearing it down
    overlay_active = True

    with display_lock:
        canvas = Image.new("RGB", (SCREEN_W, 240), BG)
        draw = ImageDraw.Draw(canvas)
        draw_frame_border(draw)
        if draw_fn is not None:
            draw_fn(draw)
        else:
            draw.text((PAD, 90), line1, font=font_np_giant, fill=GOLD)
            draw.text((PAD, 150), line2, font=font_meta, fill=DIM)
        show(canvas)

    if overlay_timer is not None:
        overlay_timer.cancel()

    def _revert():
        global overlay_active
        overlay_active = False
        if level == LEVEL_TRACKS:
            draw_tracks_view()
        else:
            draw_list()

    overlay_timer = threading.Timer(revert_after, _revert)
    overlay_timer.daemon = True
    overlay_timer.start()


# Volume range remap, Matt 2026-09-20/21 (third ask, landing it properly this
# time): the bottom half of the hardware's own 0-100 range is inaudible, so
# it's hidden from the user entirely rather than just floored. `volume`
# everywhere in this file (display, /state, logs) is a LOGICAL 0-100 value
# that only maps onto the hardware's usable upper half — logical 0 = raw 50,
# logical 100 = raw 100. Only _raw_volume_percent() converts to the real
# amixer percentage, at the last possible moment. This is why the overlay
# bar needed no separate visual fix: once it reads the logical value instead
# of the raw one, it already only ever shows the usable range.
def _raw_volume_percent(logical):
    return round(50 + logical / 2)


VOLUME_PANEL_GREY = (128, 128, 128)  # "50% grey" — a literal mid-grey badge
VOLUME_BAR_TRACK = (90, 90, 90)
VOLUME_BAR_FILL = GOLD


def draw_speaker_icon(draw, cx, cy, color, size=15, muted=False):
    """Speaker body + cone + two sound-wave arcs, built from primitives —
    no icon font/asset needed for one glyph. Muted just omits the sound-
    wave arcs (silence), same body/cone otherwise — no separate mute
    glyph (an X, a slash) needed."""
    body_w, body_h = size * 0.55, size * 0.9
    left = cx - size * 1.3
    draw.rectangle(
        [left, cy - body_h / 2, left + body_w, cy + body_h / 2],
        fill=color,
    )
    draw.polygon([
        (left + body_w, cy - body_h / 2),
        (left + body_w + size * 0.7, cy - size),
        (left + body_w + size * 0.7, cy + size),
        (left + body_w, cy + body_h / 2),
    ], fill=color)
    if muted:
        return
    tip_x = left + body_w + size * 0.7
    for r in (size * 0.55, size * 0.95):
        draw.arc(
            [tip_x - r * 0.2, cy - r, tip_x + r * 1.6, cy + r],
            start=-45, end=45, fill=color, width=2,
        )


def draw_volume_panel(draw, vol, muted=False):
    """Muted reuses this exact panel — same speaker icon (minus the sound
    waves) and same bar shape, just empty (0% fill, track only) — the
    same visual language as a real 0% volume, not separate text or a new
    glyph (Matt 2026-09-13: "no more text... use the visual language
    we've created for the vol level")."""
    panel_w, panel_h = 148, 116
    px0 = (SCREEN_W - panel_w) // 2
    py0 = (240 - panel_h) // 2 - 6
    draw.rounded_rectangle(
        [(px0, py0), (px0 + panel_w, py0 + panel_h)],
        radius=16, fill=VOLUME_PANEL_GREY,
    )

    draw_speaker_icon(draw, px0 + panel_w // 2, py0 + 42, WHITE, muted=muted)

    bar_w = panel_w - 36
    bar_x0 = px0 + 18
    bar_y0 = py0 + panel_h - 30
    bar_h = 10
    draw.rounded_rectangle(
        [(bar_x0, bar_y0), (bar_x0 + bar_w, bar_y0 + bar_h)],
        radius=bar_h // 2, fill=VOLUME_BAR_TRACK,
    )
    if not muted:
        fill_w = max(bar_h, round(bar_w * (vol / 100)))
        draw.rounded_rectangle(
            [(bar_x0, bar_y0), (bar_x0 + fill_w, bar_y0 + bar_h)],
            radius=bar_h // 2, fill=VOLUME_BAR_FILL,
        )


def apply_volume(vol):
    """Push to the hardware mixer only — no overlay, no persisted-state
    write. Used once at startup to restore the last saved level without
    flashing the volume panel over the app's real root screen on launch
    (Matt, 2026-10-10: "couldn't [apps] just land at the apps root and
    not display the volume screen when they launch")."""
    subprocess.run(["amixer", "sset", "Speaker", f"{_raw_volume_percent(vol)}%"], capture_output=True)


def set_volume(new_volume):
    global volume
    volume = max(0, min(100, new_volume))  # logical scale — see _raw_volume_percent()
    apply_volume(volume)
    log_event("volume_change", volume=volume)
    save_volume_state(volume)
    show_overlay(None, None, draw_fn=lambda draw: draw_volume_panel(draw, volume))


VOLUME_STEP = 2.5  # half the old step (5) — Matt 2026-09-20/21, deliberately separate
                    # from the range remap above: more turns to cover the same range


def volume_up():
    set_volume(volume + VOLUME_STEP)


def volume_down():
    set_volume(volume - VOLUME_STEP)


def toggle_pause():
    """Long-press Volume. No-op if nothing's playing. Takes playback_lock so
    it can't interleave with play_track()'s stop-old/start-new transition
    (the same race class that lock exists for) — a pause landing between
    the old process's death and the new one's spawn would otherwise signal
    a dead or wrong PID."""
    global paused, pause_started_at, accumulated_pause
    with playback_lock:
        proc = current_proc
        if proc is None or proc.poll() is not None:
            return
        try:
            if not paused:
                os.kill(proc.pid, signal.SIGSTOP)
                paused = True
                pause_started_at = time.time()
            else:
                os.kill(proc.pid, signal.SIGCONT)
                accumulated_pause += time.time() - pause_started_at
                pause_started_at = None
                paused = False
        except ProcessLookupError:
            return  # process vanished between poll() and the signal — nothing to pause
    log_event("pause_change", paused=paused)
    if level == LEVEL_TRACKS and not overlay_active:
        draw_tracks_view()


def toggle_mute():
    """Now wired to the physical Volume encoder's click too (2026-09-23,
    matching station_browser.py's LotD design exactly, per Matt: "bring
    over the mute function from LotD... and all of its design/logic") —
    previously remote-only here on the theory that the encoder's click was
    too noisy/unreliable without VCC to trust for something this
    disruptive. station_browser.py wires the same physical gesture
    directly and hasn't shown that problem in practice, so this follows
    suit; if it turns out unreliable here too, that'll surface the same
    way the Back-button/Stop-button issues did — through real use.

    Muted shows the volume panel with an empty bar (see
    draw_volume_panel); unmuted just calls set_volume() and shows the
    exact same restored-volume panel a normal knob turn would — no
    separate "Unmuted" screen, per Matt 2026-09-13."""
    global muted, pre_mute_volume, volume
    muted = not muted
    if muted:
        pre_mute_volume = volume
        volume = 0
        subprocess.run(["amixer", "sset", "Speaker", "0%"], capture_output=True)
        log_event("mute_change", muted=True)
        show_overlay(None, None, draw_fn=lambda draw: draw_volume_panel(draw, 0, muted=True))
    else:
        log_event("mute_change", muted=False)
        set_volume(pre_mute_volume)


# Remote control, for the mirror viewer page — same trust-the-LAN, no-auth
# posture as station_browser.py's control server. Runs in-process since it
# needs direct access to the live browse/playback state.
CONTROL_PORT = 8001


def remote_next():
    browse_enc.steps += 1
    on_rotate()


def remote_prev():
    browse_enc.steps -= 1
    on_rotate()


def remote_select():
    """Equivalent of pressing the Browse button — drills into an artist,
    starts playing a show, or (in Tracks) does nothing, same as physical."""
    on_browse_pressed()


def remote_back():
    """Equivalent of pressing the dedicated Back button — backs out a
    level (Tracks -> Shows -> Years -> Artists)."""
    on_back_pressed()


def launch_system_selector():
    """Long-press Back (Matt, 2026-10-05) hands off to the on-device
    System Selector via the same /start/<app> call the mirror page's own
    app-switch buttons already use — launcher_server.py's start_app()
    stops whatever it thinks is running (this process) through the same
    graceful SIGINT path remote_kill() sends itself, then starts
    system_selector. Falls back to a bare self-exit if the launcher's
    unreachable, matching station_browser.py's identical helper."""
    try:
        req = urllib.request.Request("http://localhost:8002/start/system_selector", method="POST")
        urllib.request.urlopen(req, timeout=5)
    except Exception:
        remote_kill()


def remote_kill():
    """Same self-signal pattern already used for launcher.py's exit-to-
    launcher gesture (hold-5s Back) — a background HTTP-handler thread
    can't just exit the process (SystemExit there only kills that one
    thread, not the app), so send the process a real SIGINT instead. That
    runs through the exact same clean shutdown path as pressing Ctrl+C at
    the console (stop_playback/module_exit in the try/finally below).
    Sets shutting_down immediately, right here, rather than waiting for
    the main thread to notice the signal — closes the race window as
    early as possible (see shutting_down's own comment above)."""
    global shutting_down
    shutting_down = True
    os.kill(os.getpid(), signal.SIGINT)


def current_label():
    """What's currently highlighted, for levels remote_select would act on
    — Tracks already has its own now_playing/track fields below. Artists
    and Years are both plain strings already; Shows are docs needing a
    field pulled out of them."""
    items = current_list()
    if not items or level == LEVEL_TRACKS:
        return None
    item = items[current_index()]
    if item is PLAY_ALL_SENTINEL:
        return "Play All"
    if item is SHUFFLE_SENTINEL:
        return "Shuffle"
    if level == LEVEL_TREETOP and item == "Now Playing":
        return now_playing_label()
    if level == LEVEL_DISCOVER_MENU:
        return FLAT_LISTS[item][0]
    if level == LEVEL_NEW_DATES:
        return mmddyy(item)
    if level in (LEVEL_TREETOP, LEVEL_ARTIST_LETTERS, LEVEL_ARTISTS, LEVEL_YEARS):
        return item
    return item.get("date", "") or item.get("title", "")


def control_state():
    now_playing = None
    if level == LEVEL_TRACKS and selected_show is not None:
        artist = selected_show.get("creator") or "Unknown Artist"
        if isinstance(artist, list):
            artist = artist[0]
        now_playing = artist
    level_names = {
        LEVEL_TREETOP: "treetop", LEVEL_DISCOVER_MENU: "discover_menu",
        LEVEL_ARTIST_LETTERS: "artist_letters", LEVEL_ARTISTS: "artists",
        LEVEL_YEARS: "years", LEVEL_SHOWS: "shows", LEVEL_NEW_DATES: "new_dates",
        LEVEL_FLAT_LIST: "flat_list", LEVEL_TRACKS: "tracks",
    }
    return {
        "level": level_names[level],
        "highlighted": current_label(),
        "now_playing": now_playing,
        "track": f"{current_track_index + 1} of {len(current_tracks)}" if current_tracks else None,
        "volume": volume,
        "muted": muted,
        "paused": paused,
    }


class ControlHandler(http.server.BaseHTTPRequestHandler):
    ACTIONS = {
        "/next": remote_next,
        "/prev": remote_prev,
        "/select": remote_select,
        "/back": remote_back,
        "/volume_up": volume_up,
        "/volume_down": volume_down,
        "/mute": toggle_mute,
        "/pause": toggle_pause,
        "/wake": wake_backlight,
        "/kill": remote_kill,
    }

    def _send_json(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/state":
            self._send_json(200, control_state())
        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self):
        global current_input_source
        action = self.ACTIONS.get(self.path)
        if action is None:
            self._send_json(404, {"error": "not found"})
            return
        current_input_source = "remote"
        action()
        current_input_source = "system"
        self._send_json(200, control_state())

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.end_headers()

    def log_message(self, format, *args):
        pass  # keep console output focused on playback status, not HTTP access noise


def start_control_server():
    server = http.server.ThreadingHTTPServer(("0.0.0.0", CONTROL_PORT), ControlHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()


browse_enc.when_rotated = lambda: wake_or(on_rotate)
browse_btn.when_pressed = lambda: wake_or(on_browse_pressed)
# Back click/hold split (2026-10-05), same shape as vol_btn's below: a
# hold/release is one physical gesture split across two gpiozero
# callbacks sharing _back_held_fired. _on_back_held skips wake_or()
# deliberately (mirrors station_browser.py) — waking the backlight
# consumes the gesture on its own, same "swallow one input to wake"
# rule used everywhere else, so a long-press that arrives asleep only
# wakes the screen rather than also launching the selector blind.
_back_held_fired = False


def _on_back_held():
    global _back_held_fired
    _back_held_fired = True
    if backlight_asleep or time.time() < backlight_wake_until:
        wake_backlight()
        return
    launch_system_selector()


def _on_back_released():
    global _back_held_fired
    was_held = _back_held_fired
    _back_held_fired = False
    if not was_held:
        wake_or(on_back_pressed)


back_btn.when_held = _on_back_held
back_btn.when_released = _on_back_released
vol_enc.when_rotated_clockwise = lambda: wake_or(volume_up)
vol_enc.when_rotated_counter_clockwise = lambda: wake_or(volume_down)
# Volume click: short press = mute, long press (HOLD_TIME) = pause. Same
# split-across-two-gpiozero-callbacks pattern as pocket_protest.py's
# _on_vol_held/_on_vol_released: when_held fires the long-press action once
# the hold threshold passes, and the flag tells when_released whether the
# short-press action still needs to run.
_vol_held_fired = False


def _on_vol_held():
    global _vol_held_fired
    _vol_held_fired = True
    wake_or(toggle_pause)


def _on_vol_released():
    global _vol_held_fired
    was_held = _vol_held_fired
    _vol_held_fired = False
    if not was_held:
        wake_or(toggle_mute)


vol_btn.when_held = _on_vol_held
vol_btn.when_released = _on_vol_released
arm_backlight_sleep()

start_control_server()
apply_volume(volume)
# No explicit start for the context row's ticker — it lazily arms itself
# the first time draw_context_row() actually runs (ensure_context_ticker_running).

# "Like a radio" auto-launch (Matt, 2026-10-31: "make the interaction
# like a radio in all apps. when you choose something, something starts
# playing from that app and it's an attempt to resume something you
# already like" — "resume whatever was last playing. if nothing was
# playing, resume something from the recently played list"). Both rules
# collapse into this one call: play_show() already resumes from
# get_resume_point() if the most-recently-played show still has a live
# one (it was "last playing," not yet finished), or starts fresh at
# track 0 if not (nothing was genuinely mid-play, so just begin
# something from the list) — the same unified behavior already used for
# every *manual* re-selection of a show, just triggered once at boot.
# Left of the Dial already does the equivalent (auto-plays the last/
# first station on boot); this brings Chicago Tape Guy in line with it.
_auto_launch_shows = recently_played_shows()
if _auto_launch_shows:
    # Real bug found 2026-10-31 testing this exact auto-launch: calling
    # play_show() directly, the way this originally shipped, leaves
    # active_flat_list/came_from_flat_list/came_from_shuffle/active_queue/
    # queue_label all at their class defaults (None/False/[]/None) since
    # none of the normal entry points (on_browse_pressed()'s
    # LEVEL_FLAT_LIST branch, Play All, Shuffle) ever ran — those are what
    # every manual show-selection path sets before calling play_show(),
    # and several Back-navigation branches (on_back_pressed() leaving
    # LEVEL_TRACKS or LEVEL_SHOWS) assume they're already correctly
    # populated, in particular that selected_artist/selected_year are
    # real values once you're backing out of an Artist/Year-reached show.
    # Confirmed live: backing out twice from an auto-launched show
    # crashed on_back_pressed() and the track-scroll ticker over and over
    # with "'NoneType' object has no attribute 'upper'" at
    # `title = selected_artist.upper()` (LEVEL_YEARS), stuck the screen
    # entirely. Setting the exact same state on_browse_pressed()'s own
    # LEVEL_FLAT_LIST branch sets before its play_show() call — as if the
    # user had manually selected this show from Recently Played — makes
    # Back behave identically and correctly either way.
    active_flat_list = "recently_played"
    came_from_flat_list = "recently_played"
    came_from_shuffle = False
    active_queue = []
    queue_label = None
    play_show(_auto_launch_shows[0])
if level == LEVEL_TREETOP:
    # Either there's no play history yet (first-ever boot) or play_show()
    # above failed (e.g. offline) and silently returned without changing
    # level — either way, fall back to the normal treetop landing.
    draw_list()
print("Turn to browse, press to select/play. Back button backs out a level. "
      "In a show, turning Browse skips tracks directly. Ctrl+C to quit.")

try:
    pause()
except KeyboardInterrupt:
    pass
finally:
    shutting_down = True  # defense-in-depth for a direct Ctrl+C, not just remote_kill()
    stop_playback()
    save_resume_points()  # flush any debounced resume-point write (see RESUME_SAVE_DEBOUNCE) before exit
    disp.module_exit()
