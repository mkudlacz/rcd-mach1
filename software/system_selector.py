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
land in has its own), and WiFi Settings isn't listed yet since
wifi_setup.py doesn't exist — add it to MENU once it does."""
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


# Largest-first — _fit_tile_text() below picks the biggest one that both
# fits the tile and gives a reasonably balanced line break, so a short
# label ("Chicago Tape Guy") renders bigger than a long one ("This Is a
# Pocket Protest") rather than everything sharing one compromise size.
TILE_FONT_SIZES = [21, 19, 17, 15, 13]
tile_fonts = {size: inter(size, weight=700) for size in TILE_FONT_SIZES}
TILE_INNER_PAD = 10

# Launcher's own app keys (launcher_server.py's APPS dict) paired with the
# on-device label — kept in sync by hand, same as mirror_viewer.html's
# button labels elsewhere in this project. Full proper names, not
# shorthand (Matt, 2026-10-05): "This Is a Pocket Protest" in full;
# "Chicago Tape Guy" — a deliberate rename from "No Tape Left Behind",
# which is the name of the Internet Archive upload effort/collection,
# not the app — Matt prefers naming it after Aadam Jacobs, the
# collection's archivist, as musicians and club folks knew him. Add a
# ("WiFi Settings", "wifi_setup") entry here once that app exists — the
# grid below sizes itself to however many entries MENU has, no other
# code needs to change.
MENU = [
    ("Left of the Dial", "station_browser"),
    ("Chicago Tape Guy", "ia_favorites"),
    ("This Is a Pocket Protest", "pocket_protest"),
]
GRID_COLS = 2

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


def line_height(font):
    ascent, descent = font.getmetrics()
    return ascent + descent


def current_index():
    return browse_enc.steps % len(MENU)


def _balanced_wrap(draw, words, font, max_width):
    """Best line-break split of `words` at this font size, or None if no
    split fits max_width. Exhaustive over every possible set of break
    points — these labels are at most five words, so brute force
    (2**(n-1) partitions) is cheap and exact, not an approximation.
    "Best" = minimizes the spread between the widest and narrowest line
    (Matt, 2026-10-05: "as full justified as possible" — avoid a short
    orphan word dangling alone under a long first line), tie-broken
    toward fuller lines, then fewer lines."""
    n = len(words)
    best, best_score = None, None
    for mask in range(1 << max(0, n - 1)):
        groups = [[words[0]]]
        for i in range(1, n):
            if mask & (1 << (i - 1)):
                groups.append([words[i]])
            else:
                groups[-1].append(words[i])
        texts = [" ".join(g) for g in groups]
        widths = [draw.textlength(t, font=font) for t in texts]
        if max(widths) > max_width:
            continue
        score = (max(widths) - min(widths), -min(widths), len(texts))
        if best_score is None or score < best_score:
            best_score, best = score, texts
    return best


def _fit_tile_text(draw, label, max_w, max_h):
    """Pick the largest font size (from TILE_FONT_SIZES) whose best
    balanced wrap fits both max_w per line and max_h total block
    height — varies size per tile rather than sharing one compromise
    size across every label (Matt, 2026-10-05: "vary the text size and
    line breaks")."""
    words = label.split()
    for size in TILE_FONT_SIZES:
        font = tile_fonts[size]
        lines = _balanced_wrap(draw, words, font, max_w)
        if lines is not None and len(lines) * line_height(font) <= max_h:
            return lines, font
    # Fallback for a pathologically long future label: smallest size,
    # greedy wrap even if it overflows a bit — better than rendering
    # nothing at all.
    font = tile_fonts[TILE_FONT_SIZES[-1]]
    lines, cur = [], ""
    for word in words:
        trial = (cur + " " + word).strip()
        if draw.textlength(trial, font=font) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines, font


# Grid geometry and each tile's (lines, font) are both fully determined by
# MENU/GRID_COLS, which never change at runtime — computed once here
# rather than on every render() call. _measure_draw is a throwaway 1x1
# canvas used only for draw.textlength()/textbbox() measurement, never
# actually shown.
GRID_MARGIN = 20
GRID_GAP = 14
GRID_ROWS = (len(MENU) + GRID_COLS - 1) // GRID_COLS
TILE_W = (SCREEN_W - 2 * GRID_MARGIN - (GRID_COLS - 1) * GRID_GAP) / GRID_COLS
TILE_H = (240 - 2 * GRID_MARGIN - (GRID_ROWS - 1) * GRID_GAP) / GRID_ROWS

_measure_draw = ImageDraw.Draw(Image.new("RGB", (1, 1)))
TILE_CACHE = [
    _fit_tile_text(_measure_draw, label, TILE_W - 2 * TILE_INNER_PAD, TILE_H - 2 * TILE_INNER_PAD)
    for label, _ in MENU
]


def render():
    """No header/divider frame on this screen at all (Matt, 2026-10-05:
    "present the selector page without the standard header/divider
    format") — every other app's list/menu screen has one, this
    deliberately doesn't. Just a grid of tiles, scrolled in reading order
    (left to right, row by row) by the Browse encoder — a true 2D cursor
    isn't possible from one rotary input, so the linear encoder position
    maps directly onto grid position via row/col math, same idea as
    every other screen's `browse_enc.steps % len(items)`, just drawn in
    two dimensions instead of a vertical list. Selected tile: solid gold
    fill, black text — the exact same gold/black highlight every other
    screen's selected row already uses, just applied to a filled tile
    instead of a filled row."""
    if shutting_down:
        return
    with display_lock:
        canvas = Image.new("RGB", (SCREEN_W, 240), BG)
        draw = ImageDraw.Draw(canvas)

        idx = current_index()
        for i, (label, _) in enumerate(MENU):
            row, col = divmod(i, GRID_COLS)
            x0 = GRID_MARGIN + col * (TILE_W + GRID_GAP)
            y0 = GRID_MARGIN + row * (TILE_H + GRID_GAP)
            x1, y1 = x0 + TILE_W, y0 + TILE_H
            is_sel = (i == idx)
            if is_sel:
                draw.rounded_rectangle([(x0, y0), (x1, y1)], radius=12, fill=GOLD)
                color = BG
            else:
                draw.rounded_rectangle([(x0, y0), (x1, y1)], radius=12, outline=BORDER_COLOR, width=2)
                color = DIM
            lines, font = TILE_CACHE[i]
            line_h = line_height(font)
            block_h = len(lines) * line_h
            text_y = y0 + (TILE_H - block_h) / 2
            for line in lines:
                w = draw.textlength(line, font=font)
                draw.text((x0 + (TILE_W - w) / 2, text_y), line, font=font, fill=color)
                text_y += line_h
        show(canvas)


def launch_selected():
    name = MENU[current_index()][1]
    try:
        req = urllib.request.Request(f"http://localhost:8002/start/{name}", method="POST")
        urllib.request.urlopen(req, timeout=5)
        log_event("selector_launch", app=name)
    except Exception as e:
        log_event("selector_launch_failed", app=name, error=str(e))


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

# No Back-button handling in this app at all — this screen is already the
# top of the device's navigation stack (that's exactly how you got here),
# so there's nowhere for either a short or long press to usefully go.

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
    pass


def remote_noop():
    pass


def control_state():
    return {"level": "selector", "highlighted": MENU[current_index()][0]}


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
