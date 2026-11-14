#!/usr/bin/env python3
"""Browse the broader Internet Archive Live Music Archive (collection:etree)
in the exact same iPod-style column view Chicago Tape Guy (ia_favorites.py)
already uses: Browse encoder scrolls, press drills in, a separate Back
button (GPIO24) backs out a level, Volume's long-press pauses. This is a
SEPARATE app, not a Chicago Tape Guy mode — different source collection
(the whole trade-friendly Archive, not just the aadamjacobs/Chicago
collection), different artist roster, its own state files.

Content scope: a hand-picked seed of artists mined from Matt's own real
listening data (regex-mined from the Pocket Protest tracklists AND his
actual Apple Music play counts), cross-checked against collection:etree
for real presence, with any show already covered by Chicago Tape Guy
excluded PER-SHOW (not per-artist — see live_from_the_archive_index.py's own
docstring: artists like Mogwai have 496 etree shows and only 6 already in
Chicago Tape Guy, so excluding the whole artist would throw away the
other 490). Run live_from_the_archive_index.py by hand to (re)build the index this
app reads; it is not re-fetched live here the way venue/weather data is
elsewhere in this project, since the actual seed-artist list is a curated,
slow-moving editorial choice, not something to silently drift on its own.

App name: "Live from the Archive" (confirmed by Matt, 2026-11-09).

Visual identity: reuses Chicago Tape Guy's cassette reels verbatim
(draw_tape_reels() below), not a bespoke design — tried a large
reel-to-reel transport first (bigger flange, tape-pack ring, flange
knockouts revealing tape volume, several rounds of real reference
photos and a hand-built mockup), but Matt called it 2026-11-10: "strip
that all out and just have it mirror the CTG tape/playback design and
logic. simple. got too skewmorphic." No tape-insert/eject sound cue —
Chicago Tape Guy's clips are its own asset, nothing has been recorded
for this app; open follow-up, not an oversight."""
import sys
import os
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

current_input_source = "system"


def log_event(event, **fields):
    entry = {
        "ts": datetime.datetime.now().isoformat(timespec="seconds"),
        "event": event,
        "source": current_input_source,
        **fields,
    }
    print(json.dumps(entry))


# On-device starred list — same shape/role as Chicago Tape Guy's
# ia_favorites_starred.json, own filename so switching apps can never
# clobber the other's (the exact collision class flagged in that file's
# own FAVORITES_PATH comment — never reuse another app's filename here).
STARRED_PATH = os.path.join(_SOFTWARE_DIR, "live_from_the_archive_favorites.json")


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
        print("Warning: could not write live_from_the_archive_favorites.json:", e)


STARRED_IDS = load_starred()


def is_starred(identifier):
    return identifier in STARRED_IDS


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


# Device-local play count, same convention as Chicago Tape Guy's
# ia_play_counts.json (ticker shows "XXX plays (all) · YYY plays (you)").
PLAY_COUNTS_PATH = os.path.join(_SOFTWARE_DIR, "live_from_the_archive_play_counts.json")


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
        print("Warning: could not write live_from_the_archive_play_counts.json:", e)


PLAY_COUNTS = load_play_counts()


def record_play(identifier):
    PLAY_COUNTS[identifier] = PLAY_COUNTS.get(identifier, 0) + 1
    save_play_counts()


# "Recently played" at the treetop root — same browser-history-style
# behavior as the other two apps (one timestamp per show, overwritten on
# every (re)play, sorted most-recent-first).
RECENTLY_PLAYED_PATH = os.path.join(_SOFTWARE_DIR, "live_from_the_archive_recently_played.json")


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
        print("Warning: could not write live_from_the_archive_recently_played.json:", e)


RECENTLY_PLAYED = load_recently_played()


def record_show_played(identifier):
    RECENTLY_PLAYED[identifier] = time.time()
    save_recently_played()


def recently_played_shows():
    all_shows = {d["identifier"]: d for shows in artists.values() for d in shows}
    ids = sorted(RECENTLY_PLAYED, key=RECENTLY_PLAYED.get, reverse=True)
    return [all_shows[i] for i in ids if i in all_shows]


# "Shows you starred but never finished" — same heuristic as Chicago Tape
# Guy's (a show counts as finished only when its last track ends on its
# own, see watch_track() below).
COMPLETED_SHOWS_PATH = os.path.join(_SOFTWARE_DIR, "live_from_the_archive_completed.json")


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
        print("Warning: could not write live_from_the_archive_completed.json:", e)


COMPLETED_SHOW_IDS = load_completed_shows()


def record_show_completed(identifier):
    if identifier not in COMPLETED_SHOW_IDS:
        COMPLETED_SHOW_IDS.add(identifier)
        save_completed_shows()


def unfinished_favorites_shows():
    return [d for d in starred_shows() if d["identifier"] not in COMPLETED_SHOW_IDS]


# Resume points — {identifier: {"track": idx, "of": total}} — identical
# mechanism and reasoning to Chicago Tape Guy's (no in-track seek needed,
# play_track() just starts mpg123 fresh on the remembered track).
RESUME_PATH = os.path.join(_SOFTWARE_DIR, "live_from_the_archive_resume.json")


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
        print("Warning: could not write live_from_the_archive_resume.json:", e)


RESUME_POINTS = load_resume_points()
RESUME_SAVE_DEBOUNCE = 2.0  # see Chicago Tape Guy's own comment — debounced off the per-detent hot path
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
    point = RESUME_POINTS.get(identifier)
    if point is None:
        return None
    return point["track"] if isinstance(point, dict) else point


