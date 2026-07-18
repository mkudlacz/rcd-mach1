# RCD Hardware — Mach 1

A standalone audio device — not a single-app companion to [Left of the Dial](https://tuner.redcontroldeck.com), but a small platform that can launch multiple long-play, low-interaction audio apps, of which Left of the Dial is the first. The device pulls its content over WiFi and runs fully on its own — a phone or browser is optional utility access, never required for normal use.

Moved into its own project on 2026-07-15 — previously developed inside the Left of the Dial repo's `hardware/` folder. All design history, options considered, and open questions below are preserved from that work.

---

## Build Comparison

| Attribute | **Mk.1 — Desktop** | **Mk.2A — Portable** | **Mk.2B — Portable+** | **Mk.2C — Field Radio** ← canonical | Mk.3 — Desktop+ | Mk.4 — Statement |
|-----------|-------------------|--------------------|----------------------|-------------------------------------|-----------------|------------------|
| **Status** | Defined | Defined | Option | **Build this one** | Defined | Defined |
| **Est. Cost** | ~$135 | ~$150 | ~$160 | ~$175 | ~$175 | ~$260 |
| **Display/Audio HAT** | AK2515 VFD | WhisPlay HAT | Pirate Audio Line-Out | WhisPlay HAT (button/RGB LED unused) | AK2515 VFD | AK2515 VFD |
| **Display** | VFD 25×15 | 1.69" 240×280 color | 1.3" 240×240 IPS | **1.69" 240×280 color, landscape-leaning** | VFD 25×15 | VFD 25×15 |
| **Spectrum** | Hardware | Software FFT | Software FFT | **Undecided — Now Playing may be static text only** | Hardware | Hardware |
| **Audio out** | Bluetooth | BT + speaker | BT + 3.5mm | **BT + speaker** | BT + RCA | BT + RCA |
| **Speaker** | None | Built-in (small) | Separate | **Built-in (2" sq., via PH2.0 JST)** | None | None |
| **3.5mm jack** | None | None | Yes (line) | **None (v1) — future revision** | RCA | RCA |
| **Buttons** | Knob only | Knob + 1 btn | Knob + 4 tactile | **None separate — encoder clicks do everything** | Knob only | Knob only |
| **Knob** | Davies plastic | Davies plastic | Davies plastic | **Two machined aluminum encoders, edge-mounted (browse + volume)** | Machined | Machined |
| **Battery** | None | PiSugar 3 Plus | PiSugar 3 Plus | **PiSugar 3 Plus 5000mAh** | None | PiJuice + LiPo |
| **Power** | Wall | Battery + USB-C | Battery + USB-C | Battery + USB-C | Wall | Battery + Wall |
| **Enclosure shape** | Landscape | Portrait/puck | Portrait | **Landscape — field radio form, solid carved wood** | Landscape | Landscape |
| **Footprint** | ~220×80×30mm | ~80×65×35mm | ~80×65×35mm | ~136×79×54mm (outer blank) | ~220×80×30mm | ~200×70×35mm |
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

**No 3.5mm jack in v1.** Bluetooth covers AirPods and wireless earphones. 3.5mm can be added in a future revision with help.

**AirPlay / HomeKit note:** AirPods pair directly via standard Bluetooth A2DP — works great. HomeKit audio is not supported (requires Apple MFi certification). AirPlay 2 sending is not available on Pi.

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

**Also open:** the two knobs may not both fit the short edge at their originally-planned 30–35mm size — that edge is 1¾" deep × 2¾" tall, tight for two knobs that size side by side. Either the volume knob is smaller than the browse knob, or the enclosure height grows slightly. Not yet decided.

### Display — WhisPlay

WhisPlay's 1.69" 240×280 color LCD, not e-ink (see Display/Audio HAT Options below for why e-ink was considered and dropped). The interaction model above (fast list scrolling, live volume feedback while turning the dial) is a poor fit for e-ink's refresh rate — 0.4s best-case partial refresh can't keep up with spinning through a station list or watching a volume level move in real time. WhisPlay's screen also brings its WM8960 audio codec bundled in, verified GPIO pinout, and a working driver library — one board instead of three, and no unresolved question about whether separate HATs can coexist on the GPIO header.

The board is confirmed **65mm × 30mm** — identical footprint to the Pi Zero 2W, from PiSugar's own product page. The panel's active area works out to roughly **28mm × 33mm** (computed from the stated diagonal and resolution, not a published spec). Because the panel's long edge (33mm) can't fit inside the board's 30mm short dimension, it's forced to run along the board's 65mm long edge — the screen is inherently **landscape-leaning (~1.17:1)** when mounted in the board's natural orientation, not portrait. `USE_HORIZONTAL` in `whisplay.py` needs setting to match the framebuffer to this physical orientation; no physical rotation of the HAT is required.

Small screen, but that's the right size for this interaction model — a treetop menu and scrolling text lists don't need to visually compete with a knob the way a spectrum-bars-centric layout would have. Whether Now Playing also shows spectrum bars (WhisPlay's backlit color LCD can do it, unlike e-ink) isn't decided — the current interaction model only specifies callsign/frequency/volume there.

WhisPlay's onboard button and RGB LED go unused — the encoder clicks handle everything the model calls for. Not wired to anything, just along for the ride on the board.

### Voice Control — Considered, Not Decided

WhisPlay has dual onboard microphones (already in the parts list, no extra hardware needed). PiSugar has an official demo, [whisplay-ai-chatbot](https://github.com/PiSugar/whisplay-ai-chatbot), supporting push-to-talk, wake-word, or always-listening capture, feeding cloud LLMs (OpenAI, Claude, via API key) or local models.

**Local/offline processing needs hardware this build doesn't have** — the repo's own README recommends 8GB RAM (Pi 5 territory) or a Hailo AI HAT accelerator for offline mode. On the Pi Zero 2W, any voice feature would have to go through a cloud API — an ongoing dependency (API key, per-use cost, audio leaving the device, requires a live connection at the moment of speaking) that cuts against the self-sufficiency principle already chosen for this device (see Interaction Model above).

**Also worth separating:** PiSugar's demo is a full conversational chatbot. What this project would actually want, if pursued, is much lighter — capture → cloud Whisper transcription → fuzzy-match the text against station names/genres/tags already in the app's DB → tune. No LLM reasoning needed for "play something jazzy." Not the same scope as adopting their demo wholesale. Confirmed feasible in principle — not yet built or tested.

**Interacts with the two-encoder decision above.** If voice becomes the primary way to find a station, the browse encoder's job shrinks — maybe down to paging a short favorites list rather than full click-wheel scrolling through the whole database. Could mean one physical control is enough after all. Not resolved either way; flagging the dependency rather than forcing it.

**Not decided** whether to pursue this at all. Genuinely open until there's real hardware in hand to try both approaches against.

### Parts List

| # | Component | Purpose | Est. Cost | Source |
|---|-----------|---------|-----------|--------|
| 1 | Raspberry Pi Zero 2W | Compute + WiFi + Bluetooth | $15 | raspberrypi.com |
| 2 | PiSugar WhisPlay HAT | 1.69" color LCD + WM8960 audio codec (button/RGB LED unused) | $36 | pisugar.com |
| 3 | PiSugar 3 Plus 5000mAh | Battery (back contact, no GPIO conflict) | $50 | pisugar.com |
| 4 | 2" sq. full-range speaker, 8Ω 3W (2pcs) | External speaker via PH2.0 JST | ~$5 | Amazon (a.co/d/07hyu3he) |
| 5 | KY-040 rotary encoder ×2 | One for browse/select/back, one for volume + BT selector entry | $10 | Amazon |
| 6 | Machined aluminum knobs ×2, 6mm D-shaft | Edge-mounted; sizes (matched 30–35mm vs. browse-primary + smaller volume) not yet decided | $20–30 | Amazon or Rean |
| 7 | GPIO hammer header (standard height, no-solder) | Confirmed real-board photos show the header runs directly behind the screen — a stacking header would push the screen back from the front panel. **Resolution: standard-height header, wire encoders/button to it *before* seating WhisPlay** (see Interaction Model open items) | $6 | Adafruit #3662 |
| 8 | MicroSD card 32GB | Pi OS + software | $8 | Amazon |
| 9 | USB-C wall adapter 5V 3A | Charging | $8 | Amazon |
| 10 | Short PH2.0 JST cable | WhisPlay → speaker driver | $2 | Amazon |
| 11 | Female-to-female jumper wires | Encoders → GPIO (2× encoders, 3 signal pins each) | $6 | Amazon |
| 12 | MicroSD USB reader | Writing Pi OS image | $8 | Amazon |
| 13 | Solid walnut block | Hand-carved enclosure body | ~$15–25 | local hardwood supplier |
| 14 | Acrylic sheet (cut to size) | Front panel over the control cluster, decal with a window cut for the screen | ~$5–10 | Amazon / hardware store |
| 15 | Silver decal/vinyl, cut with a window over the screen | Applied to the inside of the acrylic | ~$5 | Amazon / sign shop |
| 16 | Misc (standoffs, wire, screws) | Assembly | $10 | Amazon |
| | **Total** | | **~$190–205** | |

### Assembly Order Matters — Wire Before Stacking

Confirmed from real board photos (PiSugar's own listing, front and back): WhisPlay's GPIO header runs directly behind the screen, along nearly the full length of one edge. A stacking header's protruding pins would land in that same strip and push the screen back from the front panel. **Resolution: standard-height header, with all jumper wiring attached before WhisPlay is seated, not after:**

```
1. Install standard-height hammer header on the bare Pi Zero 2W
2. Wire browse encoder    → board pins 29/31/32 (+ VCC/GND)
3. Wire volume encoder    → board pins 33/36/37 (+ VCC/GND)
4. Wire button (optional) → board pin 11 / GPIO17, parallel to WhisPlay's
                             own onboard button (+ GND)
5. Route all wires out to the side, THEN seat WhisPlay HAT on top —
   it sits at its normal low profile, screen stays flush to the front panel
```

```
WhisPlay HAT      ← GPIO header (display, WM8960 audio; onboard button/LED unused
                     unless parallel-wired per step 4 above)
  └── PH2.0 JST ──────────────→ 2" sq. speaker driver (mounted in enclosure)
Pi Zero 2W        ← compute
PiSugar 3 Plus    ← back contact pogo pins (battery)
  └── USB-C ─────────────────→ charging port (enclosure wall)
```

**Real open risk:** WhisPlay matches the Pi's footprint exactly, so there may not be much edge clearance for wires to escape out from underneath once WhisPlay is seated on top of them — unconfirmed until the real board is in hand. If this proves impractical, the stacking-header fallback still fits within the cavity's ~12–16mm of spare depth margin, it would just mean notching the front panel once the exact pin position is known.

### Audio Routing

| Output | How | Use case |
|--------|-----|---------|
| Enclosure speaker | PH2.0 JST → 2" sq. driver | Table, deck, kitchen |
| AirPods | Bluetooth A2DP | Wireless earphones |
| BT speaker | Bluetooth A2DP | Marshall Willen, Tribit, etc. |

### Enclosure — Solid Wood, Layered Construction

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

**Cavity dimensions (interior):**
- **Width:** 5"
- **Height:** 2¾" — under review; may need to grow if both knobs stay matched size (see Interaction Model open item above)
- **Depth:** 1¾" — driven by the edge-mounted knobs needing clearance margin on that face, *not* by the electronics stack (~1.5" estimated) or the speaker (0.98", now the shallowest single part)

**Outer blank to source:** ~5⅜" × 3⅛" × 2⅛" (adds ~3/16" wall thickness; only the front opens, back stays solid) — pending the height question above

A tube/cylinder shape was considered and dropped in favor of this carved-block approach. E-ink was also considered and dropped — see Display above.

### Full Pin Map — All 40 Pins

Every pin accounted for, not just the ones the encoders use. Left/right columns match the header's actual physical layout (two rows of 20).

| Pin | BCM | Claimed by | | Pin | BCM | Claimed by |
|-----|-----|-----------|---|-----|-----|-----------|
| 1 | 3.3V | **Power — proposed encoder VCC tie-in** | | 2 | 5V | unused (PiSugar powers the Pi via back-contact pogo pins, not this pin) |
| 3 | GPIO2 | WhisPlay — I²C (WM8960 audio control) | | 4 | 5V | unused |
| 5 | GPIO3 | WhisPlay — I²C (WM8960 audio control) | | 6 | GND | free |
| 7 | GPIO4 | WhisPlay — LCD RST | | 8 | GPIO14 (TXD) | **free — UART, not previously listed as available** |
| 9 | GND | free | | 10 | GPIO15 (RXD) | **free — UART, not previously listed as available** |
| 11 | GPIO17 | WhisPlay — onboard button (unused by our design, pin still claimed by the HAT) | | 12 | GPIO18 | WhisPlay — I²S audio data |
| 13 | GPIO27 | WhisPlay — LCD DC | | 14 | GND | free |
| 15 | GPIO22 | WhisPlay — LCD backlight | | 16 | GPIO23 | WhisPlay — RGB LED blue (unused) |
| 17 | 3.3V | **Power — proposed encoder VCC tie-in** | | 18 | GPIO24 | WhisPlay — RGB LED green (unused) |
| 19 | GPIO10 | WhisPlay — SPI0 (LCD data, MOSI) | | 20 | GND | free |
| 21 | GPIO9 | WhisPlay — SPI0 (LCD data, MISO) | | 22 | GPIO25 | WhisPlay — RGB LED red (unused) |
| 23 | GPIO11 | WhisPlay — SPI0 (LCD data, SCLK) | | 24 | GPIO8 | WhisPlay — SPI0 (LCD data, CE0) |
| 25 | GND | free | | 26 | GPIO7 | WhisPlay — SPI0 (LCD data, CE1) |
| 27 | ID_SD | **reserved — EEPROM ID, do not repurpose** | | 28 | ID_SC | **reserved — EEPROM ID, do not repurpose** |
| 29 | GPIO5 | Browse encoder — CLK | | 30 | GND | **Ground — proposed encoder GND tie-in (closest to both encoder clusters)** |
| 31 | GPIO6 | Browse encoder — DT | | 32 | GPIO12 | Browse encoder — SW (click) |
| 33 | GPIO13 | Volume encoder — CLK | | 34 | GND | **Ground — proposed encoder GND tie-in** |
| 35 | GPIO19 | WhisPlay — I²S audio data | | 36 | GPIO16 | Volume encoder — DT |
| 37 | GPIO26 | Volume encoder — SW (click) | | 38 | GPIO20 | WhisPlay — I²S audio data |
| 39 | GND | free | | 40 | GPIO21 | WhisPlay — I²S audio data |

**All configured components connect with zero conflicts.** WhisPlay claims 18 signal pins (stacks directly through the header — no jumper wiring needed for its own connections). Both encoders claim their 6 signal pins (verified free against WhisPlay's source) plus power/ground taps at pins 1 or 17 (3.3V) and 30 or 34 (GND) — each encoder needs 5 wires total (CLK, DT, SW, VCC, GND), not just the 3 signal pins previously documented.

**Two pins genuinely still free beyond that:** 8 and 10 (GPIO14/15, UART TX/RX) — not claimed by anything, previously undercounted in this doc's "spare pins" list. Real headroom for one more simple control (a button, an LED) if ever needed, but repurposing them means giving up the serial console — useful for debugging a headless Pi Zero during development. Worth keeping in reserve rather than spending casually.

**Pins 27/28 (ID_SD/ID_SC) are not usable GPIO** regardless of what's free elsewhere — reserved for HAT EEPROM identification on the Pi platform generally, not specific to this build.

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

### Open Questions — Platform Layer

- [ ] Trigger gesture for the System Selector — short click or long-press of the volume encoder — not decided
- [ ] Does audio keep playing while the System Selector or an app's Browse list is open, or does opening the selector pause playback? Real UX call, not yet made
- [ ] Does switching apps stop the previous app's playback outright, or should there be some "still playing, tap to return" state? Leaning toward stop-on-switch as the simple default, not confirmed
- [ ] Does each app remember its own last position (station/track + scroll depth) independently when you switch away and back? Proposed yes, not confirmed
- [ ] **Browse at 2,500 items — de-risked by Remote Rich Control (see above), not fully solved.** On-device Browse can stay a modest subset (recent/curated/alphabet-jump) since a phone/computer is the real answer for full-catalog depth. Exact on-device subset still undecided.
- [x] Queue-vs-stream shell conflict — resolved conceptually: queue-based apps use classic-iPod "play through the selected collection" behavior, no persistent queue management needed on-device (see the Playback Model note above)
- [ ] Browse-encoder turn during NOW PLAYING as track-skip for queue-based apps — proposed, not confirmed (Left of the Dial has nothing to skip, so this only activates for apps like No Tape Left Behind)
- [ ] What happens when a queue reaches its end — stop and return to SELECT MODE automatically, loop, or idle in NOW PLAYING? Not decided
- [ ] The "My Radio" browser panel now needs to expose playback state and accept play-now / play-next / add-to-queue commands, not just sync favorites — a real scope increase over what's logged in Left of the Dial's own backlog. That backlog entry needs updating to match
- [ ] Is the device software actually structured as a shared shell (encoders, playback, BT, WiFi, the generic treetop→list→select→now-playing pattern) with pluggable per-app modules (content index, three tiers, theme, remote-control API), or is that too ambitious for a v1 build? Not decided — this is a real software architecture commitment, not just a UI one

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
| PiSugar WhisPlay | 1.69" 240×280 color | PH2.0 JST only | Built-in | 1 | $36 | **Mk.2A/Mk.2C — chosen** |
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
| PiSugar 3 Plus 5000mAh | 5000mAh | ~8–10 hrs | Back contact (no GPIO) | $50 | **Mk.2A/2B/2C — chosen** |
| PiSugar 3 1200mAh | 1200mAh | ~2–3 hrs | Back contact | $40 | Too small |
| PiSugar S Plus 5000mAh | 5000mAh | ~8–10 hrs | Back contact | $30 | Check compatibility with WhisPlay stack |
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
| GPIO | Python + `gpiozero` | Encoders + LED; can run against `gpiozero`'s mock pin factory for desktop dev without hardware |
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
- [x] Encoder GPIO confirmed free: board pins 29/31/32 (BCM 5/6/12), and 33/36/37 for the second encoder — verified against whisplay.py source
- [x] WhisPlay board footprint confirmed: 65×30mm, identical to Pi Zero 2W — from pisugar.com
- [ ] Locate WM8960 HPOUTL/HPOUTR/GND pads on WhisPlay PCB — confirm accessible before ordering
- [ ] PiSugar 3 Plus vs S Plus — confirm back-contact pogo pin compatibility with WhisPlay stack
- [ ] WhisPlay LCD driver — whisplay.py (PiSugar GitHub) is the library; confirm runs on Pi OS Lite Zero 2W
- [ ] PulseAudio FFT latency — must stay <50ms on Zero 2W for responsive spectrum display, if spectrum bars are kept
- [ ] Measure actual Pi + WhisPlay + PiSugar stack height before carving the cavity — depth budget assumes ~1.5" for the electronics, unverified. Not a fit risk either way: cavity depth is set by the knobs (1¾"), not the stack, so there's real margin even if this estimate is off
- [ ] **Hammer header vs. PiSugar back-contact — physical compatibility unverified.** The no-solder hammer header (Adafruit #3662) is a through-hole component pressed into the Pi's GPIO holes from the top; PiSugar 3 Plus attaches via pogo pins to contact pads on the Pi's back. Whether the hammer header's pins protrude far enough on the back side to interfere with a flush pogo-pin seat isn't confirmed — check before ordering both
- [x] **Confirmed from real product photos (PiSugar's own listing, front and back):** WhisPlay's GPIO header runs almost the full length of one long edge of the board, directly behind a meaningful portion of the screen, not tucked into an unused corner. A stacking header's protruding pins would emerge in that same edge-adjacent strip as the screen itself — this is a real, structural risk to screen positioning, not a remote edge case.
- [x] **Resolution: pre-wire before stacking, not a stacking header.** Attach the encoder and button jumper wires to a standard-height header on the bare Pi first, route the wires out, then seat WhisPlay on top afterward. WhisPlay sits at its normal low profile; the screen stays as close to the front panel as planned. Trade-off: those connections have to happen before WhisPlay is seated, and reaching them again later means unstacking WhisPlay. Real open risk: WhisPlay matches the Pi's footprint exactly, so there may not be much edge clearance for the wires to escape out from underneath once WhisPlay is seated on top of them — unconfirmed until the real board is in hand.
- [ ] **Possible physical power switch spotted on the board** (back-side photo shows a component marked "1A 250V AC," "NO" near the top edge, characteristic of a mechanical toggle/slide switch) — not yet confirmed what it does. If it's a real hardware power switch, the enclosure design hasn't accounted for it anywhere; nothing in this doc currently addresses how the device turns on and off at all
- [ ] Confirm PiSugar 3 Plus USB-C port placement on the board before finalizing the bottom charging-port hole. If it doesn't naturally face down, planned fix is a short USB-C extension cable to a panel-mount jack — not a separate routing board
- [ ] Speaker mounting hardware (screw holes vs. adhesive, wire leads vs. terminals) unconfirmed — product page fetch failed, verify before ordering
- [ ] Two-knob edge fit — matched 30–35mm sizes vs. smaller volume knob vs. taller enclosure, not decided
- [ ] BT speaker pairing/selection UX inside the volume encoder's click — which encoder navigates, how to connect, how to back out
- [ ] Add-to-favorites has no gesture on the device either — likely browser-only, not confirmed
- [ ] Whether Now Playing shows spectrum bars or static text only (callsign/frequency) — not decided
- [ ] Decal/acrylic window registration — the cutout needs to align precisely with the screen's actual active area; confirm exact position before cutting
- [ ] Station DB needs a fetchable JSON export on the Left of the Dial app side for WiFi sync
- [ ] On-device favorites persistence format (local JSON file) — implementation TBD
- [ ] WhisPlay active screen area (~28×33mm) is computed from diagonal + resolution, not a published spec — confirm against real hardware once it arrives
- [ ] Voice control — pursue or not (see Voice Control section above)
- [ ] Always prototype before cutting the enclosure

**Mk.1 (backlog):**
- [ ] PCM5102 I2S DAC board GPIO passthrough when stacking
- [ ] AK2515 exact board dimensions for face cutout

---

## Mk.2C Shopping List (canonical build)

Buy Pi + WhisPlay + PiSugar from their respective makers in one pass. Everything else Amazon or local.

| Item | Where | ~Price |
|------|-------|--------|
| Raspberry Pi Zero 2W | raspberrypi.com or Adafruit | $15 |
| PiSugar WhisPlay HAT | pisugar.com | $36 |
| PiSugar 3 Plus 5000mAh | pisugar.com (same order) | $50 |
| KY-040 rotary encoder ×2 | Amazon | $10 |
| Machined aluminum knobs ×2, 6mm D-shaft | Amazon "6mm D shaft aluminum knob" or Rean | $20–30 |
| 2" sq. full-range speaker 8Ω 3W (2pcs) | Amazon (a.co/d/07hyu3he) | ~$5 |
| Short PH2.0 JST cable | Amazon | $2 |
| GPIO hammer header (standard height, no-solder) | Adafruit #3662 | $6 |
| MicroSD 32GB (Samsung Endurance) | Amazon | $8 |
| USB-C wall adapter 5V 3A | Amazon | $8 |
| Female-to-female jumper wires | Amazon | $6 |
| MicroSD USB reader | Amazon | $8 |
| Solid walnut block | Local hardwood supplier | $15–25 |
| Acrylic sheet (cut to size) | Amazon / hardware store | $5–10 |
| Silver decal/vinyl, cut with a window over the screen | Amazon / sign shop | $5 |
| Misc (standoffs, screws) | Amazon | $10 |
| **Total** | | **~$205–220** |

---

## Reference

- App: `tuner.redcontroldeck.com` · app repo: `github.com/mkudlacz/left-of-the-dial`
- PiSugar WhisPlay: pisugar.com/products/whisplay-hat-for-pi-zero-2w-audio-display
- PiSugar 3 Plus: pisugar.com/products/pisugar-3-raspberry-pi-zero-battery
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
- Reference photos: `Amazon.com DaierTek 1590BB stomp box enclosure.pdf`, `Amazon.com Shutao 2in speaker.pdf` — both evaluated and passed over (wrong proportions / too deep) but kept for comparison
- `whisplay-board-front.jpg`, `whisplay-board-back.jpg` — actual PiSugar product photos, front (screen side) and back (GPIO header side). Confirmed the header runs directly behind the screen — the basis for the wire-before-stacking assembly order above
