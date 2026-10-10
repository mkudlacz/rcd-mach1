# Vendor LCD driver

`LCD_2inch.py` is Waveshare's vendor SDK for the 2" LCD module every Mach 1
app drives (`sys.path.append('/home/rcd_admin/LCD_Module_RPI_code/...')` in
each app). It lives on the Pi at
`~/LCD_Module_RPI_code/RaspberryPi/python/lib/LCD_2inch.py`, owned by root,
outside this repo's normal deploy path — this copy exists only so the one
patch made to it (2026-10-10) is tracked and diffable instead of living only
as an un-versioned edit on the device.

**Patch applied 2026-10-10**: `clear()` used `SetWindows(0, 0, self.height,
self.width)` — swapped from the `(0, 0, self.width, self.height)` window
every real `ShowImage()` call uses under the orientation `Init()` sets up.
That sent an out-of-range column address and only cleared part of the
panel, leaving a strip of the previous app's last frame on screen through
every app-switch transition (Matt: "a half white block on the right side of
the screen"). Fixed to match `ShowImage()`'s window. Original backed up on
the Pi alongside it as `LCD_2inch.py.orig-2026-10-10`.

Not deployed by any script — if this file changes again, it has to be
copied to the Pi by hand (`sudo cp` — it's root-owned there), same as this
first patch was.