def resume_fraction(identifier):
    point = RESUME_POINTS.get(identifier)
    if not isinstance(point, dict):
        return None
    total = point.get("of")
    if not total:
        return None
    return max(0.0, min(1.0, point["track"] / total))


def clear_resume_point(identifier):
    global _resume_save_timer
    if _resume_save_timer is not None:
        _resume_save_timer.cancel()
        _resume_save_timer = None
    if identifier in RESUME_POINTS:
        del RESUME_POINTS[identifier]
    save_resume_points()


def artist_of(d):
    artist = d.get("creator") or "Unknown Artist"
    return artist[0] if isinstance(artist, list) else artist


# Discover — same four algorithmic/curated flat lists Chicago Tape Guy
# has (based_on_favs/today/popular/new), plus two new ones Matt asked for
# specifically for this app: By Year and By Location. Thresholds below
# are placeholders until run against the real index size —
# live_from_the_archive_index.py prints real per-artist counts; re-tune POPULAR_PERCENTILE/
# NEW_WINDOW_DAYS once the real total is known, same as Chicago Tape Guy's
# own comment describes doing against its 415-show set.
POPULAR_PERCENTILE = 20
NEW_WINDOW_DAYS = 90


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
    try:
        d = datetime.date.fromisoformat(date_key)
        return d.strftime("%m/%d/%y")
    except Exception:
        return date_key


def new_to_archive_dates():
    seen = []
    for d in new_to_archive_shows():
        key = d["addeddate"][:10]
        if key not in seen:
            seen.append(key)
    return seen


def new_to_archive_shows_for_date(date_key):
    return [d for d in new_to_archive_shows() if d["addeddate"][:10] == date_key]


def based_on_favs_shows():
    starred = starred_shows()
    fav_artists = {artist_of(d) for d in starred}
    starred_ids = {d["identifier"] for d in starred}
    all_shows = [d for shows in artists.values() for d in shows]
    result = [d for d in all_shows if d["identifier"] not in starred_ids and artist_of(d) in fav_artists]
    return sorted(result, key=lambda d: d.get("date") or "")


# NEW — By Year / By Location (Matt, 2026-11-09: "to discover i want a By
# Year and By Location field"). Each is a two-level pick, same shape as
# the existing "New to the Archive" (Discover entry -> intermediate value
# list -> shows for that value) — not a flat list on its own, since
# "every show from 2004" or "every show in Seattle, WA" is itself a list
# worth browsing, not one entry. Location groups on the literal `coverage`
# string the Archive gives each show, not geocoded/normalized — real
# contributor data across the whole Archive isn't uniform ("Seattle, WA"
# vs "London, England" vs "Fairfax VA" with no comma at all, confirmed
# against real sample shows while scoping this app), and normalizing that
# well is its own real project, deliberately deferred.
def by_year_values():
    all_shows = [d for shows in artists.values() for d in shows]
    return sorted({(d.get("date") or "")[:4] for d in all_shows if d.get("date")})


def shows_for_year_value(year):
    all_shows = [d for shows in artists.values() for d in shows]
    return sorted((d for d in all_shows if (d.get("date") or "")[:4] == year), key=lambda d: d.get("date") or "")


def by_location_values():
    all_shows = [d for shows in artists.values() for d in shows]
    return sorted({d["coverage"] for d in all_shows if d.get("coverage")})


def shows_for_location_value(location):
    all_shows = [d for shows in artists.values() for d in shows]
    return sorted((d for d in all_shows if d.get("coverage") == location), key=lambda d: d.get("date") or "")


# "My Eras" — a fourth Discover axis, Matt 2026-11-11: real shows from the
# roster filtered to both a date range AND a set of places he was actually
# living at the time, built from his own life timeline (lfta_matt_eras.json,
# committed separately — he verified the real match logic and counts
# against the live index before handing this off). Date range is inclusive
# on both ends; `end: null` means open-ended (his current era). Location
# match is a case-insensitive substring check against the show's own
# `coverage` field, `location_exclude` checked first (guards a real false
# positive: "Saint Louis Park" matching the "saint louis" substring meant
# for St. Louis, MO). Values are returned in the file's own chronological
# order, not alphabetized — this is a life story, not a pick-list.
ERAS_PATH = os.path.join(_SOFTWARE_DIR, "lfta_matt_eras.json")
with open(ERAS_PATH) as f:
    MATT_ERAS = json.load(f)


def _era_show_matches(show, era):
    date_key = (show.get("date") or "")[:10]
    if not date_key or date_key < era["start"]:
        return False
    if era.get("end") and date_key > era["end"]:
        return False
    coverage = (show.get("coverage") or "").lower()
    if not coverage:
        return False
    if any(ex in coverage for ex in era.get("location_exclude", [])):
        return False
    return any(loc in coverage for loc in era["locations"])


def by_era_values():
    return [e["era"] for e in MATT_ERAS]


def shows_for_era_value(era_name):
    era = next((e for e in MATT_ERAS if e["era"] == era_name), None)
    if era is None:
        return []
    all_shows = [d for shows in artists.values() for d in shows]
    return sorted((d for d in all_shows if _era_show_matches(d, era)), key=lambda d: d.get("date") or "")


