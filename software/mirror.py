#!/usr/bin/env python3
"""Wraps an LCD driver's ShowImage so every frame drawn also lands in a PNG
a workstation can view over the LAN — the apps already render each screen
as a plain PIL image before it ever reaches SPI, so mirroring it costs one
extra write per frame. No VNC/X11/Xvfb needed, since none of that is in the
picture to begin with.

On the Pi, once per session: `python3 -m http.server 8000` from the home
directory (wherever this writes mirror.png). From the Mac, open a browser
to that PNG (or the small auto-refreshing viewer page) at
http://<pi-ip-or-hostname>:8000/mirror.png

Import and call wrap(disp) once, right after the real driver is set up."""
import os

MIRROR_PATH = os.path.expanduser("~/mirror.png")
_TMP_PATH = MIRROR_PATH + ".tmp"


def wrap(disp):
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
        return real_show_image(image)

    disp.ShowImage = show_and_mirror
    return disp
