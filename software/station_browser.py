#!/usr/bin/env python3
"""Left of the Dial tuner — browse Left of the Dial's stations with the
Browse encoder, click to play through the WM8960 HAT via mpg123; Volume
encoder adjusts output level via ALSA, click toggles mute. Landscape
card-style display matching the web app's tile design.

Four lists live behind the Browse menu (short-press Back, from anywhere),
in this order:
  - Presets — the fixed 15-station lineup (stations.json), cards.
  - All Stations — the full ~108-station Left of the Dial roster
    (stations_all.json, mirrored from the web app's own station DB), an
    iPod-style list; clicking a station opens a detail view (its own
    web-app data plus Listen / Star actions).
  - Discover — Near Me (needs HOME_LOCATION set, see below), Type
    (College/Public/Community/Freeform), and Region, each a tag-filtered
    subset of All Stations reusing that same list/Detail screen.
  - Starred — any station the user has starred (★ on Now Playing, filled
    when starred), cards, same style as Presets.
Back out of any menu/list screen (Browse itself, All Stations, Discover,
a filtered list, Detail) pops one level, Finder-column-view style; from a
Now Playing screen (Presets/Starred) it's always a hard reset straight to
Browse instead. A long press of Back hands the device back to
launcher_server.py (same clean exit the mirror's own Stop button
triggers) — a physical way to switch apps without needing a phone."""
import os
import sys
sys.path.append('/home/rcd_admin/LCD_Module_RPI_code/RaspberryPi/python')
from lib import LCD_2inch
from PIL import Image, ImageDraw, ImageFont
from gpiozero import RotaryEncoder, Button
from signal import pause
import signal
import random
import subprocess
import threading
import datetime
import time
import json
import math
import http.server
import urllib.request
import urllib.parse
from zoneinfo import ZoneInfo

SOFTWARE_DIR = os.path.dirname(os.path.abspath(__file__))

# Structured logging (Matt 2026-09-19: "what do we want the logs to
# capture") — one JSON object per line instead of free prose, so it's
# still readable in a terminal/tail but also reliably parseable by
# another script later, e.g. something reacting to specific event types.
# Not a replacement for every print() in this file, just the real state
# transitions worth being able to reconstruct a timeline from afterward
# (station/volume/mute changes, backlight sleep/wake) — those are the
# ones that have actually mattered when debugging a real incident so far.
# `current_input_source` is set briefly by whichever entry point is
# currently handling an input (wake_or() for physical, the remote
# ControlHandler for remote) so log_event() calls deeper in the call
# stack can tag *why* something happened without threading a source
# parameter through every function signature.
current_input_source = "system"


def log_event(event, **fields):
    entry = {
        "ts": datetime.datetime.now().isoformat(timespec="seconds"),
        "event": event,
        "source": current_input_source,
        **fields,
    }
    print(json.dumps(entry))

# Station data lives in stations.json (next to this script), not hardcoded
# here — edit it with stations_editor.html rather than by hand, so the three
# structures below never drift out of sync with each other.
STATIONS_PATH = os.path.join(SOFTWARE_DIR, "stations.json")
with open(STATIONS_PATH) as f:
    PRESET_STATIONS = json.load(f)  # [{call, freq, org, city_state, url, timezone, lat, lon}, ...]

# The full Left of the Dial roster, mirrored from the web app's own `const
# DB` in index.html (2026-09-13) — not hand-maintained here; re-run the
# extraction if the web app's list changes. No timezone/lat/lon (the web
# app doesn't pre-store those either — it geocodes city/state on demand via
# Open-Meteo's geocoding API, same thing this file does below).
ALL_STATIONS_PATH = os.path.join(SOFTWARE_DIR, "stations_all.json")
with open(ALL_STATIONS_PATH) as f:
    ALL_STATIONS = sorted(json.load(f), key=lambda s: s["call"])

# Merged lookup, field-level: a preset's own timezone/lat/lon (hand-set,
# accurate) wins over anything geocoded, but Browse-only fields (genre,
# tags, site, donate, rss) survive since presets' own dicts don't carry
# those keys at all — dict.update() only overwrites keys it actually has.
STATIONS_BY_CALL = {}
for _s in ALL_STATIONS:
    STATIONS_BY_CALL[_s["call"]] = dict(_s)
for _s in PRESET_STATIONS:
    STATIONS_BY_CALL.setdefault(_s["call"], {}).update(_s)

# Favorites — any station, preset or Browse, the user has starred. An
# ordered list, not a set — Starred has its own user-orderable list view
# (Matt 2026-09-13), so insertion/reorder order has to survive, not just
# membership. Persisted so it survives restarts. Starts empty.
FAVORITES_PATH = os.path.join(SOFTWARE_DIR, "favorites.json")
try:
    with open(FAVORITES_PATH) as f:
        favorite_calls = list(json.load(f))
except FileNotFoundError:
    favorite_calls = []


def save_favorites():
    with open(FAVORITES_PATH, "w") as f:
        json.dump(favorite_calls, f, indent=2)


def toggle_favorite(call):
    if call in favorite_calls:
        favorite_calls.remove(call)
    else:
        favorite_calls.append(call)  # new stars land at the end — Reorder handles moving them
    save_favorites()


def reorder_favorite(call, new_index):
    """Moves an already-starred station to a new 0-based position in the
    Starred order."""
    if call not in favorite_calls:
        return
    favorite_calls.remove(call)
    new_index = max(0, min(new_index, len(favorite_calls)))
    favorite_calls.insert(new_index, call)
    save_favorites()


def favorite_stations():
    return [STATIONS_BY_CALL[c] for c in favorite_calls if c in STATIONS_BY_CALL]


# Last-station memory (Matt, 2026-10-05: "does the LotD app return you to
# the station you were listening to? that seems intuitive too" — it
# didn't; this closes that gap). Simplest of the three resume mechanisms
# built this session: live radio has no "completion" the way an episode
# or a track has, so there's nothing to clear — just one call sign,
# overwritten on every successful tune, same shape as a real radio
# remembering its last channel.
LAST_STATION_PATH = os.path.join(SOFTWARE_DIR, "station_browser_last.json")
try:
    with open(LAST_STATION_PATH) as f:
        last_station_call = json.load(f).get("call")
except (FileNotFoundError, json.JSONDecodeError):
    last_station_call = None


def save_last_station(call):
    tmp = LAST_STATION_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"call": call}, f)
    os.replace(tmp, LAST_STATION_PATH)  # atomic, same pattern as launcher_server.py's last_app.json


# Geocode cache for Browse/Favorites stations that aren't one of the 15
# presets (which already ship hand-set lat/lon/timezone in stations.json).
# Permanent, purely-incremental — a station's city doesn't move, so once
# resolved it never needs to be refreshed (the same lesson learned the hard
# way on ia_favorites.py's venue cache the same day this was built).
GEO_CACHE_PATH = os.path.join(SOFTWARE_DIR, "station_geo_cache.json")
try:
    with open(GEO_CACHE_PATH) as f:
        _geo_cache = json.load(f)
except FileNotFoundError:
    _geo_cache = {}


def save_geo_cache():
    with open(GEO_CACHE_PATH, "w") as f:
        json.dump(_geo_cache, f, indent=2)


def get_station_coords(call):
    s = STATIONS_BY_CALL.get(call)
    if s and s.get("lat") is not None:
        return (s["lat"], s["lon"])
    cached = _geo_cache.get(call)
    return (cached["lat"], cached["lon"]) if cached else None


def get_station_tz(call):
    s = STATIONS_BY_CALL.get(call)
    if s and s.get("timezone"):
        return s["timezone"]
    cached = _geo_cache.get(call)
    return cached["timezone"] if cached else "UTC"


def geocode_station(call):
    """Same geocoding provider the web app itself uses for its map tiles
    (Open-Meteo's geocoding API) — one less new dependency, and it already
    returns a timezone alongside lat/lon in one call."""
    station = STATIONS_BY_CALL.get(call)
    if not station:
        return None
    city = station["city_state"].split(",")[0].strip()
    try:
        url = ("https://geocoding-api.open-meteo.com/v1/search?name="
               + urllib.parse.quote(city) + "&count=5&language=en&format=json")
        with urllib.request.urlopen(url, timeout=10) as r:
            data = json.load(r)
        results = data.get("results") or []
        match = next((r for r in results if r.get("country_code") == "US"), None)
        if match:
            entry = {"lat": match["latitude"], "lon": match["longitude"],
                     "timezone": match.get("timezone") or "UTC"}
            _geo_cache[call] = entry
            save_geo_cache()
            return entry
    except Exception as e:
        print(f"Geocode failed for {call}: {e}")
    return None


def ensure_geo_fresh(call):
    if get_station_coords(call) is not None:
        return
    def _resolve():
        geocode_station(call)
        if not overlay_active:
            render()
    threading.Thread(target=_resolve, daemon=True).start()


# Near Me — asked for 2026-09-13, finally answered 2026-10-24 (Matt: "use
# the same mechanism that we retrieve location for local time in the same
# app to fetch geolocation"). There wasn't actually a reusable mechanism
# for that — geocode_station() above looks up a station by its known city
# NAME, which doesn't apply to "where is this device"; this is new
# IP-geolocation code. Resolved once via the device's own public IP
# (ip-api.com, free, no key) and cached permanently, same "resolve once,
# never expires" convention as station_geo_cache.json — a kiosk device's
# physical location doesn't change, so there's no reason to re-fetch on
# every boot. Delete home_location.json by hand to force a re-resolve if
# the device ever actually moves. Approximate to city/metro level (what a
# broadband IP actually resolves to, not GPS precision) — good enough for
# these filter radii, not exact.
HOME_LOCATION_PATH = os.path.join(SOFTWARE_DIR, "home_location.json")
try:
    with open(HOME_LOCATION_PATH) as f:
        _cached_home = json.load(f)
    HOME_LOCATION = (_cached_home["lat"], _cached_home["lon"])
except (FileNotFoundError, KeyError, json.JSONDecodeError):
    HOME_LOCATION = None  # (lat, lon) once resolved — see fetch_home_location()

# Radius submenu (Matt, 2026-10-24, right after Near Me first went live:
# "let's add a submenu to it, near me / 100 miles / 250 miles / 500
# miles") — same two-level drill-down shape Format/Region already use
# (MODE_DISCOVER -> MODE_FACET_VALUES -> a filtered list), just with a
# fixed list of radii standing in for facet values. Nested, not
# exclusive — 100mi stations are a subset of 250mi's, which are a
# subset of 500mi's.
NEAR_ME_RADII = [100, 250, 500]


def save_home_location(lat, lon):
    tmp = HOME_LOCATION_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"lat": lat, "lon": lon}, f)
    os.replace(tmp, HOME_LOCATION_PATH)  # atomic, same pattern as station_browser_last.json


def fetch_home_location():
    global HOME_LOCATION
    try:
        with urllib.request.urlopen("http://ip-api.com/json/", timeout=10) as r:
            data = json.load(r)
        if data.get("status") == "success" and "lat" in data and "lon" in data:
            HOME_LOCATION = (data["lat"], data["lon"])
            save_home_location(*HOME_LOCATION)
            log_event("home_location_resolved", lat=data["lat"], lon=data["lon"], city=data.get("city"))
            if not overlay_active:
                render()
        else:
            log_event("home_location_failed", error=data.get("message", "unknown"))
    except Exception as e:
        log_event("home_location_failed", error=str(e))


def haversine_miles(a, b):
    lat1, lon1 = a
    lat2, lon2 = b
    r = 3958.8  # Earth radius, miles
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    h = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


