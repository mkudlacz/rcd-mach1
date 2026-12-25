# Mach 1 — `software/` Current-State Map

What's actually in this directory right now: which files make up which app, what's
deployed vs. dev-only, and what looks like leftover prototype code. This is a
**snapshot**, not a decision log — for *why* things are built the way they are, and
the platform-level design questions still open, see the root `README.md`
(`## Platform — App Selector & Future Apps` and after).

Last captured: 2026-10-05, partly updated 2026-12-24. Regenerate by re-reading the
directory rather than trusting this doc once it's been a while — nothing here is
enforced, and it will drift the same way the root README did before this existed.

## The apps

| App | On-device name | Entry point | Status |
|---|---|---|---|
| Left of the Dial | station tuner | `station_browser.py` | Live, deployed |
| Chicago Tape Guy | IA concert archive | `ia_favorites.py` | Live, deployed (renamed 2026-10-05 — "No Tape Left Behind" is the Internet Archive collection/upload effort's name, not the app's; Matt prefers naming it after Aadam Jacobs, the collection's archivist) |
| Pocket Protest | podcast archive player | `pocket_protest.py` + `core.py` + `render.py` | Live, deployed, tested on real hardware |
| Live from the Archive | Live Music Archive browser | `live_from_the_archive.py` (index built by `live_from_the_archive_index.py`) | Live, deployed |
| Wi-Fi setup | under the System Selector gear | `wifi_setup.py` | Live, deployed |
| System Selector | on-device app switcher | `system_selector.py` | Live, deployed 2026-10-05 — not a content app, see below |

All are launched through `launcher_server.py` (its `APPS` dict names
them by key), which is what `mach1-launcher-server.service` runs at boot.
Each exposes the same shape of local HTTP control API (port 8001: `/state`,
`/next`, `/prev`, `/select`, `/back`, `/volume_up`, `/volume_down`, `/mute`), so
`mirror_viewer.html` and the launcher can drive any of them without app-specific
code — `system_selector.py` included, though its `/volume_*`/`/mute` are no-ops
(it has no audio of its own) and `/state` returns a different, simpler shape
(`{"level": "selector", "highlighted": <app label>}`).

**`system_selector.py`** is the on-device app switcher (spec'd and shipped
2026-10-05, see root `README.md` → "Open Questions — Platform Layer"): long-press
Back in any of the other three hands off here instead of just exiting to a dead
screen, via the same `/start/<app>` call the mirror page's own buttons use. A
static iPod-style list, no audio/network/content logic of its own. Wi-Fi setup is
under its gear icon.

Pocket Protest was originally built by pattern-matching `ia_favorites.py`'s
conventions without an LCD/encoders on hand (its own docstring says as much, and
that note is what this file's previous pass here was based on) — but it has since
been deployed to and tested live on the real Pi (Now Playing redesign, favorites,
pause/scrub via real mpv IPC, and the chapter-aware title row all confirmed
working on actual hardware, 2026-09-21 through 2026-09-24). Its shared logic
(`core.py`) and screen rendering (`render.py`) are also still exercised via
`dev_console.py`/`mac_mirror.py` for fast Mac-side iteration before each real
deploy, same workflow as when it was first built.

### Pocket Protest's internal split

Unlike the other two (each one self-contained file), Pocket Protest is factored
into three layers, per `core.py`'s docstring:

- **`core.py`** — hardware-agnostic Session/Player/Favorites logic. Four listening
  modes: by date, by show/era, shuffle, favorites. Both frontends below drive it
  through the same four calls: `move()`, `select()`, `back()`,
  `toggle_favorite_current()`.
- **`render.py`** — pure `Session → PIL canvas` drawing, no hardware calls. One
  rendering path shared by both frontends so a Mac preview can't silently drift
  from what the real LCD shows.
- **`pocket_protest.py`** — the Pi frontend: LCD + rotary encoders wired around
  `core.py`/`render.py`.
- **`dev_console.py`** — a terminal frontend for the same `core.py`, for testing
  playback logic on a Mac with no Pi/LCD/encoders required.

Deploy `pocket_protest.py`, `core.py`, `render.py`, `episodes.json`,
`favorites.json`, plus its `audio/`/`artwork/` folders together (per
`pocket_protest.py`'s own docstring) — the other two apps don't need this split.

## Dev/preview tooling (not deployed to the Pi)

- **`mac_mirror.py`** — Mac-side preview of Pocket Protest's screens, reusing
  `render.py` directly, no Pi required. Serves the directory so
  `mirror_viewer.html` can point at `localhost` instead of the real device.
- **`dev_console.py`** — terminal-driven test harness for `core.py` (see above).
- **`stations_editor.html`** — standalone editor for the station list data.
- **`mirror_viewer.html`** — polls a device's (or `mac_mirror.py`'s) `mirror.png`
  and exposes the shared remote-control buttons against whichever app is running.

## Shared infrastructure

- **`mirror.py`** — wraps the LCD driver's `ShowImage` so every real frame also
  gets written to `mirror.png`, viewable over the LAN with no VNC/X11 needed. Used
  by all four on-device apps (the three content apps plus `system_selector.py`).
- **`launcher_server.py`** — the real app switcher: HTTP endpoints to start/stop
  whichever app, remembers the last-running app across reboots, plays
  `boot_chime.mp3` (Matt's own clip) via `mpg123` once at its own startup
  (2026-10-05). This is what `mach1-launcher-server.service` runs.

## Removed (2026-09-30)

`launcher.py`, `station_browser_launcher.py`, `ia_favorites_launcher.py` (the
earlier GPIO release/reclaim switcher and its smaller app copies, superseded by
`launcher_server.py`) and `mach1-station.service` (a direct-to-`station_browser.py`
unit that bypassed the launcher, never deployed) were deleted. They're recoverable
from git history if ever needed.

## Data files

| File | Belongs to | Shape |
|---|---|---|
| `boot_chime.mp3` | `launcher_server.py` (plays once at its own startup) | ~3.5s clip, Matt's |
| `stations.json` | Left of the Dial (curated presets) | 15 entries |
| `stations_all.json` | Left of the Dial (full catalog) | 108 entries |
| `chibar-venues.json` | Left of the Dial (venue lookups) | dict, 764 entries |
| `chicago-history.json` | Left of the Dial (venue lookups) | dict, 863 entries |
| `venue-overrides.json` | Left of the Dial (venue lookups) | dict, 23 entries |
| `ia_favorite_shows.json` | Chicago Tape Guy (curated show IDs) | 417 entries |
| `episodes.json` | Pocket Protest (`core.py`) | 65 entries |
| `chapters.json` | Pocket Protest (`core.py`) | 26 entries |
| `pocket_protest_favorites.json` | Pocket Protest | 1 entry so far |

## Deployment (`.service` files)

| Unit | Runs | Notes |
|---|---|---|
| `mach1-launcher-server.service` | `launcher_server.py` | The real app switcher; resumes the last-running app at boot via `~/last_app.json` |
| `mach1-mirror-server.service` | `python3 -m http.server 80` | Serves `mirror.png` + `mirror_viewer.html`; needs `setcap cap_net_bind_service` on `python3` to bind port 80 |

## Other

- `fonts/Inter.ttf` — shared UI font, used by all three apps' rendering code.
