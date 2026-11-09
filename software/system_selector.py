#!/usr/bin/env python3
"""Mach 1 System Selector — the on-device app switcher.

Long-pressing Back in any of the three content apps now hands off here
instead of just self-exiting to a dead screen (Matt, 2026-10-05: "long
press of the BACK button"). A small iPod-style list of the three apps;
selecting one POSTs to launcher_server.py's own /start/<app> endpoint
(port 8002) — the exact same mechanism the mirror page's own app-switch
buttons already use, just triggered locally instead of over the LAN.
start_app() there stops whatever's currently "running" (this process)
through the same graceful SIGINT path Ctrl+C/the mirror's Stop button
use, then starts the chosen app — so this file never needs to exit
itself; asking the launcher to start something else does that for free.

No content, network, or audio logic of its own — this is purely a menu.
v1 scope, deliberately: no volume control on this screen (every app you
land in has its own).

List style restored 2026-10-05 after a brief tile-grid detour (see git
history commits d65c919/ed2b1d1 for that version — Matt: "i don't like
the Tiles at the moment... save that code and then return to the prior
list") — same list idiom every other screen already uses, titled
"LISTEN" instead of a generic "SELECT APP" — same all-caps, bold-weight
title convention every other menu screen's "BROWSE"/"DISCOVER" uses."""
import os
import sys
sys.path.append('/home/rcd_admin/LCD_Module_RPI_code/RaspberryPi/python')
from lib import LCD_2inch
from PIL import Image, ImageDraw, ImageFont
from gpiozero import RotaryEncoder, Button
from signal import pause
import signal
import threading
import datetime
import time
import json
import math
import http.server
import urllib.request

SOFTWARE_DIR = os.path.dirname(os.path.abspath(__file__))
FONT_PATH = '/home/rcd_admin/LCD_Module_RPI_code/RaspberryPi/python/Font/Inter.ttf'

current_input_source = "system"


def log_event(event, **fields):
    entry = {
        "ts": datetime.datetime.now().isoformat(timespec="seconds"),
        "event": event,
        "source": current_input_source,
        **fields,
    }
    print(json.dumps(entry))


GOLD = (201, 162, 39)
BG = (17, 17, 17)
DIM = (140, 140, 140)
BORDER_COLOR = (48, 44, 34)
SCREEN_W = 320
PAD = 18
shutting_down = False


def inter(size, weight=400, opsz=32):
    font = ImageFont.truetype(FONT_PATH, size)
    try:
        font.set_variation_by_axes([opsz, weight])
    except Exception:
        pass
    return font


font_title = inter(24, weight=800)  # matches ia_favorites.py's treetop title weight — bold, like every other menu screen's "BROWSE"/"DISCOVER"
font_row = inter(19, weight=500)
font_row_sel = inter(22, weight=700)

# Launcher's own app keys (launcher_server.py's APPS dict) paired with the
# on-device label — kept in sync by hand, same as mirror_viewer.html's
# button labels elsewhere in this project. Full proper names (Matt,
# 2026-10-05): "This Is a Pocket Protest" in full; "Chicago Tape Guy" —
# renamed from "No Tape Left Behind", which is the Internet Archive
# upload effort/collection's name, not the app's — Matt prefers naming
# it after Aadam Jacobs, the collection's archivist, as musicians and
# club folks knew him.
#
# Each entry is (label, kind, target) — kind "app" launches target (a
# launcher_server.py APPS key) via /start/<app>; kind "folder" drills
# into target (a nested list of the same shape) instead. Folders (2026-
# 10-06, Matt: "at the system selector root, create a folder called
# Wifi and put it there") are the first real multi-level navigation
# this screen has had — see nav_stack below.
MENU = [
    ("Left of the Dial", "app", "station_browser"),
    ("Chicago Tape Guy", "app", "ia_favorites"),
    ("This Is a Pocket Protest", "app", "pocket_protest"),
    ("Live from the Archive", "app", "live_from_the_archive"),
]

# Settings — reached via the gear in the top-right of the root screen
# only (Matt, 2026-10-10: "a gear outline to the top row... right
# justified and when the user scrolled to the last item on the listen
# list... the next stroll would take them to the gear"), not a normal
# row in MENU itself — see the gear-as-virtual-last-item handling in
# current_index()/render()/launch_selected() below. Wifi launches
# wifi_setup.py directly — no extra "Wifi Setup" sub-folder (Matt,
# 2026-10-10: "do we need two levels to the Wifi section? why not just
# Settings / Wifi. that's it" — that nested folder only ever held the
# one app anyway).
SETTINGS_FOLDER = [
    ("Wifi", "app", "wifi_setup"),
]

