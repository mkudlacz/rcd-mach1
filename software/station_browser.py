#!/usr/bin/env python3
"""Browse Left of the Dial's preset stations with the Browse encoder,
click to play through the WM8960 HAT via mpg123; Volume encoder adjusts
output level via ALSA, click toggles mute. Landscape card-style display
matching the web app's tile design. Not the real app — a bring-up test."""
import os
import sys
sys.path.append('/home/rcd_admin/LCD_Module_RPI_code/RaspberryPi/python')
from lib import LCD_1inch69
from PIL import Image, ImageDraw, ImageFont
from gpiozero import RotaryEncoder, Button
from signal import pause
import subprocess
import threading
import datetime
import time
import json
import http.server
import urllib.request
import urllib.parse
from zoneinfo import ZoneInfo

# Station data lives in stations.json (next to this script), not hardcoded
# here — edit it with stations_editor.html rather than by hand, so the three
# structures below never drift out of sync with each other.
STATIONS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stations.json")
with open(STATIONS_PATH) as f:
    _station_data = json.load(f)

# (call, freq, org, city_state, url)
STATIONS = [(s["call"], s["freq"], s["org"], s["city_state"], s["url"]) for s in _station_data]

# Station-local timezone, by call letters.
STATION_TZ = {s["call"]: s["timezone"] for s in _station_data}

# Station city coordinates, hardcoded in stations.json rather than geocoded —
# one less network round-trip and one less thing that can return a wrong match.
STATION_COORDS = {s["call"]: (s["lat"], s["lon"]) for s in _station_data}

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
    coords = STATION_COORDS.get(call)
    if not coords:
        return None
    lat, lon = coords
    tz_name = STATION_TZ.get(call, "UTC")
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
        sunset_big = sunset_dt.strftime("%I:%M").lstrip("0")
        return {"temp": f"{temp}°F", "condition": condition, "sunset": sunset_big}
    except Exception as e:
        print(f"Weather fetch failed for {call}: {e}")
        return None


def refresh_weather(call):
    result = fetch_weather(call)
    if result:
        WEATHER_CACHE[call] = {**result, "fetched_at": time.time()}
        if not overlay_active:
            draw_card()


def ensure_weather_fresh(call):
    cached = WEATHER_CACHE.get(call)
    if cached is None or (time.time() - cached["fetched_at"]) > WEATHER_REFRESH_SECONDS:
        threading.Thread(target=refresh_weather, args=(call,), daemon=True).start()


def prefetch_all_weather():
    for entry in STATIONS:
        refresh_weather(entry[0])


FONT_PATH = '/home/rcd_admin/LCD_Module_RPI_code/RaspberryPi/python/Font/Inter.ttf'
GOLD = (201, 162, 39)
DIM = (140, 140, 140)
FAINT = (90, 90, 90)
WHITE = (235, 235, 235)
BG = (17, 17, 17)


def inter(size, weight=400, opsz=32):
    font = ImageFont.truetype(FONT_PATH, size)
    try:
        font.set_variation_by_axes([opsz, weight])
    except Exception:
        pass
    return font


font_call = inter(52, weight=800)
font_freq = inter(20, weight=600)
font_org = inter(22, weight=500)
font_city = inter(18, weight=400)
font_meta = inter(15, weight=400)
font_status = inter(16, weight=600)
font_widget_big = inter(24, weight=700)
font_widget_small = inter(13, weight=400)
font_local_time = inter(40, weight=800)

LIVE_ORANGE = (214, 122, 40)
WIDGET_BORDER_COLOR = (50, 50, 50)

display_lock = threading.Lock()  # only one thread may draw+push a frame at a time

PAD = 18
BORDER_COLOR = (48, 44, 34)
BORDER_INSET = 8


def draw_frame_border(draw):
    draw.rounded_rectangle(
        [(BORDER_INSET, BORDER_INSET), (280 - BORDER_INSET, 240 - BORDER_INSET)],
        radius=14, outline=BORDER_COLOR, width=2,
    )


def draw_widget_box(draw, x, y, w, h, big_text, small_text):
    """A small bordered sub-panel — a 'widget' nested inside the card's own
    frame — big number/label on top, smaller caption beneath."""
    draw.rounded_rectangle([(x, y), (x + w, y + h)], radius=8, outline=WIDGET_BORDER_COLOR, width=1)
    draw.text((x + 10, y + 6), big_text, font=font_widget_big, fill=DIM)
    draw.text((x + 10, y + 34), small_text, font=font_widget_small, fill=DIM)


