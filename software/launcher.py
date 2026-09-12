#!/usr/bin/env python3
"""Boot-time app switcher for Mach 1: pick between Left of the Dial
(terrestrial radio, station_browser.py) and No Tape Left Behind (Internet
Archive favorites, ia_favorites.py). Browse encoder scrolls, click launches.

Architecture note, since this is the one part of this design with no
precedent in the project yet: this process fully releases its own GPIO and
LCD claims (.close() on the encoder/button, disp.module_exit() on the
display) before launching the chosen app as a subprocess, and only re-claims
them after that subprocess exits — each app is a separate OS process with
its own independent GPIO handle, so this should avoid a "pin already in use"
conflict, but it hasn't been run on this exact hardware/driver stack before.
Each app returns here via a 5-second hold on the Back button (GPIO17)."""
import sys
import time
import subprocess
sys.path.append('/home/rcd_admin/LCD_Module_RPI_code/RaspberryPi/python')
from lib import LCD_1inch69
from PIL import Image, ImageDraw, ImageFont
from gpiozero import RotaryEncoder, Button
from signal import pause

FONT_PATH = '/home/rcd_admin/LCD_Module_RPI_code/RaspberryPi/python/Font/Inter.ttf'
GOLD = (201, 162, 39)
DIM = (140, 140, 140)
FAINT = (90, 90, 90)
BG = (17, 17, 17)
BORDER_COLOR = (48, 44, 34)
PAD = 22
BORDER_INSET = 8


def inter(size, weight=400, opsz=32):
    font = ImageFont.truetype(FONT_PATH, size)
    try:
        font.set_variation_by_axes([opsz, weight])
    except Exception:
        pass
    return font


font_title = inter(22, weight=800)
font_item_sel = inter(24, weight=700)
font_item = inter(20, weight=400)
font_meta = inter(14, weight=400)

APPS = [
    ("Left of the Dial", "/home/rcd_admin/station_browser_launcher.py"),
    ("No Tape Left Behind", "/home/rcd_admin/ia_favorites_launcher.py"),
]

disp = None
browse_enc = None
browse_btn = None


def draw_frame_border(draw):
    draw.rounded_rectangle(
        [(BORDER_INSET, BORDER_INSET), (280 - BORDER_INSET, 240 - BORDER_INSET)],
        radius=14, outline=BORDER_COLOR, width=2,
    )


def draw_picker():
    idx = browse_enc.steps % len(APPS)
    canvas = Image.new("RGB", (280, 240), BG)
    draw = ImageDraw.Draw(canvas)
    draw_frame_border(draw)

    draw.text((PAD, PAD), "MACH 1", font=font_title, fill=GOLD)

    y = 90
    for i, (name, _) in enumerate(APPS):
        is_sel = (i == idx)
        font = font_item_sel if is_sel else font_item
        color = GOLD if is_sel else DIM
        draw.text((PAD, y), name, font=font, fill=color)
        y += 40

    draw.text((PAD, 214), "press to launch", font=font_meta, fill=FAINT)
    disp.ShowImage(canvas.rotate(90, expand=True))


def init_hardware():
    global disp, browse_enc, browse_btn
    disp = LCD_1inch69.LCD_1inch69()
    disp.Init()
    disp.clear()
    disp.bl_DutyCycle(50)
    import mirror
    disp = mirror.wrap(disp)
    browse_enc = RotaryEncoder(5, 6, max_steps=0)
    browse_btn = Button(12, bounce_time=0.1)
    browse_enc.when_rotated = draw_picker
    browse_btn.when_pressed = launch_selected


def release_hardware():
    browse_enc.close()
    browse_btn.close()
    disp.module_exit()
    # module_exit() only sets RST/DC's logic level, it never calls .close() on
    # them — the gpiozero claim on those two lines survives it, which is what
    # blocked both the child subprocess and our own reinit from reclaiming
    # GPIO27/25 on the first end-to-end test of this switcher.
    disp.RST_PIN.close()
    disp.DC_PIN.close()
    time.sleep(0.3)  # small safety margin for the GPIO chip handle to fully free


def launch_selected():
    idx = browse_enc.steps % len(APPS)
    name, path = APPS[idx]
    print(f"Launching {name}...")
    release_hardware()
    result = subprocess.run(["python3", path])
    print(f"{name} exited (code {result.returncode}), returning to switcher.")
    init_hardware()
    draw_picker()


init_hardware()
draw_picker()
print("Turn to choose, press to launch. Hold Back 5s inside an app to return here.")

try:
    pause()
except KeyboardInterrupt:
    pass
finally:
    release_hardware()
