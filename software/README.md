# Mach 1 — `software/` Current-State Map

What's actually in this directory right now: which files make up which app, what's
deployed vs. dev-only, and what looks like leftover prototype code. This is a
**snapshot**, not a decision log — for *why* things are built the way they are, and
the platform-level design questions still open, see the root `README.md`
(`## Platform — App Selector & Future Apps` and after).

Last captured: 2026-09-24, against commit `12df4cb`. Regenerate by re-reading the
directory rather than trusting this doc once it's been a while — nothing here is
enforced, and it will drift the same way the root README did before this existed.

## The three apps

| App | On-device name | Entry point | Status |
|---|---|---|---|
| Left of the Dial | station tuner | `station_browser.py` | Live, deployed |
| No Tape Left Behind | IA concert archive | `ia_favorites.py` | Live, deployed |
| Pocket Protest | podcast archive player | `pocket_protest.py` + `core.py` + `render.py` | Live, deployed, tested on real hardware |

All three are launched through `launcher_server.py` (its `APPS` dict names all
three by key: `station_browser`, `ia_favorites`, `pocket_protest`), which is what
`mach1-launcher-server.service` runs at boot. Each app exposes the same shape of
local HTTP control API (port 8001: `/state`, `/next`, `/prev`, `/select`, `/back`,
`/volume_up`, `/volume_down`, `/mute`), so `mirror_viewer.html` and the launcher
can drive any of them without app-specific code.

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
  by all three on-device apps.
- **`launcher_server.py`** — the real app switcher: HTTP endpoints to start/stop
  whichever of the three apps, remembers the last-running app across reboots.
  This is what `mach1-launcher-server.service` runs.

## Likely-dead code (flagging, not deleting)

Three files look like an earlier-generation prototype, superseded once
`launcher_server.py` (added 2026-09-16) replaced them, and none are referenced by
any current `.service` file or by `launcher_server.py`'s own `APPS` dict:

- `launcher.py` — an on-device hardware picker UI (last touched 2026-09-12)
- `station_browser_launcher.py` — an earlier, smaller version of `station_browser.py`'s
  logic (last touched 2026-09-13)
- `ia_favorites_launcher.py` — same pattern for `ia_favorites.py` (last touched 2026-09-12)

Worth a deliberate call rather than a silent delete — confirm they're really dead
before removing.

**Also worth a look:** `mach1-station.service` still runs `station_browser.py`
directly, bypassing `launcher_server.py` entirely. That may be an intentional
single-app fallback unit, or a leftover from before the launcher existed — not
determined here.

## Data files

| File | Belongs to | Shape |
|---|---|---|
| `stations.json` | Left of the Dial (curated presets) | 15 entries |
| `stations_all.json` | Left of the Dial (full catalog) | 108 entries |
| `chibar-venues.json` | Left of the Dial (venue lookups) | dict, 764 entries |
| `chicago-history.json` | Left of the Dial (venue lookups) | dict, 863 entries |
| `venue-overrides.json` | Left of the Dial (venue lookups) | dict, 23 entries |
| `ia_favorite_shows.json` | No Tape Left Behind (curated show IDs) | 417 entries |
| `episodes.json` | Pocket Protest (`core.py`) | 61 entries |
| `chapters.json` | Pocket Protest (`core.py`) | 26 entries |
| `pocket_protest_favorites.json` | Pocket Protest | 1 entry so far |

## Deployment (`.service` files)

| Unit | Runs | Notes |
|---|---|---|
| `mach1-launcher-server.service` | `launcher_server.py` | The real app switcher |
| `mach1-mirror-server.service` | `python3 -m http.server 80` | Serves `mirror.png` + `mirror_viewer.html`; needs `setcap cap_net_bind_service` on `python3` to bind port 80 |
| `mach1-station.service` | `station_browser.py` directly | See "worth a look" above |

## Other

- `fonts/Inter.ttf` — shared UI font, used by all three apps' rendering code.