# (title, items) per level, root first — current screen is always
# nav_stack[-1]. A folder push appends; Back pops (see go_back()) unless
# already at root, where Back has nowhere further to go (same as before
# folders existed).
nav_stack = [("LISTEN", MENU)]


def at_root():
    return len(nav_stack) == 1


def item_count():
    """One more than the real item count at root — the extra slot is
    the gear, navigable by scrolling past the last real row, but never
    rendered as one (see render())."""
    n = len(current_items())
    return n + 1 if at_root() else n


def is_gear_selected():
    return at_root() and current_index() == len(current_items())


BACKLIGHT_ON_DUTY = 70
BACKLIGHT_SLEEP_SECONDS = 20  # same idle window as the other apps

disp = LCD_2inch.LCD_2inch()
disp.Init()
disp.clear()
disp.bl_DutyCycle(BACKLIGHT_ON_DUTY)
# Must exist before mirror.wrap() below — see station_browser.py's
# identical comment for why (a real crash this project already hit once).
backlight_asleep = False
backlight_timer = None
backlight_wake_until = 0.0
import mirror
disp = mirror.wrap(disp, should_push=lambda: not backlight_asleep)

display_lock = threading.Lock()


def show(canvas):
    disp.ShowImage(canvas.rotate(90, expand=True))


def truncate_to_width(draw, text, font, max_width):
    if draw.textlength(text, font=font) <= max_width:
        return text
    while text and draw.textlength(text + "…", font=font) > max_width:
        text = text[:-1]
    return text + "…"


def draw_frame_border(draw):
    draw.rounded_rectangle([(6, 6), (SCREEN_W - 6, 240 - 6)], radius=14, outline=BORDER_COLOR, width=2)


def draw_gear_icon(draw, cx, cy, r, color):
    """Hand-drawn gear outline — ring body, radiating teeth, a small
    center hole — no icon font involved. Checked directly first: the
    Unicode gear glyph (U+2699) renders as a tofu box on this device's
    Inter.ttf, same no-icon-font convention as the signal bars/lock icon
    in wifi_setup.py."""
    tooth_count = 8
    tooth_len = 3
    body_r = r - tooth_len
    draw.ellipse([cx - body_r, cy - body_r, cx + body_r, cy + body_r], outline=color, width=2)
    for i in range(tooth_count):
        angle = math.radians(i * 360 / tooth_count)
        x0, y0 = cx + body_r * math.cos(angle), cy + body_r * math.sin(angle)
        x1, y1 = cx + r * math.cos(angle), cy + r * math.sin(angle)
        draw.line([x0, y0, x1, y1], fill=color, width=2)
    hole_r = max(2, round(body_r * 0.4))
    draw.ellipse([cx - hole_r, cy - hole_r, cx + hole_r, cy + hole_r], outline=color, width=2)


def current_items():
    return nav_stack[-1][1]


def current_index():
    return browse_enc.steps % item_count()


def render():
    if shutting_down:
        return
    with display_lock:
        canvas = Image.new("RGB", (SCREEN_W, 240), BG)
        draw = ImageDraw.Draw(canvas)
        draw_frame_border(draw)
        title, items = nav_stack[-1]
        draw.text((PAD, PAD), title, font=font_title, fill=GOLD)

        # Settings gear — top-right of the root screen only (Matt,
        # 2026-10-10), gold when it's the current selection (same
        # "turns gold when selected" convention as a favorited star or
        # heart elsewhere in this project), dim otherwise. Scrolling
        # past the last real row lands here — see item_count()/
        # is_gear_selected() — rather than it being a normal list row.
        if at_root():
            gear_r = 10
            gear_cx = SCREEN_W - PAD - gear_r
            gear_cy = PAD + 12
            draw_gear_icon(draw, gear_cx, gear_cy, gear_r, GOLD if is_gear_selected() else DIM)

        idx = current_index()
        row_h = 34
        list_top = 64
        inner_w = SCREEN_W - 2 * PAD
        for i, (label, kind, _target) in enumerate(items):
            row_y = list_top + i * row_h
            is_sel = (i == idx)
            font = font_row_sel if is_sel else font_row
            display_label = f"{label} >" if kind == "folder" else label
            text = truncate_to_width(draw, display_label, font, inner_w)
            if is_sel:
                draw.rectangle([(PAD - 4, row_y), (SCREEN_W - PAD + 4, row_y + row_h - 4)], fill=GOLD)
                color = BG
            else:
                color = DIM
            _, top, _, bottom = draw.textbbox((0, 0), text, font=font)
            text_y = row_y + (row_h - 4 - (bottom - top)) / 2 - top
            draw.text((PAD, text_y), text, font=font, fill=color)
        show(canvas)


