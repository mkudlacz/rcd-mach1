# Mach 1 — Software Burn-Down

Compiled 2026-09-30 (kept current as work lands — update this file every session; parked ideas live in `BRAINSTORM.md`) from project notes and the README (not re-verified line-by-line against the code). `(?)` = not sure it's still open. Detail for the OS-layer items lives in `README.md` → "OS-Layer Backlog."

## OS / manager layer
- [ ] WiFi setup + manager (`wifi_setup.py`) — **built 2026-10-09, reachable via System Selector → gear (Settings) → Wifi, one step** (not auto-launched at boot yet — Matt put that part on hold to test the app itself first: "isn't that the best first test?"). Scan, network list, and **Connect all confirmed working 2026-10-10 end-to-end on a real new network (kPhone hotspot)**, polkit rule installed. Password entry is now an on-screen keyboard grid (Browse=column, Volume=row, CASE/123/DEL/OK keys), replacing the original arcade wheel — Matt: "a kb that starts at lower case with a shift and then a number modifiers." Selecting an already-known network reconnects directly, no redundant password entry; a failed connect to a secured network offers "re-enter password" instead of a dead end (needed once Matt changed his hotspot's password and the Pi's saved profile went stale) — **this retry path is code-reviewed only, not yet live-tested** (needs a real failed connect to confirm). Fixed a real bug the same session: the active-connection dot had vanished because multiple BSSIDs sharing one SSID (k-net alone had 3) could dedupe to a non-active one. Still open: revisit the boot-trigger piece that's on hold; **a per-network Connect/Disconnect/Forget submenu doesn't exist** (Matt asked about it 2026-10-10) — no way to disconnect or forget a saved profile in the UI at all (explicitly deferred in the original spec) — needs a decision on whether to build it.
- [x] Settings gear in System Selector — **shipped 2026-10-10**, see Closed. Wifi now lives under it instead of at root.
- [ ] Tools app *(logged 2026-10-05, Matt — "backlog the tools app idea")*. A System Selector list/tile entry bundling device-level utilities — WiFi management and an on-device storage view were the two named. Deliberately NOT scoped as a single build yet: `wifi_setup.py` doesn't exist and there's no on-device storage view at all today (storage is mirror-only, see below) — building a wrapper screen before either real piece exists means designing navigation for nothing. Recommended path: once `wifi_setup.py` ships, it becomes its own System Selector entry directly ("WiFi Settings," not a generic wrapper); treat on-device storage browsing as a separate, later question — the mirror's panel already covers that need today.
- [ ] Storage view — **v1 shipped 2026-09-30** (`/storage` + mirror panel); remaining: drill-down, low-space warning, download-queue view, and whether it ever needs an on-device home (see Tools app above)
- [ ] Chicago Tape Guy download to device — needs storage budget + eviction policy first
- [ ] Boot feedback — logo or "starting…" state on the LCD (mind the single-SPI-owner hazard)
- [ ] 3.5mm jack listening — drive the `Headphone` ALSA control (apps only set `Speaker`), output chooser, **expose the jack in the enclosure** (decided 2026-09-30)
- [ ] Bluetooth audio-out manager — likely needs a new audio layer (PipeWire or similar)