FLAT_LISTS = {
    "starred": ("Favorites", starred_shows),
    "today": ("Today in the Archive", today_in_archive_shows),
    "popular": ("Popular in the Archive", popular_shows),
    "new": ("New to the Archive", new_to_archive_shows),
    "based_on_favs": ("Based on Your Favs", based_on_favs_shows),
    "unfinished_favs": ("Unfinished Favorites", unfinished_favorites_shows),
    "recently_played": ("Recently Played", recently_played_shows),
    "by_year": ("By Year", lambda: shows_for_year_value(active_year_value)),
    "by_location": ("By Location", lambda: shows_for_location_value(active_location_value)),
    "by_era": ("My Eras", lambda: shows_for_era_value(active_era_value)),
}


def discover_menu_kinds():
    kinds = ["based_on_favs"]
    if unfinished_favorites_shows():
        kinds.append("unfinished_favs")
    if today_in_archive_shows():
        kinds.append("today")
    kinds += ["popular", "new", "by_year", "by_location", "by_era"]
    return kinds


INDEX_CACHE_FILE = os.path.expanduser("~/live_from_the_archive_index_cache.json")


def fetch_index():
    """Unlike Chicago Tape Guy's fetch_index(), this never hits the
    network itself — the seed-artist roster is a slow-moving editorial
    choice (see this file's own docstring), not something to silently
    re-derive on every boot. Run live_from_the_archive_index.py by hand to
    (re)build the cache; this just reads whatever's there."""
    if not os.path.exists(INDEX_CACHE_FILE):
        print(f"No index cache at {INDEX_CACHE_FILE} — run live_from_the_archive_index.py first.")
        return []
    with open(INDEX_CACHE_FILE) as f:
        return json.load(f)


print("Loading Live from the Archive's show index...")
docs = fetch_index()

artists = {}
for d in docs:
    artist = d.get("creator") or "Unknown Artist"
    if isinstance(artist, list):
        artist = artist[0]
    artists.setdefault(artist, []).append(d)

def _sort_title(name):
    """Library-style sort key (Matt, 2026-11-10/11: "a band name starting
    with 'The' should be filed under the next word's first letter, not
    under T... but still *displays* as 'The Walkmen' etc. everywhere" —
    scoped to this app only, Chicago Tape Guy's own Letter->Artist browse
    files everything under the literal first letter and stays that way,
    not touched here). Strips only a leading "The " (case-insensitive) —
    deliberately not "A"/"An" or anything else not asked for. This is
    purely a sort/bucket key: ARTIST_NAMES below sorts by it, and
    artist_letters()/artists_for_letter() bucket by its first character
    instead of the raw name's — the displayed string is never touched."""
    if len(name) > 4 and name[:4].lower() == "the ":
        return name[4:]
    return name


ARTIST_NAMES = sorted(artists.keys(), key=lambda n: _sort_title(n).lower())
for name in ARTIST_NAMES:
    artists[name].sort(key=lambda d: d.get("date", ""))

# Venue comes straight from the index cache's own `venue` field — fetched
# once per show by live_from_the_archive_index.py's search query, not parsed out
# of each show's HTML description the way Chicago Tape Guy's aadamjacobs
# collection needs (that collection has no clean venue field at all; the
# broader Archive mostly does, confirmed against real sample shows while
# scoping this app). No per-show metadata fetch needed here at startup.
SHOW_VENUES = {d["identifier"]: d.get("venue") for d in docs}

print(f"Loaded {len(ARTIST_NAMES)} artists, {len(docs)} shows.")


def artist_letters():
    def letter_of(name):
        sort_name = _sort_title(name)
        return sort_name[0].upper() if sort_name[0].isalpha() else "#"
    return sorted({letter_of(n) for n in ARTIST_NAMES})


def artists_for_letter(letter):
    def letter_of(name):
        sort_name = _sort_title(name)
        return sort_name[0].upper() if sort_name[0].isalpha() else "#"
    return [n for n in ARTIST_NAMES if letter_of(n) == letter]


LEVEL_TREETOP = -1
TREETOP_ITEMS = ["Discover", "All Artists", "Shuffle All", "Favorites", "Recently Played"]


def format_date_list(date_str):
    try:
        d = datetime.datetime.strptime((date_str or "")[:10], "%Y-%m-%d")
        return f"{d.strftime('%b')} {d.day} {d.year}"
    except Exception:
        return (date_str or "")[:10]


def now_playing_label():
    d = selected_show
    parts = [artist_of(d), format_date_list(d.get("date"))]
    venue = SHOW_VENUES.get(d["identifier"])
    if venue:
        parts.append(venue)
    return "Now Playing: " + " · ".join(parts)


def treetop_items():
    if current_proc is not None and selected_show is not None:
        return TREETOP_ITEMS + ["Now Playing"]
    return TREETOP_ITEMS


LEVEL_ARTISTS = 0
LEVEL_YEARS = 1
LEVEL_SHOWS = 2
LEVEL_TRACKS = 3
LEVEL_DISCOVER_MENU = 4
LEVEL_FLAT_LIST = 5
LEVEL_ARTIST_LETTERS = 6
LEVEL_NEW_DATES = 7
LEVEL_BY_YEAR_VALUES = 8      # NEW — the Year picker in front of "by_year"
LEVEL_BY_LOCATION_VALUES = 9  # NEW — the Location picker in front of "by_location"
LEVEL_BY_ERA_VALUES = 10      # NEW — the "My Eras" picker in front of "by_era"

