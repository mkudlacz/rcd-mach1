#!/usr/bin/env python3
"""Standalone HTTP launcher/chooser for the two Mach 1 apps
(station_browser.py, ia_favorites.py) — lets the mirror page start,
switch, or stop whichever app is running.

Deliberately NOT the GPIO release/reclaim approach launcher.py was
building (see project memory: that hit real, unfixed vendor-driver bugs
— a shared SpiDev object, RST/DC pins never closed — and work there is
paused). This sidesteps all of that: each app already cleanly releases
its own GPIO/SPI/display resources on exit (disp.module_exit(), already
proven working via the existing Ctrl+C and /kill paths), so this only
ever needs to spawn a fresh `python3 <script>.py` subprocess and, when
switching or stopping, cleanly signal whatever's currently running and
wait for it to fully exit before starting anything new. No hardware
hand-off logic lives here at all — that stays each app's own job.

Runs continuously and independently of either app. Starts one; either
app can still be killed from its own mirror controls too (port 8001) —
this just adds start/switch, and a kill path that works even when
neither app's own control server is reachable (nothing running to ask)."""
import os
import signal
import subprocess
import threading
import http.server
import json
import time
import fnmatch
import urllib.parse
import shutil

HOME = os.path.expanduser("~")
APPS = {
    "station_browser": os.path.join(HOME, "station_browser.py"),
    "ia_favorites": os.path.join(HOME, "ia_favorites.py"),
    "pocket_protest": os.path.join(HOME, "pocket_protest.py"),
    "live_from_the_archive": os.path.join(HOME, "live_from_the_archive.py"),
    "system_selector": os.path.join(HOME, "system_selector.py"),
    "wifi_setup": os.path.join(HOME, "wifi_setup.py"),
}
BOOT_CHIME_PATH = os.path.join(HOME, "boot_chime.mp3")
LAUNCHER_PORT = 8002

current_proc = None
current_app = None
lock = threading.Lock()  # serializes start/stop against each other; status reads stay lock-free (fine, non-critical)

# Session resume (Matt 2026-09-19): a small dedicated state file recording
# which app is currently running — not derived from a log, deliberately.
# A log is a history of events; this is the *current* value of one thing,
# kept up to date, which is what a boot-time "what should I resume"
# decision actually needs — re-scanning a growing log file for the last
# relevant line every boot would be slower and more fragile (log rotation,
# format drift) for no benefit over just writing the one fact down.
# Written on every successful start_app(); cleared only on an *explicit*
# /stop — so a reboot after a genuine "stop everything" stays stopped,
# but a reboot that interrupts a running session (power loss, or Matt
# just power-cycling to test something) comes back to the same app.
LAST_APP_PATH = os.path.join(HOME, "last_app.json")


def save_last_app(name):
    tmp = LAST_APP_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"last_app": name}, f)
    os.replace(tmp, LAST_APP_PATH)  # atomic, same pattern as mirror.py's mirror.png write


def clear_last_app():
    save_last_app(None)


