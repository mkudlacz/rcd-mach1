# AirPlay 2 / HomeKit Output — Backlog

**Status: parked, not committed.** Researched 2026-09-06. Not part of the Mk.2C spec — this is notes for later, in case it's revisited.

## The idea

Mk.2C already sends audio out over Bluetooth A2DP (AirPods, BT speakers). Could it also send directly to a HomePod or other AirPlay 2 speaker as a third output path — no pairing dance, just picks up in the room?

## What the research found

- **BabelPod** (`afaden/babelpod`, `maexdaemaege/babelpod` — identical, frozen since June 2023) — a Node.js Pi project proving the concept works in principle: it streamed audio to a real HomePod mini.
- **`node_airtunes2`** (the library BabelPod actually depends on) — a reverse-engineered implementation of the classic AirTunes/RAOP protocol (not true AirPlay 2 multi-room) with an added pairing/auth layer that mimics a real Apple sender. Its own README confirms testing against "HomePod mini (with/without passcode, tvOS 15.4.1)" — 2022-era.
- **`owntone-server`** (successor to forked-daapd) — a real, actively maintained media server (wiki page last edited April 2025) with built-in AirPlay 2 sending. More credible than BabelPod: an active project with real HomePod usage on record, not a stale hobby fork. Its analog-in-to-AirPlay wiki guide is aimed at a different use case (turntable line-in), but the reusable part is the AirPlay-out engine itself, which could take Mach 1's own stream as its source instead.
- **`pyatv`** (`postlund/pyatv`) — a Python library, actively maintained with CI, whose own docs confirm AirPlay audio streaming to HomePod/AirPort Express/third-party speakers. Better language fit than either of the above, since Mach 1's whole stack is Python (`mpv`, PulseAudio, `gpiozero`).

## The real risk — not hypothetical, found in the research itself

`owntone-server` issue #1344, "AirPlay to HomePods no longer working": a user's HomePod minis simply stopped accepting connections while every non-Apple AirPlay 2 speaker kept working — logs showed `"The AirPlay 2 device failed to activate."` This is a maintained project, not an abandoned one, and it still broke from Apple's side with no local fix available. (Comment thread wasn't fetched — resolution status unknown.)

This is a direct tension with a principle already written into the main build doc: the gift build has **no SSH-in fallback** for a non-technical friend, and the update mechanism is designed around failing safe on its own. A HomePod-output feature that can go silently dark from an Apple software update, with no way for the device to route around it, cuts against that goal specifically — not a generic "reverse-engineered stuff is risky" concern, but a real conflict with a design decision already made for this build.

## Burndown — what would need to happen before this could ship

- [ ] Prototype `pyatv` (preferred over `owntone-server` or BabelPod for the Python-stack fit) against a real HomePod, outside of Mach 1 entirely
- [ ] Run it for at least a week of real use, then again after at least one HomePod/tvOS software update cycle, to see how it holds up
- [ ] Decide whether this ships as a monitored/optional feature (with some way for the device or Matt to detect and report failure) or gets dropped for good the first time it breaks
- [ ] If it ships, document it as best-effort, not guaranteed — especially important for the gift build, where "it just stopped working" has no easy diagnosis path

## Sources

- Reddit thread that started this (not fetched directly — Claude Code is blocked from reddit.com; secondhand via search only): [r/HomePod — BabelPod lives, output audio to HomePod from...](https://www.reddit.com/r/HomePod/comments/n52got/babelpod_lives_output_audio_to_homepod_from/)
- github.com/afaden/babelpod, github.com/maexdaemaege/babelpod
- github.com/ciderapp/node_airtunes2
- github.com/postlund/pyatv
- github.com/owntone/owntone-server/wiki/Making-an-Analog-In-to-Airplay-RPi-Transmitter
- github.com/owntone/owntone-server/issues/1344