FLAT_LIST_PARENT = {
    "starred": LEVEL_TREETOP,
    "today": LEVEL_DISCOVER_MENU,
    "popular": LEVEL_DISCOVER_MENU,
    "new": LEVEL_DISCOVER_MENU,
    "based_on_favs": LEVEL_DISCOVER_MENU,
    "unfinished_favs": LEVEL_DISCOVER_MENU,
    "recently_played": LEVEL_TREETOP,
    "by_year": LEVEL_BY_YEAR_VALUES,
    "by_location": LEVEL_BY_LOCATION_VALUES,
    "by_era": LEVEL_BY_ERA_VALUES,
}
level = LEVEL_TREETOP
active_flat_list = None
active_artist_letter = None
active_new_date = None
active_year_value = None       # NEW — which year "by_year" is scoped to
active_location_value = None   # NEW — which coverage string "by_location" is scoped to
active_era_value = None        # NEW — which era name "by_era" is scoped to
came_from_flat_list = None
came_from_shuffle = False
active_queue = []
queue_label = None
PLAY_ALL_SENTINEL = {"_sentinel": "play_all"}
SHUFFLE_SENTINEL = {"_sentinel": "shuffle"}
selected_artist = None
selected_year = None
selected_show = None
playing_artist = None
playing_year = None
current_tracks = []
current_venue = None
current_proc = None
shutting_down = False
playback_lock = threading.Lock()
display_lock = threading.Lock()

browse_enc = RotaryEncoder(5, 6, max_steps=0)
browse_btn = Button(12, bounce_time=0.1)

HOLD_TIME = 0.6
back_btn = Button(24, bounce_time=0.15, hold_time=HOLD_TIME)

vol_enc = RotaryEncoder(13, 16, max_steps=0)
vol_btn = Button(26, bounce_time=0.15, hold_time=HOLD_TIME)

# Shared across all content apps on this device by design (Matt,
# 2026-10-10) — same file Chicago Tape Guy/Left of the Dial/Pocket
# Protest already read/write, so volume persists across an app switch
# rather than resetting.
VOLUME_STATE_PATH = os.path.join(_SOFTWARE_DIR, "volume_state.json")


def save_volume_state(vol):
    tmp = VOLUME_STATE_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"volume": vol}, f)
    os.replace(tmp, VOLUME_STATE_PATH)


try:
    with open(VOLUME_STATE_PATH) as f:
        volume = json.load(f).get("volume", 50)
except (FileNotFoundError, json.JSONDecodeError):
    volume = 50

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
    if level == LEVEL_BY_YEAR_VALUES:
        return by_year_values()
    if level == LEVEL_BY_LOCATION_VALUES:
        return by_location_values()
    if level == LEVEL_BY_ERA_VALUES:
        return by_era_values()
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


def fetch_show_metadata(identifier):
    with urllib.request.urlopen(f"https://archive.org/metadata/{identifier}", timeout=30) as r:
        return json.load(r)


def parse_duration(length):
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


FONT_PATH = '/home/rcd_admin/LCD_Module_RPI_code/RaspberryPi/python/Font/Inter.ttf'
GOLD = (201, 162, 39)
NOW_PLAYING_BAND = (51, 51, 51)
DIM = (140, 140, 140)
WHITE = (235, 235, 235)
BG = (17, 17, 17)
BORDER_COLOR = (48, 44, 34)
SCREEN_W = 320
PAD = 22
BORDER_INSET = 8

BREADCRUMB_Y = PAD
NAV_LEFT_PAD = PAD + 8
DIVIDER_Y = BREADCRUMB_Y + 17
BREADCRUMB_ALPHA = 0.7
font_banner = None


def dim(color, alpha):
    return tuple(int(c * alpha + bg * (1 - alpha)) for c, bg in zip(color, BG))


def draw_breadcrumb(draw, segments, y_offset=0):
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


# Tape reels — reused verbatim from Chicago Tape Guy's draw_tape_reels()
# (ia_favorites.py), after three rounds of a bespoke reel-to-reel design
# (bigger flange, tape-pack ring, flange knockouts revealing tape volume
# in first 3-rhombus then 4-wedge shapes) — Matt, 2026-11-10: "strip
# that all out and just have it mirror the CTG tape/playback design and
# logic. simple. got too skewmorphic." Same constants, same physics,
# same function body as the original; only the module-level names it
# reads (dim/DIM/WHITE/paused/math/time) are this file's own, already
# identical in shape to Chicago Tape Guy's.
TAPE_HUB_R = 18
TAPE_MAX_R = 46
TAPE_SPINDLE_R = 10
TAPE_TOOTH_COUNT = 3
TAPE_TOOTH_LEN = 5
TAPE_TOOTH_WIDTH = 3
TAPE_SPIN_DEG_PER_SEC = 6
TAPE_SPIN_MAX_DT = 2.0

_reel_angle_left = 0.0
_reel_angle_right = 0.0
_reel_last_tick = None


def _reel_angular_velocity(side_frac):
    r = math.sqrt(TAPE_HUB_R ** 2 + side_frac * (TAPE_MAX_R ** 2 - TAPE_HUB_R ** 2))
    return TAPE_SPIN_DEG_PER_SEC * TAPE_HUB_R / r


def draw_tape_reels(draw, cx_left, cx_right, cy, frac):
    outer_color = dim(DIM, 0.20)
    hub_color = dim(DIM, 0.30)
    spindle_color = dim(WHITE, 0.08)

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


font_item = inter(19, weight=400)
font_title = inter(24, weight=800)

_font_cache = {}


def get_font(size, weight=800):
    key = (size, weight)
    if key not in _font_cache:
        _font_cache[key] = inter(size, weight=weight)
    return _font_cache[key]


def line_height(font):
    ascent, descent = font.getmetrics()
    return ascent + descent