# "Stations near you that you haven't tried" — one of the simple
# heuristics Matt asked for project-wide, 2026-10-24 ("love all of the
# simple heuristics. let's do all of them"). Every call sign that's ever
# actually played (any entry point — Presets, All Stations, a Discover
# filter, boot resume, all funnel through play_selected()) gets recorded
# here permanently; this is a superset, never cleared, so "tried" means
# "ever tuned to," not "currently favorited" or "recently played."
TRIED_CALLS_PATH = os.path.join(SOFTWARE_DIR, "station_tried_calls.json")
try:
    with open(TRIED_CALLS_PATH) as f:
        TRIED_CALLS = set(json.load(f))
except (FileNotFoundError, json.JSONDecodeError):
    TRIED_CALLS = set()


def save_tried_calls():
    tmp = TRIED_CALLS_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(sorted(TRIED_CALLS), f)
    os.replace(tmp, TRIED_CALLS_PATH)  # atomic, same pattern as station_browser_last.json


def record_tried(call):
    if call not in TRIED_CALLS:
        TRIED_CALLS.add(call)
        save_tried_calls()


# "Recently played" at the treetop root, browser-history style — Matt,
# 2026-10-31: "recently played as a list at the root of every app...
# this is not analytics as much as it is browser history. simple, sorted
# from most recent to least recent... if something was played multiple
# times, make it unique and place it in the list based on last played."
# One timestamp per call sign, overwritten on every tune — not a count,
# not a log of every tune event. Separate from TRIED_CALLS above (that's
# an unordered, never-shrinking set used only to filter "New Near Me";
# this is an ordered recency map with a different purpose).
RECENTLY_PLAYED_PATH = os.path.join(SOFTWARE_DIR, "station_recently_played.json")
try:
    with open(RECENTLY_PLAYED_PATH) as f:
        RECENTLY_PLAYED = json.load(f)
except (FileNotFoundError, json.JSONDecodeError):
    RECENTLY_PLAYED = {}


def save_recently_played():
    tmp = RECENTLY_PLAYED_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(RECENTLY_PLAYED, f)
    os.replace(tmp, RECENTLY_PLAYED_PATH)  # atomic, same pattern as station_browser_last.json


def record_recently_played(call):
    RECENTLY_PLAYED[call] = time.time()
    save_recently_played()


def recently_played_stations():
    ids = sorted(RECENTLY_PLAYED, key=RECENTLY_PLAYED.get, reverse=True)
    return [STATIONS_BY_CALL[c] for c in ids if c in STATIONS_BY_CALL]


def stations_near_me(radius, unvisited_only=False):
    if HOME_LOCATION is None:
        return []
    results = []
    for s in ALL_STATIONS:
        if unvisited_only and s["call"] in TRIED_CALLS:
            continue
        coords = get_station_coords(s["call"])
        if coords is None:
            continue  # not geocoded yet — prefetch_all_geo() is still working through the roster
        dist = haversine_miles(HOME_LOCATION, coords)
        if dist <= radius:
            results.append((dist, s))
    results.sort(key=lambda x: x[0])
    return [s for _, s in results]


def prefetch_all_geo():
    """Background pass over the full ~108-station roster at startup, not
    just whatever's been played/viewed — Near Me needs a distance for
    every station up front, unlike the existing lazy per-station geocode
    (ensure_geo_fresh) which only ever resolves one on demand as it's
    displayed. Feeds the same permanent station_geo_cache.json either
    way, so this is a one-time cost per station across the cache's
    lifetime, not per boot."""
    for s in ALL_STATIONS:
        if get_station_coords(s["call"]) is None:
            geocode_station(s["call"])
            time.sleep(0.2)  # a light throttle — polite to Open-Meteo's free geocoding endpoint


# WMO weather codes, per Open-Meteo's own documented table — not exhaustive,
# unmapped codes just show a dash rather than a wrong guess.
WEATHER_CODE_TEXT = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Dense drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow",
    80: "Rain showers", 81: "Rain showers", 82: "Violent showers",
    95: "Thunderstorm",
}

WEATHER_CACHE = {}  # call -> {"temp": "61°F", "condition": "...", "sunset": "7:35", "fetched_at": ts}
WEATHER_REFRESH_SECONDS = 1800  # 30 min — weather/sunset don't need to be fresher than this


def fetch_weather(call):
    coords = get_station_coords(call)
    if not coords:
        return None
    lat, lon = coords
    tz_name = get_station_tz(call)
    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={lat}&longitude={lon}"
        "&current=temperature_2m,weather_code&daily=sunset"
        f"&temperature_unit=fahrenheit&timezone={urllib.parse.quote(tz_name)}"
    )
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            data = json.load(r)
        temp = round(data["current"]["temperature_2m"])
        condition = WEATHER_CODE_TEXT.get(data["current"]["weather_code"], "—")
        sunset_dt = datetime.datetime.fromisoformat(data["daily"]["sunset"][0])
        sunset_big = sunset_dt.strftime("%I:%M %p").lstrip("0")
        return {"temp": f"{temp}°F", "condition": condition, "sunset": sunset_big}
    except Exception as e:
        print(f"Weather fetch failed for {call}: {e}")
        return None


def refresh_weather(call):
    result = fetch_weather(call)
    if result:
        WEATHER_CACHE[call] = {**result, "fetched_at": time.time()}
        if not overlay_active:
            render()


def ensure_weather_fresh(call):
    ensure_geo_fresh(call)  # weather can't resolve without coords first
    cached = WEATHER_CACHE.get(call)
    if cached is None or (time.time() - cached["fetched_at"]) > WEATHER_REFRESH_SECONDS:
        threading.Thread(target=refresh_weather, args=(call,), daemon=True).start()


def prefetch_all_weather():
    for s in PRESET_STATIONS:
        refresh_weather(s["call"])


FONT_PATH = '/home/rcd_admin/LCD_Module_RPI_code/RaspberryPi/python/Font/Inter.ttf'
GOLD = (201, 162, 39)
DIM = (140, 140, 140)
FAINT = (90, 90, 90)
WHITE = (235, 235, 235)
BG = (17, 17, 17)
NOW_PLAYING_BAND = (51, 51, 51)  # same grey as the other two apps' progress-bar band, reused
                                   # here for the treetop's Now Playing row background


def inter(size, weight=400, opsz=32):
    font = ImageFont.truetype(FONT_PATH, size)
    try:
        font.set_variation_by_axes([opsz, weight])
    except Exception:
        pass
    return font


font_call = inter(52, weight=800)
font_call2 = inter(34, weight=800)  # detail view's smaller header call sign
font_freq = inter(20, weight=600)
font_org = inter(22, weight=500)
font_treetop_title = inter(22, weight=800)  # the root menu's own title (app name, mixed case) — bolder
                                             # than font_org's other list titles (Discover, Starred)
font_city = inter(18, weight=400)
font_meta = inter(15, weight=400)
font_status = inter(16, weight=600)
font_widget_big = inter(24, weight=700)
font_widget_suffix = inter(12, weight=700)  # AM/PM, 50% of font_widget_big
font_widget_small = inter(13, weight=400)
font_local_time = inter(40, weight=800)
font_local_time_suffix = inter(20, weight=700)  # AM/PM, 50% of font_local_time — same ratio as font_widget_suffix
font_row = inter(19, weight=500)       # menu/browse list, unselected row
font_row_sel = inter(22, weight=700)   # menu/browse list, highlighted row
font_row_now_playing = inter(19, weight=700)  # Now Playing row at rest — same size as font_row, just bold
font_fav = inter(28, weight=700)          # ★ filled, starred
font_fav_outline = inter(28, weight=400)  # ☆ outline, unstarred — lighter weight
font_banner = inter(12, weight=700)       # Now Playing's "which list" tab
font_pill = inter(12, weight=700)         # Live/Not available pill — 15% down from 14 (Matt 2026-09-14)

WIDGET_BORDER_COLOR = (50, 50, 50)

display_lock = threading.Lock()  # only one thread may draw+push a frame at a time

SCREEN_W = 320  # landscape card width — 2" panel (240x320 native portrait), was 280 on the 1.69" (240x280)
PAD = 18
BORDER_COLOR = (48, 44, 34)
BORDER_INSET = 8

# Now Playing's "which list" breadcrumb — plain text showing the whole
# path (not just the immediate parent), e.g. "Discover | By Region |
# Mid-Atlantic" with the last segment gold and the rest grey, both dimmed
# to ~70% opacity against the card background (Matt 2026-09-14). It gets
# its own extra left margin (NAV_LEFT_PAD), just for that row — every
# other row still starts flush at PAD. A thin divider sits clear of the
# text's own ink underneath it (full width, not indented — it's a rule,
# not part of the text), then the frequency dial sits well clear of the
# divider, then the call letter row right under the dial with its own,
# tighter gap.
BREADCRUMB_Y = PAD
NAV_LEFT_PAD = PAD + 8
DIVIDER_Y = BREADCRUMB_Y + 17
DIAL_GAP_TOP = 7       # divider -> dial
DIAL_Y = DIVIDER_Y + DIAL_GAP_TOP
DIAL_BOX_H = 18
DIAL_GAP_BOTTOM = 4    # dial -> call letter row
CONTENT_TOP = DIAL_Y + DIAL_BOX_H + DIAL_GAP_BOTTOM
# Trimmed back from a more generous round (Matt 2026-09-14: "the widgets
# are right on top of it [the card's own drawn border]") — on a 240px-tall
# canvas the top spacing and the bottom widget row are drawing from the
# same finite budget; giving the bottom row real clearance from
# BORDER_INSET meant taking a few px back from up here.


def dim(color, alpha):
    """Blend `color` toward the card background at `alpha` opacity —
    PIL draws flat RGB with no real alpha, so a dimmed text color is
    just precomputed as a mix with BG."""
    return tuple(int(c * alpha + bg * (1 - alpha)) for c, bg in zip(color, BG))


# Marquee scrolling, added 2026-09-24 — this app never had one before (its
# list rows just truncate). Needed for the treetop's "Now Playing" row
# specifically (Matt: "should begin scrolling almost immediately to
# orient the user" — the backlight sleeps fast, no time to spare on a
# long hold). Ported from ia_favorites.py's mask-based version (RGBA
# text-only strip composited via its own alpha, so it never needs a `bg`
# param to match whatever's actually behind it — simpler than render.py's
# older opaque-strip version, and there's nothing else in this file that
# already depends on that older shape). Only ever called for one row in
# practice, so hold time is a plain default rather than a shared/tunable
# constant.
MARQUEE_SPEED = 24  # px/second, matches the other two apps
MARQUEE_TICK_INTERVAL = 0.08
NOW_PLAYING_ROW_HOLD_SECONDS = 0.3
_marquee_state = {}
marquee_scroll_timer = None


def tick_marquee_scroll():
    global marquee_scroll_timer
    marquee_scroll_timer = None
    if not shutting_down:
        render()  # draw_marquee_line() re-arms below if still scrolling something


def ensure_marquee_tick_running():
    global marquee_scroll_timer
    if marquee_scroll_timer is None:
        marquee_scroll_timer = threading.Timer(MARQUEE_TICK_INTERVAL, tick_marquee_scroll)
        marquee_scroll_timer.daemon = True
        marquee_scroll_timer.start()


def draw_marquee_line(canvas, draw, text, font, y, color, box_left, box_width, key="default",
                       hold_seconds=NOW_PLAYING_ROW_HOLD_SECONDS):
    box_width = int(box_width)
    text_w = max(1, int(draw.textlength(text, font=font)))
    h = sum(font.getmetrics())
    if text_w <= box_width:
        draw.text((box_left, y), text, font=font, fill=color)
        _marquee_state.pop(key, None)
        return

    now = time.time()
    state = _marquee_state.get(key)
    if state is None or state["text"] != text:
        state = {"text": text, "phase": "hold", "phase_start": now}
        _marquee_state[key] = state

    ensure_marquee_tick_running()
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


def draw_frame_border(draw):
    draw.rounded_rectangle(
        [(BORDER_INSET, BORDER_INSET), (SCREEN_W - BORDER_INSET, 240 - BORDER_INSET)],
        radius=14, outline=BORDER_COLOR, width=2,
    )