disp = LCD_1inch69.LCD_1inch69()
disp.Init()
disp.clear()
disp.bl_DutyCycle(50)
import mirror
disp = mirror.wrap(disp)

browse_enc = RotaryEncoder(5, 6, max_steps=0)
browse_btn = Button(12, bounce_time=0.1)

vol_enc = RotaryEncoder(13, 16, max_steps=0)
vol_btn = Button(26, bounce_time=0.15)

current_proc = None
playing_index = None
stream_confirmed = False  # internal only, not shown — has this connection format-locked yet? (for the hang-timeout check)
# Guards the stop-old/start-new sequence in play_selected(). Without it, the
# auto-tune Timer thread and a browse-button press can call play_selected()
# concurrently (Timer.cancel() only works before it fires, not once it's
# running) and each spawn its own mpg123 process, leaving one orphaned and
# still playing — the "two streams at once" bug. Serializing here means the
# second call always waits for the first's old stream to actually die first.
playback_lock = threading.Lock()
volume = 75
pre_mute_volume = 75
muted = False
overlay_timer = None
revert_timer = None
REVERT_AFTER = 4.0

SECTION_A_KINDS = ["time", "weather", "sunset"]
ticker_index = 0
ticker_timer = None
overlay_active = False


def current_station():
    return STATIONS[browse_enc.steps % len(STATIONS)]


def draw_card():
    """Landscape 280x240 card, rotated to the panel's native 240x280 buffer."""
    with display_lock:
        canvas = Image.new("RGB", (280, 240), BG)
        draw = ImageDraw.Draw(canvas)
        draw_frame_border(draw)

        call, freq, org, city_state, _ = current_station()
        browsing_index = browse_enc.steps % len(STATIONS)
        is_current = playing_index is not None and browsing_index == playing_index
        call_color = GOLD if (is_current or playing_index is None) else DIM
        if is_current and stream_confirmed:
            status, status_color = "• Live", LIVE_ORANGE
        elif is_current and stream_failed:
            status, status_color = "Not available", ERROR_RED
        elif is_current:
            status, status_color = "", FAINT
        else:
            status, status_color = "", FAINT

        x = PAD
        draw.text((x, PAD), call, font=font_call, fill=call_color)
        call_w = draw.textlength(call, font=font_call)
        draw.text((x + call_w + 8, PAD + 6), freq, font=font_freq, fill=DIM)

        draw.text((x, 82), org, font=font_org, fill=WHITE)
        draw.text((x, 106), city_state, font=font_city, fill=DIM)
        draw.text((x, 130), status, font=font_status, fill=status_color)
        draw.line([(x, 154), (280 - x, 154)], fill=(45, 45, 45), width=1)

        weather = WEATHER_CACHE.get(call)
        kind = SECTION_A_KINDS[ticker_index % len(SECTION_A_KINDS)]
        if kind == "time":
            tz_name = STATION_TZ.get(call, "UTC")
            station_now = datetime.datetime.now(ZoneInfo(tz_name))
            a_big = station_now.strftime("%I:%M").lstrip("0")
            a_small = station_now.strftime("%p")
        elif kind == "weather":
            ensure_weather_fresh(call)
            a_big, a_small = (weather["temp"], weather["condition"]) if weather else ("—", "loading...")
        else:
            ensure_weather_fresh(call)
            a_big, a_small = (weather["sunset"], "Sunset") if weather else ("—", "Sunset")

        device_now = datetime.datetime.now()
        b_big = device_now.strftime("%I:%M").lstrip("0")

        widget_y = 163
        widget_h = 55
        gap = 10
        section_a_w = 95  # Section A is the smaller of the two
        section_b_x = x + section_a_w + gap
        section_b_w = (280 - x) - section_b_x

        draw_widget_box(draw, x, widget_y, section_a_w, widget_h, a_big, a_small)

        draw.rounded_rectangle(
            [(section_b_x, widget_y), (section_b_x + section_b_w, widget_y + widget_h)],
            radius=8, outline=WIDGET_BORDER_COLOR, width=1,
        )
        b_text_w = draw.textlength(b_big, font=font_local_time)
        draw.text((section_b_x + section_b_w - b_text_w - 10, widget_y + 3), b_big, font=font_local_time, fill=WHITE)

        disp.ShowImage(canvas.rotate(90, expand=True))