def truncate_to_width(draw, text, font, max_width):
    # Defensive str() — a row's label can transiently be something other
    # than a plain string if a physical-encoder gesture and a remote
    # control call land on the same global nav state at once (two input
    # sources moving browse_enc.steps/level without a lock between them,
    # same as ia_favorites.py's identical architecture); better to render
    # *something* for one frame than crash the request thread. Confirmed
    # live 2026-11-09: a bare TypeError here under exactly that kind of
    # concurrent physical+remote input, caught via the launcher's /logs.
    text = str(text) if text is not None else ""
    if draw.textlength(text, font=font) <= max_width:
        return text
    while text and draw.textlength(text + "…", font=font) > max_width:
        text = text[:-1]
    return text + "…" if text else ""


def format_date_pretty(date_str):
    try:
        d = datetime.datetime.strptime((date_str or "")[:10], "%Y-%m-%d")
        return f"{d.strftime('%a')}, {d.strftime('%b')} {d.day}, {d.year}"
    except Exception:
        return (date_str or "")[:10]


BACKLIGHT_ON_DUTY = 70

disp = LCD_2inch.LCD_2inch()
disp.Init()
disp.clear()
disp.bl_DutyCycle(BACKLIGHT_ON_DUTY)
backlight_asleep = False
backlight_timer = None
backlight_wake_until = 0.0
import mirror
disp = mirror.wrap(disp, should_push=lambda: not backlight_asleep)


def show(canvas):
    disp.ShowImage(canvas.rotate(90, expand=True))


def show_row_label(d):
    heart = "♥ " if is_starred(d["identifier"]) else ""
    parts = [artist_of(d), format_date_list(d.get("date"))]
    venue = SHOW_VENUES.get(d["identifier"])
    if venue:
        parts.append(venue)
    elif d.get("coverage"):
        parts.append(d["coverage"])
    parts.append(f"{(d.get('downloads') or 0):,} plays")
    return heart + " · ".join(parts)


def draw_list():
    if shutting_down:
        return
    items = current_list()
    idx = current_index()
    with display_lock:
        canvas = Image.new("RGB", (SCREEN_W, 240), BG)
        draw = ImageDraw.Draw(canvas)
        draw_frame_border(draw)

        if level == LEVEL_TREETOP:
            title = "Live from the Archive"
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
        elif level == LEVEL_BY_YEAR_VALUES:
            title = "BY YEAR"
        elif level == LEVEL_BY_LOCATION_VALUES:
            title = "BY LOCATION"
        elif level == LEVEL_BY_ERA_VALUES:
            title = "MY ERAS"
        elif level == LEVEL_FLAT_LIST:
            title = FLAT_LISTS[active_flat_list][0].upper()
        else:
            title = f"{selected_artist.upper()} · {selected_year}"
        draw.text((PAD, PAD), title[:26], font=font_title, fill=GOLD)

        if not items:
            draw.text((PAD, 100), "(empty)", font=get_font(18, weight=500), fill=DIM)
            show(canvas)
            return

        row_h = 28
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
            elif level in (LEVEL_BY_YEAR_VALUES, LEVEL_BY_LOCATION_VALUES, LEVEL_BY_ERA_VALUES):
                label = items[i]
            else:
                label = items[i]

            is_now_playing_row = level == LEVEL_TREETOP and items[i] == "Now Playing"
            if is_sel:
                draw.rectangle([(PAD - 4, row_y), (SCREEN_W - PAD + 4, row_y + row_h)], fill=GOLD)
                font = get_font(23, weight=600)
                text_y = row_y + (row_h - line_height(font)) / 2
                draw_marquee_line(canvas, draw, label, font, text_y, BG, PAD, inner_w, key="list_row")
            elif is_now_playing_row:
                draw.rectangle([(PAD - 4, row_y), (SCREEN_W - PAD + 4, row_y + row_h)], fill=NOW_PLAYING_BAND)
                font = get_font(19, weight=700)
                text_y = row_y + (row_h - line_height(font)) / 2
                draw_marquee_line(canvas, draw, label, font, text_y, GOLD, PAD, inner_w,
                                   key="list_row_now_playing", hold_seconds=NOW_PLAYING_ROW_HOLD_SECONDS)
            else:
                text_y = row_y + (row_h - line_height(font_item)) / 2
                label = truncate_to_width(draw, label, font_item, inner_w)
                draw.text((PAD, text_y), label, font=font_item, fill=DIM)
                is_real_show = items[i] is not PLAY_ALL_SENTINEL and items[i] is not SHUFFLE_SENTINEL
                if level in (LEVEL_SHOWS, LEVEL_FLAT_LIST) and is_real_show:
                    frac = resume_fraction(items[i]["identifier"])
                    if frac is not None:
                        bar_y = row_y + row_h - 2
                        draw.line([(PAD, bar_y), (PAD + frac * inner_w, bar_y)], fill=GOLD, width=2)

        show(canvas)


TRACK_SCROLL_INTERVAL = 0.08
track_scroll_timer = None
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
        track_scroll_timer = None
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


PROGRESS_TICK_INTERVAL = 1.0
track_start_time = None
progress_timer = None

paused = False
pause_started_at = None
accumulated_pause = 0.0


def track_elapsed():
    if track_start_time is None:
        return 0.0
    now = pause_started_at if (paused and pause_started_at is not None) else time.time()
    return max(0.0, now - track_start_time - accumulated_pause)


def tick_progress():
    global progress_timer
    if level != LEVEL_TRACKS or current_proc is None:
        progress_timer = None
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