def draw_widget_box(draw, x, y, w, h, big_text, small_text, big_suffix=None, big_font=None, small_font=None):
    """A small bordered sub-panel — a 'widget' nested inside the card's own
    frame — big number/label on top, smaller caption beneath. big_suffix
    (AM/PM) renders at half the big text's size, right after it — Matt
    2026-09-13. big_font/small_font let each line independently use a
    smaller face for a longer-text kind (format/genre, each auto-sized
    off its own string length — Matt 2026-09-14) without a separate box
    layout; both lines are truncated defensively either way so nothing
    can overflow the box."""
    bf = big_font or font_widget_big
    sf = small_font or font_widget_small
    inner_w = w - 20
    big_text = truncate_to_width(draw, big_text, bf, inner_w)
    small_text = truncate_to_width(draw, small_text, sf, inner_w)
    draw.rounded_rectangle([(x, y), (x + w, y + h)], radius=8, outline=WIDGET_BORDER_COLOR, width=1)
    draw.text((x + 10, y + 6), big_text, font=bf, fill=DIM)
    if big_suffix:
        big_w = draw.textlength(big_text, font=bf)
        draw.text((x + 10 + big_w + 3, y + 16), big_suffix, font=font_widget_suffix, fill=DIM)
    draw.text((x + 10, y + 34), small_text, font=sf, fill=DIM)




DIAL_MIN_MHZ = 88.0
DIAL_MAX_MHZ = 108.0


def parse_freq_mhz(freq_str):
    try:
        return float(freq_str.split()[0])
    except (ValueError, IndexError, AttributeError):
        return None


DIAL_REF_MHZ = (88, 92, 96, 100, 104)
DIAL_REF_COLOR = (190, 190, 190)


def mhz_to_dial_x(mhz, ax0, ax1):
    return ax0 + (mhz - DIAL_MIN_MHZ) / (DIAL_MAX_MHZ - DIAL_MIN_MHZ) * (ax1 - ax0)


def draw_dial_box(draw, y, h, playing_freq_str, tuning_mhz=None):
    """The frequency dial, in its own bordered box — same container
    style as the widgets lower on the card, sitting right under the
    breadcrumb divider (Matt 2026-09-14, moved back here after a round
    between city/state and the widgets). White reference ticks at
    88/92/96/100/104, same as the LOTD web app's own dial; a tick for
    every station in whatever list is currently playing's parent, at
    its real frequency position, the playing station's own tick picked
    out in red (not gold, to read as the "tuned" indicator distinct
    from every other gold accent on the card).

    tuning_mhz, when given, means a new tune is still "bouncing" —
    instead of marking any station's own tick as the tuned one, a free
    red needle floats at tuning_mhz, unattached to any tick (an old
    analog radio's searching motion — Matt 2026-09-14). No station
    reads as tuned while that's happening; it settles once tuning_mhz
    goes back to None."""
    x0, x1 = PAD, SCREEN_W - PAD
    draw.rounded_rectangle([(x0, y), (x1, y + h)], radius=8, outline=WIDGET_BORDER_COLOR, width=1)
    mid_y = y + h / 2
    inset = 10
    ax0, ax1 = x0 + inset, x1 - inset

    for ref_mhz in DIAL_REF_MHZ:
        rx = mhz_to_dial_x(ref_mhz, ax0, ax1)
        draw.line([(rx, y + 3), (rx, y + h - 3)], fill=DIAL_REF_COLOR, width=1)

    playing_mhz = None if tuning_mhz is not None else parse_freq_mhz(playing_freq_str)
    for s in current_station_list():
        mhz = parse_freq_mhz(s.get("freq", ""))
        if mhz is None or not (DIAL_MIN_MHZ <= mhz <= DIAL_MAX_MHZ):
            continue
        px = mhz_to_dial_x(mhz, ax0, ax1)
        is_playing = playing_mhz is not None and abs(mhz - playing_mhz) < 0.05
        if is_playing:
            draw.line([(px, mid_y - 6), (px, mid_y + 6)], fill=DIAL_NEEDLE_RED, width=2)
        else:
            draw.line([(px, mid_y - 4), (px, mid_y + 4)], fill=(110, 100, 60), width=1)

    if tuning_mhz is not None:
        px = mhz_to_dial_x(tuning_mhz, ax0, ax1)
        draw.line([(px, mid_y - 6), (px, mid_y + 6)], fill=DIAL_NEEDLE_RED, width=2)


def truncate_to_width(draw, text, font, max_width):
    if draw.textlength(text, font=font) <= max_width:
        return text
    while text and draw.textlength(text + "…", font=font) > max_width:
        text = text[:-1]
    return text + "…"


BACKLIGHT_ON_DUTY = 70  # bumped from 50, Matt 2026-09-20 — auto-sleep after idle frees up
                         # real battery headroom to spend on brightness while actually on

disp = LCD_2inch.LCD_2inch()
disp.Init()
disp.clear()
disp.bl_DutyCycle(BACKLIGHT_ON_DUTY)
# Must exist before mirror.wrap() below — its should_push lambda reads this
# by name, and show() can fire during module-level startup (e.g. an early
# loading/progress draw) well before this file's backlight-sleep section
# further down would otherwise define it. Real crash hit in ia_favorites.py
# from this exact ordering, 2026-09-20 — fixed here preemptively too.
backlight_asleep = False
backlight_timer = None
backlight_wake_until = 0.0
import mirror
disp = mirror.wrap(disp, should_push=lambda: not backlight_asleep)


def show(canvas):
    """The single choke point every draw_*() calls instead of
    disp.ShowImage(canvas.rotate(90, expand=True)) directly. The real
    hardware push is skipped while the backlight's asleep (mirror.py's
    should_push gate handles that), but mirror.png always gets written
    regardless — so the mirror page stays live even while the physical
    screen is dark, instead of freezing (Matt 2026-09-19: "if the
    display is asleep and you use mirror to change the song, it should
    update")."""
    disp.ShowImage(canvas.rotate(90, expand=True))

browse_enc = RotaryEncoder(5, 6, max_steps=0)
browse_btn = Button(12, bounce_time=0.1)

# WM8960 HAT's spare "Custom buttons" pin (GPIO17 / physical pin 11) — same
# physical Back button ia_favorites.py already wires up. hold_time=0.6
# drives the long-press-to-exit-to-launcher gesture below — this is
# actually the same idea the old paused launcher.py's 5s hold-to-exit
# gesture was going for, just a shorter, snappier hold.
back_btn = Button(24, bounce_time=0.15, hold_time=0.6)  # moved from GPIO17 to a dedicated
                                                         # encoder's SW terminal, Matt 2026-09-20
                                                         # — GND+SW only, no CLK/DT wired

vol_enc = RotaryEncoder(13, 16, max_steps=0)
vol_btn = Button(26, bounce_time=0.15)

current_proc = None
playing_call = None  # call sign of whatever's actually streaming, or None before first boot-play
stream_confirmed = False  # internal only, not shown — has this connection format-locked yet? (for the hang-timeout check)
stream_confirmed_at = None  # timestamp stream_confirmed flipped True
pill_ready_at = None  # stream_confirmed_at + a random 2-4s — when the signal orb is allowed to appear
PILL_DELAY_MIN = 2.0
PILL_DELAY_MAX = 4.0
LIVE_BLUE = (110, 185, 255)     # the Live pill's border/text
SIGNAL_RED = (214, 90, 70)      # the Not available pill's border/text
DIAL_NEEDLE_RED = (206, 66, 52)  # the tuned station's own tick in the dial

# Old-radio "searching" bounce: while a new station is connecting, the red
# needle jitters randomly near the target frequency instead of sitting
# dead-still on it, and the call letters go grey until the stream actually
# confirms — same visual language an old analog tuner gives you while
# you're dialing it in (Matt 2026-09-14). tuning_display_mhz is the
# needle's current (randomized) position; None means "not bouncing, show
# the real thing" — either settled onto the true frequency after the
# window ends, or never started.
tuning_bounce_until = None
tuning_target_mhz = None
tuning_range_mhz = None
tuning_display_mhz = None
bounce_timer = None
TUNE_BOUNCE_MIN = 0.5
TUNE_BOUNCE_MAX = 1.0
TUNE_BOUNCE_PCT_MIN = 0.012   # the jitter range is +/- this fraction of the target freq...
TUNE_BOUNCE_PCT_MAX = 0.025   # ...picked randomly per tune, so it doesn't feel mechanical
BOUNCE_TICK = 0.12
# Set True the instant shutdown begins (remote_kill, or the KeyboardInterrupt
# handler at the bottom) and checked by every background thread/timer before
# it touches the display or spawns a process — same fix as ia_favorites.py's,
# after a confirmed live bug there: a background watcher firing during
# shutdown spawned a new mpg123 process that nothing was left to clean up.
shutting_down = False
# Guards the stop-old/start-new sequence in play_selected(). Without it, the
# auto-tune Timer thread and a browse-button press can call play_selected()
# concurrently (Timer.cancel() only works before it fires, not once it's
# running) and each spawn its own mpg123 process, leaving one orphaned and
# still playing — the "two streams at once" bug. Serializing here means the
# second call always waits for the first's old stream to actually die first.
playback_lock = threading.Lock()

# Shared across all 3 content apps (they live flat in the same directory
# on the Pi) — Matt, 2026-10-10: "let volume be tracked such that it's
# set point is logged when changed from the default and then have it
# remain that setting even if an app is switched or the system is
# rebooted." Mute deliberately isn't part of this: every launch still
# starts unmuted (see toggle_mute() below, which never writes here).
VOLUME_STATE_PATH = os.path.join(SOFTWARE_DIR, "volume_state.json")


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

pre_mute_volume = volume
muted = False
overlay_timer = None
revert_timer = None
REVERT_AFTER = 4.0

SECTION_A_KINDS = ["time", "weather", "sunset"]
ticker_index = 0
ticker_timer = None
overlay_active = False


# ─────────────────────────────────────────────────────────────
# Mode / hierarchy
#
# One Now Playing mode, not a separate mode per source — what it shows
# and what the dial browses is entirely driven by playing_list_kind/ref
# ("presets" / "starred" / "all" / "filtered"+ref), not by which screen
# you happened to launch it from. That's what makes all of this fall out
# consistently (Matt 2026-09-13):
#   - the "which list" banner on Now Playing is just that value, displayed;
#   - turning the dial there always browses that same parent list, for
#     every source, not just Presets/Starred like it used to;
#   - Back from Now Playing goes to that exact parent (Browse-treetop for
#     Presets/Starred, since they have no separate list screen of their
#     own; the actual list screen for All Stations/a Discover filtered
#     list), positioned whereever the playing station currently sits in
#     it — recomputed fresh each time, not a stale snapshot, so it stays
#     correct even after skipping around within Now Playing.
# Treetop/Browse/Detail/Discover/FacetValues are "list" modes (turn moves
# a highlight, click drills in — no auto-tune).
# ─────────────────────────────────────────────────────────────
MODE_NOW_PLAYING = "now_playing"
MODE_TREETOP = "treetop"
MODE_BROWSE = "browse"
MODE_DETAIL = "detail"
MODE_REORDER = "reorder"
MODE_DISCOVER = "discover"
MODE_STARRED_MENU = "starred_menu"
MODE_FACET_VALUES = "facet_values"
MODE_NEAR_ME_RADIUS = "near_me_radius"
MODE_NEW_NEAR_ME_RADIUS = "new_near_me_radius"
mode = MODE_NOW_PLAYING

playing_list_kind = "presets"  # "presets" | "list" (All Stations, Starred, or a Discover filter — all the same shape)
playing_list_ref = None        # (title, items) when kind == "filtered"
playing_breadcrumb = ["Presets"]  # the whole path, e.g. ["Discover", "Region", "Mid-Atlantic"] — captured
                                   # at tune time (see tune_call/enter_presets), not derived live from nav_stack,
                                   # since nav_stack can drift if the user wanders elsewhere without re-tuning