def load_last_app():
    try:
        with open(LAST_APP_PATH) as f:
            return json.load(f).get("last_app")
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def play_boot_chime():
    """Fire-and-forget — same mpg123 the three apps already use for
    playback, just not tracked/waited-on anywhere (this process has no
    reason to care when it finishes or whether it's still running)."""
    if os.path.exists(BOOT_CHIME_PATH):
        subprocess.Popen(["mpg123", "-q", BOOT_CHIME_PATH],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def running_app_name():
    """Best-effort check for which app is actually running, independent
    of this launcher's own tracking — also catches an app started
    manually over SSH before the launcher ever knew about it."""
    global current_proc, current_app
    if current_proc is not None and current_proc.poll() is None:
        return current_app
    if current_proc is not None:
        current_proc = None
        current_app = None
    try:
        out = subprocess.run(["pgrep", "-af", "python3"], capture_output=True, text=True, timeout=5).stdout
        for line in out.splitlines():
            for name, path in APPS.items():
                if path in line:
                    return name
    except Exception:
        pass
    return None


def stop_current_locked(timeout=5):
    """Caller must already hold `lock`.

    Real bug found live 2026-09-13: on the timeout fallback, killing just
    the python3 PID (current_proc.kill()) leaves its mpg123 child process
    orphaned and still streaming — nothing ever signals mpg123 itself,
    since normally it's station_browser.py/ia_favorites.py's own
    stop_playback() that does that, and a hard-killed process never gets
    to run it. That's what "runaway instances" / a stream that kept
    playing after Stop was: an orphaned mpg123, not a second app process.
    Fixed by killing the whole process group (python3 + its mpg123 child)
    once the graceful SIGINT path has had its chance — see
    start_new_session=True in start_app() below, which is what makes each
    app's process group safely killable without touching this launcher
    itself or anything else on the Pi."""
    global current_proc, current_app
    name = running_app_name()
    if name is None:
        return
    if current_proc is not None:
        current_proc.send_signal(signal.SIGINT)  # same clean shutdown path Ctrl+C / the mirror's own kill button use
        try:
            current_proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(current_proc.pid), signal.SIGKILL)
            except ProcessLookupError:
                pass
            current_proc.wait()
    else:
        # Not something this launcher started (e.g. launched by hand over
        # SSH), so no process-group isolation to lean on here — signal it
        # directly by matching the script path, and separately sweep any
        # orphaned mpg123 by name. Broader than the tracked path above,
        # but acceptable: this device only ever runs mpg123 for these two
        # apps, and this branch is already the rare manual-start case.
        subprocess.run(["pkill", "-INT", "-f", APPS[name]])
        deadline = time.time() + timeout
        while time.time() < deadline:
            if running_app_name() is None:
                break
            time.sleep(0.3)
        else:
            subprocess.run(["pkill", "-KILL", "-f", APPS[name]])
        subprocess.run(["pkill", "-KILL", "-f", "mpg123"])
    current_proc = None
    current_app = None


def stop_current():
    with lock:
        stop_current_locked()
        clear_last_app()  # explicit stop, not a switch — see LAST_APP_PATH comment above


# Restart / Shutdown from the mirror page (2026-09-30). Matt's call: the page
# saves the Pi admin password and sends it with the request; this runs
# `sudo -S` with it on stdin. Two guards, since a power command is a bigger
# blast radius than start/stop: the password is verified BEFORE anything is
# stopped (a wrong password must not kill the running app), and a request
# carrying an Origin from a different hostname than the one it was sent to is
# refused, so a random web page open in the same browser can't fire this at
# the Pi. Plain curl (no Origin header) is still allowed — same
# trust-the-LAN posture as the rest of this server. The app is stopped via the
# same graceful SIGINT path as /stop but WITHOUT clear_last_app(), so the
# same app resumes at next boot; a power action isn't an explicit "stop".
POWER_COMMANDS = {"restart": "reboot", "shutdown": "poweroff"}
SYSTEMCTL = "/usr/bin/systemctl"

# Podcast feed toggle (2026-11-04) — mach1-podcast-feed.service runs
# independently of this launcher (see podcast_feed_server.py) and is
# default-on-at-boot, unlike the five apps above which this launcher
# itself spawns. Unlike /restart and /shutdown, start/stop/restart here
# need no admin password: a narrowly-scoped sudoers NOPASSWD rule
# (/etc/sudoers.d/mach1-podcast-feed) allows exactly these three
# `systemctl <verb> mach1-podcast-feed.service` invocations and nothing
# broader, since toggling a side RSS feed is low-stakes compared to
# rebooting/powering off the whole device. is-active needs no privilege
# at all for a system unit.
PODCAST_SERVICE = "mach1-podcast-feed.service"


def podcast_feed_active():
    try:
        r = subprocess.run(["systemctl", "is-active", PODCAST_SERVICE],
                           capture_output=True, text=True, timeout=5)
        return r.stdout.strip() == "active"
    except Exception:
        return False


