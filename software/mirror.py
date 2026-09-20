#!/usr/bin/env python3
"""Wraps an LCD driver's ShowImage so every frame drawn also lands in a PNG
a workstation can view over the LAN — the apps already render each screen
as a plain PIL image before it ever reaches SPI, so mirroring it costs one
extra write per frame. No VNC/X11/Xvfb needed, since none of that is in the
picture to begin with.

On the Pi, once per session (or via the mach1-mirror-server systemd unit,
which runs this same command at boot): `python3 -m http.server 80` from
the home directory (wherever this writes mirror.png) — port 80 needs
`setcap 'cap_net_bind_service=+ep'` on the python3 binary once so it can
bind without root (Matt 2026-09-19: no port number in the URL). From the
Mac, open a browser to that PNG (or the small auto-refreshing viewer
page) at http://<pi-ip-or-hostname>/mirror.png

Import and call wrap(disp) once, right after the real driver is set up.

should_push, if given, is a zero-arg callable checked on every frame — when
it returns False, the mirror.png write still happens (unconditionally) but
the real hardware push is skipped. This is how a backlight-sleep feature
should gate its "don't waste SPI writes to a dark screen" logic: at the
mirror.wrap() level, not by having the app skip calling ShowImage() at all,
which was a real bug found live 2026-09-19 — skipping ShowImage entirely
while asleep also silently froze the mirror page, even though real state
(track/station changes, including ones made *through* the mirror's own
remote controls) kept moving underneath it."""
import os

MIRROR_PATH = os.path.expanduser("~/mirror.png")
_TMP_PATH = MIRROR_PATH + ".tmp"


def wrap(disp, should_push=None):
    real_show_image = disp.ShowImage

    def show_and_mirror(image):
        try:
            # Every app hands ShowImage a canvas already rotated 90° to match
            # the panel's portrait mounting — undo that so the mirror shows
            # the landscape canvas as-authored, not as-mounted.
            image.rotate(-90, expand=True).save(_TMP_PATH, format="PNG")
            os.replace(_TMP_PATH, MIRROR_PATH)  # atomic — no half-written frame served
        except Exception as e:
            print(f"mirror: failed to write {MIRROR_PATH}: {e!r}")
        if should_push is None or should_push():
            return real_show_image(image)

    disp.ShowImage = show_and_mirror
    return disp
