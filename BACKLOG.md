# Mach 1 — Software Burn-Down

Compiled 2026-09-30 (kept current as work lands — update this file every session; parked ideas live in `BRAINSTORM.md`) from project notes and the README (not re-verified line-by-line against the code). `(?)` = not sure it's still open. Detail for the OS-layer items lives in `README.md` → "OS-Layer Backlog."

## OS / manager layer
- [ ] Headless WiFi manager — scan/join/forget/status via `nmcli`, for travel with no monitor/keyboard. Can be driven **on the device or through a browser** (Matt, 2026-10-01); the first connection is covered by the first-run WiFi setup spec below
- [ ] Storage view — **v1 shipped 2026-09-30** (`/storage` + mirror panel); remaining: drill-down, low-space warning, download-queue view
- [ ] NTLB download to device — needs storage budget + eviction policy first
- [ ] Boot feedback — logo or "starting…" state on the LCD (mind the single-SPI-owner hazard)
- [ ] 3.5mm jack listening — drive the `Headphone` ALSA control (apps only set `Speaker`), output chooser, **expose the jack in the enclosure** (decided 2026-09-30)
- [ ] Bluetooth audio-out manager — likely needs a new audio layer (PipeWire or similar)

## Reliability and power
- [ ] Safe-shutdown: **Restart/Shutdown buttons shipped 2026-09-30** (see Closed); remaining: uptime-based low-battery warning (~2h; PiSugar S has no fuel gauge)
- [ ] **Remove the sudoers rule** `/etc/sudoers.d/mach1-power` from the Pi — Matt decided 2026-10-01 to remove it (it was installed 2026-09-30 without being asked and is unused by the password-based buttons). **Not done yet: the Pi was unreachable (`rcd-mach1.local` didn't resolve, likely powered off for the night).** Run when it's on: `sudo rm /etc/sudoers.d/mach1-power`, then `sudo visudo -c` and confirm `sudo -n -l /usr/bin/systemctl poweroff` is refused.
- [ ] Power buttons follow-ups: test Shutdown for real (only Restart was exercised end-to-end); the saved admin password is plain text in the browser's localStorage and travels over plain HTTP on the LAN (Matt accepted this 2026-09-30) — revisit if the device is ever on a shared network; note Shutdown leaves the Pi halted but still powered by the PiSugar (see the power on/off decision)
- [ ] Backlight duty cycle as the real battery lever, if battery life becomes a priority
- [ ] **Power on/off design decision (open, raised 2026-09-30):** leave the PiSugar switch on and rely on software sleep, vs. hard switch + clean-shutdown buttons, vs. soft hold-to-shutdown button with a latching circuit. Key facts: a Pi has no real suspend-to-RAM (so "sleep" still drains the battery, ~2–3h runtime, no fuel gauge); abrupt power cuts corrupt the SD card/SSH. Depends on where the device lives between uses and who uses it (gift build). Also the README's "Device needs an actual power on/off answer" question.
- [ ] Physical power button (Matt, 2026-09-30: the PiSugar switch is too small to expose in the enclosure; use case is a desk return like a phone). Pi-native approach: `dtoverlay=gpio-shutdown` on a free GPIO (GPIO17/pin 11) for clean shutdown + wake-from-halt via GPIO3/pin 5 shorted to ground. **Risk to bench-test:** GPIO3 is the I²C SCL line the WM8960 HAT uses — fine for wake (bus idle), but a press while running briefly pulls the bus low; options are one button wired to both pins vs. two buttons. Leave the PiSugar switch on permanently once this exists.
- [ ] Measure real standby life: halted-but-powered (button design) vs. switch-off vs. awake-idle. Notes-only estimates (unmeasured): halted ~1–2 days assuming 20–50 mA; switch-off ~weeks (self-discharge); awake idle ~hours. Method: full charge, halt, check at intervals; inline USB power meter on the charge port is the cheap way given no fuel gauge.
- [ ] Code-update mechanism for deployed units — version marker, staged release, automatic rollback

## Reliability and survival (added 2026-10-01)
- [ ] SD-card protection — read-only or overlay root filesystem, with favorites/caches/logs on a writable area (abrupt power cuts have already cost an SD card and SSH)
- [ ] Weak-power warning — detect undervoltage/throttling (`vcgencmd get_throttled`) and warn on the LCD and mirror page (a phone-charger supply already caused a real crash)
- [ ] Hardware watchdog — auto-reboot if the Pi hangs
- [ ] Log rotation and size caps — app logs (`ia_favorites.log` etc.) and journald grow without limit; ties into the storage view
- [ ] Thermal monitor — CPU temperature + throttling warning on the mirror page; gives the sealed-enclosure ventilation question real data

## Setup, handoff and remote support (added 2026-10-01)
- [ ] **First-run WiFi setup — spec needed** (Matt, 2026-10-01). Premise: connecting to WiFi is one of the first things anyone does after first boot out of the box, and two of the three apps need internet. Matt: WiFi setup and management can be **on the device or through a browser**. No hotspot assumed. The spec has to answer: through what channel do credentials reach a device with no peripherals and no network yet? Note the tension: a **browser path needs the device already reachable on a network**, so for a true first run the browser can't be the first step on its own — that case needs the on-device path (LCD + encoders: pick a network from a scan, enter the password with an encoder character picker), a Bluetooth handoff from a phone, or credentials pre-seeded on the SD card before the device is handed over; the browser covers ongoing management afterward. Also to specify: what the device shows while unconfigured (ties to the boot-feedback and network-status items), and how this relates to the WiFi manager (manager = ongoing management; this = the first connection). Draft the flow starting from Matt's own picture of the first minute out of the box.
- [ ] Factory reset — clear favorites, settings and saved WiFi for a handoff
- [ ] Unique device names — two units both claiming `rcd-mach1.local` will collide (hostname/mDNS per unit)
- [ ] Backup and restore — download favorites/settings from the mirror page (today they live only on the SD card)
- [ ] **Remote support access** (raised 2026-10-01) — reach a friend's device to troubleshoot without touching their router. Candidates, from background knowledge and NOT verified for current features/pricing: **Tailscale** (WireGuard mesh, no port forwarding, works behind NAT/CGNAT, can do Tailscale SSH — likely best fit), **Cloudflare Tunnel** (fits the existing Cloudflare/redcontroldeck.com setup), **Raspberry Pi Connect** (official remote shell). Classic DynDNS + port forwarding is NOT recommended: needs router changes, fails behind CGNAT, exposes SSH to the internet. Prerequisites whatever the choice: key-only SSH (password auth with the current weak password must never be internet-reachable), an explicit opt-in "support mode" with a visible indicator, nothing that exposes the friend's home LAN, and the friend's knowledge/consent. **Every remote session must be logged** (Matt, 2026-10-01) — when it started/ended, from which identity, duration — in a log that lives on the device and that the owner/friend can view (e.g. on the device dashboard), not just on Matt's side.

## Everyday iPod-like behavior (added 2026-10-01)
- [ ] Recently played — a list built from the event log the apps already write
- [ ] Click sound on selection (the iPod click-wheel feel)
- [ ] Boot chime — audible companion to the boot-feedback item above

## Audio (added 2026-10-01)
- [ ] Gapless playback between tracks — NTLB starts a new `mpg123` process per track, so live recordings probably have an audible gap (not yet listened for or measured)
- [ ] Stream auto-reconnect for radio — a dropped stream currently just shows "Not available" (an earlier auto-skip was removed after causing a flood of false failures, so design reconnect with backoff, not instant retry)
- [ ] AVRCP — AirPods taps / headset buttons control pause and skip (depends on the Bluetooth manager)

## Time and network (added 2026-10-01)
- [ ] Offline clock and timezone setting — the Pi has no real-time clock, so the time is wrong until WiFi/NTP is up; timezone needs to be settable for travel (the Left of the Dial clock widget depends on it)
- [ ] Network status on the LCD (WiFi name and signal, offline state) and clear "no internet" screens in the two apps that need it

## Mirror page and dev workflow (added 2026-10-01)
- [ ] Device dashboard — WiFi, IP, uptime, CPU temperature, storage and a battery-runtime estimate in one view
- [ ] Install the mirror page to the phone home screen (PWA: manifest + icons)

## No Tape Left Behind
- [ ] Discover across the full ~3,373-item archive (venue lookups must go lazy)
- [ ] Queue treetop item; build a queue/playlist beyond one show
- [ ] Content tiers — user-built favorites synced from the web app (single vs. multi-user undecided)
- [ ] "Today in the archive"-style card view with extra context (other shows that night, weather, scores)
- [ ] Per-track list screen — deliberately deferred (shows stay the unit people pick)
- [ ] Pause follow-ups: test a pause longer than 3 min (a dropped IA stream could skip to the next track), add a pause button to the mirror page (the `/pause` endpoint exists)

## Pocket Protest
- [ ] Chapter-jump seeking (Tier 2; `Player.seek()` already exists)
- [ ] Ongoing metadata enrichment — low-confidence / `needs_review` dates are real gaps in a personal archive
- [ ] Content pipeline folder has no git repo; metadata copy to the deployed app is manual

## Left of the Dial (`station_browser.py`)
- [ ] Audio-reactive waveform near the status line (ALSA loopback feasibility untested)
- [ ] Second "poster" slide rotating with the card (always vs. only-while-live unanswered)
- [ ] Extend its detail/card view pattern to the other two apps

## Cross-app and architecture
- [ ] Remote control API — trust model (no auth today) and v1 control scope undecided
- [ ] Shared-shell vs. per-app architecture — mostly settled in practice by `launcher_server.py`; README still lists it open
- [ ] Dedupe shared playback/locking code across the three apps (the same race fix has landed in several files)

## Hardware and enclosure
- [ ] Enclosure material and method (being decided)
- [ ] Speaker driver — 2" square vs. 3" Dayton (leaning 3")
- [ ] Knob material — ABS choice not reconciled with the design language
- [ ] Thermal / ventilation — heatsink + perforated rear panel; one vented panel enough?
- [ ] Real 3.3V power splitter or breadboard (replaces the doubled-Dupont trick)
- [ ] Enclosure cutout for the 3.5mm jack

## Housekeeping
- [x] Git remote / off-machine backup (2026-09-30)
- [ ] Old unconfirmed items from 9/9–9/12: "Live" with no audio report, volume overlay redesign (?) — probably resolved by later use
- [ ] If SSH fails after a power cut: check host keys (`journalctl -u ssh -b`, `sudo ssh-keygen -A`)

## Closed
- [x] 2026-10-01 Decision: no hotspot/AP mode anywhere in the WiFi plan (Matt)
- [x] 2026-09-30 Matt confirmed on the device: NTLB long-press Volume pause works (physical button), and the new mirror page layout is approved
- [x] 2026-09-30 Mirror page: removed the device-address field and Connect button (page now uses the host it was served from); Stop moved under the app buttons (disabled when nothing runs); added Restart and Shutdown buttons backed by `POST /restart` and `/shutdown` on the launcher (password verified before anything stops, cross-site requests refused, app stopped gracefully and resumes after boot). Restart verified end-to-end on the Pi: back in ~24s, app resumed
- [x] 2026-09-30 NTLB long-press Volume = pause (SIGSTOP/SIGCONT on `mpg123`, pause-aware progress bar, grey fill, `/pause` + `paused` in `/state`); verified on the Pi via remote API incl. skip-while-paused and stop-while-paused, 3-min pause on a real stream
- [x] 2026-09-30 Inter variable-weight axis works on the Pi (Pillow 11.1.0 / FreeType 2.13.3; widths differ by weight, axes set in the right order)
- [x] 2026-09-30 README open-questions pruned: 6 resolved/moot items closed, 4 annotated with current status (the genuinely undecided ones left open)
- [x] 2026-09-30 Stale docs fixed: `pocket_protest.py` "NOT YET RUN" docstring; "No 3.5mm jack in v1" claims in README (x2) and `site/spec-sheet.html`
- [x] 2026-09-30 Boot autostart (systemd units enabled; launcher resumes last app), `Restart=on-failure`, dead launcher prototypes removed
- [x] Separator convention (`·` in lists, `|` in breadcrumbs) applied to all three apps (2026-09-24)
- [x] 2" panel 320px width — confirmed in use by all three apps (Matt, 2026-09-30)
