# RCD Hardware — Mach 1

A standalone Wi-Fi audio device running several long-play, low-interaction audio apps. It runs on its own; a phone or browser is optional.

## As built (December 2026)

See [BUILD.md](BUILD.md) for the hardware, apps, controls and wiring as they are now.

- Raspberry Pi Zero 2W, WM8960 Audio HAT with its two small speakers, 2" LCD, PiSugar S (mostly plugged in)
- Three encoders: Browse, Volume, and a click-only Back
- Home-built wooden enclosure
- Four content apps plus System Selector and Wi-Fi setup
- Not used: Bluetooth, headphone jack
- Undecided: a second, smaller 1.69" build

**Everything below is design history and ideas.** Where it disagrees with BUILD.md, BUILD.md is right. In particular the walnut enclosure, two-encoder controls, spectrum display, PulseAudio/WebSocket stack and `leftofthedial.local` were not built that way.

---

## Build Comparison

| Attribute | **Mk.1 — Desktop** | **Mk.2A — Portable** | **Mk.2B — Portable+** | **Mk.2C — Field Radio** ← canonical | Mk.3 — Desktop+ | Mk.4 — Statement |
|-----------|-------------------|--------------------|----------------------|-------------------------------------|-----------------|------------------|
| **Status** | Defined | Defined | Option | **Build this one** | Defined | Defined |
| **Est. Cost** | ~$135 | ~$150 | ~$160 | ~$175 | ~$175 | ~$260 |
| **Display/Audio HAT** | AK2515 VFD | WhisPlay HAT | Pirate Audio Line-Out | **Waveshare WM8960 Audio HAT (stacked) + cabled display (separate)** | AK2515 VFD | AK2515 VFD |
| **Display** | VFD 25×15 | 1.69" 240×280 color | 1.3" 240×240 IPS | **2" 240×320 color, cabled — pin-compatible 1.69" 240×280 also in use, for a planned smaller companion build (see Display section)** | VFD 25×15 | VFD 25×15 |
| **Spectrum** | Hardware | Software FFT | Software FFT | **Undecided — Now Playing may be static text only** | Hardware | Hardware |
| **Audio out** | Bluetooth | BT + speaker | BT + 3.5mm | **BT + speaker + 3.5mm** | BT + RCA | BT + RCA |
| **Speaker** | None | Built-in (small) | Separate | **Built-in, mono — evaluating 2" sq. vs. Dayton PC83-8 3" (both in hand)** | None | None |
| **3.5mm jack** | None | None | Yes (line) | **Yes — headphone out on the WM8960 HAT, to be exposed in the enclosure (decided 2026-09-30; software volume support still to do, see OS-Layer Backlog)** | RCA | RCA |
| **Buttons** | Knob only | Knob + 1 btn | Knob + 4 tactile | **None separate — encoder clicks do everything** | Knob only | Knob only |
| **Knob** | Davies plastic | Davies plastic | Davies plastic | **Two encoders, edge-mounted (browse + volume) — ABS plastic knobs ordered, not the originally-speced machined aluminum** | Machined | Machined |
| **Battery** | None | PiSugar 3 Plus | PiSugar 3 Plus | **PiSugar S, 1200mAh** | None | PiJuice + LiPo |
| **Power** | Wall | Battery + USB-C | Battery + USB-C | Battery + USB-C | Wall | Battery + Wall |
| **Enclosure shape** | Landscape | Portrait/puck | Portrait | **Landscape — field radio form, solid carved wood** | Landscape | Landscape |
| **Footprint** | ~220×80×30mm | ~80×65×35mm | ~80×65×35mm | ~162×86×73mm (outer blank) | ~220×80×30mm | ~200×70×35mm |
| **Soldering required** | No | No | No | **No** | No | No |
| **Best for** | Desk/shelf | Bedside, kitchen | Richer audio chain | **Deck, travel, work, earphones** | Receiver pairing | Statement object |

---

## Mk.2A — Portable (Committed)

Battery-powered, self-contained. WhisPlay HAT gives a color LCD, onboard speaker, RGB LED, and one programmable button — all in the Pi Zero footprint. PiSugar 3 Plus attaches via back contact (no GPIO conflict). Knob handles station navigation. Phone handles everything else.

**Why WhisPlay over Pirate Audio:** single button is the right amount for a minimalist enclosure. Four tactile buttons require four cutouts, legends, and caps — enclosure complexity not worth it for a device whose primary UI is the phone.

### Parts List

| # | Component | Purpose | Est. Cost | Source |
|---|-----------|---------|-----------|--------|
| 1 | Raspberry Pi Zero 2W | Compute + WiFi + Bluetooth | $15 | raspberrypi.com |
| 2 | PiSugar WhisPlay HAT | 1.69" color LCD + speaker + RGB LED + button | $36 | pisugar.com |
| 3 | PiSugar 3 Plus 5000mAh | Battery + charging (back contact, no GPIO) | $50 | pisugar.com |
| 4 | KY-040 rotary encoder | Station nav + BT speaker select | $5 | Amazon |
| 5 | Davies Molding 1434 knob | Primary tactile control | $6 | mouser.com |
| 6 | MicroSD card 32GB | Pi OS + software | $8 | Amazon |
| 7 | USB-C wall adapter 5V 3A | Charging | $8 | Amazon |
| 8 | GPIO hammer header | No-solder GPIO attachment | $6 | Adafruit #3662 |
| 9 | Misc (standoffs, wire, screws) | Assembly | $10 | Amazon |
| | **Total (no enclosure)** | | **~$144** | |

### Stack (top to bottom, no conflicts)

```
WhisPlay HAT     ← GPIO header (display, speaker, LED, button)
Pi Zero 2W       ← compute
PiSugar 3 Plus   ← back contact pogo pins (battery, no GPIO use)
```

### GPIO Pin Map (verified from WhisPlay source)

**Pins used by WhisPlay:**

| Board Pin | BCM GPIO | Function |
|-----------|----------|----------|
| 3, 5 | GPIO2, GPIO3 | I²C — WM8960 audio control |
| 7 | GPIO4 | LCD RST |
| 11 | GPIO17 | Button |
| 12, 35, 38, 40 | GPIO18, GPIO19, GPIO20, GPIO21 | I²S — WM8960 audio data |
| 13 | GPIO27 | LCD DC |
| 15 | GPIO22 | LCD backlight |
| 16 | GPIO23 | RGB LED blue |
| 18 | GPIO24 | RGB LED green |
| 19, 21, 23, 24, 26 | SPI0 | LCD data |
| 22 | GPIO25 | RGB LED red |

**Free pins — confirmed available for rotary encoder:**

| Board Pin | BCM GPIO | Assign to |
|-----------|----------|-----------|
| **29** | GPIO5 | Encoder CLK |
| **31** | GPIO6 | Encoder DT |
| **32** | GPIO12 | Encoder SW (button press) |
| 33 | GPIO13 | Spare |
| 36 | GPIO16 | Spare |
| 37 | GPIO26 | Spare |

Encoder wires to board pins 29, 31, 32 — no conflicts with WhisPlay whatsoever. Verified against `whisplay.py` source.

### Signal Chain

```
Pi Zero 2W
  ├── WiFi ←→ Left of the Dial app (station control)
  ├── Bluetooth → paired BT speaker (primary audio)
  ├── WhisPlay speaker → casual/bedside listening
  └── PulseAudio monitor source → Python FFT → WhisPlay LCD (spectrum)
```

### Knob + Button Interaction

```
PLAY MODE (default)
  LCD: spectrum bars + callsign + freq
  Turn knob → next / previous preset
  Short press (knob) → play / pause
  Long press (knob) → BT SPEAKER MODE
  WhisPlay button → reserved (e.g. toggle display mode)

BT SPEAKER MODE
  LCD: paired device name
  Turn → scroll paired BT devices
  Short press → connect → PLAY MODE
  Long press → cancel → PLAY MODE

IDLE MODE (stopped / no station)
  LCD: clock + last station name
```

### LCD Display Modes

```
PLAYING — software FFT spectrum
  ┌─────────────────┐
  │ WKCR  89.9      │
  │ ▁▃▅▇▅▃▁▂▄▆▇▆▄▂ │
  │ ▁▂▃▄▅▆▇▆▅▄▃▂▁▂ │
  └─────────────────┘
  Amber bars on dark — matches app aesthetic

IDLE — clock
  ┌─────────────────┐
  │    12:47 PM     │
  │   Last: WKCR    │
  └─────────────────┘

BT SELECT
  ┌─────────────────┐
  │ ◄ MARSHALL      │
  │   WILLEN      ► │
  └─────────────────┘
```

### Software — LCD Spectrum

```python
# Core concept — reads PulseAudio monitor, draws to WhisPlay LCD
import sounddevice as sd
import numpy as np
from PIL import Image, ImageDraw
import ST7789  # or equivalent SPI LCD driver

def draw_spectrum(bars, callsign, freq):
    img = Image.new('RGB', (240, 280), (0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.text((4, 4), f"{callsign}  {freq}", fill=(201, 162, 39))
    for i, val in enumerate(bars[:120]):
        h = int(val / max_val * 240)
        draw.rectangle([i*2, 280-h, i*2+1, 280], fill=(201, 162, 39))
    display.display(img)
```

