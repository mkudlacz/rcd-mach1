#!/usr/bin/env python3
"""Shared content/navigation/playback logic for the Pocket Protest app module.
Hardware-agnostic on purpose — pocket_protest.py (Pi/LCD frontend) and
dev_console.py (Mac terminal frontend) both drive a Session through the same
four calls: move(), select(), back(), toggle_favorite_current(). Neither
frontend touches playback, file paths, or navigation state directly.

Modeled on ia_favorites.py's state-machine and playback-locking conventions
(RCD Hardware/Mach 1/software/ia_favorites.py) — see that file for the
original reasoning behind the stop-before-start lock and the natural-end
watch thread; the same shape is reused here almost verbatim.

Four listening modes, per Matt (2026-09-20): by date across the whole
archive, by show/era, shuffle of everything, and a favorites list built by
marking episodes while they play. Era boundaries and dates come from
episodes.json (episodes_recovered.json, built and hand-corrected in the
enrichment tool) — nothing here re-derives them.
"""
import os
import sys
import json
import random
import socket
import subprocess
import threading
import time
import datetime
import urllib.request

APP_DIR = os.path.dirname(os.path.abspath(__file__))

# Default layout assumes deployment onto the Pi: this file's own directory
# also holds episodes.json, audio/, artwork/, favorites.json (copied over via
# SD card). Override via env vars for local dev so the exact same core.py
# points straight at the existing project folders with nothing copied.
EPISODES_PATH = os.environ.get("POCKET_PROTEST_EPISODES", os.path.join(APP_DIR, "episodes.json"))
AUDIO_ROOT = os.environ.get("POCKET_PROTEST_AUDIO_ROOT", os.path.join(APP_DIR, "audio"))
ARTWORK_ROOT = os.environ.get("POCKET_PROTEST_ARTWORK_ROOT", os.path.join(APP_DIR, "artwork"))
# Deliberately not "favorites.json" — that name collided with station_browser.py's
# own starred-stations file when both apps shared ~ as their working directory
# earlier this project (real incident, 2026-09-19: silently overwrote real user
# data). ia_favorites.py's equivalent file got the same treatment (ia_favorite_shows.json).
FAVORITES_PATH = os.environ.get("POCKET_PROTEST_FAVORITES", os.path.join(APP_DIR, "pocket_protest_favorites.json"))
CHAPTERS_PATH = os.environ.get("POCKET_PROTEST_CHAPTERS", os.path.join(APP_DIR, "chapters.json"))
RESUME_PATH = os.environ.get("POCKET_PROTEST_RESUME", os.path.join(APP_DIR, "pocket_protest_resume.json"))
LAST_PLAYING_PATH = os.environ.get("POCKET_PROTEST_LAST_PLAYING", os.path.join(APP_DIR, "pocket_protest_last_playing.json"))
RECENTLY_PLAYED_PATH = os.environ.get("POCKET_PROTEST_RECENTLY_PLAYED", os.path.join(APP_DIR, "pocket_protest_recently_played.json"))

ERA_ORDER = ["The 1st Part", "This is a Pocket Protest", "Emergency Podcast Networx",
             "Pimps of Podcast Vol. 1", "Pimps of Podcast Vol. 1.5"]

# Navigation, second pass, per Matt 2026-09-20: dropped the "By X" prefix
# convention (matches ia_favorites.py, which never had one). Root Browse is
# Discover / All Shows / Shuffle / Favorites — Discover nests the two
# structured drill-downs: Shows (by named podcast/era — "This is a Pocket
# Protest", "Emergency Podcast Networx", etc., the org this app was
# actually built around) and Years (-> Months -> episodes, whole
# collection). "All Shows" at root is the flat, chronological, every-
# episode-from-every-show list — what plain "Shows" meant in the first
# pass, renamed once real per-show browsing came back under Discover so
# the two "Shows"-named things wouldn't collide.
MODE_DISCOVER = "discover"
MODE_ALL_SHOWS = "all_shows"
MODE_SHUFFLE = "shuffle"
MODE_FAVORITES = "favorites"
# Matt, 2026-10-31: "recently played as a list at the root of every app...
# this is not analytics as much as it is browser history" — same root-level
# treetop entry as Discover/All Shows/Shuffle/Favorites, not tucked under
# Discover, so it gets MODES treatment (generic back()-to-treetop handling)
# rather than its own screen/mode pair.
MODE_RECENTLY_PLAYED = "recently_played"
MODES = [MODE_DISCOVER, MODE_ALL_SHOWS, MODE_SHUFFLE, MODE_FAVORITES, MODE_RECENTLY_PLAYED]
# Not in MODES — Session.treetop_modes() appends it conditionally, only
# while something's playing (Matt, 2026-09-24, same feature across all
# three apps). Not in MODE_LABELS either; render.py's now_playing_label()
# builds its row text directly from the playing episode, not a static label.
MODE_NOW_PLAYING = "now_playing"
MODE_LABELS = {
    MODE_DISCOVER: "Discover",
    MODE_ALL_SHOWS: "All Shows",
    MODE_SHUFFLE: "Shuffle",
    MODE_FAVORITES: "Favorites",
    MODE_RECENTLY_PLAYED: "Recently Played",
}

# Not top-level modes — reached only via SCREEN_DISCOVER_MENU — but still
# real values of Session.mode once entered, same as any other mode.
MODE_SHOW = "show"
MODE_YEARS = "years"

DISCOVER_SHOWS = "discover_shows"
DISCOVER_YEARS = "discover_years"
DISCOVER_ITEMS = [DISCOVER_SHOWS, DISCOVER_YEARS]
DISCOVER_LABELS = {
    DISCOVER_SHOWS: "Shows",
    DISCOVER_YEARS: "Years",
}

