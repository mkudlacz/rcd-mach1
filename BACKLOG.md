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
- [ ] Safe-shutdown buttons on the mirror page + uptime-based low-battery warning (~2h; PiSugar S has no fuel gauge)
- [ ] Backlight duty cycle as the real battery lever, if battery life becomes a priority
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
- [x] 2026-09-30 NTLB long-press Volume = pause (SIGSTOP/SIGCONT on `mpg123`, pause-aware progress bar, grey fill, `/pause` + `paused` in `/state`); verified on the Pi via remote API incl. skip-while-paused and stop-while-paused, 3-min pause on a real stream
- [x] 2026-09-30 Inter variable-weight axis works on the Pi (Pillow 11.1.0 / FreeType 2.13.3; widths differ by weight, axes set in the right order)
- [x] 2026-09-30 README open-questions pruned: 6 resolved/moot items closed, 4 annotated with current status (the genuinely undecided ones left open)
- [x] 2026-09-30 Stale docs fixed: `pocket_protest.py` "NOT YET RUN" docstring; "No 3.5mm jack in v1" claims in README (x2) and `site/spec-sheet.html`
- [x] 2026-09-30 Boot autostart (systemd units enabled; launcher resumes last app), `Restart=on-failure`, dead launcher prototypes removed
- [x] Separator convention (`·` in lists, `|` in breadcrumbs) applied to all three apps (2026-09-24)
- [x] 2" panel 320px width — confirmed in use by all three apps (Matt, 2026-09-30)