detail_station = None

TREETOP_ITEMS = ["Presets", "Discover", "All Stations", "Starred", "Recently Played"]


def treetop_items():
    """TREETOP_ITEMS plus a trailing "Now Playing" row, only while a
    stream is actually up (current_proc is not None — matches
    ia_favorites.py's identical check) — Matt, 2026-09-24, same feature
    across all three apps. This app never had a "Playing: X" footer to
    retire (its idle-revert already bounces back to the Now Playing card
    on its own), so there's nothing else to remove here."""
    if current_proc is not None and playing_call is not None:
        return TREETOP_ITEMS + ["Now Playing"]
    return TREETOP_ITEMS

# Discover: Near Me (needs a home location — see HOME_LOCATION below) plus
# two tag-based facets. Genre deliberately left out (Matt 2026-09-13:
# thinner, more overlapping data than Type/Region). Values and the tags
# behind them come straight from the web app's own station DB (see
# stations_all.json) — Type values match the tag strings exactly; Region
# groups the DB's finer-grained regional tags into fewer, more evenly
# sized buckets than a raw state-by-state list would give (35 states, 14
# of them with exactly one station — too sparse for a dial-driven list).
DISCOVER_ITEMS = ["Near Me", "New Near Me", "Format", "Region"]
STARRED_MENU_ITEMS = ["All Starred", "Format", "Region"]
TYPE_VALUES = ["College", "Public", "Community", "Freeform"]
REGION_VALUES = ["New England", "Midwest", "California/Bay Area", "Mid-Atlantic",
                 "Southeast", "Pacific NW", "Mountain West", "Southwest"]
REGION_TAGS = {
    "New England": ["new england"],
    "Midwest": ["midwest"],
    "California/Bay Area": ["california", "bay area"],
    "Mid-Atlantic": ["mid-atlantic"],
    "Southeast": ["southeast"],
    "Pacific NW": ["pacific northwest"],
    "Mountain West": ["mountain west"],
    "Southwest": ["southwest"],
}
active_facet = None          # "format" or "region", while in MODE_FACET_VALUES
facet_scope = "all"          # "all" (Discover, scoped to ALL_STATIONS) or "starred" (Starred's own facets)
active_browse_list = ("ALL STATIONS", ALL_STATIONS)  # (title, items) shown by MODE_BROWSE — always set while in that mode; title all-caps, matching every other list screen's title
PLAY_ALL_SENTINEL = {"_play_all": True}  # synthetic first row on a facet-filtered list — see browse_show_play_all()

# Navigation stack for the menu/list side of the app (Browse treetop, All
# Stations, Detail, Discover, Discover's facet-value lists). Each "drill
# forward" push_nav()'s the screen being left; Back pops one frame,
# Finder-column-view style. Now Playing doesn't push/pop here at all —
# leaving it is handled separately by leave_now_playing(), which always
# derives its destination fresh from playing_list_kind/ref/playing_call
# rather than a stack snapshot (see the Mode/hierarchy note above).
nav_stack = []


def push_nav():
    nav_stack.append((mode, browse_enc.steps))


def browse_show_play_all():
    """Every MODE_BROWSE list gets a Play All row — including the root
    All Stations/Starred lists, not just facet-filtered results (Matt
    2026-09-13: "All stations and All starred listed do not have Play
    all options at the top" — corrected from an earlier, narrower
    reading)."""
    return bool(active_browse_list)


def current_station_list():
    if mode == MODE_NOW_PLAYING:
        if playing_list_kind == "presets":
            return PRESET_STATIONS
        if playing_list_kind == "list":
            return playing_list_ref[1] if playing_list_ref else []
        return []
    if mode == MODE_BROWSE:
        items = active_browse_list[1] if active_browse_list else []
        return [PLAY_ALL_SENTINEL] + items if browse_show_play_all() else items
    return []


def current_station():
    items = current_station_list()
    return items[browse_enc.steps % len(items)] if items else None


BREADCRUMB_ALPHA = 0.7


def draw_now_playing_breadcrumb(draw, segments):
    """Plain text showing the whole path that led to what's playing, not
    just the immediate parent, e.g. "Discover | By Region | Mid-Atlantic"
    — every segment but the last in grey, the last (the actual parent
    list) in gold, both dimmed to BREADCRUMB_ALPHA (Matt 2026-09-14). A
    thin divider runs underneath, back after a brief removal. The text
    gets its own extra left margin (NAV_LEFT_PAD) — just this row, not
    the rest of the card (Matt 2026-09-14)."""
    if segments:
        cx = NAV_LEFT_PAD
        for i, seg in enumerate(segments):
            is_last = i == len(segments) - 1
            fill = dim(GOLD, BREADCRUMB_ALPHA) if is_last else dim(DIM, BREADCRUMB_ALPHA)
            draw.text((cx, BREADCRUMB_Y), seg, font=font_banner, fill=fill)
            cx += draw.textlength(seg, font=font_banner)
            if not is_last:
                draw.text((cx, BREADCRUMB_Y), "  |  ", font=font_banner, fill=dim((60, 60, 60), BREADCRUMB_ALPHA))
                cx += draw.textlength("  |  ", font=font_banner)
    draw.line([(PAD, DIVIDER_Y), (SCREEN_W - PAD, DIVIDER_Y)], fill=BORDER_COLOR, width=1)


def draw_signal_pill(draw, left_x, cy, color, text):
    """Outlined pill — colored border, transparent fill, colored text —
    left-anchored right after the star, vertically centered on cy (Matt
    2026-09-14: "it just falls where it falls after the star"). Sized
    and positioned off the text's own measured ink box (draw.textbbox),
    not font.getmetrics() + an anchor="mm" draw — that combination is
    the exact bug this codebase already hit once before: a font's
    nominal ascent/descent box doesn't match an all-caps string's real
    ink, especially at small sizes, so anchor="mm" alone looked
    visually off-center even though the math said it shouldn't be."""
    pad_x, pad_y = 6, 4
    l, t, r, b = draw.textbbox((0, 0), text, font=font_pill)
    ink_w, ink_h = r - l, b - t
    pill_w = ink_w + pad_x * 2
    pill_h = ink_h + pad_y * 2
    x0, x1 = left_x, left_x + pill_w
    y0, y1 = cy - pill_h / 2, cy + pill_h / 2
    draw.rounded_rectangle([(x0, y0), (x1, y1)], radius=pill_h / 2, outline=color, width=1)
    tx = x0 + (pill_w - ink_w) / 2 - l
    ty = cy - ink_h / 2 - t
    draw.text((tx, ty), text, font=font_pill, fill=color)


def draw_card():
    """Landscape SCREEN_W x 240 card, rotated to the panel's native
    240 x SCREEN_W buffer (320x240 on the 2" panel currently installed —
    see SCREEN_W). One Now Playing screen for every parent list (Presets,
    Starred, All Stations, or a Discover filtered list) — see
    playing_list_kind/ref and current_station_list()."""
    if shutting_down:
        return  # don't touch the display once module_exit() may already be tearing it down
    station = current_station()
    with display_lock:
        canvas = Image.new("RGB", (SCREEN_W, 240), BG)
        draw = ImageDraw.Draw(canvas)
        draw_frame_border(draw)
        draw_now_playing_breadcrumb(draw, playing_breadcrumb)

        if station is None:
            # Only reachable with parent Starred and nothing starred yet.
            draw.text((PAD, CONTENT_TOP + 82), "No starred stations", font=font_org, fill=DIM)
            draw.text((PAD, CONTENT_TOP + 112), "Press Select on any", font=font_meta, fill=FAINT)
            draw.text((PAD, CONTENT_TOP + 130), "station to star it.", font=font_meta, fill=FAINT)
            show(canvas)
            return

        call, freq, org, city_state = station["call"], station["freq"], station["org"], station["city_state"]
        is_current = playing_call is not None and call == playing_call
        is_bouncing = tuning_bounce_until is not None and time.time() < tuning_bounce_until
        is_tuning = is_current and (not stream_confirmed or is_bouncing)
        call_color = DIM if is_tuning else (GOLD if (is_current or playing_call is None) else DIM)
        if is_current and stream_confirmed:
            status = "Live"
        elif is_current and stream_failed:
            status = "Not available"
        else:
            status = ""

        # The dial, right under the divider (Matt 2026-09-14, moved back
        # from between city/state and the widgets) — DIAL_GAP_TOP above,
        # DIAL_GAP_BOTTOM below before the call letter row. No indicator
        # inside it anymore — see the pill next to the star below. While
        # a new tune is bouncing, the needle jitters near the target
        # instead of sitting on it (Matt 2026-09-14) — only for the
        # actual station being tuned, not a preview under the dial.
        draw_dial_box(draw, DIAL_Y, DIAL_BOX_H, freq, tuning_display_mhz if (is_current and is_bouncing) else None)

        x = PAD
        draw.text((x, CONTENT_TOP), call, font=font_call, fill=call_color)
        call_w = draw.textlength(call, font=font_call)

        draw.text((x + call_w + 8, CONTENT_TOP + 6), freq, font=font_freq, fill=DIM)

        # Favorite state sits on the call letters' own baseline, below
        # the freq text. ★/☆ + accent-on-saved, same convention the web
        # app itself already uses for favoriting — filled is bolder than
        # the lighter-weight outline so it doesn't read as visually
        # "equal" to a real star, and doubles as the click-feedback for
        # the favorite toggle (no separate confirmation screen, it just
        # flips in place).
        call_ascent, _ = font_call.getmetrics()
        baseline_y = CONTENT_TOP + call_ascent
        fav_char = "★" if call in favorite_calls else "☆"
        fav_color = GOLD if call in favorite_calls else DIM
        fav_font = font_fav if call in favorite_calls else font_fav_outline
        draw.text((x + call_w + 8, baseline_y), fav_char, font=fav_font, fill=fav_color, anchor="ls")

        # The Live/Not available pill just falls where it falls right
        # after the star (Matt 2026-09-14 — right-justifying it turned
        # out not to be wanted after all), 15% smaller than its first size.
        show_pill = status == "Live" and pill_ready_at is not None and time.time() >= pill_ready_at
        pill_color = LIVE_BLUE if status == "Live" else SIGNAL_RED
        if status == "Not available":
            show_pill = True  # a failure shows immediately — no simulated tuning delay for that case
        if show_pill:
            label = "LIVE" if status == "Live" else "DOWN"
            star_w = draw.textlength(fav_char, font=fav_font)
            pill_x = x + call_w + 8 + star_w + 8
            pill_cy = baseline_y - 11  # the star glyph's own ink center
            draw_signal_pill(draw, pill_x, pill_cy, pill_color, label)

        draw.text((x, CONTENT_TOP + 58), org, font=font_org, fill=WHITE)
        draw.text((x, CONTENT_TOP + 80), city_state, font=font_city, fill=DIM)

        ensure_weather_fresh(call)
        weather = WEATHER_CACHE.get(call)
        kind = SECTION_A_KINDS[ticker_index % len(SECTION_A_KINDS)]
        # Section A is the smaller of the two — the clock (Section B) always fills the rest.
        # 95 was sized for the 280px-wide 1.69" card; on the 320px 2" card the 40px gained
        # from SCREEN_W is split so both boxes actually use it, not just left as dead margin
        # inside the clock box (Matt 2026-09-15: "actually using that extra 40px").
        section_a_w = 95 + (SCREEN_W - 280) // 2
        a_suffix = None
        a_font = None
        if kind == "time":
            tz_name = get_station_tz(call)
            station_now = datetime.datetime.now(ZoneInfo(tz_name))
            a_big = station_now.strftime("%I:%M").lstrip("0")
            a_suffix = station_now.strftime("%p")
            a_small = "Station time"
        elif kind == "weather":
            a_big, a_small = (weather["temp"], weather["condition"]) if weather else ("—", "loading...")
        elif kind == "sunset":
            # weather["sunset"] is "7:19 PM" (combined, from fetch_weather) — split the AM/PM back
            # off so it can render at half size (Matt 2026-09-13), same as the "time" kind above.
            if weather:
                sunset_time, _, sunset_ampm = weather["sunset"].rpartition(" ")
                a_big, a_suffix = sunset_time, sunset_ampm
            else:
                a_big = "—"
            a_small = "Sunset"

        device_now = datetime.datetime.now()
        b_hour = device_now.strftime("%I").lstrip("0")
        b_big = f"{b_hour}:{device_now.strftime('%M')}"
        b_suffix = device_now.strftime("%p")  # Matt, 2026-10-05: add a subscript AM/PM to the
                                               # local-time widget — it never had one (Section A's
                                               # sunset/weather widget already does, via draw_widget_box's
                                               # big_suffix param; this is the same idea applied here)

        widget_y = CONTENT_TOP + 107
        widget_h = 53
        gap = 10
        section_b_x = x + section_a_w + gap
        section_b_w = (SCREEN_W - x) - section_b_x

        draw_widget_box(draw, x, widget_y, section_a_w, widget_h, a_big, a_small, big_suffix=a_suffix, big_font=a_font)

        draw.rounded_rectangle(
            [(section_b_x, widget_y), (section_b_x + section_b_w, widget_y + widget_h)],
            radius=8, outline=WIDGET_BORDER_COLOR, width=1,
        )
        b_text_w = draw.textlength(b_big, font=font_local_time)
        suffix_w = draw.textlength(b_suffix, font=font_local_time_suffix)
        b_start_x = section_b_x + section_b_w - b_text_w - suffix_w - 13 - 10  # 3px gap + suffix width, same as draw_widget_box's big_suffix
        draw.text((b_start_x, widget_y + 3), b_big, font=font_local_time, fill=WHITE)
        draw.text((b_start_x + b_text_w + 3, widget_y + 20), b_suffix, font=font_local_time_suffix, fill=WHITE)

        show(canvas)