Full implementation: ~150 lines Python. Libraries: `luma.lcd` or `ST7789`, `sounddevice`, `numpy`, `Pillow`.

---

## Mk.2B — Portable+ (Option)

Same as Mk.2A but uses **Pimoroni Pirate Audio Line-Out** instead of WhisPlay. Adds a 3.5mm stereo line-out (useful for feeding an external spectrum display or wired speaker). Trades built-in speaker and single button for the 3.5mm jack and four tactile buttons.

**Enclosure consideration:** four buttons require four cutouts on the face panel. Could be designed as a vintage car-radio row of chrome-capped buttons — period-correct if done well, but more work than Mk.2A.

**Replaces WhisPlay ($36) with:**
- Pimoroni Pirate Audio Line-Out (~$23) — display + 3.5mm line-out
- Separate 40mm speaker driver (~$4) + Pimoroni Audio Amp SHIM (~$11) if speaker wanted

**Net cost:** ~$10 cheaper, more capable audio chain, more complex enclosure.

---

## Mk.2C — Field Radio (Canonical Build)

The one to build. **No soldering required.** External speaker via PH2.0 JST, Bluetooth for AirPods and wireless speakers. Battery all day. Landscape orientation like the CCrane — sits on a table, holds in a hand, sounds good either way. Two physical controls: rotary encoders with integrated clicks, both edge-mounted.

**Design references:** CCrane Solar Observer (form factor, speaker-left layout, edge-mounted knob — confirmed against an actual owned unit) + iPod mini / click-wheel (compact refined body, encoder click doing navigation + selection + back).

**3.5mm jack — exposed (decided 2026-09-30).** The WM8960 HAT already provides one (headphone output), so it's exposed in the enclosure rather than deferred; Bluetooth additionally covers AirPods and wireless speakers. The port works physically, but the apps' volume control doesn't drive it yet — see OS-Layer Backlog item 5.

**AirPlay / HomeKit note:** AirPods pair directly via standard Bluetooth A2DP — works great. HomeKit audio is not supported (requires Apple MFi certification). Official/licensed AirPlay 2 sending is not available on Pi — but reverse-engineered sending to a HomePod has been demonstrated (BabelPod, owntone-server). Researched and parked, not pursued — see `airplay-homekit-backlog.md` for what was found and why it's on hold.

### Interaction Model

The device is self-sufficient: it pulls the live station database over WiFi directly from `tuner.redcontroldeck.com` and needs nothing from a phone to operate normally. A phone or desktop browser is optional utility access only — see Left of the Dial's own backlog for the planned "My Radio" browser panel (WebSocket connect to `leftofthedial.local`, push/pull favorites).

**Two dedicated encoders**, not one control doing double duty:

```
BROWSE ENCODER

SELECT MODE — TREETOP (opens here whenever no position is remembered)
  Turn → move between Presets / Browse / Starred
  Click → drill into the chosen list

SELECT MODE — WITHIN A LIST (Presets, Browse, or Starred)
  Turn → scroll the list, iPod click-wheel style
  Click → confirm selection → starts playing → after 3–5s,
          auto-transitions to NOW PLAYING (mirrors the app's own
          5s expanded now-playing panel delay)

NOW PLAYING (default while streaming)
  Click → back to SELECT MODE, restored to the exact list and
          scroll position last left — falls back to TREETOP if
          nothing's been picked yet this session

VOLUME ENCODER

Any time while streaming
  Turn  → volume up / down
  Click → enter BT SELECTOR / AUDIO SETTINGS
```

The treetop uses the same three names as the app's own tabs — Presets, Browse, Starred — deliberately, not a device-specific renaming. No separate gesture needed to reach the full database; it's just the Browse branch.

### Boot-to-Play — Three Alternatives Under Consideration

Stress-tested against a real use case ("on the deck, want a favorite show or station, no futzing, like tuning a radio or pressing play on a cassette"): the discrete select-mode → confirm-click → 3–5s transition flow above is too many steps for the common case, and the System Selector makes it worse by adding app-choice as a mandatory step before even reaching a favorite. **The fix isn't cutting an app from scope — it's flattening the path to a favorite regardless of which app it's from.** None of the following are decided; not mutually exclusive.

- **Dwell-to-play.** Turn through favorites; pause on one for ~1–1.5s and it starts, no click needed — literally how turning an analog dial works. Removes the confirm-click and most of the transition delay. Risk: brushing past an item while scrolling further could trigger an accidental start if dwell time is too short.
- **Resume-on-boot.** The device remembers exactly what was last playing and picks back up on power-on — no navigation needed at all for "the same as last time," the dial position being its own memory, like a real radio. Probably worth doing regardless of what else gets chosen, since it covers the single most common case.
- **Continuous scroll-while-playing.** Collapse Select Mode and Now Playing into one mode — turning the dial while something's already playing immediately jumps to the next favorite and starts it, no separate "enter browse mode" step exists. The biggest departure from what's written above; closest to literal channel-surfing.

A single flat list mixing favorited content from both apps (no app-selection step required to reach it) is still the base architecture any of these would sit on top of.