def podcast_feed_action(verb):
    try:
        subprocess.run(["sudo", "-n", SYSTEMCTL, verb, PODCAST_SERVICE],
                       capture_output=True, text=True, timeout=15)
    except Exception:
        pass


def sudo_password_ok(password):
    try:
        r = subprocess.run(["sudo", "-S", "-p", "", "-k", "-v"], input=password + "\n",
                           capture_output=True, text=True, timeout=10)
        return r.returncode == 0
    except Exception:
        return False


def power_action(kind, password):
    with lock:
        stop_current_locked()
    subprocess.run(["sudo", "-S", "-p", "", SYSTEMCTL, POWER_COMMANDS[kind]],
                   input=password + "\n", text=True, capture_output=True, timeout=30)


LOG_TAIL_LINES = 30
LOG_TAIL_BYTES = 8000  # only read the tail of the file, not the whole thing


def tail_log(name, lines=LOG_TAIL_LINES):
    path = os.path.join(HOME, f"{name}.log")
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - LOG_TAIL_BYTES))
            data = f.read().decode("utf-8", errors="replace")
        return data.splitlines()[-lines:]
    except FileNotFoundError:
        return []


# Storage view (OS-layer backlog, 2026-09-30). Read-only: sizes everything in
# the home directory, attributes each top-level entry to an app by filename
# (first matching bucket wins; the order below matters), and calls whatever's
# on the card outside home "System". Buckets therefore always sum to the
# card's used space, so the numbers can't silently disagree with `df`.
# Sizes use st_blocks (real disk usage, like `du`), not apparent file size.
STORAGE_BUCKETS = [
    ("pocket_protest", "This Is a Pocket Protest", [
        "audio", "artwork", "pocket_protest*", "core.py", "render.py",
        "episodes.json", "chapters.json", "mac_mirror.py", "dev_console.py"]),
    ("ia_favorites", "No Tape Left Behind", [
        "ia_*", "chibar-venues.json", "venue-overrides.json", "chicago-history.json"]),
    ("station_browser", "Left of the Dial", [
        "station_browser*", "stations*.json", "station_geo_cache.json", "favorites.json"]),
    ("live_from_the_archive", "Live from the Archive", ["live_from_the_archive*"]),
]
STORAGE_OTHER = ("tools", "Device tools & drivers")
STORAGE_CACHE_SECONDS = 30
_storage_cache = {"at": 0.0, "data": None}


def disk_bytes(path):
    """Real on-disk size of a file or directory tree; never follows symlinks."""
    try:
        st = os.lstat(path)
    except OSError:
        return 0
    total = st.st_blocks * 512
    if os.path.isdir(path) and not os.path.islink(path):
        for root, dirs, files in os.walk(path):
            for n in dirs + files:
                try:
                    total += os.lstat(os.path.join(root, n)).st_blocks * 512
                except OSError:
                    pass
    return total


def storage_report():
    now = time.time()
    if _storage_cache["data"] is not None and now - _storage_cache["at"] < STORAGE_CACHE_SECONDS:
        return _storage_cache["data"]
    sums = {key: 0 for key, _, _ in STORAGE_BUCKETS}
    sums[STORAGE_OTHER[0]] = 0
    home_total = 0
    for name in os.listdir(HOME):
        size = disk_bytes(os.path.join(HOME, name))
        home_total += size
        for key, _, patterns in STORAGE_BUCKETS:
            if any(fnmatch.fnmatch(name, pat) for pat in patterns):
                sums[key] += size
                break
        else:
            sums[STORAGE_OTHER[0]] += size
    usage = shutil.disk_usage("/")
    categories = [{"key": k, "label": label, "bytes": sums[k]} for k, label, _ in STORAGE_BUCKETS]
    categories.append({"key": STORAGE_OTHER[0], "label": STORAGE_OTHER[1], "bytes": sums[STORAGE_OTHER[0]]})
    categories.append({"key": "system", "label": "System (OS & packages)",
                       "bytes": max(0, usage.used - home_total)})
    data = {"total": usage.total, "used": usage.used, "free": usage.free, "categories": categories}
    _storage_cache.update(at=now, data=data)
    return data


