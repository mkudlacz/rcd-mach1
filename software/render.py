#!/usr/bin/env python3
"""Pure rendering: core.Session -> a 320x240 PIL canvas, landscape,
as-authored (the caller rotates for panel mounting, same as every other
Mach 1 app — see mirror.py's own comment on why it undoes that rotation).
No hardware calls, no threading, no display_lock — pocket_protest.py wraps
these with its own hardware timing/locking; mac_mirror.py just calls them
directly on a Mac. One rendering path, so a Mac preview can't silently
drift from what the real LCD shows.

Font path assumes the LCD driver's bundled font is present (real on the
Pi at FONT_PATH below; not present on a Mac) — falls back to PIL's default
bitmap font when it's missing, so a Mac preview still renders something
recognizable rather than crashing on import.
"""
import os
import time
from PIL import Image, ImageDraw, ImageFont, ImageOps

import core

FONT_PATH = '/home/rcd_admin/LCD_Module_RPI_code/RaspberryPi/python/Font/Inter.ttf'
GOLD = (201, 162, 39)
DIM = (140, 140, 140)
FAINT = (90, 90, 90)
WHITE = (235, 235, 235)
BG = (17, 17, 17)
BORDER_COLOR = (48, 44, 34)
WIDGET_BORDER_COLOR = (50, 50, 50)
NOW_PLAYING_BAND = (51, 51, 51)
ORANGE = (214, 122, 40)  # same value as station_browser.py's/ia_favorites.py's ORANGE
VOLUME_PANEL_GREY = (128, 128, 128)
VOLUME_BAR_TRACK = (90, 90, 90)
VOLUME_BAR_FILL = GOLD
SCREEN_W = 320
PAD = 22
BORDER_INSET = 8
BREADCRUMB_ALPHA = 0.7  # station_browser.py's exact value (Matt 2026-09-14)

_HAS_REAL_FONT = os.path.exists(FONT_PATH)


def dim(color, alpha, base=None):
    """Blend `color` toward `base` (BG by default) at `alpha` opacity —
    ported verbatim from station_browser.py's dim(), same reason: PIL draws
    flat RGB, no real alpha, so a dimmed color is just precomputed as a mix
    with whatever's actually behind it. `base` defaults to BG (the card
    background, what every existing caller draws over); pass a different
    base for something drawn over its own differently-colored surface —
    e.g. the paused-circle indicator, drawn over the gold progress fill."""
    if base is None:
        base = BG
    return tuple(int(c * alpha + b * (1 - alpha)) for c, b in zip(color, base))


def inter(size, weight=400, opsz=32):
    if not _HAS_REAL_FONT:
        return ImageFont.load_default()
    font = ImageFont.truetype(FONT_PATH, size)
    try:
        font.set_variation_by_axes([opsz, weight])
    except Exception:
        pass
    return font


_font_cache = {}


def get_font(size, weight=800):
    key = (size, weight)
    if key not in _font_cache:
        _font_cache[key] = inter(size, weight=weight)
    return _font_cache[key]


def line_height(font):
    try:
        a, d = font.getmetrics()
        return a + d
    except Exception:
        return 14  # PIL's default bitmap font has no usable getmetrics()


def truncate_to_width(draw, text, font, max_width):
    if draw.textlength(text, font=font) <= max_width:
        return text
    while text and draw.textlength(text + "…", font=font) > max_width:
        text = text[:-1]
    return text + "…" if text else ""


def wrap_lines(draw, text, font, max_width, max_lines=2):
    """Word-wrap into up to max_lines, ellipsizing the last line if there's
    still more text than that many lines can hold. Used where a field should
    flow onto a second line instead of scrolling (Matt, 2026-09-21: podcast
    name on Now Playing) — draw_marquee_line's hold-then-scroll is for
    fields that stay single-line."""
    words = text.split()
    lines = []
    current = ""
    i = 0
    while i < len(words) and len(lines) < max_lines:
        trial = f"{current} {words[i]}".strip()
        if not current or draw.textlength(trial, font=font) <= max_width:
            current = trial
            i += 1
        else:
            lines.append(current)
            current = ""
    if current:
        lines.append(current)
    if i < len(words) and lines:
        lines[-1] = truncate_to_width(draw, lines[-1] + "…", font, max_width)
    return lines


