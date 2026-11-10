#!/usr/bin/env python3
"""Pocket Protest — Mach 1 hardware frontend. LCD + rotary encoders drive a
core.Session (see core.py for all navigation/playback logic) and render.py
(see that file for all screen drawing) — this file only wires hardware
input/output around those two. Modeled directly on ia_favorites.py's
conventions: same LCD driver path, same wake_or() backlight wrapper, same
playback-lock/watch-thread pattern (inherited from core.py), same structured
log_event(), same remote control HTTP API shape (port 8001) so the existing
mirror_viewer.html works against this app unmodified. Deploy this file,
core.py, render.py, episodes.json, favorites.json, audio/, and artwork/
together in one directory on the Pi.

Confirmed running on real Pi hardware (LCD, encoders, audio) — per Matt,
2026-09-30, stable for over a week. It was first built by reading
ia_favorites.py's proven patterns before any hardware was on hand; core.py
was tested on a Mac and render.py's pixel output checked via mac_mirror.py's
preview, then the hardware wiring was verified live on the device.

Four listening modes at the treetop: By Date, By Show/Era, Shuffle,
Favorites (Matt, 2026-09-20). Each episode is one whole file — there's no
per-episode track list the way ia_favorites.py has per-show tracks, so
there's one fewer navigation level here than that file's Artists→Years→
Shows→Tracks. Turning Browse while Playing skips to the next/previous
episode in whatever list is actually playing through — same idea as
ia_favorites.py's turn-to-skip-tracks, just at the episode level (see
core.Session.move()/_skip_playing for the logic; an earlier version made
this a no-op, modeled too literally on ia_favorites.py's own "no
sub-tracks to skip" case for a single show — Matt caught this live,
2026-09-20). Pressing Browse while Playing toggles the current episode as
a favorite instead — the free interaction slot ia_favorites.py's own
LEVEL_TRACKS press leaves unused ("press does nothing for now").
"""
import sys
import os
import json
import time
import datetime
import threading
import http.server
import urllib.request
sys.path.append('/home/rcd_admin/LCD_Module_RPI_code/RaspberryPi/python')
from lib import LCD_2inch
from gpiozero import RotaryEncoder, Button
from signal import pause

import core
import render

_APP_DIR = os.path.dirname(os.path.abspath(__file__))

current_input_source = "system"


def log_event(event, **fields):
    entry = {
        "ts": datetime.datetime.now().isoformat(timespec="seconds"),
        "event": event,
        "source": current_input_source,
        **fields,
    }
    print(json.dumps(entry))


BACKLIGHT_ON_DUTY = 70  # bumped from 50, Matt 2026-09-20 — auto-sleep after idle frees up
                         # real battery headroom to spend on brightness while actually on
BACKLIGHT_SLEEP_SECONDS = 30
BACKLIGHT_WAKE_GRACE = 0.3
IDLE_REVERT_SECONDS = 8
CONTROL_PORT = 8001

# ---- display setup ----
disp = LCD_2inch.LCD_2inch()
disp.Init()
disp.clear()
disp.bl_DutyCycle(BACKLIGHT_ON_DUTY)
# Must exist before mirror.wrap() below — its should_push lambda reads this
# by name. Currently safe either way (nothing between here and the real
# definition further down calls show() at module level), but ia_favorites.py
# hit exactly this NameError once something did (build_venue_cache()'s
# progress bar) — moved up here preemptively rather than rely on that staying true.
backlight_asleep = False
try:
    import mirror
    disp = mirror.wrap(disp, should_push=lambda: not backlight_asleep)
except Exception as e:
    print(f"mirror.py not available ({e}) — running without the remote mirror view.")


def show(canvas):
    disp.ShowImage(canvas.rotate(90, expand=True))


display_lock = threading.Lock()
session = core.Session()


def draw_list():
    if shutting_down or overlay_active:
        return
    render.NEEDS_SCROLL_TICK = False
    with display_lock:
        show(render.draw_list(session))
    if render.NEEDS_SCROLL_TICK:
        ensure_scroll_tick_running()


def draw_now_playing():
    if shutting_down or overlay_active:
        return
    if session.playing_ep is None:
        return
    render.NEEDS_SCROLL_TICK = False
    with display_lock:
        show(render.draw_now_playing(session, scrub_mode=scrub_mode))
    if render.NEEDS_SCROLL_TICK:
        ensure_scroll_tick_running()


def render_screen():
    if session.screen == core.SCREEN_PLAYING:
        draw_now_playing()
    else:
        draw_list()