SCREEN_TREETOP = "treetop"
SCREEN_DISCOVER_MENU = "discover_menu"
SCREEN_SHOW_LIST = "show_list"
SCREEN_YEAR_LIST = "year_list"
SCREEN_MONTH_LIST = "month_list"
SCREEN_EPISODE_LIST = "episode_list"
SCREEN_PLAYING = "playing"

MONTH_NAMES = ["January", "February", "March", "April", "May", "June",
               "July", "August", "September", "October", "November", "December"]


def _parsed_date(ep):
    d = ep.get("date")
    if not d:
        return None
    try:
        return datetime.datetime.fromisoformat(d.replace("Z", "+00:00"))
    except Exception:
        return None


def year_of(ep):
    dt = _parsed_date(ep)
    return dt.strftime("%Y") if dt else None


def month_of(ep):
    dt = _parsed_date(ep)
    return dt.strftime("%m") if dt else None


def month_label(month_num_str):
    try:
        return MONTH_NAMES[int(month_num_str) - 1]
    except Exception:
        return month_num_str


def format_date_numeric(ep):
    """MM/DD/YYYY — was the universal list-row date; superseded 2026-09-23
    by format_date_list() below (kept here in case anything else wants the
    numeric form)."""
    dt = _parsed_date(ep)
    return dt.strftime("%m/%d/%Y") if dt else "date unknown"


def format_date_list(ep):
    """"Aug 10 2005" — the list-row date, per Matt 2026-09-23's literal
    spec "[Mon Day YYYY]" (no comma — distinct from format_date()'s "Aug
    10, 2005", still used on Now Playing)."""
    dt = _parsed_date(ep)
    return dt.strftime("%b %d %Y") if dt else "date unknown"


def load_episodes():
    with open(EPISODES_PATH) as f:
        episodes = json.load(f)
    episodes.sort(key=lambda e: e.get("order") or 9999)
    return episodes


def load_chapters():
    """Real per-song chapter marks Matt authored himself in GarageBand for
    26 of 61 episodes (2005-2009) — first-party ground truth, not derived.
    Per-chapter filter (Matt, 2026-09-24): only chapters with BOTH title
    and artist present are usable — a blank field means a degenerate/
    broken GarageBand marker, not a real song. Filtering per-chapter
    rather than dropping the whole episode keeps 26/26 episodes usable
    (313 of 351 total chapters) instead of only the 14 that are 100%
    clean. Keyed by episode id; missing/all-blank episodes get no entry."""
    try:
        with open(CHAPTERS_PATH) as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}
    by_episode = {}
    for entry in raw:
        usable = [
            c for c in entry.get("chapters", [])
            if (c.get("title") or "").strip() and (c.get("artist") or "").strip()
        ]
        if usable:
            by_episode[entry["episode_id"]] = usable
    return by_episode


CHAPTERS = load_chapters()


def current_chapter(ep, elapsed_seconds):
    """The usable chapter whose [start, end) window contains
    elapsed_seconds, or None if this episode has no usable chapter data
    (see load_chapters) or elapsed_seconds falls before the first one."""
    chapters = CHAPTERS.get(ep["id"])
    if not chapters:
        return None
    for c in chapters:
        if c["start_seconds"] <= elapsed_seconds < c["end_seconds"]:
            return c
    last = chapters[-1]
    return last if elapsed_seconds >= last["start_seconds"] else None


def audio_path(ep):
    return os.path.join(AUDIO_ROOT, ep["audio_file"])


def artwork_path(ep):
    """artwork_file in episodes.json is a path like 'artwork/<hash>.png'
    relative to the enrichment tool's project root — only the basename
    is portable to wherever ARTWORK_ROOT actually points here."""
    if not ep.get("artwork_file"):
        return None
    path = os.path.join(ARTWORK_ROOT, os.path.basename(ep["artwork_file"]))
    return path if os.path.exists(path) else None


def format_date(ep):
    d = ep.get("date")
    if not d:
        return "date unknown"
    try:
        dt = datetime.datetime.fromisoformat(d.replace("Z", "+00:00"))
        return f"{dt.strftime('%b')} {dt.day}, {dt.year}"
    except Exception:
        return d[:10]


def format_clock(seconds):
    seconds = max(0, int(seconds or 0))
    m, s = divmod(seconds, 60)
    return f"{m}:{s:02d}"


# ---- historical weather for the Now Playing ticker — ported from
# ia_favorites.py's ensure_day_weather_fresh/fetch_day_weather (Open-Meteo
# archive API, permanent on-disk cache — a past date's weather never
# changes). One difference here: city is date-dependent, per Matt
# 2026-09-20 — "temp/weather/sunset data in chicago for any shows before
# April 2006. After that the api should pull that for New York City" (a
# real biographical detail: where Matt was actually living at the time).
CITY_SWITCH_DATE = "2006-04-01"
CHICAGO = ("Chicago", 41.8781, -87.6298)
NEW_YORK = ("New York City", 40.7128, -74.0060)

DAY_WEATHER_CACHE_FILE = os.environ.get(
    "POCKET_PROTEST_WEATHER_CACHE", os.path.join(APP_DIR, "pocket_protest_day_weather_cache.json")
)
_day_weather_cache = {}
if os.path.exists(DAY_WEATHER_CACHE_FILE):
    try:
        with open(DAY_WEATHER_CACHE_FILE) as f:
            _day_weather_cache = json.load(f)
    except Exception:
        _day_weather_cache = {}

# Same WMO weather-code table station_browser.py/ia_favorites.py already
# use and have proven against real data — not re-derived.
WEATHER_CODE_TEXT = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Dense drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow",
    80: "Rain showers", 81: "Rain showers", 82: "Violent showers",
    95: "Thunderstorm",
}


