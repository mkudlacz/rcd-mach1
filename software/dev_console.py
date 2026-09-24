#!/usr/bin/env python3
"""Terminal frontend for core.py — test the four listening modes and real
audio playback (via afplay) on a Mac, no Pi/LCD/encoders required. Points
straight at the existing Archive Extract/ and artwork/ folders in the
separate "This Is a Pocket Protest" project by default, so nothing needs
to be copied anywhere to try this out.

Run: python3 dev_console.py
Commands each prompt: j/k (or n/p) move, enter/s select, b back, f favorite
(only while playing), q quit.
"""
import os
import sys

_APP_DIR = os.path.dirname(os.path.abspath(__file__))
# App code moved into Mach1/software/ 2026-09-21 — content (audio/artwork/
# metadata pipeline) deliberately stayed in the original project, so this is
# an explicit absolute path now, not derived from this file's own location.
_CONTENT_ROOT = os.path.expanduser("~/Projects/This Is a Pocket Protest")

# Point straight at the existing project folders — set before importing core,
# since core.py reads these as module-level constants at import time.
os.environ.setdefault("POCKET_PROTEST_EPISODES", os.path.join(_CONTENT_ROOT, "episodes_recovered.json"))
os.environ.setdefault("POCKET_PROTEST_AUDIO_ROOT", os.path.join(_CONTENT_ROOT, "Archive Extract"))
os.environ.setdefault("POCKET_PROTEST_ARTWORK_ROOT", os.path.join(_CONTENT_ROOT, "artwork"))
os.environ.setdefault("POCKET_PROTEST_FAVORITES", os.path.join(_APP_DIR, "pocket_protest_favorites.json"))

import core  # noqa: E402  (must follow the environ.setdefault calls above)


def render(session):
    os.system("clear")
    print("=" * 60)
    print("POCKET PROTEST — dev console")
    print("=" * 60)

    if session.playing_ep is not None:
        ep = session.playing_ep
        fav = "★" if session.favorites.is_favorite(ep["id"]) else " "
        bar_w = 40
        frac = session.player.progress_fraction()
        filled = int(bar_w * frac)
        bar = "=" * filled + "-" * (bar_w - filled)
        dur = ep.get("duration_seconds")
        print(f"\n  NOW PLAYING  [{fav}]\n")
        print(f"  {ep['title']}")
        print(f"  {ep['era']} · {core.format_date(ep)}")
        art = core.artwork_path(ep)
        print(f"  artwork: {art if art else '(none)'}")
        print(f"\n  [{bar}] {core.format_clock(session.player.elapsed())} / {core.format_clock(dur)}")
        if session.screen != core.SCREEN_PLAYING:
            print("\n  (browsing away — still playing in the background)")
    else:
        print()

    print()
    if session.screen == core.SCREEN_TREETOP:
        print("  MODE")
        for i, m in enumerate(core.MODES):
            marker = ">" if i == session.cursor else " "
            print(f"  {marker} {core.MODE_LABELS[m]}")
    elif session.screen == core.SCREEN_DISCOVER_MENU:
        print("  DISCOVER")
        for i, item in enumerate(core.DISCOVER_ITEMS):
            marker = ">" if i == session.cursor else " "
            print(f"  {marker} {core.DISCOVER_LABELS[item]}")
    elif session.screen == core.SCREEN_SHOW_LIST:
        print("  SHOWS")
        for i, era in enumerate(session.era_names()):
            marker = ">" if i == session.cursor else " "
            print(f"  {marker} {era}")
    elif session.screen == core.SCREEN_YEAR_LIST:
        print("  YEARS")
        for i, year in enumerate(session.year_list()):
            marker = ">" if i == session.cursor else " "
            print(f"  {marker} {year}")
    elif session.screen == core.SCREEN_MONTH_LIST:
        print(f"  {session.selected_year}")
        for i, month in enumerate(session.month_list(session.selected_year)):
            marker = ">" if i == session.cursor else " "
            print(f"  {marker} {core.month_label(month)}")
    elif session.screen == core.SCREEN_EPISODE_LIST:
        if session.mode == core.MODE_YEARS:
            label = f"{core.month_label(session.selected_month)} {session.selected_year}"
        elif session.mode == core.MODE_SHOW:
            label = session.selected_show
        else:
            label = core.MODE_LABELS[session.mode]
        print(f"  {label}  ({len(session.list_items)} episodes)")
        window = 12
        start = max(0, min(session.cursor - window // 2, max(0, len(session.list_items) - window)))
        for i in range(start, min(len(session.list_items), start + window)):
            ep = session.list_items[i]
            marker = ">" if i == session.cursor else " "
            fav = "★" if session.favorites.is_favorite(ep["id"]) else " "
            print(f"  {marker} {fav} {core.format_date(ep):>14}  {ep['title']}")
    elif session.screen == core.SCREEN_PLAYING:
        pass  # already shown above

    print()
    print("-" * 60)
    cmds = "j/k move   enter/s select   b back   q quit"
    if session.playing_ep is not None:
        cmds += "   f favorite"
    print(f"  {cmds}")


def main():
    session = core.Session()
    try:
        while True:
            render(session)
            try:
                cmd = input("> ").strip().lower()
            except EOFError:
                break
            if cmd in ("q", "quit", "exit"):
                break
            elif cmd in ("j", "n", ""):
                session.move(1)
            elif cmd in ("k", "p"):
                session.move(-1)
            elif cmd in ("s", "enter", "select"):
                session.select()
            elif cmd in ("b", "back"):
                if not session.back() and session.playing_ep is not None:
                    session.screen = core.SCREEN_PLAYING
            elif cmd in ("f", "fav", "favorite") and session.playing_ep is not None:
                session.toggle_favorite_current()
            elif cmd in ("np", "playing") and session.playing_ep is not None:
                session.screen = core.SCREEN_PLAYING
    finally:
        session.shutdown()
        print("\nStopped.")


if __name__ == "__main__":
    main()