def ensure_progress_timer_running():
    global progress_timer
    if progress_timer is None:
        progress_timer = threading.Timer(PROGRESS_TICK_INTERVAL, tick_progress)
        progress_timer.daemon = True
        progress_timer.start()


MARQUEE_HOLD_SECONDS = 4.0
MARQUEE_SPEED = 24
NOW_PLAYING_ROW_HOLD_SECONDS = 0.3
_marquee_state = {}


def draw_marquee_line(canvas, draw, text, font, y, color, box_left, box_width, key="default", hold_seconds=MARQUEE_HOLD_SECONDS):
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


# Context row — simplified from Chicago Tape Guy's (no Chicago-specific
# weather/on-this-day history; this app spans the whole Archive, not one
# city, so that whole subsystem doesn't apply). Just play counts, same
# "N,NNN plays (all) · M plays (you)" line.
def day_context_fragments():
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
    return fragments


CONTEXT_HOLD_SECONDS = 6.0
CONTEXT_SLIDE_SPEED = 18
CONTEXT_TICK_INTERVAL = 0.1
context_phase = "hold"
context_phase_start = 0.0
context_fragment_index = 0
context_ticker_timer = None


def tick_context():
    global context_ticker_timer
    if shutting_down:
        return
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
    text_img = Image.new("RGBA", (text_w, h), (0, 0, 0, 0))
    ImageDraw.Draw(text_img).text((0, 0), text, font=font, fill=(*color, 255))
    window = Image.new("RGBA", (box_width, h), (0, 0, 0, 0))
    window.paste(text_img, (-int(offset), 0))
    canvas.paste(window, (box_left, int(y)), window)


def draw_tracks_view():
    if shutting_down:
        return
    d = selected_show
    if d is None or not current_tracks:
        return
    idx = current_index()
    with display_lock:
        canvas = Image.new("RGB", (SCREEN_W, 240), BG)
        draw = ImageDraw.Draw(canvas)
        draw_frame_border(draw)

        artist = d.get("creator") or "Unknown Artist"
        if isinstance(artist, list):
            artist = artist[0]
        inner_w = SCREEN_W - 2 * PAD

        date_str = format_date_pretty(d.get("date"))
        venue_str = current_venue or d.get("coverage") or ""
        date_venue_line = f"{date_str} · {venue_str}" if (date_str and venue_str) else (date_str or venue_str)

        lines = [
            ("artist", artist, get_font(38, weight=800), GOLD),
            ("title", current_tracks[idx]["title"], get_font(24, weight=600), WHITE),
            ("date_venue", date_venue_line, get_font(16, weight=500), DIM),
        ]
        gap = 4
        context_font = get_font(14, weight=500)

        y = DIVIDER_Y + 8
        for _key, _text, font, _color in lines:
            y += line_height(font) + gap
        y += line_height(context_font) + gap
        box_top = y + 8
        box_h = min(20, (232 - BORDER_INSET) - box_top)
        natural_bottom = box_top + box_h

        available_h = (240 - BORDER_INSET) - BORDER_INSET
        content_height = natural_bottom - BREADCRUMB_Y
        desired_top = BORDER_INSET + (available_h - content_height) / 2
        y_offset = max(0, desired_top - BREADCRUMB_Y)

        if queue_label is not None:
            breadcrumb_segments = [queue_label, f"{idx + 1} of {len(current_tracks)}"]
        elif came_from_shuffle:
            breadcrumb_segments = ["Shuffle All", f"{idx + 1} of {len(current_tracks)}"]
        elif came_from_flat_list == "new":
            breadcrumb_segments = [FLAT_LISTS["new"][0], mmddyy(active_new_date), f"{idx + 1} of {len(current_tracks)}"]
        elif came_from_flat_list == "by_year":
            breadcrumb_segments = [FLAT_LISTS["by_year"][0], active_year_value, f"{idx + 1} of {len(current_tracks)}"]
        elif came_from_flat_list == "by_location":
            breadcrumb_segments = [FLAT_LISTS["by_location"][0], active_location_value, f"{idx + 1} of {len(current_tracks)}"]
        elif came_from_flat_list == "by_era":
            breadcrumb_segments = [FLAT_LISTS["by_era"][0], active_era_value, f"{idx + 1} of {len(current_tracks)}"]
        elif came_from_flat_list is not None:
            breadcrumb_segments = [FLAT_LISTS[came_from_flat_list][0], f"{idx + 1} of {len(current_tracks)}"]
        else:
            breadcrumb_segments = [str(selected_year) if selected_year else "", f"{idx + 1} of {len(current_tracks)}"]
        draw_breadcrumb(draw, breadcrumb_segments, y_offset=y_offset)

        is_fav = is_starred(d["identifier"])
        heart_char = "♥" if is_fav else "♡"
        heart_font = get_font(16, weight=700 if is_fav else 400)
        heart_color = GOLD if is_fav else DIM
        heart_w = draw.textlength(heart_char, font=heart_font)
        draw.text((SCREEN_W - PAD - heart_w, BREADCRUMB_Y + y_offset - 2), heart_char, font=heart_font, fill=heart_color)

        _y = DIVIDER_Y + 8 + y_offset
        _row_top = {}
        _row_bottom = {}
        for key, _text, font, _color in lines:
            _row_top[key] = _y
            _row_bottom[key] = _y + line_height(font)
            _y += line_height(font) + gap
        reel_cy = (_row_bottom["artist"] + _row_top["title"]) / 2 + 12
        reel_half_span = 63  # same spacing as Chicago Tape Guy's own cassette reels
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

        draw_context_row(canvas, draw, day_context_fragments(), y, context_font, DIM, PAD, inner_w)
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
            try:
                os.kill(current_proc.pid, signal.SIGCONT)
            except ProcessLookupError:
                pass
            paused = False
        current_proc.terminate()
        try:
            current_proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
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
        selected_artist = playing_artist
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
    if level == LEVEL_TRACKS:
        draw_tracks_view()
    else:
        draw_list()