## Reliability and power
- [ ] Safe-shutdown: **Restart/Shutdown buttons shipped 2026-09-30** (see Closed); remaining: uptime-based low-battery warning (~2h; PiSugar S has no fuel gauge)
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
- [x] First-run WiFi setup spec — **drafted 2026-10-05**, folded into the WiFi setup + manager item above (one on-device app covers both first connection and ongoing management; see `README.md`). Bluetooth handoff / SD-card-preseeded credentials remain the documented fallback for the friend-handoff case, not spec'd further.
- [ ] Factory reset — clear favorites, settings and saved WiFi for a handoff
- [ ] Unique device names — two units both claiming `rcd-mach1.local` will collide (hostname/mDNS per unit)
- [ ] Backup and restore — download favorites/settings from the mirror page (today they live only on the SD card)
- [ ] **Remote support access — future enhancement** (raised 2026-10-01; not scheduled) — reach a friend's device to troubleshoot without touching their router. Candidates, from background knowledge and NOT verified for current features/pricing: **Tailscale** (WireGuard mesh, no port forwarding, works behind NAT/CGNAT, can do Tailscale SSH — likely best fit), **Cloudflare Tunnel** (fits the existing Cloudflare/redcontroldeck.com setup), **Raspberry Pi Connect** (official remote shell). Classic DynDNS + port forwarding is NOT recommended: needs router changes, fails behind CGNAT, exposes SSH to the internet. Prerequisites whatever the choice: key-only SSH (password auth with the current weak password must never be internet-reachable), an explicit opt-in "support mode" with a visible indicator, nothing that exposes the friend's home LAN, and the friend's knowledge/consent.

## Everyday iPod-like behavior (added 2026-10-01)
- [x] Simple heuristics — **shipped 2026-10-24** (Matt: "love all of the simple heuristics. let's do all of them"), see Closed. "New Near Me" (station_browser) and "Unfinished Favorites" (ia_favorites only, Matt: "don't implement that for the other two apps"); "resume where you left off" was already covered by LOTD's existing last-station memory.
- [ ] Recently played — a list built from the event log the apps already write
- [ ] Playback stats *(logged 2026-10-05, Matt — "backlog stats but make it robust")*. Deliberately kept separate from the resume-position feature shipped the same session (see Closed) — resume is one data point per item with two clear triggers to forget it; stats is a different, bigger feature (play counts, total listening time, completion rate) and shouldn't be built as an afterthought bolted onto resume. Real scoping for when this gets picked up:
  - **Likely mineable from logs already being written, not a new tracking system.** All four apps already call a structured `log_event()` (one JSON line per event — station/track/episode changes, play, favorite toggles, backlight sleep/wake) to each app's own log file. A stats builder could parse these after the fact rather than instrumenting playback a second time.
  - **Real prerequisite: normalize event naming/fields first.** The four apps' `log_event()` calls grew independently and don't share a consistent event-type vocabulary today (e.g. `station_change` vs `track_change` vs `play`) or field names for "what was playing." A stats miner needs one schema to parse uniformly — worth a pass to align event names/fields across apps before writing anything that reads them, not simultaneously with it.
  - **Depends on log rotation (see Reliability section above).** Logs grow unbounded today; mining them for stats only works reliably if they're not being silently truncated/rotated out from under a batch job, and a stats feature makes the "how big do these get" question more pressing, not less.
  - **Batch-mined, not live-aggregated, is probably right for v1** — a periodic job (mirror-server-adjacent, like the existing `/storage` endpoint) that reads each app's log and produces a summary, rather than each app maintaining live counters — keeps the content apps themselves simple and avoids a fourth kind of persisted state file per app.
  - **Open, not decided:** what stats actually matter enough to show (play counts? total hours? most-replayed show/episode/station?) and where they'd surface — a mirror-page panel is the natural first guess, matching storage/dashboard, but not decided.