def city_for_date(date_key):
    return CHICAGO if date_key < CITY_SWITCH_DATE else NEW_YORK


def ensure_day_weather_fresh(date_key):
    """Non-blocking, same pattern as ia_favorites.py's own function of this
    name — kick off a background fetch and return immediately; the ticker
    just skips the weather fragment until the cache actually has this date."""
    if date_key not in _day_weather_cache:
        threading.Thread(target=fetch_day_weather, args=(date_key,), daemon=True).start()


def fetch_day_weather(date_key):
    if date_key in _day_weather_cache:
        return _day_weather_cache[date_key]
    city, lat, lon = city_for_date(date_key)
    result = None
    try:
        url = (
            "https://archive-api.open-meteo.com/v1/archive"
            f"?latitude={lat}&longitude={lon}&start_date={date_key}&end_date={date_key}"
            "&daily=temperature_2m_max,weathercode,sunset&timezone=auto&temperature_unit=fahrenheit"
        )
        with urllib.request.urlopen(url, timeout=15) as r:
            data = json.load(r)
        hi = data["daily"]["temperature_2m_max"][0]
        if hi is not None:
            code = data["daily"]["weathercode"][0]
            condition = WEATHER_CODE_TEXT.get(code, "—")
            sunset_dt = datetime.datetime.fromisoformat(data["daily"]["sunset"][0])
            sunset_str = sunset_dt.strftime("%I:%M %p").lstrip("0")
            result = {"city": city, "temp": f"{round(hi)}°F", "condition": condition, "sunset": sunset_str}
    except Exception as e:
        print(f"Day-weather fetch failed for {date_key}: {e}")
    _day_weather_cache[date_key] = result
    try:
        with open(DAY_WEATHER_CACHE_FILE, "w") as f:
            json.dump(_day_weather_cache, f)
    except Exception as e:
        print("Warning: could not write day-weather cache:", e)
    return result


def day_weather_fragment(ep):
    """Now Playing ticker fragment: 'Chicago: 72°F, Clear sky, Sunset at
    7:19 PM' for the episode's own date, or None if not yet fetched/failed."""
    d = ep.get("date")
    if not d:
        return None
    date_key = d[:10]
    ensure_day_weather_fresh(date_key)
    w = _day_weather_cache.get(date_key)
    if not w:
        return None
    return f"{w['city']}: {w['temp']}, {w['condition']}, Sunset at {w['sunset']}"


class Favorites:
    """Persisted set of favorited episode ids — favorites.json, a plain
    JSON array. Built by the user during playback, not curated up front,
    unlike ia_favorites.py's read-only ia_favorite_shows.json."""

    def __init__(self, path):
        self.path = path
        self._ids = set()
        self._load()

    def _load(self):
        if os.path.exists(self.path):
            try:
                with open(self.path) as f:
                    self._ids = set(json.load(f))
            except Exception:
                self._ids = set()

    def _save(self):
        try:
            with open(self.path, "w") as f:
                json.dump(sorted(self._ids), f)
        except Exception as e:
            print("Warning: could not write favorites.json:", e)

    def is_favorite(self, ep_id):
        return ep_id in self._ids

    def toggle(self, ep_id):
        if ep_id in self._ids:
            self._ids.discard(ep_id)
            self._save()
            return False
        self._ids.add(ep_id)
        self._save()
        return True

    def ids(self):
        return set(self._ids)


class ResumePoints:
    """Persisted {episode_id: elapsed_seconds} — where to pick back up on
    an episode you stepped away from (Matt, 2026-10-05: "treat an episode
    of TiaPP like a set that if you leave, you will want to return to in
    that location"). No separate "did the user reset to 0:00" case —
    Matt's own simplification: the saved position is just wherever
    playback currently is, kept continuously up to date by
    Session.persist_current_position(); the only thing that clears an
    entry is the episode reaching full natural completion (or never
    having gotten far enough from either end to be worth remembering —
    see RESUME_EDGE_SECONDS at the call site). Atomic tmp+rename writes,
    same pattern as mirror.py/last_app.json — this gets written far more
    often than favorites.json, so a write landing mid-power-cut matters
    more here."""

    def __init__(self, path):
        self.path = path
        self._points = {}
        self._load()

    def _load(self):
        if os.path.exists(self.path):
            try:
                with open(self.path) as f:
                    self._points = json.load(f)
            except Exception:
                self._points = {}

    def _save(self):
        try:
            tmp = self.path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(self._points, f)
            os.replace(tmp, self.path)
        except Exception as e:
            print("Warning: could not write resume points:", e)

    def get(self, ep_id):
        # str()-normalized — a real latent bug, found 2026-10-24 building
        # resume_on_launch(): JSON object keys are always strings, so a
        # freshly-loaded self._points from disk has string keys even
        # though episode ids are ints everywhere else (self.by_id,
        # episodes.json). Within one unbroken process, a .set() and its
        # matching .get() both naturally use the same live int and never
        # noticed; it only breaks once _load() has round-tripped a key
        # through JSON — which, on this device, is every single process
        # restart (launcher_server.py fully kills and respawns the app on
        # every System Selector switch, not just a cold boot). That made
        # it invisible to the original 2026-10-05 verification unless
        # that test happened to restart the process between set and get,
        # and it would have silently broken resume_on_launch() outright
        # (confirmed live: resume_points.json held {"27": 34} correctly,
        # but get(27) against that string-keyed dict returned None).
        return self._points.get(str(ep_id))

    def set(self, ep_id, elapsed_seconds):
        self._points[str(ep_id)] = round(elapsed_seconds)
        self._save()

    def clear(self, ep_id):
        if str(ep_id) in self._points:
            del self._points[str(ep_id)]
            self._save()