PROGRESS_TICK_INTERVAL = 1.0
progress_timer = None


def tick_progress():
    global progress_timer
    if session.screen != core.SCREEN_PLAYING or session.playing_ep is None:
        progress_timer = None
        return
    # Draws unconditionally, backlight asleep or not — matches
    # ia_favorites.py's tick_progress(), which never had this check.
    # mirror.wrap()'s should_push already gates the real SPI/LCD push by
    # itself; skipping the draw up here instead also skipped the
    # mirror.png write, which is what left the mirror stale during
    # playback while the physical screen was asleep (Matt, 2026-10-04 —
    # confirmed station_browser.py and ia_favorites.py stayed synced,
    # this app didn't, even with an episode actively playing).
    draw_now_playing()
    session.persist_current_position()  # throttled internally (RESUME_PERSIST_INTERVAL) — cheap to call every tick
    progress_timer = threading.Timer(PROGRESS_TICK_INTERVAL, tick_progress)
    progress_timer.daemon = True
    progress_timer.start()


def ensure_progress_timer_running():
    global progress_timer
    if progress_timer is None:
        progress_timer = threading.Timer(PROGRESS_TICK_INTERVAL, tick_progress)
        progress_timer.daemon = True
        progress_timer.start()


# Marquee text — the Now Playing era/title lines, the tracklist ticker, and
# a long highlighted row in the list view — all need a faster redraw cadence
# than the 1s progress tick can provide smoothly, same split ia_favorites.py
# uses (TRACK_SCROLL_INTERVAL there). render.py stays pure (no threading of
# its own): it just sets NEEDS_SCROLL_TICK whenever something was actually
# mid-scroll on the frame just drawn, and draw_list()/draw_now_playing()
# above check that flag and arm this timer. Self-terminating, same pattern
# as ensure_progress_timer_running() — once nothing's scrolling anywhere,
# this stops itself.
SCROLL_TICK_INTERVAL = 0.08
scroll_timer = None


def tick_scroll():
    global scroll_timer
    scroll_timer = None
    # No backlight_asleep check, same reasoning as tick_progress() above —
    # drawing (and therefore mirror.png) shouldn't stop just because the
    # real LCD push is being skipped by mirror.wrap()'s should_push gate.
    if session.screen == core.SCREEN_PLAYING:
        draw_now_playing()  # re-arms itself above if still needed
    else:
        draw_list()  # a scrolling highlighted list row needs the same ticking


def ensure_scroll_tick_running():
    global scroll_timer
    if scroll_timer is None:
        scroll_timer = threading.Timer(SCROLL_TICK_INTERVAL, tick_scroll)
        scroll_timer.daemon = True
        scroll_timer.start()


# ---- idle revert (browsing away from Now Playing snaps back after a pause) ----
idle_revert_timer = None


def cancel_idle_revert():
    global idle_revert_timer
    if idle_revert_timer is not None:
        idle_revert_timer.cancel()
        idle_revert_timer = None


def arm_idle_revert():
    global idle_revert_timer
    cancel_idle_revert()
    if session.playing_ep is not None and session.screen != core.SCREEN_PLAYING:
        idle_revert_timer = threading.Timer(IDLE_REVERT_SECONDS, _revert)
        idle_revert_timer.daemon = True
        idle_revert_timer.start()


def _revert():
    global idle_revert_timer
    idle_revert_timer = None
    session.return_to_playing()
    render_screen()


# ---- input handlers ----
# (rotation itself is wired directly to session.move(±1) near the bottom,
# where browse_enc's when_rotated_clockwise/counter_clockwise are set — RotaryEncoder
# only reports direction there, not through a shared on_rotate())

def on_browse_pressed():
    if session.screen == core.SCREEN_PLAYING:
        added = session.toggle_favorite_current()
        log_event("favorite_toggle", episode=session.playing_ep["title"], added=added)
        draw_now_playing()
        return
    was_list = session.screen == core.SCREEN_EPISODE_LIST
    session.select()
    if was_list and session.screen == core.SCREEN_PLAYING:
        log_event("play", episode=session.playing_ep["title"], era=session.playing_ep["era"])
        ensure_progress_timer_running()
    render_screen()
    arm_idle_revert()


def on_back_pressed():
    global scrub_mode
    if scrub_mode:
        # Back is the escape hatch out of scrub mode — one press just exits
        # it rather than also navigating a level, so it's never ambiguous
        # which one happened.
        scrub_mode = False
        log_event("scrub_mode", active=False)
        render_screen()
        return
    moved = session.back()
    render_screen()
    if moved:
        arm_idle_revert()


