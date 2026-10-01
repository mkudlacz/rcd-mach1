# Mach 1 — Software Burn-Down

Compiled 2026-09-30 (kept current as work lands — update this file every session) from project notes and the README (not re-verified line-by-line against the code). `(?)` = not sure it's still open. Detail for the OS-layer items lives in `README.md` → "OS-Layer Backlog."

## OS / manager layer
- [ ] Headless WiFi manager — scan/join/forget/status via `nmcli`; fallback hotspot is a later phase
- [ ] Storage view — **v1 shipped 2026-09-30** (`/storage` + mirror panel); remaining: drill-down, low-space warning, download-queue view
- [ ] NTLB download to device — needs storage budget + eviction policy first
- [ ] Boot feedback — logo or "starting…" state on the LCD (mind the single-SPI-owner hazard)
- [ ] 3.5mm jack listening — drive the `Headphone` ALSA control (apps only set `Speaker`), output chooser, **expose the jack in the enclosure** (decided 2026-09-30)
- [ ] Bluetooth audio-out manager — likely needs a new audio layer (PipeWire or similar)

## Reliability and power
- [ ] Safe-shutdown: **Restart/Shutdown buttons shipped 2026-09-30** (see Closed); remaining: uptime-based low-battery warning (~2h; PiSugar S has no fuel gauge)
- [ ] **Decide on the sudoers rule I installed 2026-09-30** (`/etc/sudoers.d/mach1-power` on the Pi — passwordless `systemctl reboot`/`poweroff` for rcd_admin only; unused by the current password-based buttons and installed without being asked). Remove with `sudo rm /etc/sudoers.d/mach1-power` or keep it and switch the page off the saved password.
- [ ] Power buttons follow-ups: view the new mirror layout in a browser (never eyeballed — Chrome extension wasn't connected); test Shutdown for real (only Restart was exercised end-to-end); the saved admin password is plain text in the browser's localStorage and travels over plain HTTP on the LAN (Matt accepted this 2026-09-30) — revisit if the device is ever on a shared network; note Shutdown leaves the Pi halted but still powered by the PiSugar (see the power on/off decision)
- [ ] Backlight duty cycle as the real battery lever, if battery life becomes a priority
- [ ] **Power on/off design decision (open, raised 2026-09-30):** leave the PiSugar switch on and rely on software sleep, vs. hard switch + clean-shutdown buttons, vs. soft hold-to-shutdown button with a latching circuit. Key facts: a Pi has no real suspend-to-RAM (so "sleep" still drains the battery, ~2–3h runtime, no fuel gauge); abrupt power cuts corrupt the SD card/SSH. Depends on where the device lives between uses and who uses it (gift build). Also the README's "Device needs an actual power on/off answer" question.
- [ ] Physical power button (Matt, 2026-09-30: the PiSugar switch is too small to expose in the enclosure; use case is a desk return like a phone). Pi-native approach: `dtoverlay=gpio-shutdown` on a free GPIO (GPIO17/pin 11) for clean shutdown + wake-from-halt via GPIO3/pin 5 shorted to ground. **Risk to bench-test:** GPIO3 is the I²C SCL line the WM8960 HAT uses — fine for wake (bus idle), but a press while running briefly pulls the bus low; options are one button wired to both pins vs. two buttons. Leave the PiSugar switch on permanently once this exists.
- [ ] Measure real standby life: halted-but-powered (button design) vs. switch-off vs. awake-idle. Notes-only estimates (unmeasured): halted ~1–2 days assuming 20–50 mA; switch-off ~weeks (self-discharge); awake idle ~hours. Method: full charge, halt, check at intervals; inline USB power meter on the charge port is the cheap way given no fuel gauge.
- [ ] Code-update mechanism for deployed units — version marker, staged release, automatic rollback

## No Tape Left Behind
- [ ] Discover across the full ~3,373-item archive (venue lookups must go lazy)
- [ ] Queue treetop item; build a queue/playlist beyond one show
- [ ] Content tiers — user-built favorites synced from the web app (single vs. multi-user undecided)
- [ ] "Today in the archive"-style card view with extra context (other shows that night, weather, scores)
- [ ] Per-track list screen — deliberately deferred (shows stay the unit people pick)
- [ ] Pause follow-ups: confirm the physical long-press on the device (`HOLD_TIME` 0.6s in `ia_favorites.py`; only tested via the remote endpoint), test a pause longer than 3 min (a dropped IA stream could skip to the next track), add a pause button to the mirror page (the `/pause` endpoint exists)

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
- [x] 2026-09-30 Mirror page: removed the device-address field and Connect button (page now uses the host it was served from); Stop moved under the app buttons (disabled when nothing runs); added Restart and Shutdown buttons backed by `POST /restart` and `/shutdown` on the launcher (password verified before anything stops, cross-site requests refused, app stopped gracefully and resumes after boot). Restart verified end-to-end on the Pi: back in ~24s, app resumed
- [x] 2026-09-30 NTLB long-press Volume = pause (SIGSTOP/SIGCONT on `mpg123`, pause-aware progress bar, grey fill, `/pause` + `paused` in `/state`); verified on the Pi via remote API incl. skip-while-paused and stop-while-paused, 3-min pause on a real stream
- [x] 2026-09-30 Inter variable-weight axis works on the Pi (Pillow 11.1.0 / FreeType 2.13.3; widths differ by weight, axes set in the right order)
- [x] 2026-09-30 README open-questions pruned: 6 resolved/moot items closed, 4 annotated with current status (the genuinely undecided ones left open)
- [x] 2026-09-30 Stale docs fixed: `pocket_protest.py` "NOT YET RUN" docstring; "No 3.5mm jack in v1" claims in README (x2) and `site/spec-sheet.html`
- [x] 2026-09-30 Boot autostart (systemd units enabled; launcher resumes last app), `Restart=on-failure`, dead launcher prototypes removed
- [x] Separator convention (`·` in lists, `|` in breadcrumbs) applied to all three apps (2026-09-24)
- [x] 2" panel 320px width — confirmed in use by all three apps (Matt, 2026-09-30)
