#!/usr/bin/env python3
"""Mach 1 WiFi Setup — scan, pick a network, enter a password, connect.

Launched manually for now (System Selector's "Wifi" folder, see
system_selector.py — Matt, 2026-10-06: "at the system selector root,
create a folder called Wifi and put it there. isn't that the best
first test?"). The originally-spec'd auto-launch-at-boot-when-offline
trigger (README.md -> "On-Device WiFi Setup") is explicitly on hold —
Matt: "put that part on hold and just build the wifi manager as its
own app" — nothing here touches launcher_server.py's boot sequence.

Same architecture as the other on-device apps: LCD + two rotary
encoders, mirror.wrap, port 8001 control API, long-press Back hands off
to the System Selector exactly like the three content apps.

KNOWN BLOCKER, found 2026-10-06 testing directly on the Pi: the
`rcd_admin` user (every app, this one included, runs as) is NOT
authorized to scan or connect via NetworkManager — `nmcli connection up
k-net` (reactivating the already-connected network, no new credentials)
failed with "Not authorized to control networking." Both
`org.freedesktop.NetworkManager.wifi.scan` and `...network-control` are
polkit auth-tier for this user. Scanning here works anyway, reading
NetworkManager's own background-scan cache (`nmcli dev wifi list` needs
no special permission) rather than forcing a fresh scan — so results
can lag a true rescan by however old NM's own cache is. Connecting is a
real, confirmed blocker: nmcli will return the same "not authorized"
failure until a polkit rule grants rcd_admin NetworkManager actions
(narrower than the sudoers rule Matt had removed before — scoped only
to org.freedesktop.NetworkManager.*) — not added without Matt saying go.
"""
import os
import sys
sys.path.append('/home/rcd_admin/LCD_Module_RPI_code/RaspberryPi/python')
from lib import LCD_2inch
from PIL import Image, ImageDraw, ImageFont
from gpiozero import RotaryEncoder, Button
from signal import pause
import signal
import subprocess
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
WHITE = (235, 235, 235)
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


font_title = inter(24, weight=800)
font_row = inter(18, weight=500)
font_row_sel = inter(20, weight=700)
font_meta = inter(14, weight=400)
font_big_char = inter(40, weight=800)
font_side_char = inter(20, weight=500)
font_dots = inter(20, weight=700)

BACKLIGHT_ON_DUTY = 70
BACKLIGHT_SLEEP_SECONDS = 20

disp = LCD_2inch.LCD_2inch()
disp.Init()
disp.clear()
disp.bl_DutyCycle(BACKLIGHT_ON_DUTY)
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


def line_height(font):
    ascent, descent = font.getmetrics()
    return ascent + descent


def draw_frame_border(draw):
    draw.rounded_rectangle([(6, 6), (SCREEN_W - 6, 240 - 6)], radius=14, outline=BORDER_COLOR, width=2)