class Player:
    """One subprocess at a time. Same stop-before-start lock and natural-
    end watch-thread pattern as ia_favorites.py's play_track/watch_track/
    playback_lock — see that file's comments for the race it closes (a
    manual skip and a track's own natural end firing at nearly the same
    moment could otherwise both spawn a player process).

    Pause and seek added 2026-09-23 (Matt: long-press volume = pause,
    long-press browse = scrub) via mpv's JSON IPC socket
    (--input-ipc-server) — mpv-only; afplay has no such control channel, so
    on a Mac these are no-ops rather than a crash (print a note instead).
    elapsed() is still wall-clock-derived, not asked of the player process
    (original design intent preserved), but now nets out accumulated paused
    time and applies seek offsets directly to _start_time, since mpv itself
    is never consulted for position — same "why ask the process when we can
    just track it" reasoning as before, extended to cover pause/seek."""

    PLAYER_CMD = os.environ.get(
        "POCKET_PROTEST_PLAYER",
        "afplay" if sys.platform == "darwin" else "mpv",
    )

    def __init__(self, on_natural_end):
        self._proc = None
        self._lock = threading.Lock()
        self._start_time = None
        self._duration = None
        self._on_natural_end = on_natural_end
        self._shutting_down = False
        self._ipc_path = None
        self._paused = False
        self._pause_started_at = None
        self._accumulated_pause = 0.0

    def _spawn(self, path):
        if self.PLAYER_CMD == "afplay":
            self._ipc_path = None
            return subprocess.Popen(["afplay", path])
        self._ipc_path = f"/tmp/pocket_protest_mpv_{os.getpid()}_{int(time.time() * 1000)}.sock"
        try:
            os.unlink(self._ipc_path)
        except OSError:
            pass
        return subprocess.Popen(
            ["mpv", "--no-video", "--really-quiet", f"--input-ipc-server={self._ipc_path}", path]
        )

    def _send_ipc(self, command):
        """Fire-and-forget JSON IPC command to mpv — never raises; pause/
        seek staying silent on failure is better than crashing playback
        over a control-channel hiccup."""
        if not self._ipc_path:
            return
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(1)
                s.connect(self._ipc_path)
                s.sendall((json.dumps({"command": command}) + "\n").encode())
        except Exception as e:
            print(f"mpv IPC command failed: {e}")

    def play(self, ep, resume_at=None):
        """resume_at (seconds), when given, both backdates _start_time so
        elapsed() reports the resumed position immediately — same
        never-ask-the-process convention seek() uses — and sends mpv an
        absolute seek once its IPC socket is up. afplay (Mac dev
        fallback) has no IPC channel, so resume_at is silently a no-op
        there, same as pause/seek already are."""
        with self._lock:
            self._stop_locked()
            self._duration = ep.get("duration_seconds")
            self._start_time = time.time() - (resume_at or 0)
            self._paused = False
            self._pause_started_at = None
            self._accumulated_pause = 0.0
            self._proc = self._spawn(audio_path(ep))
            proc = self._proc
            if resume_at:
                # mpv's IPC socket isn't necessarily listening the instant
                # the process spawns. A real bug, not just a theoretical
                # one: a fixed 0.2s sleep here (this function's first
                # version) looked fine on screen — elapsed() is backdated
                # via _start_time regardless, so the displayed time was
                # always right — but if mpv's socket genuinely wasn't up
                # yet at 0.2s on a loaded Pi, the seek silently no-ops
                # (_send_ipc's own fire-and-forget tolerance) and the
                # episode keeps playing from 0:00 with the screen showing
                # the resumed time anyway.
                #
                # Fixed 2026-10-31 (Matt, reproduced live via a real
                # Recently Played selection: screen showed "29:33"
                # remaining — a resumed position — while mpv's own IPC
                # time-pos was genuinely 0.0): checking os.path.exists(
                # ipc_path) once before a single connect attempt has a
                # real TOCTOU gap — the socket FILE can exist slightly
                # before mpv's bind()/listen() is actually ready to
                # accept a connection, so the existence check passes but
                # the immediately-following connect still raises ENOENT
                # (confirmed live: "mpv IPC command failed: [Errno 2] No
                # such file or directory", twice, matching two real
                # failed resumes). Retrying the actual connect+send
                # itself in a loop — not just a pre-check — closes that
                # gap: each iteration either succeeds outright or fails
                # and retries, with no separate "looks ready" step that
                # can go stale between checking and using it.
                # A second, independent race lives one level deeper than the
                # connection itself, found the same day debugging the first:
                # mpv's IPC socket accepts a connection before mpv's own
                # demuxer has necessarily finished enough of this file to
                # honor a seek — a connected socket doesn't mean the command
                # will succeed. mpv also freely interleaves unsolicited
                # event lines (e.g. {"event":"start-file",...}, no
                # "request_id" key at all) with actual command replies on
                # the same connection, so a single recv() can easily catch
                # an event instead of the reply — confirmed live: one
                # attempt's "reply" was literally a start-file event, not a
                # response to the seek at all, and a separate attempt did
                # get a real reply but it was {"error":"error running
                # command"} — a genuine failure, not a misread. A fixed
                # request_id (not mpv's default 0, which ordinary events
                # don't carry but could collide with unrelated traffic)
                # lets this code tell "that's my reply" apart from
                # everything else arriving on the socket, and a failed
                # reply now retries the whole attempt instead of being
                # mistaken for success just because the bytes went out
                # without a socket-level exception.
                ipc_path = self._ipc_path

                def _read_ipc_reply(s, want_request_id, deadline):
                    buf = b""
                    while time.time() < deadline:
                        try:
                            s.settimeout(max(0.05, deadline - time.time()))
                            chunk = s.recv(4096)
                        except Exception:
                            return None
                        if not chunk:
                            return None
                        buf += chunk
                        while b"\n" in buf:
                            line, buf = buf.split(b"\n", 1)
                            if not line.strip():
                                continue
                            try:
                                msg = json.loads(line)
                            except Exception:
                                continue
                            if msg.get("request_id") == want_request_id:
                                return msg
                    return None

                def _delayed_seek(proc=proc, resume_at=resume_at, ipc_path=ipc_path):
                    deadline = time.time() + 3.0
                    while time.time() < deadline:
                        if self._proc is not proc:
                            return  # superseded by a newer play() — this seek no longer applies
                        try:
                            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                                s.settimeout(1)
                                s.connect(ipc_path)
                                cmd = {"command": ["seek", resume_at, "absolute"], "request_id": 1}
                                s.sendall((json.dumps(cmd) + "\n").encode())
                                reply = _read_ipc_reply(s, want_request_id=1, deadline=min(deadline, time.time() + 1.0))
                                if reply is not None and reply.get("error") == "success":
                                    return  # confirmed — mpv actually accepted the seek
                        except Exception:
                            pass
                        time.sleep(0.1)
                    print(f"mpv resume seek never confirmed success within deadline (ipc_path={ipc_path})")
                threading.Thread(target=_delayed_seek, daemon=True).start()
        threading.Thread(target=self._watch, args=(proc, ep["id"]), daemon=True).start()

    def _watch(self, proc, ep_id):
        proc.wait()
        if self._shutting_down:
            return
        with self._lock:
            if self._proc is not proc:
                return  # superseded by a manual skip/stop — not this watcher's call anymore
        self._on_natural_end(ep_id)

    def _stop_locked(self):
        if self._proc is not None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                self._proc.wait()
            self._proc = None
        self._start_time = None
        self._duration = None
        self._ipc_path = None
        self._paused = False
        self._pause_started_at = None
        self._accumulated_pause = 0.0

    def stop(self):
        with self._lock:
            self._stop_locked()

    def is_playing(self):
        return self._proc is not None

    def is_paused(self):
        return self._paused

    def toggle_pause(self):
        """Returns the new paused state, or None if there's nothing to
        pause (no track loaded, or on a platform with no IPC channel)."""
        with self._lock:
            if self._proc is None or self._ipc_path is None:
                if self._proc is not None and self._ipc_path is None:
                    print("Pause not available — no IPC channel for this player (afplay).")
                return None
            self._paused = not self._paused
            if self._paused:
                self._pause_started_at = time.time()
            else:
                self._accumulated_pause += time.time() - self._pause_started_at
                self._pause_started_at = None
            self._send_ipc(["set_property", "pause", self._paused])
            return self._paused

    def seek(self, delta_seconds):
        """Relative seek, clamped to [0, duration]. Adjusts _start_time
        directly rather than asking mpv for the new position (same
        never-ask-the-process convention elapsed() already follows)."""
        with self._lock:
            if self._proc is None or self._ipc_path is None or not self._duration:
                return
            current = self.elapsed()
            new_elapsed = max(0.0, min(self._duration, current + delta_seconds))
            applied = new_elapsed - current
            self._start_time -= applied
            self._send_ipc(["seek", applied, "relative"])

    def elapsed(self):
        if self._start_time is None:
            return 0
        if self._paused:
            return self._pause_started_at - self._start_time - self._accumulated_pause
        return time.time() - self._start_time - self._accumulated_pause

    def progress_fraction(self):
        if not self._duration:
            return 0.0
        return max(0.0, min(1.0, self.elapsed() / self._duration))

    def shutdown(self):
        self._shutting_down = True
        self.stop()