def start_app(name):
    global current_proc, current_app
    if name not in APPS:
        return False
    with lock:
        stop_current_locked()
        logfile = open(os.path.join(HOME, f"{name}.log"), "a")
        current_proc = subprocess.Popen(
            # -u: unbuffered stdout — without it, Python block-buffers when
            # writing to a file instead of a terminal, so both this log
            # file and the mirror's live-tailing log box lag reality by
            # however long it takes the buffer to fill (found live,
            # 2026-09-13, while debugging why a real crash showed nothing).
            #
            # start_new_session=True: puts this process (and any mpg123
            # child it later spawns) in its own process group, separate
            # from this launcher's. Without it there's no safe way to
            # force-kill a hung app's mpg123 child without also being able
            # to accidentally take out this launcher itself.
            ["python3", "-u", APPS[name]], cwd=HOME, stdout=logfile, stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        current_app = name
        save_last_app(name)
    return True


class LauncherHandler(http.server.BaseHTTPRequestHandler):
    def _send_json(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/status":
            self._send_json(200, {"running": running_app_name()})
        elif self.path == "/storage":
            self._send_json(200, storage_report())
        elif self.path == "/logs":
            name = running_app_name()
            self._send_json(200, {"running": name, "lines": tail_log(name) if name else []})
        elif self.path == "/podcast/status":
            self._send_json(200, {"active": podcast_feed_active()})
        else:
            self._send_json(404, {"error": "not found"})

    def _same_site(self):
        origin = self.headers.get("Origin")
        if not origin:
            return True
        host = (self.headers.get("Host") or "").split(":")[0]
        return urllib.parse.urlparse(origin).hostname == host

    def do_POST(self):
        if self.path in ("/restart", "/shutdown"):
            kind = self.path[1:]
            if not self._same_site():
                self._send_json(403, {"error": "cross-site request refused"})
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
                password = json.loads(self.rfile.read(length) or b"{}").get("password", "")
            except Exception:
                password = ""
            if not password or not sudo_password_ok(password):
                self._send_json(403, {"error": "wrong password"})
                return
            self._send_json(200, {"ok": True, "action": kind})
            # Respond first, then act — a reboot kills this server mid-reply otherwise.
            threading.Thread(target=lambda: (time.sleep(0.5), power_action(kind, password)),
                             daemon=True).start()
            return
        if self.path in ("/podcast/start", "/podcast/stop", "/podcast/restart"):
            verb = self.path.rsplit("/", 1)[1]
            podcast_feed_action(verb)
            self._send_json(200, {"active": podcast_feed_active()})
        elif self.path == "/stop":
            stop_current()
            self._send_json(200, {"running": running_app_name()})
        elif self.path.startswith("/start/"):
            name = self.path[len("/start/"):]
            if start_app(name):
                self._send_json(200, {"running": running_app_name()})
            else:
                self._send_json(404, {"error": f"unknown app '{name}'"})
        else:
            self._send_json(404, {"error": "not found"})

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.end_headers()

    def log_message(self, format, *args):
        pass  # keep stdout focused on real events, not HTTP access noise


if __name__ == "__main__":
    server = http.server.ThreadingHTTPServer(("0.0.0.0", LAUNCHER_PORT), LauncherHandler)
    print(f"Mach 1 launcher listening on :{LAUNCHER_PORT}")
    play_boot_chime()
    # Resume whatever was last running — only if nothing's already running
    # (e.g. this launcher restarting on its own, with an app it didn't
    # start still up) and only if there's actually a recorded last app
    # (a fresh device, or one that was explicitly stopped, stays stopped).
    if running_app_name() is None:
        last = load_last_app()
        if last in APPS:
            print(f"Resuming last session: {last}")
            start_app(last)
    server.serve_forever()