def draw_signal_bars(draw, x, y, signal_pct, color_on, color_off):
    """Four ascending bars, hand-drawn (no icon font) — same PIL-
    primitive approach as the volume panel's speaker icon elsewhere in
    this project."""
    bar_w, gap, max_h, n = 3, 2, 12, 4
    lit = 0 if signal_pct <= 0 else max(1, min(n, (signal_pct - 1) // 25 + 1))
    for i in range(n):
        h = max_h * (i + 1) // n
        bx = x + i * (bar_w + gap)
        by = y + (max_h - h)
        draw.rectangle([bx, by, bx + bar_w, y + max_h], fill=(color_on if i < lit else color_off))


def draw_lock_icon(draw, x, y, color):
    """Small padlock — shackle arc over a body rect, same hand-drawn
    convention as the signal bars."""
    draw.rectangle([x, y + 4, x + 9, y + 10], fill=color)
    draw.arc([x + 1, y, x + 8, y + 8], start=180, end=360, fill=color, width=2)


# ---- NetworkManager integration ----

def _parse_nmcli_line(line):
    """Split a terse-mode nmcli line on unescaped ':' and unescape
    '\\:' -> ':' within a field — nmcli escapes literal colons in field
    values (e.g. a BSSID, or in principle an SSID) this way; a naive
    line.split(':') would break on those."""
    fields = []
    cur = ""
    i = 0
    while i < len(line):
        c = line[i]
        if c == "\\" and i + 1 < len(line):
            cur += line[i + 1]
            i += 2
            continue
        if c == ":":
            fields.append(cur)
            cur = ""
            i += 1
            continue
        cur += c
        i += 1
    fields.append(cur)
    return fields


def scan_networks():
    """Reads NetworkManager's own background-scan cache rather than
    forcing a fresh scan — `nmcli dev wifi rescan` needs the wifi.scan
    polkit permission rcd_admin doesn't have (see module docstring), but
    a plain list read needs no special permission and works today.
    Dedupes multiple BSSIDs sharing one SSID, keeping the strongest."""
    try:
        out = subprocess.run(
            ["nmcli", "-t", "-f", "ACTIVE,SSID,SIGNAL,SECURITY", "dev", "wifi"],
            capture_output=True, text=True, timeout=10,
        ).stdout
    except Exception as e:
        log_event("scan_failed", error=str(e))
        return []
    networks = {}
    for line in out.splitlines():
        if not line.strip():
            continue
        fields = _parse_nmcli_line(line)
        if len(fields) < 4:
            continue
        active, ssid, signal, security = fields[0], fields[1], fields[2], fields[3]
        if not ssid:
            continue  # hidden network — not handled in v1
        try:
            signal_i = int(signal)
        except ValueError:
            signal_i = 0
        secured = bool(security) and security != "--"
        existing = networks.get(ssid)
        if existing is None or signal_i > existing["signal"]:
            networks[ssid] = {"ssid": ssid, "signal": signal_i, "secured": secured, "active": active == "yes"}
    return sorted(networks.values(), key=lambda n: -n["signal"])


def connect_to(ssid, password=None):
    """Blocking — call from a background thread. Returns (ok, message)."""
    cmd = ["nmcli", "device", "wifi", "connect", ssid]
    if password:
        cmd += ["password", password]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        msg = (result.stderr or result.stdout or "").strip()
        return result.returncode == 0, msg
    except Exception as e:
        return False, str(e)


# ---- screens ----
SCREEN_SCANNING = "scanning"
SCREEN_LIST = "list"
SCREEN_PASSWORD = "password"
SCREEN_CONNECTING = "connecting"
SCREEN_RESULT = "result"

screen = SCREEN_SCANNING
networks = []
selected_network = None
connect_ok = None
connect_message = ""

CHARSET = (
    list("abcdefghijklmnopqrstuvwxyz")
    + list("0123456789")
    + list("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    + list("!@#$%^&*-_+=.")
    + ["DEL", "END"]
)
password_chars = []
cursor_pos = 0


def current_wheel_index():
    """Derived from browse_enc.steps, same convention as every list
    screen's current_index() (list_index() above, System Selector's
    current_index(), etc.) — gpiozero's own step counter already tracks
    net rotation correctly in both directions, so there's no reason to
    hand-maintain a separate incrementing variable that (a) duplicates
    that bookkeeping and (b) only a generic forward-only "something
    rotated" handler can drive, which is exactly what silently broke
    remote /next — it bumped browse_enc.steps but this screen used to
    read a wholly separate wheel_index nothing ever touched remotely."""
    return browse_enc.steps % len(CHARSET)


def start_scan():
    global screen, networks
    screen = SCREEN_SCANNING
    render()

    def _do():
        global networks, screen
        results = scan_networks()
        networks = results
        screen = SCREEN_LIST
        browse_enc.steps = 0
        render()
        arm_backlight_sleep()

    threading.Thread(target=_do, daemon=True).start()


def list_item_count():
    return len(networks) + 1  # +1 for the Rescan sentinel at index 0


def list_index():
    return browse_enc.steps % list_item_count()


def begin_password_entry(network):
    global screen, selected_network, password_chars, cursor_pos
    selected_network = network
    password_chars = []
    cursor_pos = 0
    browse_enc.steps = 0
    screen = SCREEN_PASSWORD
    render()


def begin_connect(network, password=None):
    global screen, connect_ok, connect_message, selected_network
    selected_network = network
    connect_ok = None
    connect_message = ""
    screen = SCREEN_CONNECTING
    render()

    def _do():
        global connect_ok, connect_message, screen
        ok, msg = connect_to(network["ssid"], password)
        connect_ok = ok
        connect_message = msg
        screen = SCREEN_RESULT
        render()
        if ok:
            log_event("wifi_connect_ok", ssid=network["ssid"])
        else:
            log_event("wifi_connect_failed", ssid=network["ssid"], error=msg)

    threading.Thread(target=_do, daemon=True).start()


def on_rotate_list():
    render()


def on_click_list():
    idx = list_index()
    if idx == 0:
        start_scan()
        return
    network = networks[idx - 1]
    if network["secured"]:
        begin_password_entry(network)
    else:
        begin_connect(network, password=None)


def on_rotate_password():
    render()  # browse_enc.steps already updated by gpiozero itself; current_wheel_index() reads it fresh


def submit_password():
    """Shared by the wheel's own END entry and the Volume-button
    shortcut below — added 2026-10-10 after Matt asked "once I've
    entered the pw how do I connect?": END sits at the very end of a
    77-entry wheel with zero on-screen indication it's there (scrolling
    backward once from a fresh slot wraps straight to it, which is how
    it actually got found — not exactly discoverable). The wheel itself
    still has END, unchanged, but a direct physical shortcut shouldn't
    require scrolling to find it."""
    if password_chars:
        begin_connect(selected_network, password="".join(password_chars))


def on_click_password():
    global password_chars, cursor_pos
    entry = CHARSET[current_wheel_index()]
    if entry == "DEL":
        if cursor_pos > 0:
            del password_chars[cursor_pos - 1]
            cursor_pos -= 1
    elif entry == "END":
        submit_password()
        return
    else:
        if cursor_pos < len(password_chars):
            password_chars[cursor_pos] = entry
        else:
            password_chars.append(entry)
        cursor_pos += 1
    browse_enc.steps = 0  # fresh wheel (starts back at 'a') for whichever slot is now active
    render()


def nudge_password_cursor(delta):
    global cursor_pos
    cursor_pos = max(0, min(len(password_chars), cursor_pos + delta))
    browse_enc.steps = 0
    render()


def on_rotate():
    if screen == SCREEN_LIST:
        on_rotate_list()
    elif screen == SCREEN_PASSWORD:
        on_rotate_password()


def on_click():
    if screen == SCREEN_LIST:
        on_click_list()
    elif screen == SCREEN_PASSWORD:
        on_click_password()
    elif screen == SCREEN_RESULT:
        start_scan()


def on_vol_rotate(delta):
    if screen == SCREEN_PASSWORD:
        nudge_password_cursor(delta)


def go_up_level():
    """Short Back: one level up within this app. The network list is
    this app's own root — Back there exits straight back to the System
    Selector (same call long-press already makes everywhere), not a
    no-op like it originally was (Matt, 2026-10-10: "backing out of the
    current list of networks appears to be failing" — it really was,
    this screen had no short-Back behavior at all before)."""
    global screen
    if screen == SCREEN_PASSWORD:
        screen = SCREEN_LIST
        render()
    elif screen == SCREEN_RESULT:
        screen = SCREEN_LIST
        render()
    elif screen == SCREEN_LIST:
        launch_system_selector()
    # SCREEN_SCANNING / SCREEN_CONNECTING: don't interrupt in-flight work


# ---- rendering ----

def render():
    if shutting_down:
        return
    with display_lock:
        canvas = Image.new("RGB", (SCREEN_W, 240), BG)
        draw = ImageDraw.Draw(canvas)
        draw_frame_border(draw)
        if screen == SCREEN_SCANNING:
            _render_scanning(draw)
        elif screen == SCREEN_LIST:
            _render_list(draw)
        elif screen == SCREEN_PASSWORD:
            _render_password(draw, canvas)
        elif screen == SCREEN_CONNECTING:
            _render_connecting(draw)
        elif screen == SCREEN_RESULT:
            _render_result(draw)
        show(canvas)


def _render_scanning(draw):
    draw.text((PAD, PAD), "WIFI", font=font_title, fill=GOLD)
    msg = "Scanning for networks…"
    w = draw.textlength(msg, font=font_row)
    draw.text(((SCREEN_W - w) / 2, 110), msg, font=font_row, fill=DIM)


def _render_list(draw):
    draw.text((PAD, PAD), "WIFI", font=font_title, fill=GOLD)
    idx = list_index()
    row_h = 30
    visible = 6
    n = list_item_count()
    start = max(0, min(idx - visible // 2, max(0, n - visible)))
    list_top = 58
    inner_w = SCREEN_W - 2 * PAD
    rows = list(range(start, min(n, start + visible)))

    for row, i in enumerate(rows):
        row_y = list_top + row * row_h
        is_sel = (i == idx)
        if i == 0:
            label = "↻  Rescan"
            font = font_row_sel if is_sel else font_row
            if is_sel:
                draw.rectangle([(PAD - 4, row_y), (SCREEN_W - PAD + 4, row_y + row_h - 2)], fill=GOLD)
                color = BG
            else:
                color = DIM
            text = truncate_to_width(draw, label, font, inner_w)
            text_y = row_y + (row_h - 2 - line_height(font)) / 2
            draw.text((PAD, text_y), text, font=font, fill=color)
            continue
        net = networks[i - 1]
        font = font_row_sel if is_sel else font_row
        label = net["ssid"]
        # Icons right-aligned at the row's right edge, left to right:
        # active-connection dot (if this is the network we're already
        # on), signal bars, lock (if secured) — label text takes
        # whatever width is left on the row's left side.
        dot_r = 3
        dot_w = (dot_r * 2 + 8) if net["active"] else 0
        bars_w = 4 * 3 + 3 * 2  # 4 bars, 3px each, 2px gaps between
        lock_w = 10
        icons_w = dot_w + bars_w + (8 + lock_w if net["secured"] else 0)
        label_max_w = inner_w - icons_w - 10
        text = truncate_to_width(draw, label, font, label_max_w)
        if is_sel:
            draw.rectangle([(PAD - 4, row_y), (SCREEN_W - PAD + 4, row_y + row_h - 2)], fill=GOLD)
            color = BG
            bar_on, bar_off = BG, (170, 150, 90)
            dot_color = BG  # gold-on-gold would be invisible on the highlighted row
        else:
            color = DIM
            bar_on, bar_off = WHITE, (60, 60, 60)
            dot_color = GOLD  # the one thing on this screen that's gold even unselected — it's real state, not a UI choice
        text_y = row_y + (row_h - 2 - line_height(font)) / 2
        draw.text((PAD, text_y), text, font=font, fill=color)
        x = SCREEN_W - PAD - icons_w
        if net["active"]:
            cy = row_y + (row_h - 2) / 2
            draw.ellipse([x, cy - dot_r, x + dot_r * 2, cy + dot_r], fill=dot_color)
            x += dot_w
        draw_signal_bars(draw, x, row_y + 9, net["signal"], bar_on, bar_off)
        if net["secured"]:
            draw_lock_icon(draw, SCREEN_W - PAD - lock_w, row_y + 8, color)

    if n == 1:
        draw.text((PAD, 110), "(no networks found)", font=font_row, fill=DIM)


def _render_password(draw, canvas):
    # Title block first, instructions right under it (Matt, 2026-10-10:
    # "the instructions for these pages shouldn't be scrolls at the
    # bottom... they should be in a block before the page header" — read
    # first, not stumbled on after the fact) — then the SSID as context,
    # then the actual input widgets below.
    draw.text((PAD, PAD), "WIFI", font=font_title, fill=GOLD)
    hint = "Volume click: Connect  ·  Browse: pick · click to confirm"
    hint = truncate_to_width(draw, hint, font_meta, SCREEN_W - 2 * PAD)
    draw.text((PAD, 46), hint, font=font_meta, fill=DIM)
    ssid = truncate_to_width(draw, selected_network["ssid"] if selected_network else "", font_meta, SCREEN_W - 2 * PAD)
    draw.text((PAD, 64), ssid, font=font_meta, fill=WHITE)

    # Masked password-so-far, sliding window so the cursor stays visible.
    dots_y = 92
    max_visible = 20
    window_end = max(cursor_pos, len(password_chars))
    window_start = max(0, window_end - max_visible)
    dots = "".join("•" for _ in password_chars[window_start:cursor_pos])
    draw.text((PAD, dots_y), dots, font=font_dots, fill=WHITE)

    # Slot-reel: previous / current (big) / next character from CHARSET,
    # centered — "arcade high-score style" per the spec (Matt, 2026-10-05).
    reel_y = 165
    cx = SCREEN_W / 2
    wi = current_wheel_index()
    cur_label = CHARSET[wi]
    prev_label = CHARSET[(wi - 1) % len(CHARSET)]
    next_label = CHARSET[(wi + 1) % len(CHARSET)]

    cur_font = font_big_char if len(cur_label) == 1 else font_row_sel
    cur_w = draw.textlength(cur_label, font=cur_font)
    draw.text((cx - cur_w / 2, reel_y - line_height(cur_font) / 2), cur_label, font=cur_font, fill=GOLD)

    prev_w = draw.textlength(prev_label, font=font_side_char)
    draw.text((cx - cur_w / 2 - 24 - prev_w, reel_y - line_height(font_side_char) / 2 + 8),
              prev_label, font=font_side_char, fill=DIM)
    draw.text((cx + cur_w / 2 + 24, reel_y - line_height(font_side_char) / 2 + 8),
              next_label, font=font_side_char, fill=DIM)


def _render_connecting(draw):
    draw.text((PAD, PAD), "WIFI", font=font_title, fill=GOLD)
    ssid = selected_network["ssid"] if selected_network else ""
    msg = truncate_to_width(draw, f"Connecting to {ssid}…", font_row, SCREEN_W - 2 * PAD)
    w = draw.textlength(msg, font=font_row)
    draw.text(((SCREEN_W - w) / 2, 110), msg, font=font_row, fill=DIM)


def _render_result(draw):
    draw.text((PAD, PAD), "WIFI", font=font_title, fill=GOLD)
    hint = "Press to rescan"
    draw.text((PAD, 46), hint, font=font_meta, fill=DIM)

    ssid = selected_network["ssid"] if selected_network else ""
    if connect_ok:
        msg = f"Connected to {ssid}"
        color = GOLD
    else:
        msg = "Couldn't connect"
        color = (214, 90, 70)
    msg = truncate_to_width(draw, msg, font_row_sel, SCREEN_W - 2 * PAD)
    w = draw.textlength(msg, font=font_row_sel)
    draw.text(((SCREEN_W - w) / 2, 110), msg, font=font_row_sel, fill=color)
    if not connect_ok and connect_message:
        detail = truncate_to_width(draw, connect_message, font_meta, SCREEN_W - 2 * PAD)
        dw = draw.textlength(detail, font=font_meta)
        draw.text(((SCREEN_W - dw) / 2, 145), detail, font=font_meta, fill=DIM)


# ---- backlight (same pattern as every other app) ----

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


# ---- hardware wiring ----

browse_enc = RotaryEncoder(5, 6, max_steps=0)
browse_btn = Button(12, bounce_time=0.1)
browse_enc.when_rotated = lambda: wake_or(on_rotate)
browse_btn.when_pressed = lambda: wake_or(on_click)

vol_enc = RotaryEncoder(13, 16, max_steps=0)
vol_enc.when_rotated_clockwise = lambda: wake_or(lambda: on_vol_rotate(1))
vol_enc.when_rotated_counter_clockwise = lambda: wake_or(lambda: on_vol_rotate(-1))

# Volume click: direct "connect now" shortcut on the password screen —
# every other app wires GPIO26 for its own Volume-click action (mute,
# pause); this app never had one. Only does anything on SCREEN_PASSWORD;
# a no-op elsewhere, same spirit as Volume rotation being a no-op
# outside that screen.
vol_btn = Button(26, bounce_time=0.15)


def on_vol_click():
    if screen == SCREEN_PASSWORD:
        submit_password()


vol_btn.when_pressed = lambda: wake_or(on_vol_click)

HOLD_TIME = 0.6  # same long-press threshold every other app uses
back_btn = Button(24, bounce_time=0.15, hold_time=HOLD_TIME)
_back_held_fired = False


def launch_system_selector():
    """Long-press Back — same hand-off every content app already has."""
    try:
        req = urllib.request.Request("http://localhost:8002/start/system_selector", method="POST")
        urllib.request.urlopen(req, timeout=5)
    except Exception:
        remote_kill()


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
        go_up_level()


back_btn.when_held = _on_back_held
back_btn.when_released = _on_back_released


def remote_kill():
    global shutting_down
    shutting_down = True
    os.kill(os.getpid(), signal.SIGINT)


# ---- remote control, mirror-page-compatible shape ----
CONTROL_PORT = 8001


def remote_next():
    browse_enc.steps += 1
    render()


def remote_prev():
    browse_enc.steps -= 1
    render()


def remote_select():
    on_click()


def remote_back():
    go_up_level()


def remote_noop():
    pass


def control_state():
    if screen == SCREEN_LIST:
        highlighted = "Rescan" if list_index() == 0 else networks[list_index() - 1]["ssid"]
    elif selected_network:
        highlighted = selected_network["ssid"]
    else:
        highlighted = None
    return {"level": screen, "highlighted": highlighted}


class ControlHandler(http.server.BaseHTTPRequestHandler):
    ACTIONS = {
        "/next": remote_next,
        "/prev": remote_prev,
        "/select": remote_select,
        "/back": remote_back,
        "/volume_up": lambda: on_vol_rotate(1),
        "/volume_down": lambda: on_vol_rotate(-1),
        "/mute": remote_noop,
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


start_control_server()
start_scan()
print("WiFi Setup: turn to browse networks, press to select. Hold Back for System Selector.")

try:
    pause()
except KeyboardInterrupt:
    pass
finally:
    shutting_down = True
    disp.module_exit()