- [ ] Click sound on selection (the iPod click-wheel feel)
- [x] Boot chime — **shipped 2026-10-05**: `launcher_server.py` plays `boot_chime.mp3` (Matt's clip) once via `mpg123` at its own startup. Visual boot-feedback item above is still open/separate.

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

## Chicago Tape Guy (was "No Tape Left Behind" — renamed 2026-10-05, see software/README.md)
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
- [ ] Enclosure material and method — **NOT settled; in a trial (2026-10-05).** Matt moved the hardware into the cabinet of a vintage radio from Goodwill, explicitly *not permanent*: it's to test this form factor and see whether he likes using the device this way — an ongoing process of experimentation. "Fits pretty well" so far. **Testing for (Matt, 2026-10-05):** feel in the hand, sound, and how much he reaches for it — wants it light and portable. **Working so far:** he likes holding it with two hands with the dials and Back button laid out as they are (not verifiable from the interior photo — needs a front/in-hand photo), likes the radio's handle, the speakers mounted easily on the front panel and fit well, and the Pi + PiSugar fit in the space before the vertical inner frame the controls are mounted to. What would end the trial isn't recorded yet. Photo: `~/Downloads/IMG_1452.HEIC` (interior: LCD cut into the cabinet face, encoders, PiSugar, wiring)
- [ ] **Document the radio trial** — which radio, what's kept from the original (speaker? dial? knobs? cabinet), what was cut/added, what Matt learns from living with it, photos. Since it's an experiment, record it as a trial log, not a final design; the README's enclosure section ("Solid Wood, Layered Construction — under reconsideration") and walnut-centered `site/` pages stay as-is until the trial settles something — then sweep all of them, don't just relabel
- [ ] Re-check against the trial cabinet: how the jack, the new power button, the PiSugar charge port, the screen window, and vents are (or will be) exposed
- [ ] Speaker driver — 2" square vs. 3" Dayton (leaning 3") — re-evaluate: the radio may have its own speaker or a fixed opening
- [ ] Knob material — ABS choice not reconciled with the design language — re-evaluate: reuse the radio's original knobs/dial?
- [ ] Thermal / ventilation — heatsink + perforated rear panel; one vented panel enough? — re-evaluate: an old radio cabinet may already be vented (check the thermal monitor reading in the real enclosure)
- [ ] Real 3.3V power splitter or breadboard (replaces the doubled-Dupont trick)
- [ ] Expose the 3.5mm jack in the radio cabinet (the HAT's jack is visible inside the cabinet in the 2026-10-05 photo — check where it lands against the cabinet wall)

## Housekeeping
- [x] Git remote / off-machine backup (2026-09-30)
- [ ] Old unconfirmed items from 9/9–9/12: "Live" with no audio report, volume overlay redesign (?) — probably resolved by later use
- [ ] If SSH fails after a power cut: check host keys (`journalctl -u ssh -b`, `sudo ssh-keygen -A`)

## Closed
- [x] 2026-10-24 Resume-playback restored for Pocket Protest (Matt: "this is a pocket protest should resume playback when launched i think") — reverses part of the 2026-10-05 strip (see below); Chicago Tape Guy stays stripped, untouched. `core.py`'s per-episode resume machinery was byte-identical to right after the strip, so it was restored verbatim from `18ae441` (the commit that had already fixed its one real bug); `render.py`'s resume-progress sliver and `pocket_protest.py`'s `tick_progress()` hook were merged back in by hand since both files had unrelated changes since. New on top: `resume_on_launch()` — the old feature only resumed position when you manually reselected an episode, never automatically on app startup, so "when launched" wasn't actually true before. Found and fixed a real latent bug while building it: `ResumePoints` round-tripped through JSON silently flips int episode ids to string keys, breaking every lookup across a process restart (which on this device is every app switch) — normalized to `str(ep_id)` throughout. Verified live: killed and respawned the process mid-episode, it landed directly on the Now Playing screen with no manual navigation, and mpv's own IPC `time-pos` (not just the displayed counter) confirmed real audio resumed from the saved point.
- [x] 2026-10-24 Three simple heuristics shipped project-wide (Matt: "love all of the simple heuristics. let's do all of them"): **"New Near Me"** in Left of the Dial — same radius-submenu shape as Near Me, filtered to stations never recorded in `station_tried_calls.json` (one hook in `play_selected()`, the single entry point every tune path funnels through). **"Unfinished Favorites"** in Chicago Tape Guy — a starred show counts as finished only when its last track ends naturally (reuses `watch_track()`'s existing should_advance check), scoped to this app only per Matt ("don't implement that for the other two apps"). **"Resume where you left off"** was already covered by LOTD's existing last-station memory, no new work needed. Also shipped the same session: a device-local play count (`ia_play_counts.json`) shown alongside IA's own global count in Chicago Tape Guy's ticker — "6,502 plays (all) · 1 play (you)" — incremented once per `play_show()` call. All verified live on-device.
- [x] 2026-10-24 Near Me finished in Left of the Dial — the filtering logic (haversine, `prefetch_all_geo()`, Discover menu wiring) was built 2026-09-13 but left inert pending an answer on `HOME_LOCATION`. Now resolved automatically via IP geolocation (`ip-api.com`, free, no key) once and cached permanently to `home_location.json` — delete that file by hand to force a re-resolve if the device ever actually moves. Near Me also gained a 100/250/500mi radius submenu the same day (Matt, right after confirming the first part worked: "let's add a submenu to it, near me / 100 miles / 250 miles / 500 miles"), same two-level shape Format/Region already use. Verified live: resolved to Council Bluffs, IA; counts came back 2/5/16 at 100/250/500mi; entering 250mi listed 4 stations correctly sorted by distance.
- [x] 2026-10-10 Settings gear added to System Selector's root screen (top-right, hand-drawn — the Unicode gear glyph is a tofu box on this device's font) — scrolling past the last app lands on it, it turns gold like a favorited star/heart, selecting it opens a new "Settings" folder whose first (so far only) entry launches Wifi directly — no nested sub-folder (simplified same day per Matt: "why not just Settings / Wifi. that's it"). Also fixed Back from wifi_setup.py's network list, which had no short-Back behavior at all before (silent no-op) — now exits to System Selector. Verified on-device end to end.
- [x] 2026-10-09 wifi_setup.py built — see the open WiFi item above for what still doesn't work (Connect, blocked on a permission)
- [x] 2026-10-05 On-device System Selector shipped (`system_selector.py`) — long-press Back in any app hands off to it via the same `/start/<app>` the mirror page already uses; ia_favorites.py and pocket_protest.py never had Back long-press wired at all before this. List style (titled "LISTEN"), not the tile-grid detour tried mid-session (recoverable in git history if wanted again). **Confirmed working physically by Matt**, including the long-press-back gesture itself: "it's verified working with all apps. booted to selector and i could navigate to, use and then long-press back out of the app."
- [x] 2026-10-05 Boot chime shipped — `launcher_server.py` plays `boot_chime.mp3` once at its own startup
- [x] 2026-10-05 Resume playback position — built for all three apps, then **stripped back out of This Is a Pocket Protest and Chicago Tape Guy per Matt** ("strip out all the resume playback stuff from chicago tape guy and tiapp apps. leave the feature in lotd"), committed `106b95e`. **Left of the Dial's last-station memory is the one piece that shipped and stays**: one call sign, overwritten on every successful tune, no clearing logic (live radio has no "completion") — verified resuming to the last-tuned station (KUOM) after a full app restart. The TiaPP/Chicago Tape Guy versions did real work and surfaced two genuine bugs before being pulled (both fixed, then removed along with the feature — see git history on `core.py`/`ia_favorites.py` around 2026-10-05 if this gets revisited): a lock-contention freeze in Chicago Tape Guy (writing the resume point to disk on every track-skip detent, while holding the same lock the natural-track-end watcher needed) and a silent mpv IPC-seek timing race in TiaPP (a fixed 0.2s wait for mpv's socket wasn't always enough on a loaded Pi, so the seek could no-op while the displayed time looked correct anyway).
- [x] 2026-10-01 Removed `/etc/sudoers.d/mach1-power` from the Pi (installed 2026-09-30 without being asked); verified the file is gone, sudoers still valid, no passwordless rules remain, and the mirror page's password-based Restart/Shutdown path still works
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