def station_row_label(s):
    """Call + freq + city/state, star if starred — the row label shared
    by All Stations and every Discover list (they're both just MODE_BROWSE
    with different underlying items, see active_browse_list)."""
    label = f"{s['call']} {s['freq']} · {s['city_state']}"  # middle dot, not bullet — cross-app convention set 2026-09-24, see ia_favorites.py
    return label + " ★" if s["call"] in favorite_calls else label


def draw_menu_list(title, items, idx, label_fn, title_font=None):
    """iPod-style list — separators drawn first, gold highlight on top of
    them (not notched by a separator showing through its bottom edge, the
    same bug already caught and fixed once on ia_favorites.py's list),
    vertically centered rows, highlighted row bumped up in size. Used for
    both the 3-item treetop menu and the full Browse roster."""
    if shutting_down:
        return
    with display_lock:
        canvas = Image.new("RGB", (SCREEN_W, 240), BG)
        draw = ImageDraw.Draw(canvas)
        draw_frame_border(draw)
        draw.text((PAD, PAD), title[:26], font=title_font or font_org, fill=GOLD)

        if not items:
            show(canvas)
            return

        # row_h shaved from 30 to 29, visible bumped 5->6 (Matt,
        # 2026-10-31: "Now playing drifted off of the list on root. Can't
        # we fit that row in the open space at the bottom of the page 1
        # list?") — adding Recently Played to the treetop the same day
        # grew it to 6 entries once something's playing (TREETOP_ITEMS +
        # the conditional trailing "Now Playing" row), overflowing the
        # old 5-row window. At row_h=30 six rows would land exactly on
        # the border (58 + 6*30 = 238 vs. the border at 232,
        # BORDER_INSET=8) — 6px over. Dropping to 29 lands it exactly on
        # the border instead (58 + 6*29 = 232), a 1px-per-row difference
        # too small to read as a design change, applied uniformly since
        # this is the shared geometry every list in this app draws with,
        # not a treetop-only special case.
        row_h = 29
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
            label = label_fn(items[i])
            font = font_row_sel if is_sel else font_row
            if is_sel:
                draw.rectangle([(PAD - 4, row_y), (SCREEN_W - PAD + 4, row_y + row_h)], fill=GOLD)
                color = BG
                label = truncate_to_width(draw, label, font, inner_w)
                _, top, _, bottom = draw.textbbox((0, 0), label, font=font)
                text_y = row_y + (row_h - (bottom - top)) / 2 - top
                draw.text((PAD, text_y), label, font=font, fill=color)
            elif items[i] == "Now Playing":
                # Set off from other rows at rest even when not selected
                # — bold gold text on the standard grey band, rather than
                # the dim-gold fill from the previous pass (Matt,
                # 2026-09-24: "I don't like the change... roll that
                # back"). Always marquees, not just when selected, with a
                # near-zero hold. Only the treetop's literal "Now Playing"
                # string row ever matches this — a station dict never
                # equals it — so this is safe to check unconditionally in
                # this shared list-drawing function.
                draw.rectangle([(PAD - 4, row_y), (SCREEN_W - PAD + 4, row_y + row_h)], fill=NOW_PLAYING_BAND)
                _, top, _, bottom = draw.textbbox((0, 0), label, font=font_row_now_playing)
                text_y = row_y + (row_h - (bottom - top)) / 2 - top
                draw_marquee_line(canvas, draw, label, font_row_now_playing, text_y, GOLD, PAD, inner_w, key="list_row_now_playing")
            else:
                color = DIM
                label = truncate_to_width(draw, label, font, inner_w)
                _, top, _, bottom = draw.textbbox((0, 0), label, font=font)
                text_y = row_y + (row_h - (bottom - top)) / 2 - top
                draw.text((PAD, text_y), label, font=font, fill=color)

        show(canvas)


def current_detail_actions():
    """Reorder only makes sense for a station's position within Starred
    specifically — everywhere else (All Stations, a Discover filter) it's
    just Listen/Star, same as before (Matt 2026-09-13: "let's make list
    views for starred which allow for a detail view with: Reorder ...
    AND Unstar")."""
    if active_browse_list and active_browse_list[0] == "STARRED":
        return ["listen", "reorder", "favorite"]
    return ["listen", "favorite"]


def draw_detail_view():
    if shutting_down:
        return
    station = detail_station
    if station is None:
        return
    is_fav = station["call"] in favorite_calls
    actions = current_detail_actions()
    idx = browse_enc.steps % len(actions)
    with display_lock:
        canvas = Image.new("RGB", (SCREEN_W, 240), BG)
        draw = ImageDraw.Draw(canvas)
        draw_frame_border(draw)

        x = PAD
        call = station["call"]
        draw.text((x, PAD), call, font=font_call2, fill=GOLD)
        call_w = draw.textlength(call, font=font_call2)
        draw.text((x + call_w + 8, PAD + 8), station["freq"], font=font_freq, fill=DIM)

        inner_w = SCREEN_W - 2 * x
        draw.text((x, 66), truncate_to_width(draw, station["org"], font_org, inner_w), font=font_org, fill=WHITE)
        draw.text((x, 90), station["city_state"], font=font_city, fill=DIM)
        if station.get("genre"):
            draw.text((x, 112), truncate_to_width(draw, station["genre"], font_meta, inner_w), font=font_meta, fill=DIM)
        draw.line([(x, 134), (SCREEN_W - x, 134)], fill=(45, 45, 45), width=1)

        action_labels = {
            "listen": "▶  Listen",
            "reorder": "↕  Reorder",
            "favorite": "★  Unstar" if is_fav else "☆  Star",
        }
        row_h = 28
        list_top = 142
        for i, action in enumerate(actions):
            row_y = list_top + i * row_h
            label = action_labels[action]
            if i == idx:
                draw.rectangle([(x - 4, row_y), (SCREEN_W - x + 4, row_y + row_h)], fill=GOLD)
                draw.text((x, row_y + 4), label, font=font_org, fill=BG)
            else:
                draw.text((x, row_y + 4), label, font=font_org, fill=DIM)

        show(canvas)


def draw_reorder_view():
    if shutting_down:
        return
    station = detail_station
    if station is None:
        return
    n = len(favorite_calls)
    value = (browse_enc.steps % n) + 1 if n else 1
    with display_lock:
        canvas = Image.new("RGB", (SCREEN_W, 240), BG)
        draw = ImageDraw.Draw(canvas)
        draw_frame_border(draw)

        x = PAD
        draw.text((x, PAD), "REORDER", font=font_org, fill=GOLD)
        draw.text((x, PAD + 26), station["call"], font=font_call2, fill=WHITE)

        big = str(value)
        big_w = draw.textlength(big, font=font_local_time)
        draw.text(((SCREEN_W - big_w) / 2, 108), big, font=font_local_time, fill=GOLD)

        caption = f"of {n}"
        cap_w = draw.textlength(caption, font=font_meta)
        draw.text(((SCREEN_W - cap_w) / 2, 172), caption, font=font_meta, fill=DIM)

        show(canvas)


def treetop_label(item):
    if item == "Now Playing":
        # Reuses station_row_label() — "the station list item as
        # presented throughout the app" (Matt, 2026-09-24) — rather than
        # a bespoke format.
        station = STATIONS_BY_CALL.get(playing_call)
        return f"Now Playing: {station_row_label(station)}" if station else "Now Playing"
    if item == "Presets":
        return f"Presets ({len(PRESET_STATIONS)})"
    if item == "All Stations":
        return f"All Stations ({len(ALL_STATIONS)})"
    if item == "Starred":
        return f"Starred ({len(favorite_calls)})"
    if item == "Recently Played":
        return f"Recently Played ({len(RECENTLY_PLAYED)})"
    return f"Discover ({len(ALL_STATIONS)})"  # same pool All Stations browses, just filtered views into it


def starred_menu_label(item):
    if item == "All Starred":
        return f"All Starred ({len(favorite_calls)})"
    if item == "Format":
        return f"Format ({facet_total_count('format', 'starred')})"
    return f"Region ({facet_total_count('region', 'starred')})"


def discover_label(item):
    if item == "Near Me":
        # Same "aggregate up the whole tree" rule facet_total_count()
        # documents for Format/Region — the radii are nested (100mi is a
        # subset of 250mi, which is a subset of 500mi), so the union
        # across all three is just the count at the largest one.
        return f"Near Me ({len(stations_near_me(max(NEAR_ME_RADII)))})"
    if item == "New Near Me":
        return f"New Near Me ({len(stations_near_me(max(NEAR_ME_RADII), unvisited_only=True))})"
    if item == "Format":
        return f"Format ({facet_total_count('format', 'all')})"
    return f"Region ({facet_total_count('region', 'all')})"


def facet_value_label(value):
    base = favorite_stations() if facet_scope == "starred" else ALL_STATIONS
    n = len(stations_matching_format(base, value)) if active_facet == "format" else len(stations_matching_region(base, value))
    return f"{value} ({n})"


def near_me_radius_label(radius):
    return f"{radius} mi ({len(stations_near_me(radius))})"


def new_near_me_radius_label(radius):
    return f"{radius} mi ({len(stations_near_me(radius, unvisited_only=True))})"


def browse_row_label(s):
    if s is PLAY_ALL_SENTINEL:
        return "▶  Play All"
    return station_row_label(s)