BACKLIGHT_SLEEP_SECONDS = 30
BACKLIGHT_WAKE_GRACE = 0.3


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
    global level
    proc.wait()
    if shutting_down:
        return
    with playback_lock:
        if current_proc is not proc:
            return
        should_advance = idx + 1 < len(current_tracks)
        finished_identifier = selected_show["identifier"] if not should_advance and selected_show else None
        next_queued_show = active_queue.pop(0) if not should_advance and active_queue else None
    if shutting_down:
        return
    if finished_identifier is not None:
        clear_resume_point(finished_identifier)
        record_show_completed(finished_identifier)
    if should_advance:
        play_track(idx + 1)
    elif next_queued_show is not None:
        play_show(next_queued_show)
    elif finished_identifier is not None:
        # Same show-end-to-root behavior as Chicago Tape Guy, including
        # the real bug that fix fixed: stop_playback() MUST run before
        # level flips, or current_proc stays non-None and arm_idle_revert()
        # silently snaps this straight back to LEVEL_TRACKS 8 seconds
        # later (see ia_favorites.py's watch_track() for the full story —
        # not re-litigating it here, just not reintroducing it).
        stop_playback()
        level = LEVEL_TREETOP
        browse_enc.steps = 0
        draw_list()
        arm_idle_revert()


def play_track(idx):
    global current_proc, current_track_index, track_start_time, paused, pause_started_at, accumulated_pause
    if shutting_down:
        return
    with playback_lock:
        cancel_idle_revert()
        stop_playback()
        current_track_index = idx
        browse_enc.steps = idx
        track_start_time = time.time()
        paused = False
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
    global selected_show, playing_artist, playing_year, current_tracks, current_venue, level
    global context_fragment_index, context_phase, context_phase_start
    print(f"Loading tracks for {d.get('title')}...")
    try:
        meta = fetch_show_metadata(d["identifier"])
        tracks = extract_tracks(d["identifier"], meta)
    except Exception as e:
        print("Failed to load tracks:", e)
        return
    if not tracks:
        print("No playable tracks found for this show.")
        return
    selected_show = d
    playing_artist = selected_artist
    playing_year = selected_year
    current_tracks = tracks
    current_venue = SHOW_VENUES.get(d["identifier"])
    level = LEVEL_TRACKS
    record_play(d["identifier"])
    record_show_played(d["identifier"])

    context_fragment_index = 0
    context_phase = "hold"
    context_phase_start = time.time()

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
    global active_queue, queue_label, came_from_flat_list, came_from_shuffle
    came_from_flat_list = None
    came_from_shuffle = False
    queue_label = label
    active_queue = list(shows[1:])
    play_show(shows[0])


def on_browse_pressed():
    global level, selected_artist, selected_year, active_flat_list, active_artist_letter
    global active_new_date, active_year_value, active_location_value, active_era_value
    global came_from_flat_list, came_from_shuffle, active_queue, queue_label
    if level == LEVEL_TREETOP:
        choice = treetop_items()[current_index()]
        if choice == "Now Playing":
            revert_to_now_playing()
            return
        if choice == "Shuffle All":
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
        elif choice == "by_year":
            level = LEVEL_BY_YEAR_VALUES
        elif choice == "by_location":
            level = LEVEL_BY_LOCATION_VALUES
        elif choice == "by_era":
            level = LEVEL_BY_ERA_VALUES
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
    elif level == LEVEL_BY_YEAR_VALUES:
        active_year_value = by_year_values()[current_index()]
        active_flat_list = "by_year"
        level = LEVEL_FLAT_LIST
        browse_enc.steps = 0
        draw_list()
        arm_idle_revert()
    elif level == LEVEL_BY_LOCATION_VALUES:
        active_location_value = by_location_values()[current_index()]
        active_flat_list = "by_location"
        level = LEVEL_FLAT_LIST
        browse_enc.steps = 0
        draw_list()
        arm_idle_revert()
    elif level == LEVEL_BY_ERA_VALUES:
        active_era_value = by_era_values()[current_index()]
        active_flat_list = "by_era"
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
            start_queue(list(artists[selected_artist]), "Play All")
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
        if selected_show is not None:
            added = toggle_starred(selected_show["identifier"])
            log_event("favorite_toggle", show=selected_show.get("identifier"), added=added)
            draw_tracks_view()


