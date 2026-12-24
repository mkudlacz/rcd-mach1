#!/usr/bin/env python3
"""Standalone RSS feed + file server exposing core.py's episode library
(This Is a Pocket Protest) as a normal podcast feed any client can
subscribe to over the local network — Apple's Podcasts app included,
which is otherwise the one place Matt can't reach this show since the
real frontend only runs on the RCD's own screen/encoders.

Deliberately separate from pocket_protest.py's own process: it has no
GPIO/LCD dependency, so it can run all the time regardless of which app
currently owns the Pi's screen. Reuses core.py purely for episode data/
paths (load_episodes, audio_path, artwork_path) — no playback, no
session state, no hardware.

URLs are built from the incoming request's own Host header rather than
a hardcoded hostname, so the same feed works whether a client reaches it
via the Pi's mDNS name (rcd-mach1.local) or its raw local IP — both
resolve fine from an iPhone on the same WiFi.
"""
import os
import sys
import json
import email.utils
import datetime
import urllib.parse
import http.server
import threading
import hmac
import html
from xml.sax.saxutils import escape

import core

FEED_PORT = int(os.environ.get("PODCAST_FEED_PORT", "8010"))

# Secret path segment required on requests that arrive through the
# Cloudflare Tunnel (public internet). LAN requests stay open, as before.
# Missing/empty file means every tunneled request is refused (fail closed).
FEED_TOKEN_PATH = os.environ.get("PODCAST_FEED_TOKEN_FILE", os.path.expanduser("~/.podcast_feed_token"))
try:
    with open(FEED_TOKEN_PATH) as _f:
        FEED_TOKEN = _f.read().strip()
except OSError:
    FEED_TOKEN = ""
CHANNEL_TITLE = "This Is a Pocket Protest"
CHANNEL_AUTHOR = "Radioredcontroldeck"
CHANNEL_DESCRIPTION = "A college radio show, recovered and streamed off the actual hardware it was meant to live on."
CHANNEL_ART_PATH = os.path.join(core.APP_DIR, "show_cover.jpg")
# Podcast apps cache cover art by URL; bump this when the image changes.
CHANNEL_ART_VERSION = "2"

_episodes_by_id = {}


def _load_episodes():
    global _episodes_by_id
    eps = core.load_episodes()
    _episodes_by_id = {ep["id"]: ep for ep in eps}


def _rfc822(date_str):
    try:
        dt = datetime.datetime.fromisoformat(date_str.replace("Z", "+00:00"))
    except Exception:
        dt = datetime.datetime.now(datetime.timezone.utc)
    return email.utils.format_datetime(dt)


AUDIO_MIME_TYPES = {
    ".mp3": "audio/mpeg",
    ".m4a": "audio/x-m4a",
    ".m4b": "audio/x-m4a",  # same AAC-in-MP4 container as m4a, just the audiobook-flavored extension
    ".mp4": "audio/mp4",
}


def _audio_mime(audio_file):
    return AUDIO_MIME_TYPES.get(os.path.splitext(audio_file)[1].lower(), "audio/mpeg")


def _hhmmss(seconds):
    seconds = int(seconds or 0)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _season_episode_numbers():
    """ep_id -> season number and ep_id -> episode-within-season number.

    Season comes from each catalog record's own `season` field (Matt's call:
    Season 2 starts at "Player-piano", whose first track is "in a stage
    whisper"; everything dated before it is Season 1, regardless of which
    feed/era it was posted under). Records without one fall back to the old
    era-position rule. Episodes are numbered within a season by date, with
    `order` as the tiebreak."""
    present = {e["era"] for e in _episodes_by_id.values()}
    season_of_era = {era: i + 1 for i, era in enumerate(e for e in core.ERA_ORDER if e in present)}
    season_of = {i: ep.get("season") or season_of_era[ep["era"]] for i, ep in _episodes_by_id.items()}
    episode_num = {}
    by_season = {}
    for ep in _episodes_by_id.values():
        by_season.setdefault(season_of[ep["id"]], []).append(ep)
    for eps in by_season.values():
        for rank, ep in enumerate(sorted(eps, key=lambda e: (e.get("date") or "", e.get("order") or 0)), start=1):
            episode_num[ep["id"]] = rank
    return season_of, episode_num