def render():
    if shutting_down:
        return
    if mode == MODE_NOW_PLAYING:
        draw_card()
    elif mode == MODE_TREETOP:
        items = treetop_items()
        draw_menu_list("Left of the Dial", items, browse_enc.steps % len(items), treetop_label,
                       title_font=font_treetop_title)
    elif mode == MODE_BROWSE:
        title, _ = active_browse_list
        items = current_station_list()
        idx = browse_enc.steps % len(items) if items else 0
        draw_menu_list(title, items, idx, browse_row_label)
    elif mode == MODE_DETAIL:
        draw_detail_view()
    elif mode == MODE_REORDER:
        draw_reorder_view()
    elif mode == MODE_DISCOVER:
        draw_menu_list("DISCOVER", DISCOVER_ITEMS, browse_enc.steps % len(DISCOVER_ITEMS), discover_label)
    elif mode == MODE_STARRED_MENU:
        draw_menu_list("STARRED", STARRED_MENU_ITEMS, browse_enc.steps % len(STARRED_MENU_ITEMS), starred_menu_label)
    elif mode == MODE_FACET_VALUES:
        values = TYPE_VALUES if active_facet == "format" else REGION_VALUES
        title = "FORMAT" if active_facet == "format" else "REGION"
        draw_menu_list(title, values, browse_enc.steps % len(values), facet_value_label)
    elif mode == MODE_NEAR_ME_RADIUS:
        draw_menu_list("NEAR ME", NEAR_ME_RADII, browse_enc.steps % len(NEAR_ME_RADII), near_me_radius_label)
    elif mode == MODE_NEW_NEAR_ME_RADIUS:
        draw_menu_list("NEW NEAR ME", NEAR_ME_RADII, browse_enc.steps % len(NEAR_ME_RADII), new_near_me_radius_label)
    arm_idle_revert()


IDLE_REVERT_SECONDS = 15  # Matt 2026-09-13: "something tells me 10-20 seconds maybe"
idle_revert_timer = None


def cancel_idle_revert():
    global idle_revert_timer
    if idle_revert_timer is not None:
        idle_revert_timer.cancel()
        idle_revert_timer = None


def revert_to_now_playing():
    """Idle too long in the menu/list side of the app (Browse, All
    Stations, Detail) and it snaps back to showing what's actually
    playing — same idea as ia_favorites.py's own idle-revert, ported
    here since this app grew the same "wander off into a menu and never
    come back" risk once it grew menus at all (Matt 2026-09-13)."""
    global mode, idle_revert_timer
    idle_revert_timer = None
    if mode == MODE_NOW_PLAYING:
        return  # already showing Now Playing, nothing to revert from
    nav_stack.clear()
    mode = MODE_NOW_PLAYING  # current_station_list() now resolves via playing_list_kind, unchanged since the last real tune
    lineup = current_station_list()
    browse_enc.steps = next((i for i, s in enumerate(lineup) if s["call"] == playing_call), 0)
    render()


def arm_idle_revert():
    cancel_idle_revert()
    if mode != MODE_NOW_PLAYING:
        global idle_revert_timer
        idle_revert_timer = threading.Timer(IDLE_REVERT_SECONDS, revert_to_now_playing)
        idle_revert_timer.daemon = True
        idle_revert_timer.start()


# Backlight sleep, 30s after the last real physical input (Matt 2026-09-19).
# Deliberately NOT reset by render() the way arm_idle_revert() above is —
# the 4s Section A ticker calls render() continuously while sitting on Now
# Playing, so reusing that hook would mean the backlight almost never
# actually sleeps in the most common resting state. This timer is only
# ever reset by wake_or() below, from the seven real input handlers.
BACKLIGHT_SLEEP_SECONDS = 30
# A single physical detent on these encoders fires when_rotated more than
# once — real electrical sub-pulses, not a library quirk — confirmed live
# 2026-09-19: one turn woke the backlight *and* moved the dial one step,
# because only the very first callback was being swallowed while a later
# sub-pulse of that same turn already found the backlight awake. Fixed with
# a SLIDING grace window: every swallowed pulse pushes the window further
# out, so as long as pulses keep arriving faster than the gap, it's still
# "one gesture," however long it actually runs.
#
# An earlier version of this also snapshotted (mode, dial position, volume,
# mute) on sleep and force-restored it on wake, as an extra backstop. Real
# bug, found live 2026-09-19: that backstop can't distinguish "the waking
# gesture's own stray pulses" from "a legitimate change made through the
# mirror's remote controls while asleep" — it reverted BOTH, discarding
# real state changes made during however long the screen had been dark.
# Removed. The sliding window alone already does the one job that was
# actually needed (don't let the wake gesture itself navigate); waking
# now just re-renders whatever is currently, actually true.
BACKLIGHT_WAKE_GRACE = 0.3
# backlight_asleep/backlight_timer/backlight_wake_until moved up near the
# mirror.wrap() call (see there) — must exist before any show() call.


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
    log_event("backlight_sleep", station=playing_call, mode=mode)


def arm_backlight_sleep():
    global backlight_timer
    cancel_backlight_sleep()
    backlight_timer = threading.Timer(BACKLIGHT_SLEEP_SECONDS, sleep_backlight)
    backlight_timer.daemon = True
    backlight_timer.start()


def wake_backlight():
    """Wakes the backlight and re-renders whatever is currently, actually
    true — not a snapshot from whenever it fell asleep (see the comment
    above BACKLIGHT_WAKE_GRACE for why that was wrong). mirror.py's own
    should_push gate is what actually keeps the physical SPI push off
    while asleep; this function is responsible for the backlight duty
    cycle, the timer, and one more thing:

    gpiozero's RotaryEncoder updates browse_enc.steps on every raw
    electrical pulse, from inside the library itself, regardless of
    whether wake_or()'s swallow logic ever calls the real action. So a
    swallowed wake gesture can still silently move the dial position
    even though nothing real happened — same bug class caught live in
    ia_favorites.py 2026-09-19 (turning the dial to wake mid-track
    visually "advanced" the track while the audio correctly never
    changed). draw_card() trusts browse_enc.steps to find which station
    to show in MODE_NOW_PLAYING, so resync it to the real playing
    station before rendering, freshly computed from playing_call (not a
    snapshot), so it's correct even if the station changed via remote
    control while asleep."""
    global backlight_asleep, backlight_wake_until
    backlight_asleep = False
    backlight_wake_until = time.time() + BACKLIGHT_WAKE_GRACE
    if mode == MODE_NOW_PLAYING and playing_call is not None:
        items = current_station_list()
        browse_enc.steps = next((i for i, s in enumerate(items) if s.get("call") == playing_call), browse_enc.steps)
    disp.bl_DutyCycle(BACKLIGHT_ON_DUTY)
    render()
    arm_backlight_sleep()
    log_event("backlight_wake", station=playing_call, mode=mode)


def wake_or(action):
    """Most real input handlers route through here instead of being
    wired to their action directly. Asleep, or still inside the
    post-wake grace window: this input is swallowed — wakes the
    backlight (if it wasn't already) but never reaches `action` — so
    the whole physical gesture that wakes the screen never also
    navigates/changes volume, even though it fires several raw
    when_rotated events. Each swallowed pulse also pushes the grace
    window further out (sliding, not one-shot), so a longer burst of
    sub-pulses from a single turn still reads as one gesture. Fully
    awake: runs `action` normally and resets the sleep timer (Matt
    2026-09-19). The Back button's hold/release pair doesn't use this —
    see _on_back_held/_on_back_released, which need to treat one
    physical long-press as a single swallowable gesture split across
    two callbacks, not two independently-swallowable inputs."""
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
            draw.text((PAD, 90), line1, font=font_call, fill=GOLD)
            draw.text((PAD, 150), line2, font=font_org, fill=DIM)
        show(canvas)

    if overlay_timer is not None:
        overlay_timer.cancel()

    def _revert():
        global overlay_active
        overlay_active = False
        render()

    overlay_timer = threading.Timer(revert_after, _revert)
    overlay_timer.daemon = True
    overlay_timer.start()


def advance_ticker():
    global ticker_index
    ticker_index = (ticker_index + 1) % len(SECTION_A_KINDS)
    if not overlay_active and mode == MODE_NOW_PLAYING:
        render()
    start_ticker()


def start_ticker():
    global ticker_timer
    ticker_timer = threading.Timer(4.0, advance_ticker)
    ticker_timer.daemon = True
    ticker_timer.start()


def revert_to_playing():
    """4s after wandering away from the playing station while previewing
    (dial turned, not yet committed) — snap back to it. current_station_
    list() always contains playing_call by construction now (it's
    derived from playing_list_kind, which only changes on a real tune),
    so there's no "station isn't part of this list" fallback needed
    anymore — that used to be possible with the old guest-slot design,
    not with this one."""
    global revert_timer
    revert_timer = None
    if playing_call is None:
        return
    items = current_station_list()
    browse_enc.steps = next((i for i, s in enumerate(items) if s["call"] == playing_call), 0)
    render()


AUTO_TUNE_DELAY = 0.6  # seconds after the last turn before the highlighted station auto-plays
auto_tune_timer = None


def cancel_auto_tune():
    global auto_tune_timer
    if auto_tune_timer is not None:
        auto_tune_timer.cancel()
        auto_tune_timer = None


def show_selection():
    """Card-mode (Presets/Favorites) rotate handler: preview immediately,
    auto-tune after a short pause, revert-to-playing if left idle
    somewhere other than what's actually on air."""
    global revert_timer, auto_tune_timer
    station = current_station()
    render()
    if station is None:
        return
    print(f"Selected: {station['call']}")

    if revert_timer is not None:
        revert_timer.cancel()
        revert_timer = None
    if playing_call is not None and station["call"] != playing_call:
        revert_timer = threading.Timer(REVERT_AFTER, revert_to_playing)
        revert_timer.daemon = True
        revert_timer.start()

    cancel_auto_tune()
    if station["call"] != playing_call:
        auto_tune_timer = threading.Timer(AUTO_TUNE_DELAY, play_selected)
        auto_tune_timer.daemon = True
        auto_tune_timer.start()


def stop_playback():
    global current_proc, stream_confirmed, stream_confirmed_at, pill_ready_at, stream_failed
    if current_proc is not None:
        current_proc.terminate()
        try:
            current_proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            # A stuck/misbehaving mpg123 not responding to terminate() — force it,
            # rather than leaving a real runaway process behind (same fix as
            # ia_favorites.py's, after a confirmed live bug there).
            current_proc.kill()
            current_proc.wait()
        current_proc = None
    stream_confirmed = False
    stream_confirmed_at = None
    pill_ready_at = None
    stream_failed = False
    stop_tuning_bounce()


ERROR_RED = (196, 92, 70)
TUNE_TIMEOUT_SECONDS = 30
tune_timeout_timer = None
stream_failed = False


def cancel_tune_timeout():
    global tune_timeout_timer
    if tune_timeout_timer is not None:
        tune_timeout_timer.cancel()
        tune_timeout_timer = None


def stop_tuning_bounce():
    global bounce_timer, tuning_bounce_until, tuning_display_mhz
    if bounce_timer is not None:
        bounce_timer.cancel()
        bounce_timer = None
    tuning_bounce_until = None
    tuning_display_mhz = None


def start_tuning_bounce(target_mhz):
    """Old-radio "searching" effect: for a random 1-2s right as a new
    station is selected, the red needle jitters to a random frequency
    within a random +/-3-6% band around the real target instead of
    sitting still on it — like a hand is turning the dial (Matt
    2026-09-14). advance_bounce() re-schedules itself every BOUNCE_TICK
    until the window closes, then settles the needle back onto the real
    frequency and stops."""
    global tuning_target_mhz, tuning_range_mhz, tuning_bounce_until
    stop_tuning_bounce()
    if target_mhz is None:
        return
    tuning_target_mhz = target_mhz
    tuning_range_mhz = target_mhz * random.uniform(TUNE_BOUNCE_PCT_MIN, TUNE_BOUNCE_PCT_MAX)
    tuning_bounce_until = time.time() + random.uniform(TUNE_BOUNCE_MIN, TUNE_BOUNCE_MAX)
    advance_bounce()


