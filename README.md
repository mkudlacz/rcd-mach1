# RCD Hardware — Mach 1

A standalone streaming radio device — the physical hardware companion to [Left of the Dial](https://tuner.redcontroldeck.com) (`github.com/mkudlacz/left-of-the-dial`), but not dependent on it. The device pulls the live station database over WiFi and runs fully on its own — a phone or browser is optional utility access, never required for normal use.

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

**Open problem:** stations with no real terrestrial frequency (`freq: 'Web'` in the app's DB) — this doesn't block them from the treetop model the way an earlier frequency-dial-sweep idea would have; a plain list has no trouble including them. Frequency-dial "tuning feel" for browsing was considered and dropped in favor of this simpler list model.

**Also open:** there's no dedicated "add to favorites" gesture in this model. Likely handled entirely through the browser front-end rather than the device — not yet confirmed.

**Also open:** what happens *inside* BT SELECTOR / AUDIO SETTINGS once you've clicked into it — which encoder scrolls paired devices, how you connect, how you back out — isn't defined yet.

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
| 7 | GPIO hammer header | No-solder GPIO install | $6 | Adafruit #3662 |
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

### Stack (top to bottom, zero soldering)

```
WhisPlay HAT      ← GPIO header (display, WM8960 audio; onboard button/LED unused)
  └── PH2.0 JST ──────────────→ 2" sq. speaker driver (mounted in enclosure)
Pi Zero 2W        ← compute
PiSugar 3 Plus    ← back contact pogo pins (battery)
  └── USB-C ─────────────────→ charging port (enclosure wall)

Encoder CLK/DT/SW → jumper wires → board pins 29/31/32 (browse)
Encoder CLK/DT/SW → jumper wires → board pins 33/36/37 (volume)
```

### Audio Routing

| Output | How | Use case |
|--------|-----|---------|
| Enclosure speaker | PH2.0 JST → 2" sq. driver | Table, deck, kitchen |
| AirPods | Bluetooth A2DP | Wireless earphones |
| BT speaker | Bluetooth A2DP | Marshall Willen, Tribit, etc. |

### Enclosure — Solid Wood, Hand-Carved

Not a purchased extrusion box — a solid walnut block, hollowed by hand (Dremel + straight bit) from the front face. The front becomes the serviceable panel: an acrylic sheet, screwed on (not glued, for SD card / battery access), with a **silver decal applied to the inside of the acrylic** — protected from wear, reads as a brushed-metal faceplate. This physically reproduces the app's own design language: wood cabinet wrapping the outside, inset silver faceplate behind glass.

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

### GPIO Assignments (confirmed free from WhisPlay source)

| Board Pin | BCM | Function |
|-----------|-----|----------|
| 29 | GPIO5 | Browse encoder CLK |
| 31 | GPIO6 | Browse encoder DT |
| 32 | GPIO12 | Browse encoder SW (click) |
| 33 | GPIO13 | Volume encoder CLK |
| 36 | GPIO16 | Volume encoder DT |
| 37 | GPIO26 | Volume encoder SW (click) |

Every previously-spare pin is now claimed by the second encoder — no further GPIO headroom for additional controls without freeing something else up. WhisPlay's onboard button (board pin 11 / GPIO17) remains unused, not wired to anything.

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
- [ ] Measure actual Pi + WhisPlay + PiSugar stack height before carving the cavity — depth budget assumes ~1.5" for the electronics, unverified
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
| GPIO hammer header | Adafruit #3662 | $6 |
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