def show_overlay(line1, line2, revert_after=1.5, draw_fn=None):
    """draw_fn, if given, replaces the default line1/line2 text layout —
    used by the volume panel below without duplicating the revert-timer
    plumbing every overlay needs."""
    global overlay_timer, overlay_active
    overlay_active = True

    with display_lock:
        canvas = Image.new("RGB", (280, 240), BG)
        draw = ImageDraw.Draw(canvas)
        draw_frame_border(draw)
        if draw_fn is not None:
            draw_fn(draw)
        else:
            draw.text((PAD, 90), line1, font=font_call, fill=GOLD)
            draw.text((PAD, 150), line2, font=font_org, fill=DIM)
        disp.ShowImage(canvas.rotate(90, expand=True))

    if overlay_timer is not None:
        overlay_timer.cancel()

    def _revert():
        global overlay_active
        overlay_active = False
        draw_card()

    overlay_timer = threading.Timer(revert_after, _revert)
    overlay_timer.daemon = True
    overlay_timer.start()


def advance_ticker():
    global ticker_index
    ticker_index = (ticker_index + 1) % len(SECTION_A_KINDS)
    if not overlay_active:
        draw_card()
    start_ticker()


def start_ticker():
    global ticker_timer
    ticker_timer = threading.Timer(4.0, advance_ticker)
    ticker_timer.daemon = True
    ticker_timer.start()


def revert_to_playing():
    global revert_timer
    revert_timer = None
    if playing_index is not None:
        browse_enc.steps = playing_index
        draw_card()


AUTO_TUNE_DELAY = 0.6  # seconds after the last turn before the highlighted station auto-plays
auto_tune_timer = None


def cancel_auto_tune():
    global auto_tune_timer
    if auto_tune_timer is not None:
        auto_tune_timer.cancel()
        auto_tune_timer = None


def show_selection():
    global revert_timer, auto_tune_timer
    call, *_ = current_station()
    print(f"Selected: {call}")
    draw_card()

    if revert_timer is not None:
        revert_timer.cancel()
        revert_timer = None
    browsing_index = browse_enc.steps % len(STATIONS)
    if playing_index is not None and browsing_index != playing_index:
        revert_timer = threading.Timer(REVERT_AFTER, revert_to_playing)
        revert_timer.daemon = True
        revert_timer.start()

    cancel_auto_tune()
    if browsing_index != playing_index:
        auto_tune_timer = threading.Timer(AUTO_TUNE_DELAY, play_selected)
        auto_tune_timer.daemon = True
        auto_tune_timer.start()


def stop_playback():
    global current_proc, stream_confirmed, stream_failed
    if current_proc is not None:
        current_proc.terminate()
        current_proc.wait()
        current_proc = None
    stream_confirmed = False
    stream_failed = False


ERROR_RED = (196, 92, 70)
TUNE_TIMEOUT_SECONDS = 30
tune_timeout_timer = None
stream_failed = False


def cancel_tune_timeout():
    global tune_timeout_timer
    if tune_timeout_timer is not None:
        tune_timeout_timer.cancel()
        tune_timeout_timer = None


def watch_stream_start(proc):
    """mpg123 prints its format line (e.g. 'MPEG 1.0 layer III...') the
    instant it locks onto the stream's format — the signal that flips the
    display to '• Live'. If the process exits at any point while it's still
    the current one without ever reaching that point, it's shown as
    'Not available' (see mark_not_available)."""
    global stream_confirmed
    try:
        for line in proc.stdout:
            if "MPEG" in line:
                if current_proc is proc:
                    stream_confirmed = True
                    cancel_tune_timeout()
                    if not overlay_active:
                        draw_card()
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
    print("Stream not available.")
    if not overlay_active:
        draw_card()


def play_selected():
    global current_proc, playing_index, revert_timer, stream_confirmed
    global stream_failed, tune_timeout_timer
    with playback_lock:
        call, _, _, _, url = current_station()
        cancel_auto_tune()
        stop_playback()
        print(f"Playing: {call}")
        stream_confirmed = False
        stream_failed = False
        current_proc = subprocess.Popen(
            ["mpg123", url], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1,
        )
        threading.Thread(target=watch_stream_start, args=(current_proc,), daemon=True).start()
        cancel_tune_timeout()
        tune_timeout_timer = threading.Timer(TUNE_TIMEOUT_SECONDS, check_tune_timeout, args=(current_proc,))
        tune_timeout_timer.daemon = True
        tune_timeout_timer.start()
        playing_index = browse_enc.steps % len(STATIONS)
        if revert_timer is not None:
            revert_timer.cancel()
            revert_timer = None
    draw_card()