def advance_bounce():
    global tuning_display_mhz, bounce_timer
    if shutting_down or tuning_bounce_until is None or time.time() >= tuning_bounce_until:
        tuning_display_mhz = None
        bounce_timer = None
        if not shutting_down and not overlay_active and mode == MODE_NOW_PLAYING:
            render()
        return
    lo = max(DIAL_MIN_MHZ, tuning_target_mhz - tuning_range_mhz)
    hi = min(DIAL_MAX_MHZ, tuning_target_mhz + tuning_range_mhz)
    tuning_display_mhz = random.uniform(lo, hi)
    if not overlay_active and mode == MODE_NOW_PLAYING:
        render()
    bounce_timer = threading.Timer(BOUNCE_TICK, advance_bounce)
    bounce_timer.daemon = True
    bounce_timer.start()


def watch_stream_start(proc):
    """mpg123 prints its format line (e.g. 'MPEG 1.0 layer III...') the
    instant it locks onto the stream's format — the signal that flips the
    display to Live. The signal orb itself waits a further random 2-4s
    after that, simulating a tuning-in pause, rather than appearing the
    instant the stream locks (Matt 2026-09-13, re-added after being lost
    when the antenna icon was removed: "I still want it to simulate a
    pause for 2-4 secs"). If the process exits at any point while it's
    still the current one without ever reaching that point, it's shown
    as 'Not available' (see mark_not_available)."""
    global stream_confirmed, stream_confirmed_at, pill_ready_at
    try:
        for line in proc.stdout:
            if "MPEG" in line:
                if current_proc is proc:
                    stream_confirmed = True
                    stream_confirmed_at = time.time()
                    pill_ready_at = stream_confirmed_at + random.uniform(PILL_DELAY_MIN, PILL_DELAY_MAX)
                    cancel_tune_timeout()
                    if not overlay_active:
                        render()
                    # A dedicated render once the delay elapses, so the
                    # Live pill's appearance timing is crisp rather than
                    # waiting on the next incidental redraw.
                    def _show_pill():
                        if current_proc is proc and not overlay_active:
                            render()
                    t = threading.Timer(pill_ready_at - stream_confirmed_at, _show_pill)
                    t.daemon = True
                    t.start()
                break
    except Exception:
        pass
    proc.wait()
    if current_proc is proc and not stream_confirmed:
        mark_not_available(proc)


def check_tune_timeout(proc):
    if current_proc is proc and not stream_confirmed:
        current_proc.terminate()  # unblocks watch_stream_start's proc.wait(), which reports the failure


def mark_not_available(proc):
    global stream_failed
    if current_proc is not proc:
        return  # already superseded by a newer selection — not a real failure
    cancel_tune_timeout()
    stream_failed = True
    log_event("stream_failed", call=playing_call)
    if not overlay_active:
        render()


def play_selected():
    """Plays whatever current_station() resolves to right now (re-read at
    call time, not captured earlier — matters because this can fire from a
    Timer set up half a second ago)."""
    global current_proc, playing_call, revert_timer, stream_confirmed
    global stream_failed, tune_timeout_timer
    if shutting_down:
        return  # don't spawn a new process once the app is on its way out
    with playback_lock:
        station = current_station()
        if station is None:
            return
        call, url = station["call"], station["url"]
        cancel_auto_tune()
        stop_playback()
        log_event("station_change", call=call, previous=playing_call)
        stream_confirmed = False
        stream_failed = False
        start_tuning_bounce(parse_freq_mhz(station["freq"]))
        current_proc = subprocess.Popen(
            ["mpg123", url], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1,
        )
        threading.Thread(target=watch_stream_start, args=(current_proc,), daemon=True).start()
        cancel_tune_timeout()
        tune_timeout_timer = threading.Timer(TUNE_TIMEOUT_SECONDS, check_tune_timeout, args=(current_proc,))
        tune_timeout_timer.daemon = True
        tune_timeout_timer.start()
        playing_call = call
        save_last_station(call)
        record_tried(call)
        record_recently_played(call)
        if revert_timer is not None:
            revert_timer.cancel()
            revert_timer = None
    render()


def tune_call(call):
    """Tunes to a station by call sign — the Detail view's Listen action,
    or Play All straight from a filtered list. The parent list becomes
    whatever list is currently active (active_browse_list — All
    Stations, Starred, or a Discover filter, all the same shape), so the
    dial and Back both follow it exactly like they would from Presets
    (Matt 2026-09-13, "apply this to all list behavior"). Doesn't touch
    nav_stack itself — leave_now_playing() reconstructs the return point
    fresh from playing_list_kind/ref, and any stale frame a caller's own
    detour (e.g. entering Detail) pushed is that caller's job to discard,
    not this function's — Play All calls this directly with no such
    detour, and popping unconditionally here once cost it a breadcrumb
    segment (caught live, Matt: "By Format" missing from "Starred |
    Public")."""
    global mode, playing_list_kind, playing_list_ref
    station = STATIONS_BY_CALL.get(call)
    if not station:
        return
    cancel_auto_tune()
    global revert_timer
    if revert_timer is not None:
        revert_timer.cancel()
        revert_timer = None
    global playing_breadcrumb
    segments = []
    for m, _ in nav_stack:
        if m == MODE_DISCOVER:
            segments.append("Discover")
        elif m == MODE_STARRED_MENU:
            segments.append("Starred")
        elif m == MODE_FACET_VALUES:
            segments.append("Format" if active_facet == "format" else "Region")
        elif m == MODE_NEAR_ME_RADIUS:
            segments.append("Near Me")
        elif m == MODE_NEW_NEAR_ME_RADIUS:
            segments.append("New Near Me")
    segments.append(active_browse_list[0].title())
    playing_breadcrumb = segments
    playing_list_kind, playing_list_ref = "list", active_browse_list
    mode = MODE_NOW_PLAYING
    lineup = active_browse_list[1]
    browse_enc.steps = next((i for i, s in enumerate(lineup) if s["call"] == call), 0)
    play_selected()


def enter_starred_list():
    """Starred is now a real list view, same shape as All Stations —
    clicking a row opens Detail (Listen / Reorder / Unstar), not an
    immediate Now-Playing card (Matt 2026-09-13: "let's make list views
    for starred")."""
    push_nav()
    global mode, active_browse_list
    active_browse_list = ("STARRED", favorite_stations())
    mode = MODE_BROWSE
    # Index against current_station_list(), not active_browse_list[1] directly — the former
    # already accounts for the Play All sentinel every MODE_BROWSE list gets prepended, the
    # latter doesn't, which was leaving the highlight one row early (Matt 2026-09-16: "the
    # list item above it is selected").
    browse_enc.steps = next((i for i, s in enumerate(current_station_list()) if s.get("call") == playing_call), 0)
    render()


def enter_browse():
    push_nav()
    global mode, active_browse_list
    active_browse_list = ("ALL STATIONS", ALL_STATIONS)
    mode = MODE_BROWSE
    browse_enc.steps = next((i for i, s in enumerate(current_station_list()) if s.get("call") == playing_call), 0)
    render()


def enter_filtered_list(title, items):
    """The screen a Discover facet value (or Near Me) drills into —
    reuses MODE_BROWSE's own list/Detail wiring wholesale rather than
    inventing a parallel mode, since a filtered list is exactly the same
    UI as All Stations, just with a different title and a subset of it."""
    push_nav()
    global mode, active_browse_list
    active_browse_list = (title, items)
    mode = MODE_BROWSE
    browse_enc.steps = 0
    render()


def enter_discover():
    push_nav()
    global mode
    mode = MODE_DISCOVER
    browse_enc.steps = 0
    render()


def enter_from_discover():
    choice = DISCOVER_ITEMS[browse_enc.steps % len(DISCOVER_ITEMS)]
    if choice == "Near Me":
        enter_near_me_radius()
    elif choice == "New Near Me":
        enter_new_near_me_radius()
    elif choice == "Format":
        enter_facet_values("format", "all")
    else:  # "Region"
        enter_facet_values("region", "all")


def enter_near_me_radius():
    push_nav()
    global mode
    mode = MODE_NEAR_ME_RADIUS
    browse_enc.steps = 0
    render()


def enter_from_near_me_radius():
    # Title is just the selected value, same convention
    # enter_from_facet_values() uses below (e.g. "COLLEGE", not "Format
    # · College") — the parent facet name already shows up as its own
    # breadcrumb segment ("Discover | Near Me | ..."), so repeating it
    # here was redundant (Matt, 2026-10-24, pointing at the breadcrumb:
    # "does it need to include Near Me in the last bank?").
    radius = NEAR_ME_RADII[browse_enc.steps % len(NEAR_ME_RADII)]
    enter_filtered_list(f"{radius} MI", stations_near_me(radius))


def enter_new_near_me_radius():
    """"Stations near you that you haven't tried" — one of the simple
    heuristics Matt asked for project-wide, 2026-10-24. Same radius-
    submenu shape as Near Me itself, just filtered to stations never
    recorded in TRIED_CALLS (see record_tried(), hooked into
    play_selected())."""
    push_nav()
    global mode
    mode = MODE_NEW_NEAR_ME_RADIUS
    browse_enc.steps = 0
    render()


def enter_from_new_near_me_radius():
    # Just the radius, same convention as enter_from_near_me_radius() —
    # "New Near Me" already shows up as its own breadcrumb segment.
    radius = NEAR_ME_RADII[browse_enc.steps % len(NEAR_ME_RADII)]
    enter_filtered_list(f"{radius} MI", stations_near_me(radius, unvisited_only=True))


def enter_starred_menu():
    """Starred's own smart folders — same idea as Discover, just scoped
    to favorite_stations() instead of the full ~108-station roster (Matt
    2026-09-13: "inside of Starred ... All / Format / Region")."""
    push_nav()
    global mode
    mode = MODE_STARRED_MENU
    browse_enc.steps = 0
    render()


def enter_from_starred_menu():
    choice = STARRED_MENU_ITEMS[browse_enc.steps % len(STARRED_MENU_ITEMS)]
    if choice == "All Starred":
        enter_starred_list()
    elif choice == "Format":
        enter_facet_values("format", "starred")
    else:  # "Region"
        enter_facet_values("region", "starred")


def stations_matching_format(base, value):
    return [s for s in base if value.lower() in s.get("tags", [])]


def stations_matching_region(base, value):
    return [s for s in base if any(t in s.get("tags", []) for t in REGION_TAGS[value])]


def facet_total_count(facet, scope):
    """How many distinct stations are reachable through this facet at
    all — the union across every one of its values, not any single
    value's own count. Matt 2026-09-14: counts should aggregate up the
    whole tree so a user can see what's available at every level, not
    just at the leaves."""
    base = favorite_stations() if scope == "starred" else ALL_STATIONS
    matcher = stations_matching_format if facet == "format" else stations_matching_region
    values = TYPE_VALUES if facet == "format" else REGION_VALUES
    calls = set()
    for v in values:
        calls.update(s["call"] for s in matcher(base, v))
    return len(calls)


def enter_facet_values(facet, scope):
    push_nav()
    global mode, active_facet, facet_scope
    active_facet = facet
    facet_scope = scope
    mode = MODE_FACET_VALUES
    browse_enc.steps = 0
    render()


def enter_from_facet_values():
    values = TYPE_VALUES if active_facet == "format" else REGION_VALUES
    value = values[browse_enc.steps % len(values)]
    base = favorite_stations() if facet_scope == "starred" else ALL_STATIONS
    if active_facet == "format":
        filtered = stations_matching_format(base, value)
    else:
        filtered = stations_matching_region(base, value)
    enter_filtered_list(value.upper(), filtered)


def enter_detail(station):
    push_nav()
    global mode, detail_station
    mode = MODE_DETAIL
    detail_station = station
    browse_enc.steps = 0
    render()


