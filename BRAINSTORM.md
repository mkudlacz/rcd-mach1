# Mach 1 — Backlog Brainstorm (parked ideas)

Ideas raised 2026-10-01 that Matt chose not to add to `BACKLOG.md` yet. These are **not commitments** — they're here so they don't get lost. Pull one into `BACKLOG.md` when you want it.

## Everyday iPod-like behavior
- **Sleep timer** — stop playback after N minutes (a long-form listening / bedtime feature)
- **Resume inside long shows and episodes** — pick up mid-track where you left off (Pocket Protest files are hours long); the long-form cousin of boot-resume
- **Hold/lock gesture** — so encoder clicks in a bag don't change anything

## Audio
- **Tone/EQ** — the WM8960 exposes EQ and 3D controls
- **Headphone volume cap** — a safety limit for the 3.5mm output (pairs with the 3.5mm listening item)
- **Bluetooth sink mode** — the device acts as a speaker for a phone (the "speaker" half of the iPod-speaker idea)

## Setup and security
- **Admin password change from the UI** — plus the already-open question of auth for the control APIs

## Left of the Dial
- **Record a live show to the device** *(Matt, 2026-11-01: "what if you could press and hold on browse in the LotD app and record the show to the pi?")*. Explicitly flagged by Matt as a bigger build, not a quick add — real sub-pieces, probably worth phasing:
  - **Capture**: `mpg123` decodes and plays in one step, it doesn't cleanly tee a copy while playing — likely a second, independent process hitting the same station URL purely to save the raw stream to disk, alongside (not replacing) the normal playback path. Keeps the original compressed format, doesn't touch existing playback code.
  - **Gesture (decided, Matt 2026-11-01)**: hold Browse to start, hold again to stop — symmetric, and not even a new pattern in this codebase: Pocket Protest's scrub mode already toggles the exact same way (`scrub_mode = not scrub_mode` on a single Browse hold). Also auto-stops on switching stations — considered and explicitly rejected letting one recording span multiple stations ("interesting... but I think that gets a little messy/confusing"), so a recording is always exactly one station, one continuous span. Hooks naturally into `play_selected()`, the single point every tune already funnels through (same hook `record_tried()`/`record_recently_played()` use) — "a different call sign started playing" is the trigger.
  - **Storage (decided, Matt 2026-11-01): hard 1-hour cap per recording.** Ties directly into the already-open storage-budget/low-space-warning gap (see Reliability and survival in `BACKLOG.md`) — an indefinite live stream recording would've made that urgent rather than theoretical; the cap sidesteps it. Bounded and reasonable in real terms: at a typical ~128kbps web radio bitrate, 1 hour is roughly 55-60MB worst case. Still open: silent hard stop at 60:00, or some warning as it approaches — not decided, not urgent to decide yet.
  - **File/list management**: recordings need their own manifest (new JSON file, same pattern as every other piece of persisted state in this project) and their own list screen with date/time visible per row, plus a storage bucket of their own (ties into the existing `/storage` view).
  - **Recording-in-progress indicator**: a red dot near the Live pill — small, consistent with the project's existing visual-cue conventions (gold dot/sliver elsewhere).
  - **Screenshot timeline (v2, not v1)**: Matt's idea of periodically snapshotting device state during a recording so waking the screen later during playback shows something contextual instead of blank/current info. Genuinely novel and doable — frames are small (~10KB each; even one every 30s across a 2hr show is only ~2-3MB) and the exact machinery already exists via `mirror.png`'s write path — but it's a second feature (a scrubbable visual history synced to audio), not a detail of the first. Worth building record → save → list → play as v1 first, this as a clearly separate phase after.

## Dev workflow and apps
- **Deploy script** — warns before restarting a playing app (every deploy so far has been a manual `scp`)
- **Local Files app** — play anything downloaded or copied onto the device; the natural destination for the download-to-device feature