def launch_selected():
    if is_gear_selected():
        nav_stack.append(("SETTINGS", SETTINGS_FOLDER))
        browse_enc.steps = 0
        render()
        return
    label, kind, target = current_items()[current_index()]
    if kind == "folder":
        nav_stack.append((label.upper(), target))
        browse_enc.steps = 0
        render()
        return
    try:
        req = urllib.request.Request(f"http://localhost:8002/start/{target}", method="POST")
        urllib.request.urlopen(req, timeout=5)
        log_event("selector_launch", app=target)
    except Exception as e:
        log_event("selector_launch_failed", app=target, error=str(e))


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
    log_event("backlight_sleep")


def arm_backlight_sleep():
    global backlight_timer
    cancel_backlight_sleep()
    backlight_timer = threading.Timer(BACKLIGHT_SLEEP_SECONDS, sleep_backlight)
    backlight_timer.daemon = True
    backlight_timer.start()


def wake_backlight():
    global backlight_asleep, backlight_wake_until
    backlight_asleep = False
    backlight_wake_until = time.time() + 0.3
    disp.bl_DutyCycle(BACKLIGHT_ON_DUTY)
    render()
    arm_backlight_sleep()
    log_event("backlight_wake")


def wake_or(action):
    if backlight_asleep or time.time() < backlight_wake_until:
        wake_backlight()
        return
    action()
    arm_backlight_sleep()


def on_rotate():
    render()


def on_click():
    launch_selected()


browse_enc = RotaryEncoder(5, 6, max_steps=0)
browse_btn = Button(12, bounce_time=0.1)
browse_enc.when_rotated = lambda: wake_or(on_rotate)
browse_btn.when_pressed = lambda: wake_or(on_click)

# Back button (2026-10-05, closing a real gap Matt caught): wired for
# wake-only at first, since there was nowhere to back out TO — this
# screen was the top of the device's navigation stack. Folders (2026-
# 10-06) gave it real sublevels, so Back now pops one when there's
# somewhere to go; at root it's still the same wake-only no-op as
# before. Every other screen treats Back as a universal wake command
# (pressing it while asleep always just wakes, never fires the normal
# action) — preserved here too.
back_btn = Button(24, bounce_time=0.15)


def go_back():
    if len(nav_stack) > 1:
        nav_stack.pop()
        browse_enc.steps = 0
        render()


def on_back_pressed():
    if backlight_asleep or time.time() < backlight_wake_until:
        wake_backlight()
        return
    go_back()


back_btn.when_pressed = on_back_pressed

# Remote control, for the mirror viewer page — same shape as the other
# three apps' control API so mirror_viewer.html needs no app-specific
# code. Volume/mute are no-ops here (this screen has no audio of its own)
# rather than 404s, so the mirror's shared buttons don't error out while
# this app happens to be the one running.
CONTROL_PORT = 8001


def remote_next():
    browse_enc.steps += 1
    render()


def remote_prev():
    browse_enc.steps -= 1
    render()


def remote_select():
    launch_selected()


def remote_back():
    go_back()


def remote_noop():
    pass


def control_state():
    title, items = nav_stack[-1]
    highlighted = "Settings" if is_gear_selected() else items[current_index()][0]
    return {"level": "selector", "menu": title, "highlighted": highlighted}


class ControlHandler(http.server.BaseHTTPRequestHandler):
    ACTIONS = {
        "/next": remote_next,
        "/prev": remote_prev,
        "/select": remote_select,
        "/back": remote_back,
        "/volume_up": remote_noop,
        "/volume_down": remote_noop,
        "/mute": remote_noop,
        "/wake": wake_backlight,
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


render()
start_control_server()
arm_backlight_sleep()
print("System Selector: turn to choose an app, press to launch it.")

try:
    pause()
except KeyboardInterrupt:
    pass
finally:
    shutting_down = True
    disp.module_exit()