def enter_reorder():
    """Turn to pick a new 1..N position for detail_station within
    Starred, click to commit (Matt 2026-09-13). Reuses browse_enc.steps
    directly as the picker value — same convention every other list in
    this app already uses — rather than a separate tracked variable."""
    push_nav()
    global mode
    mode = MODE_REORDER
    browse_enc.steps = favorite_calls.index(detail_station["call"]) if detail_station["call"] in favorite_calls else 0
    render()


def commit_reorder():
    """Moves detail_station to the picked position, then jumps straight
    to the (freshly re-ordered) Starred list at that spot — not back to
    Detail, which the reorder already superseded. Pops the two stale
    frames (Detail's own, and the pre-reorder Starred-list position)
    nav_stack would otherwise still be holding, same discard-and-
    reconstruct-fresh pattern as tune_call()."""
    n = len(favorite_calls)
    if n == 0:
        return
    new_index = browse_enc.steps % n
    reorder_favorite(detail_station["call"], new_index)
    global mode, active_browse_list
    if nav_stack:
        nav_stack.pop()
    if nav_stack:
        nav_stack.pop()
    active_browse_list = ("STARRED", favorite_stations())
    mode = MODE_BROWSE
    browse_enc.steps = new_index
    render()


def enter_presets():
    """A Now Playing destination, same as Starred — "Presets" means the
    15-station list specifically, not whatever list a Detail view's
    Listen action last tuned from. If what's playing isn't actually one
    of the 15, start playing preset #1 rather than continuing to show/
    play whatever else was on (Matt 2026-09-13: "when you go into
    presets it should also autoplay from the top of that list")."""
    push_nav()
    global mode, playing_list_kind, playing_list_ref, playing_breadcrumb
    playing_list_kind, playing_list_ref = "presets", None
    playing_breadcrumb = ["Presets"]
    mode = MODE_NOW_PLAYING
    idx = next((i for i, s in enumerate(PRESET_STATIONS) if s["call"] == playing_call), None)
    if idx is not None:
        browse_enc.steps = idx
        render()
    else:
        browse_enc.steps = 0
        play_selected()


def enter_from_treetop():
    items = treetop_items()
    choice = items[browse_enc.steps % len(items)]
    if choice == "Now Playing":
        # Reuses revert_to_now_playing() — already derives Back's real
        # destination fresh from playing_list_kind/ref/playing_call, so
        # nothing extra needed here (Matt, 2026-09-24, same idea as the
        # identical addition in ia_favorites.py).
        revert_to_now_playing()
    elif choice == "All Stations":
        enter_browse()
    elif choice == "Discover":
        enter_discover()
    elif choice == "Starred":
        enter_starred_menu()
    elif choice == "Recently Played":
        enter_filtered_list("RECENTLY PLAYED", recently_played_stations())
    else:  # "Presets"
        enter_presets()


def on_rotate():
    if mode == MODE_NOW_PLAYING:
        show_selection()
    else:
        render()


def on_browse_click():
    """The Browse encoder's click. On Now Playing it toggles favorite
    status for whatever's currently highlighted — 'the button's
    unassigned in that app currently' was true because it just duplicated
    the auto-tune that already happens a half-second later. Everywhere
    else it's the normal list-navigation select/drill-in."""
    if mode == MODE_NOW_PLAYING:
        station = current_station()
        if station is not None:
            toggle_favorite(station["call"])
            render()
    elif mode == MODE_TREETOP:
        enter_from_treetop()
    elif mode == MODE_BROWSE:
        station = current_station()
        if station is PLAY_ALL_SENTINEL:
            items = active_browse_list[1]
            if items:
                tune_call(items[0]["call"])
        elif station is not None:
            enter_detail(station)
    elif mode == MODE_STARRED_MENU:
        enter_from_starred_menu()
    elif mode == MODE_DETAIL:
        actions = current_detail_actions()
        action = actions[browse_enc.steps % len(actions)]
        if action == "listen":
            # Discard the frame enter_detail() pushed for the list this
            # came from — tune_call() reconstructs that same spot fresh
            # via leave_now_playing(), so this would otherwise sit stale
            # and get popped by mistake on the *next* Back past Now
            # Playing.
            if nav_stack:
                nav_stack.pop()
            tune_call(detail_station["call"])
        elif action == "reorder":
            enter_reorder()
        else:
            toggle_favorite(detail_station["call"])
            render()
    elif mode == MODE_REORDER:
        commit_reorder()
    elif mode == MODE_DISCOVER:
        enter_from_discover()
    elif mode == MODE_FACET_VALUES:
        enter_from_facet_values()
    elif mode == MODE_NEAR_ME_RADIUS:
        enter_from_near_me_radius()
    elif mode == MODE_NEW_NEAR_ME_RADIUS:
        enter_from_new_near_me_radius()


def leave_now_playing():
    """Back from Now Playing goes to its parent list, positioned at
    wherever the playing station currently sits within it — always
    freshly derived from playing_list_kind/ref/playing_call, never a
    stale snapshot, so it stays correct even after skipping around
    within Now Playing (Matt 2026-09-13: "with your current item
    selected"). Presets has no separate list screen of its own — Now
    Playing with that parent already *is* "browsing" Presets — so its
    "parent" is Browse-treetop itself. Every "list" kind (All Stations,
    Starred, a Discover filter) really does have a separate list screen,
    so that's what's reconstructed instead. nav_stack is left untouched
    either way, so a second Back continues the real trail above it
    (Discover, a facet-value list, ...)."""
    global mode, active_browse_list
    if playing_list_kind == "presets":
        mode = MODE_TREETOP
        browse_enc.steps = TREETOP_ITEMS.index("Presets")
    else:  # "list"
        active_browse_list = playing_list_ref
        mode = MODE_BROWSE
        # current_station_list(), not playing_list_ref[1] directly — see the same fix in
        # enter_starred_list()/enter_browse() for why (the Play All sentinel row).
        browse_enc.steps = next((i for i, s in enumerate(current_station_list()) if s.get("call") == playing_call), 0)
    render()


def on_back_short():
    """Short press of Back. From Now Playing, always leave_now_playing()
    (see there). Everywhere else, pop one level off nav_stack, Finder-
    column-view style, landing on Browse (steps=0, "Presets" highlighted)
    once it empties."""
    global mode
    cancel_auto_tune()
    global revert_timer
    if revert_timer is not None:
        revert_timer.cancel()
        revert_timer = None
    if mode == MODE_NOW_PLAYING:
        leave_now_playing()
        return
    if nav_stack:
        mode, browse_enc.steps = nav_stack.pop()
    else:
        mode = MODE_TREETOP
        browse_enc.steps = 0
    render()


_back_held_fired = False


def launch_system_selector():
    """Hand off to the on-device System Selector (Matt, 2026-10-05: "long
    press of the BACK button") via the exact same /start/<app> call the
    mirror page's own app-switch buttons already use — launcher_server.py's
    start_app() stops whatever it thinks is running (this process) through
    the same graceful SIGINT path remote_kill() used to send itself, then
    starts system_selector. No self-exit needed here; asking the launcher
    for a different app does that for free. Falls back to the old bare
    self-exit if the launcher's unreachable, so a long-press still does
    *something* sane rather than silently no-opping."""
    try:
        req = urllib.request.Request("http://localhost:8002/start/system_selector", method="POST")
        urllib.request.urlopen(req, timeout=5)
    except Exception:
        remote_kill()


def _on_back_held():
    """Long press of Back: hand the device to the System Selector (Matt
    2026-09-13: "save the long press of back for getting to the app
    launcher"; 2026-10-05: wired to an actual on-device selector instead
    of just exiting to a dead screen). A physical way to switch apps
    without needing a phone.

    Doesn't route through wake_or() — a hold/release is one physical
    gesture split across two gpiozero callbacks sharing _back_held_fired,
    and wake_or() assumes one callback = one swallowable input. Handled
    directly instead: _back_held_fired is set unconditionally (even when
    swallowed) so the matching _on_back_released knows this release
    belongs to an already-handled hold and doesn't fall through to
    on_back_short() (Matt 2026-09-19)."""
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
    if backlight_asleep or time.time() < backlight_wake_until:
        wake_backlight()
        return
    if was_held:
        return
    on_back_short()
    arm_backlight_sleep()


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
    global muted
    muted = False
    set_volume(volume + VOLUME_STEP)


def volume_down():
    global muted
    muted = False
    set_volume(volume - VOLUME_STEP)


def toggle_mute():
    """Muted shows the volume panel with an empty bar (see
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


# back_btn's pair isn't wrapped in wake_or() here — they already handle
# sleep/wake themselves, see _on_back_held's docstring for why.
browse_enc.when_rotated = lambda: wake_or(on_rotate)
browse_btn.when_pressed = lambda: wake_or(on_browse_click)
back_btn.when_held = _on_back_held
back_btn.when_released = _on_back_released
vol_enc.when_rotated_clockwise = lambda: wake_or(volume_up)
vol_enc.when_rotated_counter_clockwise = lambda: wake_or(volume_down)
vol_btn.when_pressed = lambda: wake_or(toggle_mute)
arm_backlight_sleep()


# Remote control, for the mirror viewer page — trust-the-LAN, no auth, same
# posture as the mirror's own http.server. Runs in-process (not a separate
# service) since it needs direct access to the live encoder/playback state.
CONTROL_PORT = 8001


def remote_next():
    """Card modes tune immediately, matching the physical dial. Everywhere
    else (treetop/browse/detail) just moves the highlight — note this
    can't gate on `current_station_list()` being non-empty, since treetop
    and detail aren't station lists at all (an empty check there was a
    real bug: it silently no-opped Next/Prev while in the treetop menu,
    caught live 2026-09-13)."""
    browse_enc.steps += 1
    if mode == MODE_NOW_PLAYING:
        play_selected()
    else:
        render()


def remote_prev():
    browse_enc.steps -= 1
    if mode == MODE_NOW_PLAYING:
        play_selected()
    else:
        render()


def remote_select():
    on_browse_click()


def remote_back():
    on_back_short()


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


def control_state():
    return {
        "station": playing_call,
        "mode": mode,
        "list": " | ".join(playing_breadcrumb) if mode == MODE_NOW_PLAYING else None,
        "live": stream_confirmed,
        "failed": stream_failed,
        "volume": volume,
        "muted": muted,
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


apply_volume(volume)
# Boot into Starred instead of Presets once there are enough favorites to
# make that the more useful default — same "autoplay from the top of the
# list" pattern Presets/Starred already use on manual entry (Matt
# 2026-09-13: "if a user has more than 5 favorites, then the app starts
# in that list").
if len(favorite_calls) > 5:
    playing_list_kind, playing_list_ref = "list", ("STARRED", favorite_stations())
    playing_breadcrumb = ["Starred"]
# Resume the last station tuned, if it's findable within whichever boot
# list was just chosen above (Presets, or Starred per the >5-favorites
# rule) — known limitation: a last station that was only ever reached via
# All Stations/Discover and isn't itself a preset or favorite won't be
# found here, so boot falls back to the list's first entry as before,
# same as today. Covers the common case (presets, or an established
# favorites habit) without the complexity of generalizing to every list.
if last_station_call is not None:
    boot_list = current_station_list()
    idx = next((i for i, s in enumerate(boot_list) if s.get("call") == last_station_call), None)
    if idx is not None:
        browse_enc.steps = idx
render()
start_ticker()
threading.Thread(target=prefetch_all_weather, daemon=True).start()
threading.Thread(target=prefetch_all_geo, daemon=True).start()
if HOME_LOCATION is None:
    threading.Thread(target=fetch_home_location, daemon=True).start()
start_control_server()
play_selected()  # resumes the last station if found above, else auto-plays the first on boot
print("Browse: turn to browse, press to favorite. Back: menu. Hold Back: exit to launcher. Ctrl+C to quit.")

try:
    pause()
except KeyboardInterrupt:
    pass
finally:
    shutting_down = True  # defense-in-depth for a direct Ctrl+C, not just remote_kill()
    stop_playback()
    disp.module_exit()