def on_back_pressed():
    global level, selected_artist, selected_year
    if level == LEVEL_TRACKS:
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
        shows = current_list()
        browse_enc.steps = shows.index(selected_show) if selected_show in shows else 0
        draw_list()
        arm_idle_revert()
    elif level == LEVEL_FLAT_LIST:
        if active_flat_list == "new":
            level = LEVEL_NEW_DATES
            dates = new_to_archive_dates()
            browse_enc.steps = dates.index(active_new_date) if active_new_date in dates else 0
        elif active_flat_list == "by_year":
            level = LEVEL_BY_YEAR_VALUES
            values = by_year_values()
            browse_enc.steps = values.index(active_year_value) if active_year_value in values else 0
        elif active_flat_list == "by_location":
            level = LEVEL_BY_LOCATION_VALUES
            values = by_location_values()
            browse_enc.steps = values.index(active_location_value) if active_location_value in values else 0
        elif active_flat_list == "by_era":
            level = LEVEL_BY_ERA_VALUES
            values = by_era_values()
            browse_enc.steps = values.index(active_era_value) if active_era_value in values else 0
        else:
            parent = FLAT_LIST_PARENT[active_flat_list]
            level = parent
            if parent == LEVEL_TREETOP:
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
    elif level == LEVEL_BY_YEAR_VALUES:
        level = LEVEL_DISCOVER_MENU
        kinds = discover_menu_kinds()
        browse_enc.steps = kinds.index("by_year") if "by_year" in kinds else 0
        draw_list()
        arm_idle_revert()
    elif level == LEVEL_BY_LOCATION_VALUES:
        level = LEVEL_DISCOVER_MENU
        kinds = discover_menu_kinds()
        browse_enc.steps = kinds.index("by_location") if "by_location" in kinds else 0
        draw_list()
        arm_idle_revert()
    elif level == LEVEL_BY_ERA_VALUES:
        level = LEVEL_DISCOVER_MENU
        kinds = discover_menu_kinds()
        browse_enc.steps = kinds.index("by_era") if "by_era" in kinds else 0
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
        years = current_list()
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
    else:
        arm_idle_revert()


def show_overlay(line1, line2, revert_after=1.5, draw_fn=None):
    global overlay_timer, overlay_active
    if shutting_down:
        return
    overlay_active = True

    with display_lock:
        canvas = Image.new("RGB", (SCREEN_W, 240), BG)
        draw = ImageDraw.Draw(canvas)
        draw_frame_border(draw)
        if draw_fn is not None:
            draw_fn(draw)
        else:
            draw.text((PAD, 90), line1, font=get_font(40, weight=800), fill=GOLD)
            draw.text((PAD, 150), line2, font=get_font(14, weight=400), fill=DIM)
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


def _raw_volume_percent(logical):
    return round(50 + logical / 2)


VOLUME_PANEL_GREY = (128, 128, 128)
VOLUME_BAR_TRACK = (90, 90, 90)
VOLUME_BAR_FILL = GOLD


def draw_speaker_icon(draw, cx, cy, color, size=15, muted=False):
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
    subprocess.run(["amixer", "sset", "Speaker", f"{_raw_volume_percent(vol)}%"], capture_output=True)


def set_volume(new_volume):
    global volume
    volume = max(0, min(100, new_volume))
    apply_volume(volume)
    log_event("volume_change", volume=volume)
    save_volume_state(volume)
    show_overlay(None, None, draw_fn=lambda draw: draw_volume_panel(draw, volume))


VOLUME_STEP = 2.5


def volume_up():
    set_volume(volume + VOLUME_STEP)


def volume_down():
    set_volume(volume - VOLUME_STEP)


def toggle_pause():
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
            return
    log_event("pause_change", paused=paused)
    if level == LEVEL_TRACKS and not overlay_active:
        draw_tracks_view()


def toggle_mute():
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


CONTROL_PORT = 8001


def remote_next():
    browse_enc.steps += 1
    on_rotate()


def remote_prev():
    browse_enc.steps -= 1
    on_rotate()


def remote_select():
    on_browse_pressed()


def remote_back():
    on_back_pressed()


def launch_system_selector():
    try:
        req = urllib.request.Request("http://localhost:8002/start/system_selector", method="POST")
        urllib.request.urlopen(req, timeout=5)
    except Exception:
        remote_kill()


def remote_kill():
    global shutting_down
    shutting_down = True
    os.kill(os.getpid(), signal.SIGINT)


def current_label():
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
    if level in (LEVEL_TREETOP, LEVEL_ARTIST_LETTERS, LEVEL_ARTISTS, LEVEL_YEARS,
                 LEVEL_BY_YEAR_VALUES, LEVEL_BY_LOCATION_VALUES, LEVEL_BY_ERA_VALUES):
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
        LEVEL_BY_YEAR_VALUES: "by_year_values", LEVEL_BY_LOCATION_VALUES: "by_location_values",
        LEVEL_BY_ERA_VALUES: "by_era_values",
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
        pass


def start_control_server():
    server = http.server.ThreadingHTTPServer(("0.0.0.0", CONTROL_PORT), ControlHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()


browse_enc.when_rotated = lambda: wake_or(on_rotate)
browse_btn.when_pressed = lambda: wake_or(on_browse_pressed)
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

# "Radio" auto-launch — same unified behavior as Chicago Tape Guy/Pocket
# Protest (Matt, 2026-10-31): resume whatever was last playing, or start
# something from Recently Played if nothing was mid-play. Sets the same
# navigation state a manual Recently-Played selection would (not just a
# bare play_show() call) — see Chicago Tape Guy's own comment on this for
# the real crash that skipping this caused there; not reintroducing it.
_auto_launch_shows = recently_played_shows()
if _auto_launch_shows:
    active_flat_list = "recently_played"
    came_from_flat_list = "recently_played"
    came_from_shuffle = False
    active_queue = []
    queue_label = None
    play_show(_auto_launch_shows[0])
if level == LEVEL_TREETOP:
    draw_list()
print("Turn to browse, press to select/play. Back button backs out a level. "
      "In a show, turning Browse skips tracks directly. Ctrl+C to quit.")

try:
    pause()
except KeyboardInterrupt:
    pass
finally:
    shutting_down = True
    stop_playback()
    save_resume_points()
    disp.module_exit()