VOLUME_FLOOR = 50  # below this the speaker is inaudible — don't let the knob spin for nothing

VOLUME_PANEL_GREY = (128, 128, 128)  # "50% grey" — a literal mid-grey badge
VOLUME_BAR_TRACK = (90, 90, 90)
VOLUME_BAR_FILL = GOLD


def draw_speaker_icon(draw, cx, cy, color, size=15):
    """Speaker body + cone + two sound-wave arcs, built from primitives —
    no icon font/asset needed for one glyph."""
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
    tip_x = left + body_w + size * 0.7
    for r in (size * 0.55, size * 0.95):
        draw.arc(
            [tip_x - r * 0.2, cy - r, tip_x + r * 1.6, cy + r],
            start=-45, end=45, fill=color, width=2,
        )


def draw_volume_panel(draw, vol):
    panel_w, panel_h = 148, 116
    px0 = (280 - panel_w) // 2
    py0 = (240 - panel_h) // 2 - 6
    draw.rounded_rectangle(
        [(px0, py0), (px0 + panel_w, py0 + panel_h)],
        radius=16, fill=VOLUME_PANEL_GREY,
    )

    draw_speaker_icon(draw, px0 + panel_w // 2, py0 + 42, WHITE)

    bar_w = panel_w - 36
    bar_x0 = px0 + 18
    bar_y0 = py0 + panel_h - 30
    bar_h = 10
    draw.rounded_rectangle(
        [(bar_x0, bar_y0), (bar_x0 + bar_w, bar_y0 + bar_h)],
        radius=bar_h // 2, fill=VOLUME_BAR_TRACK,
    )
    fill_w = max(bar_h, round(bar_w * (vol / 100)))
    draw.rounded_rectangle(
        [(bar_x0, bar_y0), (bar_x0 + fill_w, bar_y0 + bar_h)],
        radius=bar_h // 2, fill=VOLUME_BAR_FILL,
    )


def set_volume(new_volume):
    global volume
    volume = max(VOLUME_FLOOR, min(100, new_volume))
    subprocess.run(["amixer", "sset", "Speaker", f"{volume}%"], capture_output=True)
    print(f"Volume: {volume}%")
    show_overlay(None, None, draw_fn=lambda draw: draw_volume_panel(draw, volume))


def volume_up():
    global muted
    muted = False
    set_volume(volume + 5)


def volume_down():
    global muted
    muted = False
    set_volume(volume - 5)


def toggle_mute():
    global muted, pre_mute_volume, volume
    muted = not muted
    if muted:
        pre_mute_volume = volume
        volume = 0
    else:
        volume = pre_mute_volume
    subprocess.run(["amixer", "sset", "Speaker", f"{volume}%"], capture_output=True)
    label = "Muted" if muted else "Unmuted"
    print(label)
    show_overlay(label, "")


browse_enc.when_rotated = show_selection
browse_btn.when_pressed = play_selected
vol_enc.when_rotated_clockwise = volume_up
vol_enc.when_rotated_counter_clockwise = volume_down
vol_btn.when_pressed = toggle_mute


# Remote control, for the mirror viewer page — trust-the-LAN, no auth, same
# posture as the mirror's own http.server. Runs in-process (not a separate
# service) since it needs direct access to the live encoder/playback state.
CONTROL_PORT = 8001


def remote_next():
    browse_enc.steps += 1
    play_selected()


def remote_prev():
    browse_enc.steps -= 1
    play_selected()


def remote_select():
    """Equivalent of the Browse button. Redundant with next/prev (which
    already play immediately, unlike ia_favorites' select/drill-in model)
    but included so the shared mirror page has the same button set on
    either app — lets you replay the current station without moving."""
    play_selected()


def remote_back():
    """No station hierarchy to back out of here (flat list) — a no-op,
    present only so the shared mirror page's Back button doesn't 404."""
    pass


def control_state():
    call, _, _, _, _ = current_station()
    return {
        "station": call,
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
        action = self.ACTIONS.get(self.path)
        if action is None:
            self._send_json(404, {"error": "not found"})
            return
        action()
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


set_volume(volume)
draw_card()
start_ticker()
threading.Thread(target=prefetch_all_weather, daemon=True).start()
start_control_server()
play_selected()  # auto-play the first station on boot — don't make someone nudge the dial to hear anything
print("Browse: turn to browse, press to play. Volume: turn to adjust, press to mute. Ctrl+C to quit.")

try:
    pause()
except KeyboardInterrupt:
    pass
finally:
    stop_playback()
    disp.module_exit()