def toggle_pause():
    """Long-press Volume (Matt, 2026-09-23: "long press on vol as pause").
    Delegates to core.Player.toggle_pause() — mpv-only (see core.py); on a
    platform with no IPC channel it just logs and does nothing further."""
    if session.playing_ep is None:
        return
    paused = session.player.toggle_pause()
    if paused is None:
        return
    log_event("pause_change", paused=paused, episode=session.playing_ep["title"])
    render_screen()


# Shared across all 3 content apps (they live flat in the same directory
# on the Pi) — Matt, 2026-10-10: "let volume be tracked such that it's
# set point is logged when changed from the default and then have it
# remain that setting even if an app is switched or the system is
# rebooted." Mute deliberately isn't part of this: every launch still
# starts unmuted (see toggle_mute() below, which never writes here).
VOLUME_STATE_PATH = os.path.join(_APP_DIR, "volume_state.json")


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

# Volume range remap, Matt 2026-09-20/21 (third ask, landing it properly this
# time): the bottom half of the hardware's own 0-100 range is inaudible, so
# it's hidden from the user entirely rather than just floored. `volume`
# everywhere in this file (overlay, /state, logs) is a LOGICAL 0-100 value
# that only maps onto the hardware's usable upper half — logical 0 = raw 50,
# logical 100 = raw 100. Only _raw_volume_percent() converts to the real
# amixer percentage, at the last possible moment. This is why the overlay
# bar needed no separate visual fix: once it reads the logical value instead
# of the raw one, it already only ever shows the usable range.
def _raw_volume_percent(logical):
    return round(50 + logical / 2)


# Volume overlay — ported from ia_favorites.py's show_overlay(): a brief
# full-screen panel (render.draw_volume_overlay) that auto-reverts back to
# whatever screen was actually active. overlay_active gates the periodic
# redraw timers below so a progress/scroll tick firing mid-overlay doesn't
# paint over it (same reason ia_favorites.py's own timers check this flag).
OVERLAY_REVERT_SECONDS = 1.5
overlay_active = False
overlay_timer = None


def show_volume_overlay():
    global overlay_active, overlay_timer
    if shutting_down:
        return
    overlay_active = True
    with display_lock:
        show(render.draw_volume_overlay(0 if muted else volume, muted=muted))
    if overlay_timer is not None:
        overlay_timer.cancel()

    def _revert():
        global overlay_active
        overlay_active = False
        render_screen()

    overlay_timer = threading.Timer(OVERLAY_REVERT_SECONDS, _revert)
    overlay_timer.daemon = True
    overlay_timer.start()


def apply_volume(vol):
    """Push to the hardware mixer only — no overlay, no persisted-state
    write. Used once at startup to restore the last saved level without
    flashing the volume panel over the app's real root screen on launch
    (Matt, 2026-10-10: "couldn't [apps] just land at the apps root and
    not display the volume screen when they launch")."""
    import subprocess
    subprocess.run(["amixer", "sset", "Speaker", f"{_raw_volume_percent(vol)}%"], capture_output=True)


def set_volume(new_volume):
    global volume
    volume = max(0, min(100, new_volume))  # logical scale — see _raw_volume_percent()
    apply_volume(volume)
    log_event("volume_change", volume=volume)
    save_volume_state(volume)
    show_volume_overlay()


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
    """Real mute, ported from station_browser.py's LotD design/logic
    verbatim (2026-09-23, per Matt: "bring over the mute function from
    LotD... and all of its design/logic") — replaces the earlier Stop
    feature on this exact physical button/remote slot, Matt's explicit
    choice: full mute everywhere (physical press and the mirror page's
    Mute button both), no split behavior. Muted shows the volume panel
    with an empty bar; unmuted just calls set_volume() and shows the same
    restored-volume panel a normal knob turn would."""
    global muted, pre_mute_volume, volume
    muted = not muted
    if muted:
        pre_mute_volume = volume
        volume = 0
        import subprocess
        subprocess.run(["amixer", "sset", "Speaker", "0%"], capture_output=True)
        log_event("mute_change", muted=True)
        show_volume_overlay()
    else:
        log_event("mute_change", muted=False)
        set_volume(pre_mute_volume)


# ---- backlight sleep/wake — same sliding-grace-window pattern as ia_favorites.py ----
# backlight_asleep itself moved up near mirror.wrap() (see display setup above).
backlight_timer = None
backlight_wake_until = 0.0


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
    log_event("backlight_sleep", screen=session.screen)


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
    disp.bl_DutyCycle(BACKLIGHT_ON_DUTY)
    render_screen()
    arm_backlight_sleep()
    log_event("backlight_wake", screen=session.screen)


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


