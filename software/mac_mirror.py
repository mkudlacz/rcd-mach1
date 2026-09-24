#!/usr/bin/env python3
"""Mac preview of the Pocket Protest LCD screens, using the exact same
render.py drawing code the real Pi app uses — so what you see here is what
the actual hardware will show, not a guess at it. No Pi required.

Writes mirror.png straight into the real Mach 1 software/ directory, next
to the existing mirror_viewer.html (now updated with a third "This Is a
Pocket Protest" entry), and serves that whole directory statically — so
opening the one existing viewer page against "localhost:8080" previews this
app exactly the way it already previews the other two against the real Pi.

Exposes the same control API shape as ia_favorites.py/pocket_protest.py
(port 8001: /state, /next, /prev, /select, /back, /volume_up, /volume_down,
/mute) so the viewer's existing control buttons work unmodified.

Run: python3 mac_mirror.py
Then open http://localhost:8080/mirror_viewer.html and enter "localhost:8080"
as the host.

Volume buttons update the displayed number only — there's no real amixer/
speaker to drive from a Mac preview, unlike the Pi app.
"""
import os
import sys
import json
import threading
import http.server
import socketserver

_APP_DIR = os.path.dirname(os.path.abspath(__file__))
# App code moved into Mach1/software/ 2026-09-21 (Matt: keeping the deployed
# app in the same place as station_browser.py/ia_favorites.py, consistency
# over the disconnected-folder setup this inherited from the handoff) — but
# the content-curation pipeline (enrich.html, build_episodes.py) and the raw
# source archive (~2.5GB audio/artwork) deliberately stayed in the original
# project. This is now a genuinely separate directory tree, not a sibling/
# parent relationship, so the content root is an explicit absolute path
# rather than derived from this file's own location.
_MACH1_SOFTWARE_DIR = _APP_DIR
_CONTENT_ROOT = os.path.expanduser("~/Projects/This Is a Pocket Protest")

os.environ.setdefault("POCKET_PROTEST_EPISODES", os.path.join(_CONTENT_ROOT, "episodes_recovered.json"))
os.environ.setdefault("POCKET_PROTEST_AUDIO_ROOT", os.path.join(_CONTENT_ROOT, "Archive Extract"))
os.environ.setdefault("POCKET_PROTEST_ARTWORK_ROOT", os.path.join(_CONTENT_ROOT, "artwork"))
os.environ.setdefault("POCKET_PROTEST_FAVORITES", os.path.join(_APP_DIR, "pocket_protest_favorites.json"))

import core   # noqa: E402
import render  # noqa: E402

CONTROL_PORT = 8001
STATIC_PORT = 8080

if not os.path.isdir(_MACH1_SOFTWARE_DIR):
    print(f"Can't find Mach 1's software/ directory at {_MACH1_SOFTWARE_DIR}")
    print("Set _MACH1_SOFTWARE_DIR at the top of this file if RCD Hardware has moved.")
    sys.exit(1)

MIRROR_PATH = os.path.join(_MACH1_SOFTWARE_DIR, "mirror.png")
_TMP_PATH = MIRROR_PATH + ".tmp"

session = core.Session()
volume = 75


def write_mirror():
    """Same atomic-write pattern as mirror.py's wrap() — no half-written
    frame ever served to a browser mid-poll."""
    try:
        canvas = render.render(session)
        canvas.save(_TMP_PATH, format="PNG")
        os.replace(_TMP_PATH, MIRROR_PATH)
    except Exception as e:
        print(f"mac_mirror: failed to write {MIRROR_PATH}: {e!r}")


def remote_next():
    session.move(1)
    write_mirror()


def remote_prev():
    session.move(-1)
    write_mirror()


def remote_select():
    if session.screen == core.SCREEN_PLAYING:
        return  # matches pocket_protest.py: select while Playing is a no-op (favoriting is separate)
    session.select()
    write_mirror()


def remote_back():
    session.back()
    write_mirror()


def remote_favorite():
    """Not part of the shared control API's action set (the physical
    Browse-button-while-Playing gesture has no equivalent on the viewer
    page yet) — exposed anyway at /favorite so it's reachable for preview
    even before that gets a real button added to mirror_viewer.html."""
    if session.playing_ep is not None:
        session.toggle_favorite_current()
    write_mirror()


def remote_volume_up():
    global volume
    volume = min(100, volume + 5)
    write_mirror()


def remote_volume_down():
    global volume
    volume = max(0, volume - 5)
    write_mirror()


def remote_mute():
    """Repurposed as Stop, matching pocket_protest.py's on_vol_button_pressed
    — there was no way to actually stop playback from this preview page
    (Matt found this live, 2026-09-20: an episode kept playing with no
    button to silence it). Mute itself does nothing real here anyway."""
    if session.playing_ep is None:
        return
    session.stop_playing()
    session.screen = core.SCREEN_EPISODE_LIST if session.list_items else core.SCREEN_TREETOP
    write_mirror()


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
        "muted": False,
    }


class ControlHandler(http.server.BaseHTTPRequestHandler):
    ACTIONS = {
        "/next": remote_next,
        "/prev": remote_prev,
        "/select": remote_select,
        "/back": remote_back,
        "/favorite": remote_favorite,
        "/volume_up": remote_volume_up,
        "/volume_down": remote_volume_down,
        "/mute": remote_mute,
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
        pass


class StaticHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=_MACH1_SOFTWARE_DIR, **kw)

    def log_message(self, format, *args):
        pass


def main():
    write_mirror()  # so mirror.png exists before the first browser load

    control_server = http.server.ThreadingHTTPServer(("0.0.0.0", CONTROL_PORT), ControlHandler)
    threading.Thread(target=control_server.serve_forever, daemon=True).start()

    static_server = socketserver.ThreadingTCPServer(("0.0.0.0", STATIC_PORT), StaticHandler)
    print(f"Serving {_MACH1_SOFTWARE_DIR} at http://localhost:{STATIC_PORT}")
    print(f"Open http://localhost:{STATIC_PORT}/mirror_viewer.html and enter 'localhost:{STATIC_PORT}' as the host.")
    print(f"Control API on :{CONTROL_PORT} (same shape as the real Pi apps).")
    print(f"Loaded {len(session.episodes)} episodes across {len(session.year_list())} years.")
    try:
        static_server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        session.shutdown()


if __name__ == "__main__":
    main()