**Open problem:** stations with no real terrestrial frequency (`freq: 'Web'` in the app's DB) — this doesn't block them from the treetop model the way an earlier frequency-dial-sweep idea would have; a plain list has no trouble including them. Frequency-dial "tuning feel" for browsing was considered and dropped in favor of this simpler list model.

**Also open:** there's no dedicated "add to favorites" gesture in this model. Likely handled entirely through the browser front-end rather than the device — not yet confirmed.

**Also open:** what happens *inside* BT SELECTOR / AUDIO SETTINGS once you've clicked into it — which encoder scrolls paired devices, how you connect, how you back out — isn't defined yet. This destination is now understood to be one branch of a broader system selector — see **Platform — App Selector & Future Apps** below.

**Resolved 2026-09-07:** the short edge grew to 2.5" deep × 3" tall specifically to fit two matched 30–35mm knobs side by side without shrinking either one.

### Display — Waveshare Cabled Modules, Two Sizes in Play (WhisPlay Dropped)

**WhisPlay was dropped entirely on 2026-07-18**, not just its unused button/LED/mic features. The reasoning: WhisPlay welds the screen and the header-stacking audio board into one rigid PCB, which forces the screen's physical position to be dictated by GPIO header geometry rather than by where the enclosure actually needs it. Real board photos confirmed the header runs directly behind the screen (see the resolved Open Questions history below), which meant every fix short of this one was a workaround for a coupling this project never needed. WhisPlay's bundled extras — dual mics, RGB LED, onboard button, onboard speaker — were built for PiSugar's own target use case (a voice-assistant terminal), not this radio; keeping WhisPlay meant paying for and physically routing around hardware serving a product not being built here.

**Replacement, originally: [Waveshare 1.69inch LCD Display Module](https://www.waveshare.com/1.69inch-lcd-module.htm)** — the *same panel* WhisPlay used (240×280, IPS, ST7789V2 driver chip), sold as a bare module on a **20cm GH1.25 8-pin cable** instead of a rigid stacked board. ~28×33mm active area, landscape-leaning (~1.17:1) orientation, `luma.lcd`/`ST7789` driver notes. Confirmed via Waveshare's own product page and wiki (see Reference).

**Two-build plan, as of 2026-09-16: the 2" panel is what's actually being built first, with the 1.69" kept for a planned second, smaller build after.** Matt has a used Pi Zero board, encoders, and a speaker already in hand for that second build — a few more components still needed, not yet spec'd out as its own parts list. The **[Waveshare 2inch LCD Display Module](https://www.waveshare.com/2inch-lcd-module.htm)** (240×320, IPS, ST7789V driver — same chip family, bigger active area, ~30.6×40.8mm) is now physically installed on the primary build and confirmed working end-to-end (driver swapped in `station_browser.py`/`ia_favorites.py`, both apps redrawn to use the full width — see `software/`'s own history for that work). Real, useful finding from getting both panels in hand: **they're pin-compatible** — identical 8-signal wiring (confirmed against Waveshare's own wiki PDF for the 2", saved in `research/`), so the two builds don't need separate wiring plans, just a different module on the end of the same cable.

**Wiring** (both panels, identical): 8 signals total — SCLK, MOSI, CS, D/C, RST, backlight, plus VCC and GND. Standard, well-documented SPI pattern (confirmed against Adafruit's guides for the same class of display, and independently against Waveshare's own pin tables for both specific modules) — no new driver risk beyond what was already assumed under WhisPlay. One real deviation from Waveshare's own stock default on both panels: backlight moves from their default GPIO18 to GPIO22, since GPIO18 collides with the WM8960 HAT's I²S bit clock — see `site/pinout-map.html` for the confirmed pin table.

**This also eliminates the "wire before stacking" workaround entirely.** Nothing forces an assembly order anymore — the display was the only thing whose position mattered, and it's no longer stacked on anything.

### Audio — Waveshare WM8960 Audio HAT

Now sourced separately from the screen: **Waveshare WM8960 Audio HAT** (~$15, no display, no mics, no LED — audio codec only). Its physical position doesn't matter the way the screen's did — nothing needs to see it or reach it — so it stacks normally on the GPIO header with no screen-position conflict, regardless of header type.

**Open risk carried forward, unresolved:** exact GPIO pin usage for this specific board hasn't been verified against source the way WhisPlay's was. Confirm before ordering.

### Voice Control — Considered, Not Decided, Now Costs More

With WhisPlay dropped, the dual microphones it would have provided for free are gone too. Voice control (see the original reasoning: cloud Whisper transcription → fuzzy-match against station names/genres/tags, not a full conversational chatbot) would now need a **separate mic module** as well, on top of the cloud-API dependency already flagged as cutting against this device's self-sufficiency principle. Was already "not decided"; now a further-out consideration than before, not a closer one. No change to the underlying reasoning, just a higher bar to actually pursuing it.

### Parts List

| # | Component | Purpose | Est. Cost | Source |
|---|-----------|---------|-----------|--------|
| 1 | Raspberry Pi Zero 2W | Compute + WiFi + Bluetooth | $15 | raspberrypi.com |
| 2 | Waveshare WM8960 Audio HAT | Audio codec only — stacks normally, position doesn't matter | ~$15 | waveshare.com (confirm exact product page) |
| 3 | Waveshare 1.69" LCD Display Module | Screen — cabled (20cm GH1.25 8-pin), mounted independently at the front panel | ~$15 | waveshare.com/1.69inch-lcd-module.htm |
| 4 | PiSugar S, 1200mAh | Battery (back contact, no GPIO conflict) — real runtime ~2–3 hrs, not the 8–10 hrs the originally-speced 3 Plus assumed | ~$30 | pisugar.com |
| 5 | Speaker driver, mono — **evaluating 2" sq. vs. Dayton Audio PC83-8 3" (both ordered, leaning 3")** | External speaker, wired to WM8960 HAT's audio output | ~$3–15 | Amazon |
| 6 | KY-040 rotary encoder ×2 | One for browse/select/back, one for volume + BT selector entry | $10 | Amazon |
| 7 | **ABS plastic knobs ×2, 6mm D-shaft (ordered 2026-09-06)** — material changed from originally-speced machined aluminum, a deliberate choice, not yet reconciled with the rest of the design language | Edge-mounted; diameter not yet confirmed against the 30–35mm target | ~$18 | Amazon (MECCANIXITY) |
| 8 | Panel-mount momentary button (optional) | No onboard button to piggyback on anymore (WhisPlay dropped) — a plain free-pin assignment like the encoders, not a parallel-wire trick | $3–5 | Amazon |
| 9 | GPIO hammer header (standard height, no-solder) | No special height requirement now that the screen isn't stacked — a plain standard header for the WM8960 HAT + encoder/display wiring | $6 | Adafruit #3662 |
| 10 | MicroSD card 32GB | Pi OS + software | $8 | Amazon |
| 11 | USB wall adapter, genuine 5V/2.5A+ actual output (USB-C or USB-A, plus a USB-to-micro-USB cable for the bare board's power port) | Powers the bare board directly during bring-up/dev, and charges the PiSugar S once assembled — **confirmed 2026-09-07: a plain iPhone charger fell back to an unreliable low-current profile with a non-PD cable and crashed the board mid-SD-write (kernel oops in the SD host controller); a dedicated 2.5A-rated supply fixed it immediately.** Don't assume any phone charger is sufficient — verify actual rated output, not just what brick is lying around | $8–12 | Amazon |
| 12 | Female-to-female jumper wires | Encoders, button, display → GPIO | $8 | Amazon |
| 13 | MicroSD USB reader | Writing Pi OS image | $8 | Amazon |
| 14 | Solid walnut block | Hand-carved enclosure body | ~$15–25 | local hardwood supplier |
| 15 | Acrylic sheet (cut to size) | Front panel over the control cluster, decal with a window cut for the screen | ~$5–10 | Amazon / hardware store |
| 16 | Silver decal/vinyl, cut with a window over the screen | Applied to the inside of the acrylic | ~$5 | Amazon / sign shop |
| 17 | Misc (standoffs, wire, screws) | Assembly | $10 | Amazon |
| | **Total** | | **~$200–225** | |

### Assembly — No Special Order Required

With the screen decoupled from the header entirely, the "wire before stacking" workaround this section used to describe is no longer needed — nothing about assembly order matters anymore, because nothing critical is stacked on top of anything else:

```
WM8960 Audio HAT  ← GPIO header (audio codec; position doesn't matter,
                     nothing needs to see or reach it)
  └── speaker out ────────────→ speaker driver, TBD size (mounted in enclosure)
Pi Zero 2W        ← compute
PiSugar S         ← back contact pogo pins (battery)
  └── USB-C ─────────────────→ charging port (enclosure wall)

Display (cabled, 8-pin GH1.25) → mounted independently at the front panel,
  wired to GPIO via the included cable — fully decoupled from the stack

Browse encoder    → jumper wires → board pins 29/31/32 (+ VCC/GND)
Volume encoder    → jumper wires → board pins 33/36/37 (+ VCC/GND)
Button (optional) → jumper wire  → any free GPIO pin (+ GND) — no longer
                     a parallel-wire trick, just a plain assignment
```

### Audio Routing

| Output | How | Use case |
|--------|-----|---------|
| Enclosure speaker | PH2.0 JST → 2" sq. driver | Table, deck, kitchen |
| AirPods | Bluetooth A2DP | Wireless earphones |
| BT speaker | Bluetooth A2DP | Marshall Willen, Tribit, etc. |
| 3.5mm jack | WM8960 HAT headphone out | Wired headphones / small powered speaker (volume control not yet wired in software) |

### Enclosure — Solid Wood, Layered Construction — **UNDER RECONSIDERATION (2026-09-07)**

**The material and fabrication method below are no longer settled.** A more traditional built-box method, and a different material than walnut, are both under active consideration — not yet laid out enough to spec or replace the section below. Everything that follows (the layered-carving method, the decal-behind-acrylic screen window, the speaker/knob placement drawing) assumes the walnut approach and may not survive this reconsideration. Kept below as the last fully-specified version, not as the current plan. See Open Questions.

Not a purchased extrusion box, and not a solid block hollowed freehand — that's a real skill (closer to router-table or CNC work) and not the right first fabrication project for someone inexperienced with these tools. Instead: **build the cavity from several thinner layers of walnut**, each with a shape cut from its middle, stacked and glued to the target depth, capped front and back. A Sonicrafter-style oscillating multi-tool's plunge-cut blade is well suited to cutting each layer's internal opening — a controllable, straight-line task, not freehand sculpting. A Dremel becomes a detail tool at that point (edge cleanup, the screen window, speaker grille holes), not the primary material-removal tool. A grinder handles rougher shaping/sanding of the outer profile. **Practice the layer-cutting technique on scrap pine or plywood before cutting the actual walnut** — mistakes on a test layer are cheap, mistakes on the final material aren't, especially with both money and time scarce right now.

The front is still the serviceable panel: an acrylic sheet, screwed on (not glued, for SD card / battery access), with a **silver decal applied to the inside of the acrylic** — protected from wear, reads as a brushed-metal faceplate. This physically reproduces the app's own design language: wood cabinet wrapping the outside, inset silver faceplate behind glass.

**The decal has a precise window cut into it, sized to the screen's active area** — the LCD displays through clear acrylic there, while the decal covers the rest of that panel as a brushed-metal surround, like a real instrument bezel around a display window. Registration between the cutout and the screen needs to be tight when it's actually cut.

**The decal-and-acrylic panel covers only the screen zone, not the speaker.** A speaker grille needs open holes for sound to pass, which a decal can't provide. The speaker zone stays bare wood with drilled/punched grille holes — also closer to the CCrane reference, where wood is visible around an inset control cluster rather than covered by it.

**Both knobs live on the short edge, not the front face** — confirmed against an actual CCrane unit, whose knob is barely visible from the front at all.

```
FRONT FACE                            SHORT EDGE (right)
┌────────────────┬────────────┐       ┌──────────┐
│                 │  ┌──────┐ │       │  ( ⬤ )   │ ← browse
│    speaker      │  │screen│ │       │  (click)  │
│  (bare wood,     │  └──────┘ │       │           │
│   drilled        │  (window  │       │  ( ⬤ )   │ ← volume
│   grille)        │  cut in   │       │  (click)  │
│                 │  the decal)│       └──────────┘
└────────────────┴────────────┘
```

**Cavity dimensions (interior):** Resized 2026-09-07 — 6"W × 3"H × 2.5"D, up from 5" × 2¾" × 1¾".
- **Width:** 6" — generous headroom past what mono + the 1.69" display need; not fixing an active blocker, just room to revisit a bigger screen later without a fight
- **Height:** 3" — resolves the two-knob edge-fit question below: matched 30–35mm knobs side by side didn't comfortably fit 2¾", now they do
- **Depth:** 2.5" — resolves the 3" speaker depth-block: real driver depth (Dayton Audio PC83-8 at 50mm, Shutao 3" at 52mm) exceeded the old 44.5mm interior depth; 63.5mm now clears either with margin. Still mono 2" as speced, but the 3" option is no longer physically ruled out if reconsidered

**Outer blank to source:** ~6⅜" × 3⅜" × 2⅞" (adds ~3/16" wall thickness per side; only the front opens, back stays solid)

A tube/cylinder shape was considered and dropped in favor of this carved-block approach. E-ink was also considered and dropped — see Display above.

### Pin Map — Mostly Confirmed

WhisPlay's fixed 18-pin claim no longer applies — dropping it frees significantly more of the header than before. Encoder pins and the WM8960 HAT's pins are both confirmed against real source (the HAT's actual device tree overlay, `wm8960-soundcard.dts` from waveshareteam/WM8960-Audio-HAT on GitHub, checked 2026-09-06 — I²C on GPIO2/3, I²S on GPIO18/19/20/21, matching the pattern originally guessed from WhisPlay's convention). Only the display's pins below remain a reasonable proposal, not something pulled from a source file.

| Pin | BCM | Claimed by | | Pin | BCM | Claimed by |
|-----|-----|-----------|---|-----|-----|-----------|
| 1 | 3.3V | Power — encoder VCC tie-in | | 2 | 5V | unused (PiSugar powers the Pi via back-contact pogo pins) |
| 3 | GPIO2 | WM8960 HAT — I²C control (confirmed) | | 4 | 5V | unused |
| 5 | GPIO3 | WM8960 HAT — I²C control (confirmed) | | 6 | GND | free |
| 7 | GPIO4 | free | | 8 | GPIO14 (TXD) | free — UART, keep in reserve (serial console debug) |
| 9 | GND | free | | 10 | GPIO15 (RXD) | free — UART, keep in reserve |
| 11 | GPIO17 | free — no onboard button to piggyback on anymore; available for the optional button | | 12 | GPIO18 | WM8960 HAT — I²S bit clock (confirmed) |
| 13 | GPIO27 | proposed — display RST | | 14 | GND | free |
| 15 | GPIO22 | proposed — display backlight | | 16 | GPIO23 | free |
| 17 | 3.3V | Power — encoder VCC tie-in | | 18 | GPIO24 | free |
| 19 | GPIO10 | proposed — display SPI MOSI | | 20 | GND | free |
| 21 | GPIO9 | free (display doesn't need MISO — write-only) | | 22 | GPIO25 | proposed — display DC |
| 23 | GPIO11 | proposed — display SPI SCLK | | 24 | GPIO8 | proposed — display SPI CE0 |
| 25 | GND | free | | 26 | GPIO7 | free |
| 27 | ID_SD | reserved — EEPROM ID, do not repurpose | | 28 | ID_SC | reserved — EEPROM ID, do not repurpose |
| 29 | GPIO5 | Browse encoder — CLK | | 30 | GND | Ground — encoder GND tie-in |
| 31 | GPIO6 | Browse encoder — DT | | 32 | GPIO12 | Browse encoder — SW (click) |
| 33 | GPIO13 | Volume encoder — CLK | | 34 | GND | Ground — encoder GND tie-in |
| 35 | GPIO19 | WM8960 HAT — I²S frame clock (confirmed) | | 36 | GPIO16 | Volume encoder — DT |
| 37 | GPIO26 | Volume encoder — SW (click) | | 38 | GPIO20 | WM8960 HAT — I²S data in (confirmed) |
| 39 | GND | free | | 40 | GPIO21 | WM8960 HAT — I²S data out (confirmed) |

**Real headroom increase from dropping WhisPlay:** roughly a dozen pins that were locked up in unused RGB LED, onboard button, and other WhisPlay-specific functions are now genuinely free — including pin 11/GPIO17 for the optional button, no longer dependent on piggybacking off an onboard switch that doesn't exist anymore.

**Resolved 2026-09-06:** WM8960 HAT pin usage confirmed against its device tree overlay — it does follow the guessed I²C/I²S convention, so the display pin proposal above stands unchanged. Still open: the display pins themselves remain a proposal, not confirmed the same way.

---

## Platform — App Selector & Future Apps

New as of 2026-07-16: this device isn't a single-app Left of the Dial companion. It's a small platform that can launch between multiple long-play, low-interaction audio apps. The volume encoder's click is the entry point.

### System Selector

An iPod column-view menu, reached by clicking the volume encoder (short click vs. long-press as the trigger gesture is still undecided):

```
SYSTEM SELECTOR (column view)
├── Apps
│   ├── Left of the Dial   → its own treetop: Presets / Browse / Starred
│   └── No Tape Left Behind → its own treetop: RCD Favs / Favorites / Browse
└── Bluetooth / Audio Settings
```

The browse encoder navigates *within* whichever app is active. The volume encoder's click is a global jump straight to the System Selector from anywhere — not something reached by backing out through an app's own navigation. That keeps each app's back-stack simple; it never needs to know the system level exists.

### App Module Contract

Both apps already independently converged on the same three-tier pattern — a curated list, a personal list, and the full catalog:

| | Curated | Personal | Full catalog |
|---|---|---|---|
| **Left of the Dial** | Presets | Starred | Browse |
| **No Tape Left Behind** | RCD Favs (`rcd-favs.json`) | Favorites (`favorites.js`, localStorage) | Browse (`discover` mode) |

That convergence is worth treating as the formal contract for any future app module: a content index, those three tiers, and a visual theme. If a future app can't be described that way, it doesn't fit this device cleanly.

### No Tape Left Behind — Hardware Port

Confirmed by reading the actual project (`/Users/mkudlacz/Projects/Internetarchiveplayer/`), not assumed:

- It's a PWA that turns any Internet Archive audio collection into a player. Default collection `aadamjacobs` — Chicago live music recordings. **The collection ID is already user-configurable** — this app was built collection-agnostic from the start.
- Index size: ~2,500 items, ~200KB, single-shot fetch (`rows=9999`) from IA's `advancedsearch.php`. An order of magnitude bigger than Left of the Dial's ~101 stations.
- Design language: dark, minimal, amber accent (`#c8902a`) — SoundJam-era iTunes influence. Close in spirit to Left of the Dial's own amber palette, even though the two web apps were deliberately kept visually distinct from each other (see [[design-system]] in the app-side memory).
- **Playback model differs from Left of the Dial's, simplified to classic-iPod behavior.** Left of the Dial streams one indefinite internet-radio URL. No Tape Left Behind's queue doesn't need general reordering or persistent management on-device — selecting a show/artist/collection in SELECT MODE sets the queue to that collection's contents, playback proceeds sequentially through NOW PLAYING, and it ends when the collection does. This fits the existing SELECT MODE → NOW PLAYING transition without a separate queue data model. Proposed mapping: browse encoder **turn** during NOW PLAYING (currently undefined for Left of the Dial, which has nothing to skip within) becomes prev/next track skip for queue-based apps.
- **Optional, not required:** a long-press on a list item in SELECT MODE — mirroring the web app's own long-press gesture — for "play next" / "add to queue" instead of replacing playback immediately. A third gesture on the browse encoder, deferred rather than committed.
- Now Playing content differs too: Left of the Dial shows callsign/frequency; this app's equivalent needs artist/venue/date (`title`, `creator`, `date`, `coverage` fields from the IA metadata).

### Remote Rich Control (HomePod-style)

The device's own screen and two-encoder input are never going to match the web apps' full browsing depth — faceted artist/venue/year views, full search, real queue management. Rather than trying to cram that onto hardware, a phone or computer can be the rich control surface, the device just plays: browse and queue from Apple Music on your phone, HomePod does the audio. Concretely, this is the same "My Radio" browser panel already logged in Left of the Dial's own backlog — WebSocket to `leftofthedial.local` — but scoped up from "push/pull favorites" to "see what's playing, browse the full catalog with each web app's actual existing UI, and remotely command play-now / play-next / add-to-queue."

This directly de-risks the Browse-at-2,500-items problem below: on-device Browse doesn't have to solve full-catalog browsing by itself if remote control is the real answer for depth. It still probably wants *some* sensible on-device subset for when a phone isn't handy, just a much lower bar than "make 2,500 items scroll well with a knob."

**Concrete shape, 2026-09-13 — three separable pieces hiding under "found local devices, show the mirror, maybe control it," with very different amounts of new work behind each:**

1. **Mirror view in the web app — nearly free.** `mirror.py` already writes every LCD frame to `~/mirror.png`, served today by a plain `python3 -m http.server 80` (port 80, the default — no port number needed in the URL, moved off 8000 2026-09-19 via `setcap` so it doesn't need root) and polled by the standalone `mirror_viewer.html`. Left of the Dial's "My Radio" panel can do the identical polling `<img>` trick inline — no new device-side code required at all.

2. **"Found local devices" — the discovery half has a real ceiling, worth naming before it's assumed away.** A static web app (Cloudflare Pages, no backend) cannot actually scan the LAN for devices — browsers don't expose raw UDP/multicast/mDNS browsing to JS, by design, for security reasons. What *does* already work, confirmed this session from both a Mac and an iPhone: plain `.local` mDNS hostname resolution through an ordinary `fetch()`/`<img>` request, transparently, no extra code needed. So "discovery" in practice means: try `rcd-mach1.local` automatically, and fall back to a manually-entered host/IP saved in `localStorage` if that fails — exactly the "manual IP fallback" the WebSocket backlog entry below already anticipated, just reused for the mirror. True multi-device LAN scanning isn't achievable from a static web app no matter how the device-side API is designed; if that's ever genuinely needed (more than one physical device), each device would need its own configurable hostname and the app would remember a small saved list, not auto-discover one.

3. **Control API — this is the actual new device-side work.** A small local endpoint on the Pi exposing:
   - `GET /state` — the same information already computed and drawn to the LCD every frame (active app, current station/track, live/not-available status, volume, mute), just serialized as JSON instead of pixels
   - A handful of commands matching what's already named above: play station/track by index, next/prev, volume, mute
   - Polling `/state` once a second (same pattern the mirror already uses) is a perfectly good v1; push over WebSocket is a real upgrade later, not a requirement to ship

**Two decisions this forces that are genuinely open — not defaulted here, flagging rather than picking:**
- **Trust model.** Nothing in this project has any auth anywhere yet — SSH is password-only, the mirror server is wide open on the LAN — and that's been fine so far because everything exposed has been either read-only or physically local. A command API that can actually control playback is the first piece meaningfully more sensitive than that. Probably still fine to just trust the LAN for a v1, but that's a call worth making on purpose once, not sliding into by default.
- **V1 control scope.** Full parity (station/track select + skip + volume + mute) vs. a smaller first cut (station select only, say). This also revives the still-unresolved shared-shell-vs-per-app-API question in Open Questions below — this feature is what actually forces that architecture decision to get made rather than deferred again.

### Content Tiers — Curated / Discovery / User Favorites (future, not spec'd)

Matt's direction, 2026-09-13, still forming — recorded here as a real destination, not a plan to build yet. No Tape Left Behind currently has exactly one tier on-device: a single hardcoded curated list (`FAVORITE_IDS`, Matt's own ~350 shows). The NTLB web app already has a richer shape — curated favorites, a Discover mode over the full collection, and per-browser user favorites — and Matt wants Mach 1 to eventually grow toward that same three-tier model: curated list (as now), Discovery (browse the full ~3,373-item collection, not just the curated subset), and the ability for a user to build their own favorites — ideally interactable/creatable on the device itself, with the web app's nicer browsing UI as one way to *build* those lists too.

**Explicitly called out as a real step toward this, not incidental:** the venue/track-title parsing work done 2026-09-13 (see `extract_venue`, `extract_tracks` in `software/ia_favorites.py`) had to be made robust against genuinely inconsistent real-world IA metadata formats precisely because it can't assume a hand-picked, pre-vetted list — that's exactly the bar Discovery mode would need anyway, so it generalizes for free.

**Four real open snags, surfaced but not resolved:**
- **No sync mechanism exists yet, and it's not obvious.** NTLB's own favorites live in browser `localStorage` with zero backend — its current "sync" is a manually-exported/pasted URL hash (`encodeFavsHash`/`decodeFavsHash`), not a live sync. Getting a web-app-built favorites list onto the device means either carrying that hash over manually (extending the existing "Restore Starred" pattern this project already has), or building real shared storage, which neither app has today.
- **Single-user or multi-user, undecided, and it changes the shape a lot.** "Users" plural implies genuinely different people each with their own list; a single evolving list that's just Matt across devices is a much simpler problem. Worth deciding early since it drives whether "sync" means one list or N.
- **Discovery at device scale is a bigger number than the curated case.** The one-time venue-cache cost fixed the same day (see Software Updates) was for ~350 shows; the full collection is ~3,373 — roughly 10x if Discovery mode tried to eagerly precompute venue for everything the way the curated list does now. Would need to be lazy/on-demand per-show instead, not a reuse of today's eager-cache pattern.
- **On-device favoriting is a new interaction, not just a data change.** Something like long-press-to-favorite while browsing Discovery, on hardware whose entire input vocabulary today is two rotary encoders' worth of turns/clicks.

**Concrete shape for the Discovery tier specifically, per Matt 2026-09-13 — logged, explicitly not built.** A menu sitting above the existing Artists level, offering Discover-style categories: Popular in the Archive, Favorites (the existing curated list), New to the Archive (shows added in the last 30 days), each organized by Artist / Artists / Years — i.e., the same Artist → Year → Show hierarchy `ia_favorites.py` already has (see the Years tier added the same day), just fed from a different underlying set depending on which category is picked, rather than always the fixed `FAVORITE_IDS` list. "Popular" and "New" both need data the app doesn't currently fetch at all (a popularity ranking across the full collection, and a way to filter by add-date) — real, unscoped work, not a small addition to what's there. Matt was clear this is future/backlog, not something to build alongside tonight's fixes.

### OS-Layer Backlog — Manager Services & Device Basics (logged 2026-09-30, none built)

Matt's software-first list while the enclosure is still undecided. These all live *below* the three apps — the always-on layer (`launcher_server.py`, the mirror, the systemd units — see `software/README.md`) rather than any one app. The WiFi manager is the anchor; the rest are the same shape of problem (a phone-facing UI over a system service) and likely share one small web front end.

1. **Headless WiFi manager** *(first logged 2026-09-23, earlier only in project notes — added here so the list is in one place).* Use `nmcli connection add/modify`, never hand-edited `.nmconnection` files (see the failed `pico` edit, 2026-09-24). A bad "join" can drop the very connection the UI runs over — the design has to survive that. **Full on-device spec drafted 2026-10-05 — see below**, which also absorbs the "First-run WiFi setup" item from `BACKLOG.md` (same app covers both).
2. **Storage view** *(new).* Show SD capacity, space used, and a per-app breakdown, in the manager layer. Today: 57G card, ~6.1G used; the one big consumer is Pocket Protest's `~/audio` (~2.4G); everything else is small (caches, fonts/drivers, logs). Mostly `df` + `du` over known per-app paths — a per-app *attribution map* (which directories belong to which app) is the real design work, since it doesn't exist yet. **This is a prerequisite for the next item**, not a nice-to-have. **First cut shipped 2026-09-30:** read-only `GET /storage` on the launcher (port 8002) plus a stacked-bar panel on the mirror page, bucketing the home directory by app (filename patterns in `launcher_server.py`'s `STORAGE_BUCKETS`) and calling the rest "System"; verified against `df` on the Pi. Not yet: per-folder drill-down, a download-queue view, or a low-space warning.
3. **Download a show/track to local storage** *(logged 2026-09-24 in project notes, not previously in this README).* NTLB has no local-audio layer at all — `play_track()` hands `mpg123` the Internet Archive URL directly; nothing is written to disk. Pocket Protest, by contrast, already plays from local files. Open: storage budget and eviction policy, per-track vs. per-show, where "downloaded" state shows in the UI (row icon vs. a treetop "Downloaded" tier), and whether it works from Discover. The storage view above is what makes any of those answerable.
4. **Boot feedback.** Something on the LCD (logo/splash or a simple "starting…" state) so the user knows the device is live during boot rather than facing a dark screen. Real hazard to design around: the display is a single SPI/GPIO resource, and the old `launcher.py` died on exactly this kind of hand-off (a vendor driver whose SPI handle can't be re-acquired after release — see git history). So a splash must either be drawn by something that never gives the display back to a second owner, or be fully released before an app starts; not decided. Also open: how the splash relates to the existing backlight auto-sleep, and to the Boot-to-Play options above.
5. **3.5mm jack listening.** The jack is physically functional but volume does nothing on it. **Verified 2026-09-30:** the WM8960 exposes separate `Speaker` and `Headphone` ALSA controls (Headphone range 0–127, currently ~86%), and the apps only ever set `Speaker` (e.g. `station_browser.py` `amixer sset Speaker ...`). So the likely fix is making the apps' volume path drive `Headphone` (or both) — not yet tested. Open questions: output selection (manual toggle vs. auto-detecting a plug — whether this HAT reports jack insertion hasn't been checked), whether the logical 0–100 remap (hardware-inaudible bottom half hidden, see project notes) applies to the headphone range too, and a safety look at maximum headphone level. Decided 2026-09-30: the jack is exposed in the enclosure (the Mk.2C description, comparison table, audio-routing table and `site/spec-sheet.html` were updated to match; the old "No 3.5mm jack in v1" claim is gone).
6. **Bluetooth audio-out manager.** Pair/connect/forget a Bluetooth speaker from the same manager UI and route playback to it (A2DP). Concept already exists in this README as the "Bluetooth / Audio Settings" System Selector branch and the Bluetooth Speaker Pairings table; this makes it a real managed service. Open: audio routing on this stack (the apps call `mpg123`/`mpv` against ALSA directly — sending to a BT sink likely means introducing PipeWire/PulseAudio or an ALSA-bluealsa path, not yet investigated), reconnection behavior at boot, and how BT interacts with the 3.5mm/speaker selection in item 5 (probably one "output" chooser, not two features).

*Items added after 2026-09-30 (reliability, setup/handoff and remote support, time/network, audio, dashboard) live in `BACKLOG.md`; parked ideas live in `BRAINSTORM.md`.*

### On-Device WiFi Setup — spec drafted 2026-10-05; `wifi_setup.py` built 2026-10-09, Connect blocked on a permission

**Status 2026-10-09:** the app exists and is reachable through System Selector's "Wifi" folder (Matt redirected the build here mid-stream: "put that part on hold and just build the wifi manager as its own app... isn't that the best first test?") rather than through the boot-trigger described below, which is explicitly on hold. Scanning and the network list (signal bars, lock icon, a gold dot marking the already-connected network) work and are verified on-device. **Connect does not work yet**: `rcd_admin` lacks NetworkManager authorization (`nmcli connection up k-net` fails "Not authorized to control networking," confirmed directly) — needs a polkit rule scoped to `org.freedesktop.NetworkManager.*`, drafted but not installed (a security-sensitive change, needs Matt to run it or explicitly approve it in-session). See `BACKLOG.md` for the current single source of truth on this item's status; the rest of this section is the original spec, largely still accurate for what's built and what's still ahead (the boot trigger, in particular).

Matt, 2026-10-05: "couldn't we just trigger the app to run onboard the device if there's no wifi connection?" — this directly resolves the first-run spec's open question ("through what channel do credentials reach a device with no peripherals and no network yet?") that a phone-facing browser UI can't answer on its own, since a browser path needs the device already reachable on a network. The channel is the device's own screen and encoders. One app, `wifi_setup.py`, covers both the first-connection case and ongoing management — collapses the "Headless WiFi manager" item above and `BACKLOG.md`'s separate "First-run WiFi setup" item into a single build.

**Trigger.** `launcher_server.py`'s boot block (`if running_app_name() is None: ... start_app(last)`) gains a WiFi check before that resume: wait a short timeout for a known network to auto-associate (`nmcli -t -f ACTIVE,SSID dev wifi` — any `ACTIVE:yes` row), and if nothing's associated by then, `start_app("wifi_setup")` instead of `last`. `last_app.json` is untouched, so the normal app resumes once setup finishes or is cancelled. Checking association, not full internet reachability — a known network with no internet is a separate, later problem (see Network status item). Also addable to `APPS` for on-demand launch (mirror button or a menu item) so it doubles as ongoing management, not just a boot gate.

**Screen flow**, same architecture as the other three apps (self-contained script, two rotary encoders, PIL over `mirror.wrap`, port 8001 control API):
1. **Scanning** — "Scanning for networks…", `nmcli dev wifi list` (rescan first).
2. **Network list** — Browse-encoder list sorted by signal, reusing the existing gold-highlight scrolling-list idiom. Each row: SSID, a hand-drawn signal-bars glyph (same no-icon-font PIL-primitive technique as the volume panel's speaker icon), a lock glyph if secured. A "Rescan" sentinel row at the top, same idiom as the Play All/Shuffle All sentinels elsewhere.
3. **Password entry** (secured networks only — open networks skip straight to Connecting) — **arcade high-score style**, not a keyboard grid: one character slot at a time, cursor flashing under the active position (classic Pac-Man "AAA" initials screen). Browse encoder rotates through an ordered character set for that slot (lowercase first, then digits, then uppercase, then a handful of symbols — ordered for the common case to keep the average scroll short); Browse-click confirms the character and advances the cursor. `DEL` and `END` are fixed entries in the wheel, not separate buttons. Volume encoder (idle on this screen, nothing playing) nudges the cursor left/right along the string-so-far to fix an earlier character without re-scrolling past everything after it. Already-confirmed characters show masked; the character currently being dialed in is shown live since you're actively choosing it — same reveal-then-mask convention as a phone keyboard, just one character at a time.
4. **Connecting** — "Connecting to {SSID}…", `nmcli device wifi connect "<ssid>" password "<pw>"`. Success: brief confirmation, then the launcher's boot continuation proceeds. Failure (bad password / timeout): error message, back to password entry pre-filled (fix a typo) or back to the network list.

**Scope for v1 — explicitly deferred**, matching this project's established pattern of shipping the narrow case first:
- No hotspot/AP mode (already decided 2026-10-01 — this design is exactly what makes that decision workable rather than a gap)
- No Bluetooth handoff or SD-card-preseeded-credentials path — those stay the documented fallback for the friend-handoff case, where a long password on two encoders is genuinely painful regardless of entry style
- Boot-time check only, not live mid-session disconnect detection (separate from the still-open Network status item below)
- No saved-profile management (forget/rename) in the UI — `nmcli connection show`/`delete` by hand remains the fallback, as today

**Open, needs Matt's call before building:**
- Exact boot timeout before falling into setup mode
- Whether setup can be cancelled/skipped outright (boot into the chosen app offline anyway) for someone who doesn't want to deal with it right now

### Open Questions — Platform Layer

- [x] Trigger gesture for the System Selector — **decided and shipped 2026-10-05: long-press of the Back button** (Matt), not the volume encoder. `software/system_selector.py` is a real on-device app now — iPod-style list of the three apps, selecting one calls the same `/start/<app>` the mirror page's buttons already use. Not yet listed there: WiFi Settings, once `wifi_setup.py` exists.
- [x] Does audio keep playing while an app's Browse list is open? **Yes, in practice (2026-09-30)** — all three apps keep playing while you browse, and each shows a "Now Playing" row at its root to jump back. (The original question was about an on-device System Selector, which was never built — see the first item.)
- [x] Does switching apps stop the previous app's playback? **Yes — stop-on-switch, as built (2026-09-30):** `launcher_server.py` signals the running app to exit cleanly and waits for it before starting the next one.
- [ ] Does each app remember its own last position (station/track + scroll depth) independently when you switch away and back? Proposed yes, not confirmed. **Status 2026-09-30:** at *boot* the last app reopens (via `last_app.json`) at its root, not mid-browse — Matt confirmed that's the intended behavior. Switch-away-and-back position memory is still undecided.
- [ ] **Browse at 2,500 items — de-risked by Remote Rich Control (see above), not fully solved.** On-device Browse can stay a modest subset (recent/curated/alphabet-jump) since a phone/computer is the real answer for full-catalog depth. Exact on-device subset still undecided.
- [x] Queue-vs-stream shell conflict — resolved conceptually: queue-based apps use classic-iPod "play through the selected collection" behavior, no persistent queue management needed on-device (see the Playback Model note above)
- [ ] Browse-encoder turn during NOW PLAYING as track-skip for queue-based apps — proposed, not confirmed (Left of the Dial has nothing to skip, so this only activates for apps like No Tape Left Behind)
- [ ] What happens when a queue reaches its end — stop and return to SELECT MODE automatically, loop, or idle in NOW PLAYING? Not decided
- [ ] The "My Radio" browser panel now needs to expose playback state, a live screen mirror, and accept play-now / play-next / add-to-queue commands, not just sync favorites — concrete shape spec'd under Remote Rich Control above (2026-09-13). **Status 2026-09-30:** a v1 with full parity was built 2026-09-13 (port 8001 per app: next/prev/select/back, volume up/down, mute, `/state`) and is used from the mirror page. Left of the Dial's own backlog entry updated to match; still open there: trust model for the command API, and exact v1 control scope
- [ ] Is the device software actually structured as a shared shell (encoders, playback, BT, WiFi, the generic treetop→list→select→now-playing pattern) with pluggable per-app modules (content index, three tiers, theme, remote-control API), or is that too ambitious for a v1 build? **Status 2026-09-30:** in practice it's three separate app scripts plus a thin always-on launcher (`launcher_server.py`) and a mirror — only Pocket Protest has a split `core.py`/`render.py`; WiFi/BT would be new manager services beside the launcher, not a shared shell. Not formally decided — this is a real software architecture commitment, not just a UI one

### Future App Modules

Given No Tape Left Behind is already collection-agnostic, the strongest, most concrete future-apps path is: **the same app module, pointed at different Internet Archive collections** — other live-music archives, old-time radio drama, field recordings, historical speeches, netlabel/ambient collections. That's not a new app to build, just new configuration of one already-built module.

Beyond that, the category worth watching for is anything **free, web-based, and built for long, low-interaction listening** rather than active selection — genres of source, not specific verified products yet:
- Other Internet Archive audio collections (see above — already supported)
- College/community radio archives of past broadcasts, as distinct from Left of the Dial's live streams
- Long-form DJ mixes or netlabel catalogs with permissive licensing
- Anything with a stable, fetchable index and no login — the same constraint that makes Left of the Dial and Internet Archive both work here

Nothing in this list is vetted the way Left of the Dial and No Tape Left Behind are — flagging as a direction, not a commitment.

---

## Software Updates — Keeping Deployed Units Current

A requirement, not just an idea: once a unit ships — especially the Mach 1 gift build, which will live in someone else's home with no physical access afterward — it needs a way to receive new features and fixes without Matt visiting it in person.

**Content/data updates are already solved.** Station lists, favorites, the Internet Archive index — the device already fetches these over WiFi from live sources. New stations or archive content reach a deployed unit automatically, no code change required on-device.

**Code/feature updates are not yet solved.** The actual Python application — interaction model, encoder handling, screen rendering, whichever boot-flow option gets chosen — lives on the device's SD card. A new capability (dwell-to-play, say) is new code, and fetching JSON over WiFi doesn't deliver that. This needs a real, separate mechanism.

**Proposed shape, same underlying idea as the data updates, applied to the app itself:**
- Device periodically checks a version marker on a server Matt controls (a plain version file is enough)
- If out of date, pulls new application code (`git pull` from a repo, or a release archive) and restarts the service running it
- Checked and applied when idle — silent, background, doesn't interrupt active listening, consistent with the "no futzing" philosophy already governing the interaction model

**Two refinements to build in from the start, not bolt on later:**
- **Staged/gated release** — Matt tests a new version on his own prototype first, only flips a "this version is stable" marker once confident. Not every commit going live immediately on a friend's unit mid-listening-session.
- **Fail-safe rollback** — if a new version crashes or fails to start, automatically revert to the last known-good version. No SSH-in fallback exists for a non-technical friend three states away; an update that breaks something has to fail safe on its own.

### Open Questions

- [ ] Where does the version marker / release server live — same Cloudflare Pages deployment as the app, or something separate?
- [ ] What exactly triggers an update check — boot, a periodic timer, both?
- [ ] How is "idle" detected for silent background updates — no encoder input for N minutes, nothing playing, or both?
- [ ] Rollback mechanism specifics — keep the last-known-good version on disk and revert on crash-loop detection? Not designed yet, just required in principle.

---

## Mk.1 — Desktop (Simpler Option)

Desk/shelf unit. AK2515 VFD handles spectrum in hardware. Wall powered. BT audio to nearby speaker.

**Key issue resolved:** Pi Zero 2W has no native 3.5mm. Audio to AK2515 best handled by a **PCM5102 I2S DAC board** (~$5) on the GPIO header. Tiny board, no USB conflicts, clean analog signal out to AK2515 3.5mm AUX in.

**Parts over Mk.2A:** AK2515 ($36 net swap), PCM5102 DAC ($5), larger Hammond 1455N2202 enclosure. No battery. No WhisPlay.

---

## Mk.3 — Desktop+

Mk.1 + clean RCA out for home receiver pairing.

**Adds over Mk.1:**
- HiFiBerry DAC Zero ($25) replaces PCM5102 — cleaner I²S, proper RCA out
- 3.5mm Y-splitter → AK2515 + RCA jacks
- Machined aluminum knob

---

## Mk.4 — Statement

Mk.3 hardware in a fully custom CNC aluminum + walnut enclosure. Battery added.

**Adds over Mk.3:** PiJuice Zero + LiPo ($57), CNC face plate via SendCutSend (~$50).

---

## Display/Audio HAT Options (all evaluated)

| HAT | Display | Audio out | Speaker | Buttons | Price | Verdict |
|-----|---------|-----------|---------|---------|-------|---------|
| PiSugar WhisPlay | 1.69" 240×280 color | PH2.0 JST only | Built-in | 1 | $36 | Mk.2A — chosen. **Dropped for Mk.2C on 2026-07-18** — welds screen position to header geometry, unused mics/LED/button paid for regardless |
| Waveshare WM8960 Audio HAT + Waveshare 1.69" LCD Module (separate) | 1.69" 240×280 color, cabled | Speaker terminals | None onboard, external via HAT | None | ~$30 | **Mk.2C — chosen.** Same screen spec as WhisPlay, decoupled from the header |
| Pimoroni Pirate Audio Line-Out | 1.3" 240×240 IPS | 3.5mm stereo line | None | 4 | $23 | Mk.2B option |
| Pimoroni Pirate Audio Mini Speaker | 1.3" 240×240 IPS | Speaker terminals | 1W onboard | 4 | $23 | 4-btn enclosure issue |
| Pimoroni Pirate Audio Headphone Amp | 1.3" 240×240 IPS | 3.5mm headphone | None | 4 | $23 | 4-btn enclosure issue |
| Waveshare WM8960 | None | 3.5mm + speaker | None | None | ~$15 | No display |
| RPi Codec Zero | None | Speaker terminals | None | None | $20 | No display, input-only 3.5mm |
| Waveshare 1.28" round touch LCD | 1.28" round, 240×240 | None (raw SPI panel) | None | None | ~$15–20 | No audio codec — needs separate DAC/amp if used instead of WhisPlay |
| Waveshare 4.2" e-ink raw panel | 4.2" 400×300, 4-level grey | None (raw SPI panel) | None | None | $22.95 + driver HAT | Considered and dropped for Mk.2C: refresh too slow for the list-scroll/volume interaction model, not just the spectrum bars |

---

## Battery Options (all evaluated)

| Battery | Capacity | Runtime est. | Interface | Price | Verdict |
|---------|----------|-------------|-----------|-------|---------|
| PiSugar 3 Plus 5000mAh | 5000mAh | ~8–10 hrs | Back contact (no GPIO) | $50 | Mk.2A/2B — chosen. **Doesn't fit the Pi Zero form factor at all — dropped for Mk.2C, 2026-09-06** |
| PiSugar 3 1200mAh | 1200mAh | ~2–3 hrs | Back contact | $40 | Too small |
| PiSugar S Plus 5000mAh | 5000mAh | ~8–10 hrs | Back contact | $30 | Check compatibility with WhisPlay stack |
| PiSugar S, 1200mAh | 1200mAh | ~2–3 hrs | Back contact (no GPIO) | ~$30 | **Mk.2C — chosen, 2026-09-06.** Real runtime accepted as the trade-off for actually fitting |
| PiJuice Zero + 3000mAh | 3000mAh | ~5–6 hrs | GPIO (conflicts with HATs) | $57 | Use only if no HAT on GPIO |

**Note:** PiSugar battery attaches via pogo pins to Pi Zero back — zero GPIO conflict regardless of what's on top. PiJuice uses GPIO header — can't stack with WhisPlay or Pirate Audio.

---

## Software Stack (all builds)

| Layer | Technology | Notes |
|-------|-----------|-------|
| OS | Raspberry Pi OS Lite 64-bit | Headless |
| Stream playback | `mpv` | Radio stream URLs |
| Audio routing | `PulseAudio` | BT sink; monitor source for FFT |
| Bluetooth | `bluez` + `pulseaudio-module-bluetooth` | `bluetoothctl` for pairing |
| GPIO | Python + `gpiozero` | Encoders + optional button; can run against `gpiozero`'s mock pin factory for desktop dev without hardware |
| Display (Mk.1/3/4) | Audio signal → AK2515 | Hardware spectrum |
| Display (Mk.2A/2B/2C) | `sounddevice` + `numpy` FFT → LCD | Software spectrum, amber-on-black, if kept — not yet decided for Mk.2C; frame content (PIL image) can be built/previewed on desktop, only the final SPI push needs real hardware |
| Station DB sync | HTTP fetch → static `stations.json` | Device pulls the live list from `tuner.redcontroldeck.com` over WiFi on its own — no phone dependency. Needs a new static JSON export on the app side; DB currently lives only inside Left of the Dial's `index.html` JS |
| Favorites persistence | Local JSON file on device | Survives reboot/power loss; optionally synced via the browser "My Radio" panel over WebSocket |
| Device server | Python + `asyncio` + `websockets` | WebSocket API for the optional browser control panel (`leftofthedial.local`) — not required for normal operation |
| Network discovery | `avahi-daemon` | `leftofthedial.local` on LAN |

---

## Bluetooth Speaker Pairings

| Speaker | Size | Price | Best with |
|---------|------|-------|-----------|
| Marshall Willen | 4.5"×2.7" | $80 | Mk.2A (aesthetic match) |
| Tribit StormBox Micro 2 | 3"×3"×1.5" | $45 | Mk.2A/2B travel use |
| Sony SRS-XB13 | 4"×2.8" cylinder | $60 | Mk.2A kitchen/bath |
| B&O Beosound A1 | 4.7" puck | $250 | Mk.4 |

---

## Open Questions

**Mk.2C (canonical — active):**

*Resolved by dropping WhisPlay (2026-07-18) — kept here as history, not live:*
- [x] Header-behind-screen coupling confirmed from real board photos → resolved by decoupling the screen from the header entirely (cabled display), not by any wiring workaround
- [x] Hammer header vs. PiSugar back-contact physical compatibility question → still technically relevant (PiSugar's pogo-pin contacts don't care what stacks on the header), but no longer screen-position-critical since the screen isn't stacked
- [x] Possible physical power switch on WhisPlay's board → moot, WhisPlay is dropped; device now needs its own power-switch answer, see new item below

*Still open — active reconsideration, 2026-09-07 (bigger than the fit-checklist items below, these touch what the object actually is):*
- [ ] **Enclosure material and fabrication method unsettled** — a more traditional built-box method and a different material than walnut are both under consideration, not yet laid out enough to spec
- [ ] **Speaker driver size, still evaluating** — 2" sq. vs. Dayton Audio PC83-8 3" (both ordered), leaning 3" now that the 2026-09-07 depth increase clears it
- [ ] **Knob material changed to ABS** (ordered 2026-09-06), not yet reconciled with the aluminum/brushed-metal character the rest of the design language assumes

*Still open — fit and hardware detail:*
- [x] Encoder GPIO confirmed free: board pins 29/31/32 (BCM 5/6/12), and 33/36/37 for the second encoder
- [x] Waveshare 1.69" LCD Module confirmed to be the same panel/chip WhisPlay used (240×280, ST7789V2) — from Waveshare's own product page
- [x] WM8960 HAT's GPIO pin usage confirmed 2026-09-06 against its device tree overlay (waveshareteam/WM8960-Audio-HAT on GitHub) — matches the guessed I²C/I²S pattern exactly
- [x] PiSugar 3 Plus vs. S Plus — moot as of 2026-09-06: neither fits the Pi Zero form factor. PiSugar S, 1200mAh, ordered instead
- [x] Hammer header vs. PiSugar back-contact — resolved 2026-09-08: header installed clean, PiSugar reattached, booted from battery successfully. No interference.
- [x] PulseAudio FFT latency — moot (2026-09-30): no spectrum bars were built and the apps play via ALSA directly; an audio-reactive element is only a backlog idea now
- [ ] Measure actual stack height before carving the cavity — not a fit risk either way, cavity depth is set by the knobs (2.5" as of 2026-09-07), real margin regardless
- [ ] **Device needs an actual power on/off answer** — nothing in this doc addresses it. Software-only (always-on, sleeps when idle) vs. a real physical switch, not decided
- [ ] Confirm the PiSugar S's actual charging port type and placement before finalizing the bottom charging-port hole — not yet checked against the specific unit ordered. If it doesn't face down, planned fix is a short extension cable to a panel-mount jack
- [ ] Speaker mounting hardware (screw holes vs. adhesive, wire leads vs. terminals) unconfirmed — verify before ordering
- [x] Two-knob edge fit — resolved 2026-09-07 by growing the enclosure to 2.5"D × 3"H, fits both matched 30–35mm knobs
- [ ] BT speaker pairing/selection UX inside the volume encoder's click — which encoder navigates, how to connect, how to back out
- [x] Add-to-favorites gesture — resolved: on-device favoriting exists (Browse-press while playing toggles the heart in No Tape Left Behind and Pocket Protest; Left of the Dial has starring)
- [x] Spectrum bars vs. static text on Now Playing — resolved in practice: static/card layouts in all three apps (Left of the Dial: dial + call letters; NTLB: text plus tape reels)
- [ ] Decal/acrylic window registration — the cutout needs to align precisely with the screen's actual active area; confirm exact position before cutting
- [ ] Station DB needs a fetchable JSON export on the Left of the Dial app side for WiFi sync
- [x] On-device favorites persistence — resolved: local JSON files (`favorites.json`, `ia_favorites_starred.json`, `pocket_protest_favorites.json`)
- [ ] Display active screen area (~28×33mm) is computed from diagonal + resolution, not a published spec — confirm against real hardware once it arrives
- [ ] Voice control — pursue or not, now costs a separate mic module too (see Voice Control section above)
- [ ] Always prototype before cutting the enclosure

**Mk.1 (backlog):**
- [ ] PCM5102 I2S DAC board GPIO passthrough when stacking
- [ ] AK2515 exact board dimensions for face cutout

---

## Mk.2C Shopping List (canonical build)

Buy Pi + PiSugar from their makers, WM8960 HAT + display from Waveshare, everything else Amazon or local. Display line reflects the primary build (2" panel, in hand and installed as of 2026-09-16) — see the note below for the planned second, smaller build.

| Item | Where | ~Price |
|------|-------|--------|
| Raspberry Pi Zero 2W | raspberrypi.com or Adafruit | $15 |
| Waveshare WM8960 Audio HAT | waveshare.com (confirm exact product page) | ~$15 |
| Waveshare 2" LCD Display Module | waveshare.com/2inch-lcd-module.htm | ~$15 |
| PiSugar S, 1200mAh | pisugar.com | ~$30 |
| KY-040 rotary encoder ×2 | Amazon | $10 |
| ABS plastic knobs ×2, 6mm D-shaft (ordered 2026-09-06, replaces originally-speced machined aluminum) | Amazon (MECCANIXITY) | ~$18 |
| Panel-mount momentary button (optional) | Amazon | $3–5 |
| Speaker driver, mono — evaluating 2" sq. vs. Dayton Audio PC83-8 3" (both ordered, leaning 3") | Amazon | ~$3–15 |
| GPIO hammer header (standard height, no-solder) | Adafruit #3662 | $6 |
| MicroSD 32GB (Samsung Endurance) | Amazon | $8 |
| USB wall adapter, genuine 5V/2.5A+ actual output + USB-to-micro-USB cable — confirmed 2026-09-07 that an underpowered phone charger crashes the board mid-SD-write | Amazon | $8–12 |
| Female-to-female jumper wires | Amazon | $8 |
| MicroSD USB reader | Amazon | $8 |
| Solid walnut block | Local hardwood supplier | $15–25 |
| Acrylic sheet (cut to size) | Amazon / hardware store | $5–10 |
| Silver decal/vinyl, cut with a window over the screen | Amazon / sign shop | $5 |
| Misc (standoffs, screws) | Amazon | $10 |
| **Total** | | **~$200–225** |

**Planned second build, smaller, using the 1.69" panel instead** — not its own finalized parts list yet, just what's already in hand as of 2026-09-16: a used Raspberry Pi Zero board, rotary encoders, and a speaker, sourced separately from the list above. A few more components still needed before that build's own shopping list is worth writing out. Display and wiring are identical in kind to the 2" build (see the Display section above) — same 8-pin cable, same pin table, just a smaller panel and presumably a smaller enclosure, not yet designed.

---

## Reference

- App: `tuner.redcontroldeck.com` · app repo: `github.com/mkudlacz/left-of-the-dial`
- Waveshare 1.69" LCD Display Module (Mk.2C display, replaces WhisPlay's screen): waveshare.com/1.69inch-lcd-module.htm
- Waveshare 1.69" LCD Module wiki (pinout/setup): waveshare.com/wiki/1.69inch_LCD_Module
- PiSugar WhisPlay (Mk.2A only — dropped for Mk.2C, see Display section above): pisugar.com/products/whisplay-hat-for-pi-zero-2w-audio-display
- PiSugar 3 Plus (dropped for Mk.2C — doesn't fit the Pi Zero form factor): pisugar.com/products/pisugar-3-raspberry-pi-zero-battery
- PiSugar S (Mk.2C — chosen): pisugar.com/collections/all
- PiSugar S Plus: pisugar.com/collections/all
- PiSugar WhisPlay AI chatbot demo: github.com/PiSugar/whisplay-ai-chatbot
- Pimoroni Pirate Audio Line-Out: shop.pimoroni.com/en-us/products/pirate-audio-line-out
- Pimoroni Audio Amp SHIM: shop.pimoroni.com/en-us/products/audio-amp-shim-3w-mono-amp
- Adafruit hammer header #3662: adafruit.com/product/3662
- luma.lcd docs: luma-lcd.readthedocs.io
- Hammond 1455N2202 (Mk.1/3): mouser.com
- HiFiBerry DAC Zero (Mk.3/4): hifiberry.com
- SendCutSend (Mk.4 CNC): sendcutsend.com
- Marshall Willen: marshallheadphones.com
- Waveshare 1.28" touch LCD: pishop.us/product/1-28inch-touch-lcd/
- Waveshare 4.2" e-ink raw display: pishop.us/product/400x300-4-2inch-e-ink-raw-display/
- WM8960 HAT device tree overlay (source for the confirmed I²C/I²S pins above): github.com/waveshareteam/WM8960-Audio-HAT/blob/master/wm8960-soundcard.dts
- Reference photos (archived): `Archive/Amazon.com DaierTek 1590BB stomp box enclosure.pdf`, `Archive/Amazon.com Shutao 2in speaker.pdf` — both evaluated and passed over (wrong proportions / too deep) but kept for comparison
- `Archive/whisplay-board-front.jpg`, `Archive/whisplay-board-back.jpg` — actual PiSugar product photos, front (screen side) and back (GPIO header side). Confirmed the header runs directly behind the screen — the basis for the now-superseded wire-before-stacking assembly order (WhisPlay dropped 2026-07-18, see Display section above)
- `Archive/pinout-map.html`, `Archive/component-templates.html` — WhisPlay-era pinout map and component-footprint/enclosure-hunting templates. Both keyed to the dropped WhisPlay stack (65×30mm footprint, WhisPlay's I²C/I²S/LCD pin claims) — superseded, not yet redone for Mk.2C