# ---- remote control HTTP API — same shape as ia_favorites.py's ControlHandler,
# so the existing mirror_viewer.html works against this app with no JS changes ----

def remote_next():
    session.move(1)
    render_screen()


def remote_prev():
    session.move(-1)
    render_screen()


def remote_select():
    on_browse_pressed()


def remote_back():
    on_back_pressed()


def remote_kill():
    global shutting_down
    shutting_down = True
    import signal as signal_module
    os.kill(os.getpid(), signal_module.SIGINT)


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


def control_state():
    ep = session.playing_ep
    highlighted = None
    if session.screen != core.SCREEN_PLAYING:
        items = session.active_list()
        if items:
            highlighted = render.list_label(session, items[session.cursor])
    return {
        "now_playing": ep["title"] if ep else None,
        "highlighted": highlighted,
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
        pass


def start_control_server():
    server = http.server.ThreadingHTTPServer(("0.0.0.0", CONTROL_PORT), ControlHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()


shutting_down = False

HOLD_TIME = 0.6  # same threshold station_browser.py's Back long-press uses

browse_enc = RotaryEncoder(5, 6, max_steps=0)
browse_btn = Button(12, bounce_time=0.1, hold_time=HOLD_TIME)
back_btn = Button(24, bounce_time=0.15, hold_time=HOLD_TIME)  # moved from GPIO17 to a dedicated encoder's
                                          # SW terminal, Matt 2026-09-20 — GND+SW only,
                                          # no CLK/DT wired (rotation unused for Back).
                                          # hold_time added 2026-10-05 for the
                                          # long-press-to-System-Selector gesture.
vol_enc = RotaryEncoder(13, 16, max_steps=0)
vol_btn = Button(26, bounce_time=0.15, hold_time=HOLD_TIME)

# Scrub mode (Matt, 2026-09-23: "long press on browse to scrub") — while
# active, turning Browse seeks instead of navigating/skipping. Toggled by
# holding Browse; Back also exits it (see on_back_pressed above). Lives
# here, not on core.Session, since it's purely an input-mode concept, not
# navigation state core.py's four-call frontend contract needs to know about.
SCRUB_SEEK_SECONDS = 30  # Matt, 2026-10-31: 10s/click took ~200 clicks to cross a
                          # ~33min episode end to end; 30s/click (~66 clicks) is still
                          # fine enough to land near a specific moment, just far less tedious
scrub_mode = False

# Button-press screen flash (Matt, 2026-11-09: "some visual feedback to
# show that button has been depressed? slight difference click vs long
# press... a screen flash (accessibility style)... subtle. maybe the
# hold is a double flash." Prototyped on Browse only, per Matt — "let's
# just try it in TIAPP" — not yet on Volume/Back or the other apps.
FLASH_PULSE_SECONDS = 0.07   # how long one pulse stays visible — quick, not a wait-it-out blink
FLASH_GAP_SECONDS = 0.09     # pause between the two pulses of a hold's double-flash
FLASH_ALPHA = 0.18           # subtle brightening, not a hard white blast


def _current_canvas():
    """Whatever render_screen() would currently draw, without pushing it
    — flash_screen() blends on top of the REAL on-screen content so the
    flash reads as "this screen just blinked," not as a wrong-content
    flicker."""
    if session.screen == core.SCREEN_PLAYING:
        return render.draw_now_playing(session, scrub_mode=scrub_mode)
    return render.draw_list(session)


def flash_screen(pulses=1):
    """One pulse for a click, two (with a short gap) for a hold.
    Deliberately does NOT restore the real screen itself afterward —
    every caller already redraws (render_screen() or on_browse_pressed())
    right after this returns, so reverting here first would just be a
    wasted extra frame between the flash and the real post-action
    redraw. Runs synchronously on the calling button-handler thread;
    gpiozero already serializes button callbacks one at a time, and each
    pulse is short enough this doesn't make the gesture feel laggy."""
    if shutting_down or overlay_active:
        return
    flash = render.flash_overlay(_current_canvas(), FLASH_ALPHA)
    for i in range(pulses):
        if i > 0:
            time.sleep(FLASH_GAP_SECONDS)
            if shutting_down or overlay_active:
                return
        with display_lock:
            show(flash)
        time.sleep(FLASH_PULSE_SECONDS)


def _on_rotate(delta):
    if scrub_mode and session.screen == core.SCREEN_PLAYING:
        session.player.seek(delta * SCRUB_SEEK_SECONDS)
        draw_now_playing()
        return
    session.move(delta)  # core.Session.move() itself branches on screen: list-cursor or episode-skip
    render_screen()
    arm_idle_revert()


browse_enc.when_rotated_clockwise = lambda: wake_or(lambda: _on_rotate(1))
browse_enc.when_rotated_counter_clockwise = lambda: wake_or(lambda: _on_rotate(-1))
vol_enc.when_rotated_clockwise = lambda: wake_or(volume_up)
vol_enc.when_rotated_counter_clockwise = lambda: wake_or(volume_down)

# Browse and Volume both now carry a hold gesture alongside their short
# press — same split-across-two-gpiozero-callbacks pattern as
# station_browser.py's Back button (_on_back_held/_on_back_released):
# when_held fires the long-press action once hold_time elapses, and the
# *_fired flag tells when_released whether the short-press action still
# needs to run. Doesn't route through wake_or() for the same reason Back's
# hold/release pair doesn't — a hold/release is one physical gesture, and
# wake_or() assumes one callback = one swallowable input.
_browse_held_fired = False
_vol_held_fired = False


def _on_browse_held():
    global _browse_held_fired, scrub_mode
    _browse_held_fired = True
    if backlight_asleep or time.time() < backlight_wake_until:
        wake_backlight()
        return
    if session.screen != core.SCREEN_PLAYING:
        return  # scrubbing only makes sense while something's actually playing
    flash_screen(pulses=2)
    scrub_mode = not scrub_mode
    log_event("scrub_mode", active=scrub_mode)
    render_screen()


def _on_browse_released():
    global _browse_held_fired
    was_held = _browse_held_fired
    _browse_held_fired = False
    if backlight_asleep or time.time() < backlight_wake_until:
        wake_backlight()
        return
    if not was_held:
        flash_screen(pulses=1)
        on_browse_pressed()


def _on_vol_held():
    global _vol_held_fired
    _vol_held_fired = True
    if backlight_asleep or time.time() < backlight_wake_until:
        wake_backlight()
        return
    toggle_pause()


def _on_vol_released():
    global _vol_held_fired
    was_held = _vol_held_fired
    _vol_held_fired = False
    if backlight_asleep or time.time() < backlight_wake_until:
        wake_backlight()
        return
    if not was_held:
        toggle_mute()


browse_btn.when_held = _on_browse_held
browse_btn.when_released = _on_browse_released
vol_btn.when_held = _on_vol_held
vol_btn.when_released = _on_vol_released

# Back click/hold split (2026-10-05), same shape as Browse/Volume above —
# short press backs out a level, long press hands off to the System
# Selector. Doesn't route through wake_or() for the same reason the other
# two held handlers don't.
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
    if backlight_asleep or time.time() < backlight_wake_until:
        wake_backlight()
        return
    if not was_held:
        on_back_pressed()


back_btn.when_held = _on_back_held
back_btn.when_released = _on_back_released

arm_backlight_sleep()
apply_volume(volume)
start_control_server()
# Matt, 2026-10-24: "this is a pocket protest should resume playback
# when launched" — this fires on every app start, which (same as every
# app on this device) means every System Selector switch into this app,
# not just a cold boot. Extended 2026-10-31 into a full "radio" rule
# ("resume whatever was last playing. if nothing was playing, resume
# something from the recently played list... when you choose something,
# something starts playing from that app"): resume_on_launch() only
# actually resumes if the last episode played still has a live
# mid-episode resume point (tier 1 — "was last playing"); if not (never
# played, or the last thing finished and had its resume point already
# cleared), play_most_recently_played() falls back to the top of
# Recently Played instead (tier 2), itself resuming from 0:00 if that
# episode has no live resume point of its own either. Only truly falls
# through to a blank treetop boot if there's no play history at all.
if session.resume_on_launch() or session.play_most_recently_played():
    log_event("play", episode=session.playing_ep["title"], era=session.playing_ep["era"])
    ensure_progress_timer_running()
render_screen()
print(f"Loaded {len(session.episodes)} episodes across {len(session.year_list())} years.")
print("Turn to browse, press to select. Back button (GPIO17) backs out a level. "
      "Press Browse while playing to favorite. Ctrl+C to quit.")

try:
    pause()
except KeyboardInterrupt:
    pass
finally:
    shutting_down = True
    session.shutdown()
    disp.module_exit()