class Session:
    """Top-level navigation + playback state, shared by whichever frontend
    is driving it. Four calls are the entire input surface a frontend
    needs: move(delta), select(), back(), toggle_favorite_current(). A
    frontend reads .screen to know what to draw and .cursor/.active_list()
    for list contents — it never sets navigation state directly."""

    def __init__(self):
        self.episodes = load_episodes()
        self.by_id = {e["id"]: e for e in self.episodes}
        self.favorites = Favorites(FAVORITES_PATH)
        self.resume_points = ResumePoints(RESUME_PATH)
        self._last_persist_at = 0.0
        self._last_playing_episode_id = self._load_last_playing()
        self._recently_played = self._load_recently_played()  # {str(episode_id): last-played unix ts}
        self.player = Player(on_natural_end=self._on_natural_end)

        self.screen = SCREEN_TREETOP
        self.mode = None
        self.selected_show = None
        self.selected_year = None
        self.selected_month = None
        self.list_items = []
        self.cursor = 0

        self.playing_ep = None     # episode dict currently loaded in Player, or None
        self.playing_list = None   # snapshot of the list actually playing through —
                                    # independent of list_items, so browsing away and back
                                    # (or favoriting mid-playback) can't change what auto-advances

    # ---- what's on screen ----
    def treetop_modes(self):
        if self.playing_ep is not None:
            return MODES + [MODE_NOW_PLAYING]
        return MODES

    def active_list(self):
        if self.screen == SCREEN_TREETOP:
            return self.treetop_modes()
        if self.screen == SCREEN_DISCOVER_MENU:
            return DISCOVER_ITEMS
        if self.screen == SCREEN_SHOW_LIST:
            return self.era_names()
        if self.screen == SCREEN_YEAR_LIST:
            return self.year_list()
        if self.screen == SCREEN_MONTH_LIST:
            return self.month_list(self.selected_year)
        if self.screen == SCREEN_EPISODE_LIST:
            return self.list_items
        return []

    def era_names(self):
        present = {e["era"] for e in self.episodes}
        return [e for e in ERA_ORDER if e in present]

    def year_list(self):
        return sorted({y for e in self.episodes if (y := year_of(e))})

    def month_list(self, year):
        return sorted({m for e in self.episodes if year_of(e) == year and (m := month_of(e))})

    # ---- input ----
    def move(self, delta):
        """List screens: move the cursor. Playing screen: skip to the
        next/previous episode in the list actually playing through — the
        equivalent of ia_favorites.py's turn-to-skip-tracks, just at the
        episode level since there's no sub-track tier here. (Fixed
        2026-09-20: an earlier version made Playing a no-op for rotation,
        modeled too literally on ia_favorites.py's own "no sub-tracks to
        skip" case — Matt confirmed j/k should skip episodes during
        playback, same as a normal next/prev-track gesture.)"""
        if self.screen == SCREEN_PLAYING:
            self._skip_playing(delta)
            return
        items = self.active_list()
        if not items:
            return
        self.cursor = (self.cursor + delta) % len(items)

    def _skip_playing(self, delta):
        if self.playing_list is None or self.playing_ep is None:
            return
        ids = [e["id"] for e in self.playing_list]
        try:
            idx = ids.index(self.playing_ep["id"])
        except ValueError:
            return
        # CD-player "previous" convention (Matt, 2026-11-01: "a dial turn
        # backwards on a podcast during playback at a later point in the
        # show to restart the show. like a cd player. i don't think
        # scrubbing should be the solution in that situation") — a
        # backward turn once you're meaningfully into an episode restarts
        # THIS episode from 0:00 rather than jumping to the previous one;
        # only a backward turn within the first RESUME_EDGE_SECONDS
        # actually goes to the previous episode. Reuses that same
        # threshold rather than inventing a new one — it already means
        # "not meaningfully into this yet," the same judgment call this
        # needs. Forward skip is untouched; CD players don't have a
        # "restart" behavior for next, only previous.
        if delta < 0 and self.player.elapsed() > self.RESUME_EDGE_SECONDS:
            self.player.play(self.playing_ep, resume_at=None)
            self._record_recently_played(self.playing_ep["id"])
            return
        self.persist_current_position(force=True)
        next_ep = self.playing_list[(idx + delta) % len(self.playing_list)]
        self.playing_ep = next_ep
        self._record_recently_played(next_ep["id"])
        self.player.play(next_ep, resume_at=self.resume_points.get(next_ep["id"]))

    def select(self):
        if self.screen == SCREEN_TREETOP:
            item = self.treetop_modes()[self.cursor]
            if item == MODE_NOW_PLAYING:
                # return_to_playing() already exists for exactly this —
                # was built for a frontend's own idle-revert timer, reused
                # verbatim here (Matt, 2026-09-24, same idea as the
                # identical addition in the other two apps).
                self.return_to_playing()
            elif item == MODE_DISCOVER:
                self.cursor = 0
                self.screen = SCREEN_DISCOVER_MENU
            else:
                self._enter_mode(item)
        elif self.screen == SCREEN_DISCOVER_MENU:
            item = DISCOVER_ITEMS[self.cursor]
            if item == DISCOVER_SHOWS:
                self.mode = MODE_SHOW
                self.selected_show = None
                self.cursor = 0
                self.screen = SCREEN_SHOW_LIST
            elif item == DISCOVER_YEARS:
                self._enter_mode(MODE_YEARS)
        elif self.screen == SCREEN_SHOW_LIST:
            self._enter_show(self.era_names()[self.cursor])
        elif self.screen == SCREEN_YEAR_LIST:
            self._enter_year(self.year_list()[self.cursor])
        elif self.screen == SCREEN_MONTH_LIST:
            self._enter_month(self.month_list(self.selected_year)[self.cursor])
        elif self.screen == SCREEN_EPISODE_LIST:
            self._play_current()
        elif self.screen == SCREEN_PLAYING:
            pass  # no action on select while already playing — favoriting is its own gesture

    def back(self):
        """True if it moved back a level, False if there was nowhere to go
        (frontend can use that to decide e.g. a long-press-back = quit)."""
        if self.screen == SCREEN_PLAYING:
            # Return to browsing without stopping playback — mirrors
            # ia_favorites.py's on_back_pressed from LEVEL_TRACKS, which
            # backs the screen out a level but leaves the track playing.
            self.screen = SCREEN_EPISODE_LIST if self.list_items else SCREEN_TREETOP
            return True
        if self.screen == SCREEN_EPISODE_LIST:
            if self.mode == MODE_YEARS:
                self.screen = SCREEN_MONTH_LIST
                months = self.month_list(self.selected_year)
                self.cursor = months.index(self.selected_month) if self.selected_month in months else 0
            elif self.mode == MODE_SHOW:
                self.screen = SCREEN_SHOW_LIST
                eras = self.era_names()
                self.cursor = eras.index(self.selected_show) if self.selected_show in eras else 0
            else:
                self.screen = SCREEN_TREETOP
                self.cursor = MODES.index(self.mode) if self.mode in MODES else 0
            self.list_items = []
            return True
        if self.screen == SCREEN_MONTH_LIST:
            self.screen = SCREEN_YEAR_LIST
            years = self.year_list()
            self.cursor = years.index(self.selected_year) if self.selected_year in years else 0
            self.selected_month = None
            return True
        if self.screen == SCREEN_YEAR_LIST:
            self.screen = SCREEN_DISCOVER_MENU
            self.cursor = DISCOVER_ITEMS.index(DISCOVER_YEARS)
            self.selected_year = None
            return True
        if self.screen == SCREEN_SHOW_LIST:
            self.screen = SCREEN_DISCOVER_MENU
            self.cursor = DISCOVER_ITEMS.index(DISCOVER_SHOWS)
            self.selected_show = None
            return True
        if self.screen == SCREEN_DISCOVER_MENU:
            self.screen = SCREEN_TREETOP
            self.cursor = MODES.index(MODE_DISCOVER)
            return True
        return False

    def return_to_playing(self):
        """For a frontend's own idle-revert timer, same idea as
        ia_favorites.py's revert_to_now_playing — jump straight back to
        the Now Playing screen after some idle browsing."""
        if self.playing_ep is not None:
            self.screen = SCREEN_PLAYING

    def toggle_favorite_current(self):
        if self.playing_ep is None:
            return None
        return self.favorites.toggle(self.playing_ep["id"])

    RESUME_EDGE_SECONDS = 15  # too close to either end to be worth remembering
    RESUME_PERSIST_INTERVAL = 10  # throttle for the periodic (tick-driven) write only

    def persist_current_position(self, force=False):
        """Save (or clear) the currently-playing episode's resume point.
        Called with force=True at every point playback is about to move
        on from this episode (manual skip, auto-advance, explicit stop,
        app shutdown) so the final position is never lost to a throttle
        window; called with force=False from the frontend's own
        once-a-tick progress redraw so a crash or power cut doesn't lose
        more than ~RESUME_PERSIST_INTERVAL seconds of progress either."""
        if self.playing_ep is None:
            return
        now = time.time()
        if not force and now - self._last_persist_at < self.RESUME_PERSIST_INTERVAL:
            return
        self._last_persist_at = now
        self._save_last_playing(self.playing_ep["id"])
        elapsed = self.player.elapsed()
        duration = self.playing_ep.get("duration_seconds")
        if elapsed < self.RESUME_EDGE_SECONDS or (duration and duration - elapsed < self.RESUME_EDGE_SECONDS):
            self.resume_points.clear(self.playing_ep["id"])
            return
        self.resume_points.set(self.playing_ep["id"], elapsed)

    def _load_last_playing(self):
        try:
            with open(LAST_PLAYING_PATH) as f:
                return json.load(f).get("episode_id")
        except Exception:
            return None

    def _save_last_playing(self, episode_id):
        if episode_id == self._last_playing_episode_id:
            return  # already on disk — persist_current_position() calls this every tick
        self._last_playing_episode_id = episode_id
        try:
            tmp = LAST_PLAYING_PATH + ".tmp"
            with open(tmp, "w") as f:
                json.dump({"episode_id": episode_id}, f)
            os.replace(tmp, LAST_PLAYING_PATH)
        except Exception as e:
            print("Warning: could not write last-playing episode:", e)

    def _load_recently_played(self):
        try:
            with open(RECENTLY_PLAYED_PATH) as f:
                return json.load(f)
        except Exception:
            return {}

    def _save_recently_played(self):
        try:
            tmp = RECENTLY_PLAYED_PATH + ".tmp"
            with open(tmp, "w") as f:
                json.dump(self._recently_played, f)
            os.replace(tmp, RECENTLY_PLAYED_PATH)
        except Exception as e:
            print("Warning: could not write recently-played:", e)

    def _record_recently_played(self, episode_id):
        """"Recently played" as browser history, not analytics (Matt,
        2026-10-31: "this is not analytics as much as it is browser
        history") — one timestamp per episode, overwritten on every play,
        not a log of every individual play event. Called at every real
        point playback actually starts on a (possibly already-seen)
        episode: a deliberate pick (_play_current), a manual skip
        (_skip_playing), and a natural auto-advance (_on_natural_end) —
        all three already call self.player.play() directly, same
        repeated-call-site pattern persist_current_position(force=True)
        already uses across this file rather than a single centralized
        wrapper."""
        self._recently_played[str(episode_id)] = time.time()
        self._save_recently_played()

    def recently_played_episodes(self):
        """Most-recently-played first; each episode id appears at most
        once, positioned by its LAST play — not a count, not first-played
        (Matt: "if something was played multiple times, make it unique
        and place it in the list based on last played")."""
        ids = sorted(self._recently_played, key=self._recently_played.get, reverse=True)
        return [self.by_id[int(i)] for i in ids if int(i) in self.by_id]

    def resume_on_launch(self):
        """Matt, 2026-10-24: "this is a pocket protest should resume
        playback when launched" — auto-starts playback on app startup
        (which, same as every app on this device, happens on every
        System Selector switch, not just a cold boot — launcher_server.py
        fully stops and respawns the process each time) if the last
        episode played still has a saved mid-episode resume point.
        Returns False (and leaves self.screen at its SCREEN_TREETOP
        default) if there's nothing genuinely mid-playback to resume —
        covers both "nothing's ever been played" and "the last episode
        finished naturally," since persist_current_position() already
        clears a resume point once playback is within RESUME_EDGE_SECONDS
        of either end. Deliberately doesn't try to reconstruct which
        year/month/show list the episode was originally reached through —
        list_items stays [] so Back from here goes straight to the
        treetop, same as it would from any other fresh boot."""
        ep_id = self._last_playing_episode_id
        if ep_id is None or ep_id not in self.by_id:
            return False
        resume_at = self.resume_points.get(ep_id)
        if resume_at is None:
            return False
        ep = self.by_id[ep_id]
        self.playing_ep = ep
        self.playing_list = [ep]
        self.screen = SCREEN_PLAYING
        self.player.play(ep, resume_at=resume_at)
        return True

    def play_most_recently_played(self):
        """Tier 2 of the "radio" auto-launch (Matt, 2026-10-31: "resume
        whatever was last playing. if nothing was playing, resume
        something from the recently played list... when you choose
        something, something starts playing from that app"). Only
        reached if resume_on_launch() found nothing genuinely mid-play
        (nothing's ever been played, or the last thing played already
        finished and had its resume point cleared). Falls back to the
        top of Recently Played, started the normal way _play_current()
        always starts anything — which itself resumes from
        resume_points if THIS episode happens to still have its own
        saved position, or begins at 0:00 if not. list_items/mode are
        set to the full Recently Played list, not just this one
        episode, so Back from here lands on that list rather than a
        dead-end single-item screen."""
        recent = self.recently_played_episodes()
        if not recent:
            return False
        self.mode = MODE_RECENTLY_PLAYED
        self.list_items = recent
        self.cursor = 0
        self._play_current()
        return True

    def resume_fraction(self, ep_id):
        """0-1 progress for the visual cue on a list row, or None if there
        is no saved resume point for this episode. Isolated on purpose —
        Matt, 2026-10-05: "use a visual cue but be prepared to pull it" —
        a frontend can stop calling this without touching the persistence
        logic above at all."""
        point = self.resume_points.get(ep_id)
        if point is None:
            return None
        ep = self.by_id.get(ep_id)
        duration = ep.get("duration_seconds") if ep else None
        if not duration:
            return None
        return max(0.0, min(1.0, point / duration))

    def stop_playing(self):
        self.persist_current_position(force=True)
        self.player.stop()
        self.playing_ep = None
        self.playing_list = None

    def shutdown(self):
        self.persist_current_position(force=True)
        self.player.shutdown()

    # ---- internal ----
    def _enter_mode(self, mode):
        previous_mode = self.mode
        self.mode = mode
        self.cursor = 0
        if mode == MODE_ALL_SHOWS:
            # self.episodes is sorted by `order` (era-then-date, from
            # build_episodes.py) — All Shows is explicitly chronological
            # across the whole collection, so re-sort by date here.
            self.list_items = sorted(self.episodes, key=lambda e: e.get("date") or "")
            self.screen = SCREEN_EPISODE_LIST
        elif mode == MODE_SHUFFLE:
            if previous_mode == MODE_SHUFFLE and self.playing_ep is not None:
                # A shuffle is already actively playing (possibly in the
                # background, several backs deep) — re-selecting Shuffle
                # should land on that existing queue like any other already-
                # populated list, not silently generate a new shuffle and
                # interrupt what's playing. Only a *fresh* Shuffle entry (no
                # shuffle currently going) gets a new queue + autoplay below.
                # Matt, 2026-09-21, caught live: "if i'm listening on
                # shuffle, back out... click Shuffle and I start a new list."
                self.list_items = list(self.playing_list)  # the actual queue, not
                                                             # whatever list_items last
                                                             # held (could be stale from
                                                             # browsing elsewhere meanwhile)
                self.screen = SCREEN_EPISODE_LIST
                return
            # Autoplay straight into the shuffled queue rather than parking
            # on its list first (Matt, 2026-09-20: "clicking shuffle should
            # just autoplay a queue... presented as a list") — every other
            # mode still stops at its list for a deliberate pick; Shuffle's
            # whole point is "just start playing something."
            self.list_items = list(self.episodes)
            random.shuffle(self.list_items)
            self.cursor = 0
            self._play_current()
            return
        elif mode == MODE_FAVORITES:
            fav_ids = self.favorites.ids()
            self.list_items = [e for e in self.episodes if e["id"] in fav_ids]
            self.screen = SCREEN_EPISODE_LIST
        elif mode == MODE_RECENTLY_PLAYED:
            self.list_items = self.recently_played_episodes()
            self.screen = SCREEN_EPISODE_LIST
        elif mode == MODE_YEARS:
            self.selected_year = None
            self.selected_month = None
            self.list_items = []
            self.screen = SCREEN_YEAR_LIST

    def _enter_show(self, era):
        self.selected_show = era
        self.cursor = 0
        self.list_items = sorted([e for e in self.episodes if e["era"] == era], key=lambda e: e.get("date") or "")
        self.screen = SCREEN_EPISODE_LIST

    def _enter_year(self, year):
        self.selected_year = year
        self.cursor = 0
        self.list_items = []
        self.screen = SCREEN_MONTH_LIST

    def _enter_month(self, month):
        self.selected_month = month
        self.cursor = 0
        self.list_items = sorted(
            [e for e in self.episodes if year_of(e) == self.selected_year and month_of(e) == month],
            key=lambda e: e.get("date") or "",
        )
        self.screen = SCREEN_EPISODE_LIST

    def _play_current(self):
        if not self.list_items:
            return
        self.persist_current_position(force=True)
        ep = self.list_items[self.cursor]
        self.playing_ep = ep
        self.playing_list = list(self.list_items)
        self.screen = SCREEN_PLAYING
        self._record_recently_played(ep["id"])
        self.player.play(ep, resume_at=self.resume_points.get(ep["id"]))

    def _on_natural_end(self, ep_id):
        """Auto-advance through whatever list was actually playing —
        mirrors ia_favorites.py's watch_track auto-advance through a
        show's tracks, applied here across a whole listening mode
        ('like a long radio station list', Matt 2026-09-20) rather than
        one show's internal tracklist."""
        # self.playing_ep is still the episode that just finished — this
        # clears its resume point via persist_current_position()'s own
        # near-the-end heuristic (elapsed is ~duration here), same as any
        # other transition away from it, just always landing in the
        # "close enough to done" branch rather than the "save it" one.
        self.persist_current_position(force=True)
        if self.playing_list is None:
            return
        try:
            idx = next(i for i, e in enumerate(self.playing_list) if e["id"] == ep_id)
        except StopIteration:
            return
        if idx + 1 >= len(self.playing_list):
            self.playing_ep = None
            self.playing_list = None
            return
        next_ep = self.playing_list[idx + 1]
        self.playing_ep = next_ep
        self._record_recently_played(next_ep["id"])
        self.player.play(next_ep, resume_at=self.resume_points.get(next_ep["id"]))