def _build_feed_xml(base_url):
    season_of, episode_num = _season_episode_numbers()
    items = []
    for ep in sorted(_episodes_by_id.values(), key=lambda e: e.get("date") or "", reverse=True):
        audio_file = core.audio_path(ep)
        if not os.path.exists(audio_file):
            print(f"podcast_feed_server: skipping ep {ep['id']} ({ep.get('title')!r}) — audio file missing: {audio_file}")
            continue
        size = os.path.getsize(audio_file)
        enclosure_url = f"{base_url}/audio/{ep['id']}"
        title = escape(ep.get("title") or "Untitled")
        # Descriptions are stored one track per line; podcast apps collapse
        # plain newlines, so render them as line breaks.
        summary = html.escape(ep.get("raw_description") or "", quote=False).replace("\n", "<br/>")
        item_image = ""
        if core.artwork_path(ep):
            item_image = f'<itunes:image href="{base_url}/artwork/{ep["id"]}"/>'
        items.append(f"""
    <item>
      <title>{title}</title>
      <guid isPermaLink="false">pocketprotest-{ep['id']}</guid>
      <pubDate>{_rfc822(ep.get('date') or '')}</pubDate>
      <description><![CDATA[{summary}]]></description>
      <itunes:summary><![CDATA[{summary}]]></itunes:summary>
      <itunes:author>{escape(ep.get('artist_credit') or CHANNEL_AUTHOR)}</itunes:author>
      <itunes:duration>{_hhmmss(ep.get('duration_seconds'))}</itunes:duration>
      <itunes:season>{season_of[ep['id']]}</itunes:season>
      <itunes:episode>{episode_num[ep['id']]}</itunes:episode>
      <itunes:episodeType>full</itunes:episodeType>
      <itunes:explicit>false</itunes:explicit>
      {item_image}
      <enclosure url="{enclosure_url}" length="{size}" type="{_audio_mime(audio_file)}"/>
    </item>""")

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>{escape(CHANNEL_TITLE)}</title>
    <link>{base_url}/feed.xml</link>
    <atom:link href="{base_url}/feed.xml" rel="self" type="application/rss+xml"/>
    <language>en-us</language>
    <itunes:author>{escape(CHANNEL_AUTHOR)}</itunes:author>
    <description>{escape(CHANNEL_DESCRIPTION)}</description>
    <itunes:explicit>false</itunes:explicit>
    <itunes:type>serial</itunes:type>
    <itunes:image href="{base_url}/channel-art?v={CHANNEL_ART_VERSION}"/>
    <image>
      <url>{base_url}/channel-art?v={CHANNEL_ART_VERSION}</url>
      <title>{escape(CHANNEL_TITLE)}</title>
      <link>{base_url}/feed.xml</link>
    </image>
    <itunes:category text="Music"/>
    {''.join(items)}
  </channel>
</rss>
"""


class FeedHandler(http.server.BaseHTTPRequestHandler):
    def _tunneled(self):
        # Cloudflare adds these to every request it proxies; a LAN client
        # hitting the Pi directly never has them.
        return bool(self.headers.get("Cf-Ray") or self.headers.get("Cf-Connecting-Ip"))

    def _base_url(self):
        host = self.headers.get("Host", f"localhost:{FEED_PORT}")
        if self._tunneled():
            return f"https://{host}/t/{FEED_TOKEN}"
        return f"http://{host}"

    def _serve_file(self, path, content_type, head_only=False):
        if not os.path.exists(path):
            self.send_response(404)
            self.end_headers()
            return
        size = os.path.getsize(path)
        range_header = self.headers.get("Range")
        start, end = 0, size - 1
        status = 200
        if range_header and range_header.startswith("bytes="):
            try:
                spec = range_header.split("=", 1)[1].split("-")
                if spec[0]:
                    start = int(spec[0])
                if len(spec) > 1 and spec[1]:
                    end = int(spec[1])
                status = 206
            except (ValueError, IndexError):
                start, end, status = 0, size - 1, 200

        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if head_only:
            return
        with open(path, "rb") as f:
            f.seek(start)
            remaining = length
            while remaining > 0:
                chunk = f.read(min(65536, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def _handle(self, head_only):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if self._tunneled():
            segs = path.split("/", 3)  # ["", "t", token, rest]
            if not (FEED_TOKEN and len(segs) == 4 and segs[1] == "t"
                    and hmac.compare_digest(segs[2].encode(), FEED_TOKEN.encode())):
                self.send_response(404)
                self.end_headers()
                return
            path = "/" + segs[3]
        parts = path.strip("/").split("/")

        if path in ("/", "/feed.xml"):
            xml = _build_feed_xml(self._base_url())
            body = xml.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/rss+xml; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if not head_only:
                self.wfile.write(body)
            return

        if path == "/channel-art":
            art_type = "image/png" if CHANNEL_ART_PATH.lower().endswith(".png") else "image/jpeg"
            self._serve_file(CHANNEL_ART_PATH, art_type, head_only)
            return

        if len(parts) == 2 and parts[0] == "audio":
            ep = _episodes_by_id.get(int(parts[1])) if parts[1].isdigit() else None
            if ep is None:
                self.send_response(404)
                self.end_headers()
                return
            audio_file = core.audio_path(ep)
            self._serve_file(audio_file, _audio_mime(audio_file), head_only)
            return

        if len(parts) == 2 and parts[0] == "artwork":
            ep = _episodes_by_id.get(int(parts[1])) if parts[1].isdigit() else None
            art = core.artwork_path(ep) if ep else None
            if not art:
                self.send_response(404)
                self.end_headers()
                return
            ext = os.path.splitext(art)[1].lower()
            content_type = "image/png" if ext == ".png" else "image/jpeg"
            self._serve_file(art, content_type, head_only)
            return

        self.send_response(404)
        self.end_headers()

    # Clients (podcast apps especially) drop connections mid-download all
    # the time; that's not an error worth a traceback in the journal.
    def do_GET(self):
        try:
            self._handle(head_only=False)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_HEAD(self):
        try:
            self._handle(head_only=True)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, format, *args):
        pass


def main():
    _load_episodes()
    server = http.server.ThreadingHTTPServer(("0.0.0.0", FEED_PORT), FeedHandler)
    print(f"podcast_feed_server: serving {len(_episodes_by_id)} episodes on port {FEED_PORT}")
    print(f"podcast_feed_server: subscribe at http://rcd-mach1.local:{FEED_PORT}/feed.xml")
    if not FEED_TOKEN:
        print(f"podcast_feed_server: no token at {FEED_TOKEN_PATH} — tunneled (public) requests will be refused")
    server.serve_forever()


if __name__ == "__main__":
    main()