def draw_frame_border(draw):
    draw.rounded_rectangle(
        [(BORDER_INSET, BORDER_INSET), (SCREEN_W - BORDER_INSET, 240 - BORDER_INSET)],
        radius=14, outline=BORDER_COLOR, width=2,
    )


def draw_speaker_icon(draw, cx, cy, color, size=15, muted=False):
    """Ported verbatim from ia_favorites.py — speaker body + cone + two
    sound-wave arcs from primitives, no icon font/asset needed. Muted just
    omits the sound-wave arcs."""
    body_w, body_h = size * 0.55, size * 0.9
    left = cx - size * 1.3
    draw.rectangle([left, cy - body_h / 2, left + body_w, cy + body_h / 2], fill=color)
    draw.polygon([
        (left + body_w, cy - body_h / 2),
        (left + body_w + size * 0.7, cy - size),
        (left + body_w + size * 0.7, cy + size),
        (left + body_w, cy + body_h / 2),
    ], fill=color)
    if muted:
        return
    tip_x = left + body_w + size * 0.7
    for r in (size * 0.55, size * 0.95):
        draw.arc([tip_x - r * 0.2, cy - r, tip_x + r * 1.6, cy + r], start=-45, end=45, fill=color, width=2)


def draw_volume_panel(draw, vol, muted=False):
    """Ported verbatim from ia_favorites.py — same rounded grey badge,
    speaker icon, and percentage bar, no separate text/numeral."""
    panel_w, panel_h = 148, 116
    px0 = (SCREEN_W - panel_w) // 2
    py0 = (240 - panel_h) // 2 - 6
    draw.rounded_rectangle([(px0, py0), (px0 + panel_w, py0 + panel_h)], radius=16, fill=VOLUME_PANEL_GREY)
    draw_speaker_icon(draw, px0 + panel_w // 2, py0 + 42, WHITE, muted=muted)
    bar_w = panel_w - 36
    bar_x0 = px0 + 18
    bar_y0 = py0 + panel_h - 30
    bar_h = 10
    draw.rounded_rectangle([(bar_x0, bar_y0), (bar_x0 + bar_w, bar_y0 + bar_h)], radius=bar_h // 2, fill=VOLUME_BAR_TRACK)
    if not muted:
        fill_w = max(bar_h, round(bar_w * (vol / 100)))
        draw.rounded_rectangle([(bar_x0, bar_y0), (bar_x0 + fill_w, bar_y0 + bar_h)], radius=bar_h // 2, fill=VOLUME_BAR_FILL)


def draw_volume_overlay(vol, muted=False):
    canvas = Image.new("RGB", (SCREEN_W, 240), BG)
    draw = ImageDraw.Draw(canvas)
    draw_frame_border(draw)
    draw_volume_panel(draw, vol, muted=muted)
    return canvas


def flash_overlay(canvas, alpha):
    """Blends canvas toward white at a given alpha — the pixel op behind
    pocket_protest.py's screen-flash button feedback (Matt, 2026-11-09:
    "a screen flash (accessibility style)... subtle"). Lives here, not
    in pocket_protest.py, for the same reason every other pixel
    operation does — this file owns all screen drawing; that one only
    wires hardware input/output around it."""
    white = Image.new("RGB", canvas.size, (255, 255, 255))
    return Image.blend(canvas, white, alpha)


# ---- scroll/ticker animation state — ported from ia_favorites.py's
# draw_marquee_line/draw_context_row (proven live, Matt 2026-09-13: "long
# lines scroll instead of shrinking", "soothing... like a screensaver" for
# the context row). Module-level and time.time()-driven like the original,
# so this stays a pure function of wall-clock time — no threading here,
# same "no hardware calls, no threading" contract as the rest of this file.
# NEEDS_SCROLL_TICK is the one side effect: draw_marquee_line/draw_context_row
# only ever set it True; resetting it False before each draw is the caller's
# job (same split ia_favorites.py's tick_track_scroll() uses), since either
# draw_list() or draw_now_playing() might be the one doing the scrolling —
# render.py itself never schedules anything. See pocket_protest.py's
# tick_scroll()/ensure_scroll_tick_running() for the timer that reads it.
MARQUEE_HOLD_SECONDS = 4.0
MARQUEE_SPEED = 24  # px/second
NOW_PLAYING_ROW_HOLD_SECONDS = 0.3  # near-immediate — Matt, 2026-09-24: "should begin scrolling
                                      # almost immediately to orient the user" (the backlight sleeps fast)
_marquee_state = {}

CONTEXT_HOLD_SECONDS = 6.0
CONTEXT_SLIDE_SPEED = 18  # px/second
_context_state = {"phase": "hold", "phase_start": 0.0, "fragment_index": 0}

NEEDS_SCROLL_TICK = False


def draw_marquee_line(canvas, draw, text, font, y, color, box_left, box_width, bg=BG, key="default",
                       hold_seconds=MARQUEE_HOLD_SECONDS, segments=None):
    """Long lines scroll instead of shrinking to fit (shrinking makes text
    illegibly small). Hold for MARQUEE_HOLD_SECONDS, then scroll one full
    pass at MARQUEE_SPEED, then hold again — not a continuous loop.

    segments, if given, is a list of (fragment_text, fragment_color) drawn
    left-to-right in place of the plain text/color pair — e.g. the
    episode title in GOLD followed by the chapter info in DIM (Matt,
    2026-09-24, re-added — this existed once before, was reverted to a
    single-color string, and is genuinely needed again for the same
    two-tone idea, just gold-then-grey instead of the earlier gold-then-
    grey-with-quotes attempt). `text` still carries the full concatenated
    string for width measurement and the scroll-state key/reset check
    either way."""
    global NEEDS_SCROLL_TICK
    # box_width often arrives derived from draw.textlength() (e.g. a star
    # icon's width subtracted out) — that returns a float, and Image.new()
    # below requires an int size. Crashed live on real hardware, 2026-09-20:
    # never surfaced on the Mac preview because its fallback font never
    # rendered text wide enough to actually reach the scrolling branch.
    box_width = int(box_width)
    text_w = max(1, int(draw.textlength(text, font=font)))
    h = line_height(font)

    def _draw_segments(d, x0, y0):
        if segments is None:
            d.text((x0, y0), text, font=font, fill=color)
            return
        x = x0
        for seg_text, seg_color in segments:
            d.text((x, y0), seg_text, font=font, fill=seg_color)
            x += d.textlength(seg_text, font=font)
    if text_w <= box_width:
        _draw_segments(draw, box_left, y)
        _marquee_state.pop(key, None)
        return

    now = time.time()
    state = _marquee_state.get(key)
    if state is None or state["text"] != text:
        state = {"text": text, "phase": "hold", "phase_start": now}
        _marquee_state[key] = state

    NEEDS_SCROLL_TICK = True
    gap_px = box_width // 2
    period = text_w + gap_px

    if state["phase"] == "hold":
        offset = 0
        if now - state["phase_start"] >= hold_seconds:
            state["phase"] = "scroll"
            state["phase_start"] = now
    else:
        offset = int((now - state["phase_start"]) * MARQUEE_SPEED)
        if offset >= period:
            state["phase"] = "hold"
            state["phase_start"] = now
            offset = 0

    strip = Image.new("RGB", (period, h), bg)
    _draw_segments(ImageDraw.Draw(strip), 0, 0)
    window = Image.new("RGB", (box_width, h), bg)
    part1 = strip.crop((offset, 0, min(offset + box_width, period), h))
    window.paste(part1, (0, 0))
    if part1.width < box_width:
        part2 = strip.crop((0, 0, box_width - part1.width, h))
        window.paste(part2, (part1.width, 0))
    canvas.paste(window, (box_left, int(y)))


def draw_context_row(canvas, draw, fragments, y, font, color, box_left, box_width):
    """Holds a fragment still, slides it fully off to the left, swaps to
    the next one — a one-way exit, not marquee's loop-back. A fragment
    wider than the box just gets progressively revealed as it slides
    through and off, no separate "does it fit" branch needed."""
    global NEEDS_SCROLL_TICK
    if not fragments:
        return
    box_width = int(box_width)  # same float-from-textlength() guard as draw_marquee_line
    _context_state["fragment_index"] %= len(fragments)
    text = fragments[_context_state["fragment_index"]]
    text_w = max(1, int(draw.textlength(text, font=font)))
    h = line_height(font)
    now = time.time()

    if _context_state["phase"] == "hold":
        offset = 0
        if now - _context_state["phase_start"] >= CONTEXT_HOLD_SECONDS:
            _context_state["phase"] = "slide"
            _context_state["phase_start"] = now
    else:
        offset = (now - _context_state["phase_start"]) * CONTEXT_SLIDE_SPEED
        if offset >= text_w:
            _context_state["fragment_index"] = (_context_state["fragment_index"] + 1) % len(fragments)
            _context_state["phase"] = "hold"
            _context_state["phase_start"] = now
            offset = 0

    NEEDS_SCROLL_TICK = True
    text_img = Image.new("RGB", (text_w, h), BG)
    ImageDraw.Draw(text_img).text((0, 0), text, font=font, fill=color)
    window = Image.new("RGB", (box_width, h), BG)
    window.paste(text_img, (-int(offset), 0))
    canvas.paste(window, (box_left, int(y)))


BREADCRUMB_Y = 10
NAV_LEFT_PAD = PAD + 8  # station_browser.py: this one row gets extra left margin, not the rest of the card
DIVIDER_Y = BREADCRUMB_Y + 17
font_banner = None  # set lazily below — get_font() isn't defined yet at module load time


def now_playing_breadcrumb_segments(session):
    """Mode + queue position — the same "show the whole path" idea as
    station_browser.py's breadcrumb. Discover-reached episodes get richer
    context (Matt, 2026-09-23: the generic mode label "isn't descriptive
    enough") — Shows path shows the show name, Years path shows year +
    month, both ahead of the queue position.

    Values come from the playing episode's own data (ep["era"], its actual
    date) rather than session.selected_show/selected_year/selected_month —
    those drift if the user browses a *different* show/year while this
    episode keeps playing in the background, same bug class already fixed
    for Shuffle's re-entry (2026-09-21). Deriving from the episode itself
    means the values shown can never be wrong, even if which branch runs
    could rarely be stale in that exact scenario."""
    ep = session.playing_ep
    if session.mode == core.MODE_SHOW and ep:
        segments = [ep["era"]]
    elif session.mode == core.MODE_YEARS and ep:
        month = core.month_of(ep)
        segments = [core.year_of(ep) or "", core.month_label(month) if month else ""]
    else:
        segments = [core.MODE_LABELS.get(session.mode, "").upper()]
    if session.playing_list and ep:
        ids = [e["id"] for e in session.playing_list]
        if ep["id"] in ids:
            idx = ids.index(ep["id"])
            segments.append(f"{idx + 1} of {len(session.playing_list)}")
    return segments


def draw_breadcrumb(draw, segments, y_offset=0):
    """Ported from station_browser.py's draw_now_playing_breadcrumb: every
    segment but the last in dimmed grey, the last in dimmed gold, both
    alpha-blended toward BG via dim() rather than drawn at full brightness
    — that alpha wash (not just a color swap) is what makes it read as a
    secondary nav row instead of competing with the real content below.
    y_offset shifts the whole row (Now Playing centers its whole block
    vertically inside the frame, 2026-09-23) — 0 for every other caller."""
    global font_banner
    if font_banner is None:
        font_banner = get_font(12, weight=700)
    breadcrumb_y = BREADCRUMB_Y + y_offset
    divider_y = DIVIDER_Y + y_offset
    cx = NAV_LEFT_PAD
    for i, seg in enumerate(segments):
        if not seg:
            continue
        is_last = i == len(segments) - 1
        fill = dim(GOLD, BREADCRUMB_ALPHA) if is_last else dim(DIM, BREADCRUMB_ALPHA)
        draw.text((cx, breadcrumb_y), seg, font=font_banner, fill=fill)
        cx += draw.textlength(seg, font=font_banner)
        if not is_last:
            draw.text((cx, breadcrumb_y), "  |  ", font=font_banner, fill=dim((60, 60, 60), BREADCRUMB_ALPHA))
            cx += draw.textlength("  |  ", font=font_banner)
    draw.line([(PAD, divider_y), (SCREEN_W - PAD, divider_y)], fill=BORDER_COLOR, width=1)


def now_playing_ticker_fragments(ep):
    """Song-list content is the whole point of this row (Matt, 2026-09-20:
    "The Scroll should be the song lists") — era/date now live as their own
    static fields in the body, so they're not repeated here. Historical
    weather for the episode's own date comes after the tracklist when it's
    loaded (non-blocking — see core.day_weather_fragment). Recovered data
    is inconsistent episode to episode (old feed text, not authored for
    this screen) — every fragment is optional and just gets skipped if
    missing, same as ia_favorites.py's day_context_fragments()."""
    fragments = []
    raw = (ep.get("raw_description") or "").strip()
    if raw:
        fragments.append("Tracklist: " + " ".join(raw.split()))
    notes = (ep.get("notes") or "").strip()
    if notes:
        fragments.append(notes)
    weather = core.day_weather_fragment(ep)
    if weather:
        fragments.append(weather)
    if not fragments:
        fragments.append(core.format_date(ep))  # always show *something* rather than an empty row
    return fragments


_artwork_cache = {}


def get_artwork_image(ep, size=(92, 92)):
    """ImageOps.fit scales to cover the target box then center-crops the
    overflow, preserving aspect ratio — a plain .resize() stretches
    whatever the source aspect ratio actually is into a square, which
    is exactly the "terrible" distortion Matt caught live, 2026-09-20:
    most of this recovered artwork is landscape (e.g. 298x188), not square."""
    path = core.artwork_path(ep)
    if not path:
        return None
    key = (path, size)
    if key not in _artwork_cache:
        try:
            img = Image.open(path).convert("RGB")
            _artwork_cache[key] = ImageOps.fit(img, size, method=Image.LANCZOS, centering=(0.5, 0.5))
        except Exception:
            _artwork_cache[key] = None
    return _artwork_cache[key]


def list_title(session):
    # Treetop says the app's own name, mixed case (Matt, 2026-10-05) —
    # was "BROWSE", matching station_browser.py's old convention, which
    # itself switched to its own app name the same day.
    if session.screen == core.SCREEN_TREETOP:
        return "This Is a Pocket Protest"
    if session.screen == core.SCREEN_DISCOVER_MENU:
        return "DISCOVER"
    if session.screen == core.SCREEN_SHOW_LIST:
        return "SHOWS"
    if session.screen == core.SCREEN_YEAR_LIST:
        return "YEARS"
    if session.screen == core.SCREEN_MONTH_LIST:
        return session.selected_year or "YEARS"
    return core.MODE_LABELS.get(session.mode, "").upper()


def episode_row_label(session, ep):
    """Universal episode-row convention: "[N] · [Episode Title] · [Mon Day
    YYYY]" — middle dot, not pipe, per the cross-app list-view convention
    (2026-09-24, ia_favorites.py). Heart, not star (Matt: "the list view
    items shouldn't have stars when we're using hearts") — same show-
    only-when-favorited behavior as before, just the matching glyph.
    Shared by list_label() (a Shows/Years-list row) and
    now_playing_label() (the treetop's Now Playing row) — same format
    either place."""
    fav = "♥ " if session.favorites.is_favorite(ep["id"]) else ""
    return f"{fav}{ep.get('order')} · {ep['title']} · {core.format_date_list(ep)}"


def now_playing_label(session):
    """"Now Playing: [show list item as presented throughout the app]"
    (Matt, 2026-09-24) — reuses episode_row_label() rather than a
    bespoke format."""
    ep = session.playing_ep
    return f"Now Playing: {episode_row_label(session, ep)}" if ep else "Now Playing"


def list_label(session, item):
    if session.screen == core.SCREEN_TREETOP and item == core.MODE_NOW_PLAYING:
        return now_playing_label(session)
    if session.screen == core.SCREEN_TREETOP:
        return core.MODE_LABELS[item]
    if session.screen == core.SCREEN_DISCOVER_MENU:
        return core.DISCOVER_LABELS[item]
    if session.screen == core.SCREEN_SHOW_LIST:
        return item
    if session.screen == core.SCREEN_YEAR_LIST:
        return item
    if session.screen == core.SCREEN_MONTH_LIST:
        return core.month_label(item)
    return episode_row_label(session, item)


def draw_list(session):
    items = session.active_list()
    canvas = Image.new("RGB", (SCREEN_W, 240), BG)
    draw = ImageDraw.Draw(canvas)
    draw_frame_border(draw)
    draw.text((PAD, PAD), list_title(session)[:26], font=get_font(24, weight=800), fill=GOLD)

    if not items:
        draw.text((PAD, 100), "(empty)", font=get_font(18, weight=500), fill=DIM)
        return canvas

    idx = session.cursor
    row_h = 28
    # 6, not 5 (Matt, 2026-10-31: "Now playing drifted off of the list on
    # root. Can't we fit that row in the open space at the bottom of the
    # page 1 list?") — adding Recently Played to the treetop the same day
    # grew it to 6 entries once something's playing (MODES + the
    # conditional trailing MODE_NOW_PLAYING row), overflowing the old
    # 5-row window. 6 rows at this row_h genuinely fit the screen:
    # list_top(58) + 6*row_h(28) = 226, inside the border at 232
    # (BORDER_INSET=8) — matches ia_favorites.py's draw_list.
    visible = 6
    start = max(0, min(idx - visible // 2, max(0, len(items) - visible)))
    list_top = 58
    inner_w = SCREEN_W - 2 * PAD
    rows = list(range(start, min(len(items), start + visible)))

    for row in range(len(rows) - 1):
        row_y = list_top + row * row_h
        draw.line([(PAD, row_y + row_h), (SCREEN_W - PAD, row_y + row_h)], fill=(40, 40, 40), width=1)

    # Sizes match ia_favorites.py's font_item/font_item_sel exactly (19/23,
    # 400/600) — the previous pass here used smaller, less differentiated
    # sizes (16/19) that read flat by comparison.
    font_item = get_font(19, weight=400)
    for row, i in enumerate(rows):
        is_sel = (i == idx)
        row_y = list_top + row * row_h
        label = list_label(session, items[i])
        if is_sel:
            draw.rectangle([(PAD - 4, row_y), (SCREEN_W - PAD + 4, row_y + row_h)], fill=GOLD)
            font = get_font(23, weight=600)
            text_y = row_y + (row_h - line_height(font)) / 2
            # Scrolls instead of truncating, like ia_favorites.py's own
            # highlighted row — the earlier pass here truncated instead,
            # which is exactly the "shrink to fit" approach that pattern
            # was built to avoid.
            draw_marquee_line(canvas, draw, label, font, text_y, BG, PAD, inner_w, bg=GOLD, key="list_row")
        elif session.screen == core.SCREEN_TREETOP and items[i] == core.MODE_NOW_PLAYING:
            # Set off from other rows at rest even when not the selected
            # one — bold gold text on the standard grey band, rather than
            # the dim-gold fill from the previous pass (Matt, 2026-09-24:
            # "I don't like the change... roll that back"). Always
            # marquees, not just when selected, with a near-zero hold so
            # it starts moving almost immediately.
            draw.rectangle([(PAD - 4, row_y), (SCREEN_W - PAD + 4, row_y + row_h)], fill=NOW_PLAYING_BAND)
            font = get_font(19, weight=700)
            text_y = row_y + (row_h - line_height(font)) / 2
            draw_marquee_line(canvas, draw, label, font, text_y, GOLD, PAD, inner_w, bg=NOW_PLAYING_BAND,
                               key="list_row_now_playing", hold_seconds=NOW_PLAYING_ROW_HOLD_SECONDS)
        else:
            label = truncate_to_width(draw, label, font_item, inner_w)
            text_y = row_y + (row_h - line_height(font_item)) / 2
            draw.text((PAD, text_y), label, font=font_item, fill=DIM)

        # Resume-progress indicator — a thin gold sliver along the bottom
        # of an episode row with a saved resume point (Matt, 2026-10-05:
        # "use a visual cue but be prepared to pull it"; restored
        # 2026-10-24 after being pulled project-wide, Matt: "this is a
        # pocket protest should resume playback when launched"). Isolated
        # on purpose: delete this one block to pull the whole visual
        # without touching the row layout/text logic above. Only on
        # unselected rows — the selected row's background is already
        # solid gold, so a gold sliver would be invisible on it anyway.
        if session.screen == core.SCREEN_EPISODE_LIST and not is_sel:
            frac = session.resume_fraction(items[i]["id"])
            if frac is not None:
                bar_y = row_y + row_h - 2
                draw.line([(PAD, bar_y), (PAD + frac * inner_w, bar_y)], fill=GOLD, width=2)

    # No more "Playing: X" here (Matt, 2026-09-24) — that information now
    # lives only in the treetop's own "Now Playing" row.
    return canvas


SCRUB_FILL_ALPHA = 0.5  # dimmed gold while scrubbing, not a separate color —
                         # PIL has no real alpha on a flat canvas, so this
                         # blends toward BG the same way dim() already does
                         # for the breadcrumb (Matt, 2026-09-23: "lower
                         # opacity gold instead of white")


def draw_progress_bar(draw, box_top, box_h, frac, remaining_label, scrubbing=False, paused=False):
    """Short pill-shaped bar (Matt, 2026-09-21: "the current progress bar is
    far too tall and wastes space") — GOLD fill (not orange) over the same
    grey used elsewhere for this exact purpose (NOW_PLAYING_BAND), time
    REMAINING (not elapsed/total) as grey text right-justified inside the
    bar itself, standard M:SS. No separate playhead marker — the fill edge
    itself is the indicator. scrubbing=True (long-press Browse) dims the
    fill toward a translucent-reading gold. paused=True (long-press Volume)
    turns the fill the same DIM grey as the remaining-time label itself —
    per Matt, 2026-09-23, replacing an earlier circle-and-glyph indicator
    ("get rid of the pause circle entirely... turn the entire progress
    section... to the same color grey as the time remaining font")."""
    bar_left, bar_right = PAD, SCREEN_W - PAD
    bar_bottom = box_top + box_h
    draw.rounded_rectangle([(bar_left, box_top), (bar_right, bar_bottom)], radius=box_h // 2, fill=NOW_PLAYING_BAND)
    fill_right = bar_left + frac * (bar_right - bar_left)
    if frac > 0:
        if paused:
            fill_color = DIM
        elif scrubbing:
            fill_color = dim(GOLD, SCRUB_FILL_ALPHA)
        else:
            fill_color = GOLD
        draw.rounded_rectangle([(bar_left, box_top), (fill_right, bar_bottom)], radius=box_h // 2, fill=fill_color)

    label_font = get_font(11, weight=600)
    label_w = draw.textlength(remaining_label, font=label_font)
    label_h = line_height(label_font)
    inset = 8
    draw.text((bar_right - inset - label_w, box_top + (box_h - label_h) / 2),
              remaining_label, font=label_font, fill=DIM)


def draw_now_playing(session, scrub_mode=False):
    """Redesigned from Matt's whiteboard sketch, 2026-09-21, refined through
    2026-09-23:
      - Episode Title moved to be the first row right below the breadcrumb
        divider (2026-09-23) — same font/styling as before (26pt/800 GOLD,
        marquee), just promoted to the top instead of sitting under the
        cover block. Everything else follows in its existing order: cover
        art (80px) + Podcast Name (wraps to a 2nd line) + Date beside it,
        then the tracklist/weather ticker, then the progress bar.
      - ☆/★ replaced with ♡/♥, same size/weight/color logic — stays aligned
        with whatever is now the first content row (the title), same
        top-right placement station_browser.py uses relative to its own
        hero line (the call letters).
      - Progress bar is a short pill (draw_progress_bar) — GOLD fill, no
        separate playhead marker, time REMAINING (M:SS, grey) right-
        justified inside the bar, no divider above it.
      - The whole block (breadcrumb through the bottom of the bar) is
        centered vertically inside the frame — computed in two passes:
        first the natural (unshifted) layout to measure its total height
        (pure arithmetic + wrap_lines, no drawing yet), then one real
        drawing pass with a uniform y_offset applied everywhere. Two passes
        specifically to avoid calling draw_marquee_line/draw_context_row
        more than once — they have real side effects (scroll-animation
        state, actual pixels already pasted onto the canvas) that would
        double up if invoked during a first "trial" draw.
    """
    ep = session.playing_ep
    canvas = Image.new("RGB", (SCREEN_W, 240), BG)
    if ep is None:
        return canvas
    draw = ImageDraw.Draw(canvas)
    draw_frame_border(draw)

    art_size = 80
    art = get_artwork_image(ep, size=(art_size, art_size))
    text_left = PAD + (art_size + 16 if art is not None else 0)

    is_fav = session.favorites.is_favorite(ep["id"])
    heart_char = "♥" if is_fav else "♡"
    heart_font = get_font(16, weight=700 if is_fav else 400)  # sized for the breadcrumb row, was 26 for the title row
    heart_color = GOLD if is_fav else DIM
    heart_w = draw.textlength(heart_char, font=heart_font)

    era_font = get_font(20, weight=600)
    date_font = get_font(19, weight=500)
    title_font = get_font(26, weight=800)
    ticker_font = get_font(13, weight=500)

    # Podcast Name no longer shares its row with the heart (title does now),
    # so its wrap width only needs to clear the cover column, not the heart.
    era_lines = wrap_lines(draw, ep["era"], era_font, SCREEN_W - text_left - PAD, max_lines=2)

    # ---- pass 1: pure arithmetic, no drawing — measure the natural layout ----
    title_top = DIVIDER_Y + 8
    cover_top = title_top + line_height(title_font) + 8
    y = cover_top + len(era_lines) * (line_height(era_font) + 2) + 2
    y += line_height(date_font)
    text_block_bottom = y
    ticker_y = max(text_block_bottom, cover_top + art_size) + 8
    box_top = ticker_y + line_height(ticker_font) + 8  # no divider — see draw_progress_bar
    box_h = min(20, (232 - BORDER_INSET) - box_top)
    natural_bottom = box_top + box_h

    available_h = (240 - BORDER_INSET) - BORDER_INSET
    # Content's true top edge is BREADCRUMB_Y, not BORDER_INSET — see
    # ia_favorites.py's identical fix, 2026-09-23, for the real bug this
    # was: measuring from BORDER_INSET double-counts BREADCRUMB_Y's own
    # built-in gap as "content," throwing the two margins off.
    content_height = natural_bottom - BREADCRUMB_Y
    desired_top = BORDER_INSET + (available_h - content_height) / 2
    y_offset = max(0, desired_top - BREADCRUMB_Y)

    # ---- pass 2: the real drawing, every y shifted by y_offset ----
    draw_breadcrumb(draw, now_playing_breadcrumb_segments(session), y_offset=y_offset)
    # Right-justified in the breadcrumb row itself, not the title row (Matt,
    # 2026-09-23) — frees the title to use the card's full width (it no
    # longer needs to leave room for the heart) and uses space the
    # breadcrumb's own short text was leaving empty on the right anyway.
    draw.text((SCREEN_W - PAD - heart_w, BREADCRUMB_Y + y_offset - 2), heart_char, font=heart_font, fill=heart_color)

    title_top += y_offset
    chapter = core.current_chapter(ep, session.player.elapsed())
    if chapter:
        # Episode title in GOLD, then the chapter info in DIM. Episode vs.
        # chapter is a discrete-field split (pipe, grey), matching the
        # cross-app convention; title vs. artist *within* the chapter is
        # still a flowing description (middle dot) — Matt, 2026-09-24:
        # "separate episode and title/artist with a pipe (in grey)."
        episode_part = ep["title"]
        chapter_part = f" | {chapter['title']} · {chapter['artist']}"
        title_text = episode_part + chapter_part
        title_segments = [(episode_part, GOLD), (chapter_part, DIM)]
    else:
        title_text = ep["title"]
        title_segments = None
    draw_marquee_line(canvas, draw, title_text, title_font, title_top, GOLD, PAD, SCREEN_W - 2 * PAD,
                       key="title", segments=title_segments)

    cover_top += y_offset
    if art is not None:
        canvas.paste(art, (PAD, int(cover_top)))
        draw.rounded_rectangle(
            [(PAD - 1, cover_top - 1), (PAD + art_size + 1, cover_top + art_size + 1)],
            radius=4, outline=WIDGET_BORDER_COLOR, width=1,
        )

    y = cover_top
    for line in era_lines:
        draw.text((text_left, y), line, font=era_font, fill=WHITE)
        y += line_height(era_font) + 2
    y += 2
    draw.text((text_left, y), core.format_date(ep), font=date_font, fill=DIM)

    ticker_y += y_offset
    draw_context_row(canvas, draw, now_playing_ticker_fragments(ep), ticker_y,
                      ticker_font, FAINT, PAD, SCREEN_W - 2 * PAD)

    box_top += y_offset
    duration_s = ep.get("duration_seconds") or 0
    remaining_s = max(0, duration_s - session.player.elapsed())
    draw_progress_bar(draw, box_top, box_h, session.player.progress_fraction(),
                       core.format_clock(remaining_s), scrubbing=scrub_mode, paused=session.player.is_paused())

    return canvas


def render(session, scrub_mode=False):
    """The one entrypoint both frontends call: current screen -> canvas.
    scrub_mode only affects draw_now_playing (see there) — mac_mirror.py's
    plain render(session) call keeps working unchanged, never scrubs."""
    if session.screen == core.SCREEN_PLAYING:
        return draw_now_playing(session, scrub_mode=scrub_mode)
    return draw_list(session)
