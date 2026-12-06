#!/usr/bin/env python3
"""Render one newspaper front page (1024x1024 PNG) from stories.json.

Original engine for the make.fun contest "Today's News in One Image:
sum up Sunday 6 December 2026 in a single page". Content is data
(stories.json); this file is only the press: geometry, type, scenes.
Deterministic: no random, no clock, no network. Two runs must give
byte-identical entry.png.

Layout: navy masthead with the date, one lead story (biggest, first),
three heroes beside it, an IN NUMBERS strip, nine illustrated cards
(the four Sunday verdict stories first), a WHERE IT HAPPENED world
map strip with numbered pins, a three-column also-list, and a named
date-check strip. Every story on the page names its source and the
date 6 December 2026; Saturday events are labelled as Saturday.
"""
import hashlib
import json
import math
import os
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
W = H = 1024
MARGIN = 14
DATE_STR = "6 December 2026"

CREAM = (246, 240, 226)
PAPER = (253, 251, 245)
INK = (26, 28, 34)
NAVY = (15, 35, 72)
NAVY2 = (26, 58, 108)
RED = (178, 44, 40)
TEAL = (18, 110, 108)
AMBER = (206, 142, 26)
GREEN = (46, 128, 70)
GREY = (92, 96, 104)
LIGHT = (233, 227, 211)
SKY = (168, 204, 228)
SKY2 = (206, 228, 242)
SAND = (226, 208, 168)
LAND = (199, 188, 158)
WHITE = (255, 255, 255)

SERIF_B = "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"
SANS = "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"
SANS_B = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"
SANS_SB = "/usr/share/fonts/truetype/noto/NotoSans-SemiBold.ttf"
SANS_M = "/usr/share/fonts/truetype/noto/NotoSans-Medium.ttf"

_cache = {}


def font(path, size):
    key = (path, int(round(size * 2)))
    if key not in _cache:
        _cache[key] = ImageFont.truetype(path, int(round(size)))
    return _cache[key]


FLOOR_BODY = 12.5
FLOOR_SMALL = 11.0
AUDIT = {"truncations": 0, "overlaps": 0, "glyph_fixes": 0, "fact_cuts": 0}

SAFE_MAP = {
    "\u2019": "'", "\u2018": "'", "\u201c": '"', "\u201d": '"',
    "\u2013": "-", "\u2014": "-", "\u00b7": "-", "\u2026": "...",
    "\u20ac": "EUR ", "\u00a5": "JPY ", "\u20b9": "Rs ",
    "\u2192": "->", "\u00d7": "x", "\u2011": "-",
}


def safe(text):
    out = []
    for ch in str(text):
        if ch in SAFE_MAP:
            out.append(SAFE_MAP[ch])
            AUDIT["glyph_fixes"] += 1
        else:
            out.append(ch)
    return "".join(out)


def wrap(d, text, fnt, max_w, max_lines=None, count=False):
    words = safe(text).split()
    lines, cur = [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if d.textlength(trial, font=fnt) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    truncated = False
    if max_lines is not None and len(lines) > max_lines:
        truncated = True
        if count:
            AUDIT["truncations"] += 1
        lines = lines[:max_lines]
    return lines, truncated


def fit_font(d, text, path, start, floor, max_w, max_lines):
    size = start
    while size >= floor:
        fnt = font(path, size)
        lines, trunc = wrap(d, text, fnt, max_w, max_lines)
        if not trunc:
            return fnt, lines
        size -= 0.5
    fnt = font(path, floor)
    lines, _ = wrap(d, text, fnt, max_w, max_lines, count=True)
    return fnt, lines


def fit_one_line(d, text, path, start, floor, max_w):
    """Shrink to fit one line; if still too long, cut words (counted)."""
    size = start
    while size >= floor:
        fnt = font(path, size)
        if d.textlength(safe(text), font=fnt) <= max_w:
            return fnt, safe(text)
        size -= 0.5
    fnt = font(path, floor)
    words = safe(text).split()
    while words and d.textlength(" ".join(words), font=fnt) > max_w:
        words.pop()
    AUDIT["fact_cuts"] += 1
    return fnt, " ".join(words)


def draw_lines(d, x, y, lines, fnt, fill, leading):
    for i, ln in enumerate(lines):
        d.text((x, y + i * leading), ln, font=fnt, fill=fill)
    return y + len(lines) * leading


def sentences(text):
    text = safe(text)
    parts, cur = [], ""
    for i, ch in enumerate(text):
        cur += ch
        if ch == ".":
            prev = text[i - 1] if i > 0 else ""
            nxt = text[i + 1] if i + 1 < len(text) else ""
            if prev.isdigit() and nxt.isdigit():
                continue  # decimal point, not a sentence end
            if cur.strip():
                parts.append(cur.strip())
                cur = ""
    if cur.strip():
        parts.append(cur.strip())
    return parts


def clause_shorten(d, text, fnt, max_w, max_lines):
    """Shorten text at clause boundaries until its wrap fits max_lines.

    Drops trailing clauses (comma / semicolon / ' as ' / ' with ' /
    ' and ') before resorting to a word-level cut, so facts end on a
    complete clause instead of mid-phrase.
    """
    text = safe(text).strip()
    lines, trunc = wrap(d, text, fnt, max_w, max_lines)
    if not trunc:
        return lines
    seps = [", ", "; ", " as ", " with ", " and "]
    work = text.rstrip(".")
    while work:
        cut = -1
        for sep in seps:
            idx = work.rfind(sep)
            if idx > cut:
                cut = idx
        if cut <= 0:
            break
        work = work[:cut].rstrip(",; ")
        cand = work + "."
        lines, trunc = wrap(d, cand, fnt, max_w, max_lines)
        if not trunc:
            return lines
    AUDIT["truncations"] += 1
    lines, _ = wrap(d, text, fnt, max_w, max_lines)
    if lines:
        dangling = {"on", "in", "at", "to", "with", "and", "as", "the", "a", "of", "for"}
        words = lines[-1].split()
        while words and words[-1].strip(",.;").lower() in dangling:
            words.pop()
        if words:
            last = " ".join(words).rstrip(",;")
            lines[-1] = last if last.endswith(".") else last + "."
    return lines


def fit_fact(d, text, path, start, floor, max_w, max_lines):
    size = start
    while size >= floor:
        fnt = font(path, size)
        lines, trunc = wrap(d, text, fnt, max_w, max_lines)
        if not trunc:
            return fnt, lines
        size -= 0.5
    fnt = font(path, floor)
    return fnt, clause_shorten(d, text, fnt, max_w, max_lines)


def shorten_one_line(d, text, path, start, floor, max_w):
    size = start
    while size >= floor:
        fnt = font(path, size)
        if d.textlength(safe(text), font=fnt) <= max_w:
            return fnt, safe(text)
        size -= 0.5
    fnt = font(path, floor)
    lines = clause_shorten(d, text, fnt, max_w, 1)
    return fnt, lines[0] if lines else ""


def fact_and_why(text, fact_sentences=2):
    s = sentences(text)
    if len(s) <= fact_sentences:
        return " ".join(s), ""
    return " ".join(s[:fact_sentences]), " ".join(s[fact_sentences:])


def rects_overlap(a, b):
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def check_siblings(rects, label):
    for i in range(len(rects)):
        for j in range(i + 1, len(rects)):
            if rects_overlap(rects[i], rects[j]):
                AUDIT["overlaps"] += 1
                print(f"OVERLAP {label}: {rects[i]} vs {rects[j]}", file=sys.stderr)


# ---- scenes -------------------------------------------------------------
# Flat code-drawn scenes, one clear metaphor each. Every scene draws
# inside rect (x, y, w, h) on a sky/paper backdrop. No text inside
# scenes except big chart numbers that are part of the story.

def _bg(d, x, y, w, h, top=SKY2, bottom=SKY):
    steps = 24
    for i in range(steps):
        t = i / steps
        c = tuple(int(top[k] + (bottom[k] - top[k]) * t) for k in range(3))
        d.rectangle([x, y + h * i / steps, x + w, y + h * (i + 1) / steps + 1], fill=c)


def _sun(d, cx, cy, r, color=(246, 196, 64)):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color)
    for a in range(0, 360, 45):
        rad = math.radians(a)
        d.line([cx + math.cos(rad) * (r + 2), cy + math.sin(rad) * (r + 2),
                cx + math.cos(rad) * (r + 7), cy + math.sin(rad) * (r + 7)],
               fill=color, width=3)


def sc_seatchart(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (240, 236, 224), (226, 218, 196))
    # Knesset dome + deadline clock above the columns
    dcx, dcy = x + w * 0.50, y + h * 0.21
    d.pieslice([dcx - w * 0.09, dcy - h * 0.10, dcx + w * 0.09, dcy + h * 0.10], 180, 360, fill=NAVY2)
    d.rectangle([dcx - 2, dcy - h * 0.14, dcx + 2, dcy - h * 0.09], fill=NAVY2)
    ccx, ccy, cr = x + w * 0.90, y + h * 0.17, min(w, h) * 0.10
    d.ellipse([ccx - cr, ccy - cr, ccx + cr, ccy + cr], fill=WHITE, outline=RED, width=3)
    d.line([ccx, ccy, ccx, ccy - cr * 0.7], fill=INK, width=3)
    d.line([ccx, ccy, ccx + cr * 0.55, ccy + cr * 0.3], fill=INK, width=3)
    # parliament columns along the top
    for i in range(9):
        cxp = x + w * (0.08 + i * 0.105)
        d.rectangle([cxp, y + h * 0.10, cxp + w * 0.045, y + h * 0.30], fill=(200, 190, 165))
    d.rectangle([x + w * 0.05, y + h * 0.06, x + w * 0.95, y + h * 0.10], fill=NAVY2)
    # seat bars 48 / 53 / 61
    bars = [("48", 48, TEAL, "Eisenkot"), ("53", 53, RED, "Netanyahu"), ("61", 61, AMBER, "majority")]
    bw = w * 0.15
    base = y + h * 0.83
    for i, (label, val, col, name) in enumerate(bars):
        bx = x + w * (0.16 + i * 0.27)
        bh = h * 0.36 * val / 61.0
        d.rectangle([bx, base - bh, bx + bw, base], fill=col)
        fnt = font(SANS_B, max(14, h * 0.15))
        tw = d.textlength(label, font=fnt)
        d.text((bx + bw / 2 - tw / 2, base - bh - h * 0.17), label, font=fnt, fill=INK)
        fn = font(SANS_SB, max(10, h * 0.085))
        tw2 = d.textlength(name, font=fn)
        d.text((bx + bw / 2 - tw2 / 2, base + 3), name, font=fn, fill=INK)
    d.line([x + w * 0.06, base, x + w * 0.94, base], fill=INK, width=2)


def sc_chartdown(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (250, 244, 238), (240, 226, 214))
    gx, gy, gw, gh = x + w * 0.08, y + h * 0.14, w * 0.62, h * 0.66
    d.line([gx, gy + gh, gx + gw, gy + gh], fill=GREY, width=2)
    d.line([gx, gy, gx, gy + gh], fill=GREY, width=2)
    pts = [(0.0, 0.18), (0.22, 0.24), (0.40, 0.30), (0.55, 0.55),
           (0.68, 0.82), (0.80, 0.76), (1.0, 0.72)]
    px = [(gx + p[0] * gw, gy + p[1] * gh) for p in pts]
    d.line(px, fill=RED, width=max(3, int(h * 0.035)))
    for p in px:
        r = max(2.5, h * 0.022)
        d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=RED)
    # fear gauge
    cx, cy, r = x + w * 0.85, y + h * 0.52, min(w, h) * 0.17
    d.pieslice([cx - r, cy - r, cx + r, cy + r], 180, 360, fill=(240, 200, 160))
    d.pieslice([cx - r, cy - r, cx + r, cy + r], 180, 225, fill=RED)
    ang = math.radians(195)
    d.line([cx, cy, cx + math.cos(ang) * r * 0.85, cy + math.sin(ang) * r * 0.85],
           fill=INK, width=3)
    fnt = font(SANS_B, max(11, h * 0.10))
    d.text((cx - d.textlength("8", font=fnt) / 2, cy + r * 0.25), "8", font=fnt, fill=INK)
    fnt2 = font(SANS_SB, max(9, h * 0.075))
    t = "fear"
    d.text((cx - d.textlength(t, font=fnt2) / 2, cy + r * 0.62), t, font=fnt2, fill=GREY)
    # coin
    cx2, cy2, r2 = x + w * 0.85, y + h * 0.20, min(w, h) * 0.10
    d.ellipse([cx2 - r2, cy2 - r2, cx2 + r2, cy2 + r2], fill=(246, 170, 40), outline=(190, 120, 20), width=2)
    fb = font(SANS_B, max(11, r2 * 1.1))
    d.text((cx2 - d.textlength("B", font=fb) / 2, cy2 - r2 * 0.62), "B", font=fb, fill=(120, 70, 10))


def sc_concert(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (30, 40, 84), (74, 60, 110))
    # moon + stars
    d.ellipse([x + w * 0.80, y + h * 0.08, x + w * 0.90, y + h * 0.08 + w * 0.10], fill=(244, 238, 210))
    for sx, sy in [(0.10, 0.12), (0.24, 0.20), (0.40, 0.09), (0.58, 0.16), (0.70, 0.10)]:
        d.ellipse([x + w * sx, y + h * sy, x + w * sx + 3, y + h * sy + 3], fill=WHITE)
    # beach + crowd silhouettes
    d.rectangle([x, y + h * 0.72, x + w, y + h], fill=(40, 34, 60))
    for i in range(9):
        cx = x + w * (0.08 + i * 0.105)
        cy = y + h * 0.80
        d.ellipse([cx - 4, cy - 8, cx + 4, cy], fill=(20, 18, 36))
        d.rectangle([cx - 5, cy, cx + 5, cy + h * 0.16], fill=(20, 18, 36))
    # glowing bowls row
    for i in range(7):
        cx = x + w * (0.12 + i * 0.13)
        cy = y + h * 0.66
        d.pieslice([cx - 9, cy - 6, cx + 9, cy + 8], 0, 180, fill=(150, 96, 60))
        d.ellipse([cx - 3, cy - 9, cx + 3, cy - 3], fill=(255, 205, 90))
    # menorah candles centre
    mx, my = x + w * 0.50, y + h * 0.44
    d.line([mx, my, mx, my + h * 0.22], fill=(230, 200, 120), width=3)
    for k in range(-2, 3):
        fx = mx + k * w * 0.055
        fy = my - abs(k) * h * 0.02
        d.line([mx, my + h * 0.10, fx, fy + h * 0.06], fill=(230, 200, 120), width=2)
        d.ellipse([fx - 3, fy - 7, fx + 3, fy], fill=(255, 214, 100))


def sc_rainmap(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (214, 230, 240), (190, 214, 232))
    # simplified Indonesia: island blobs
    blobs = [(0.16, 0.30, 0.30, 0.42), (0.38, 0.52, 0.52, 0.64),
             (0.55, 0.30, 0.70, 0.48), (0.72, 0.40, 0.84, 0.54),
             (0.82, 0.28, 0.96, 0.42)]
    for i, (x0, y0, x1, y1) in enumerate(blobs):
        col = RED if i in (0, 1, 3, 4) else LAND
        d.ellipse([x + w * x0, y + h * y0, x + w * x1, y + h * y1], fill=col)
    # rain cloud
    cx, cy = x + w * 0.30, y + h * 0.16
    d.ellipse([cx - w * 0.12, cy - h * 0.08, cx + w * 0.12, cy + h * 0.08], fill=(120, 130, 145))
    d.ellipse([cx - w * 0.06, cy - h * 0.14, cx + w * 0.07, cy + h * 0.04], fill=(120, 130, 145))
    for i in range(5):
        rx = cx - w * 0.09 + i * w * 0.045
        d.line([rx, cy + h * 0.10, rx - 3, cy + h * 0.22], fill=NAVY2, width=2)
    # warning triangle
    tx, ty, ts = x + w * 0.86, y + h * 0.72, min(w, h) * 0.13
    d.polygon([(tx, ty - ts), (tx - ts, ty + ts * 0.8), (tx + ts, ty + ts * 0.8)],
              fill=(250, 200, 40), outline=INK)
    fnt = font(SANS_B, max(11, ts * 0.9))
    d.text((tx - d.textlength("!", font=fnt) / 2, ty - ts * 0.45), "!", font=fnt, fill=INK)


def sc_rocket(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (22, 34, 78), (52, 80, 140))
    for sx, sy in [(0.08, 0.10), (0.20, 0.30), (0.85, 0.12), (0.92, 0.34), (0.70, 0.06)]:
        d.ellipse([x + w * sx, y + h * sy, x + w * sx + 3, y + h * sy + 3], fill=WHITE)
    # earth arc
    d.pieslice([x + w * 0.02, y + h * 0.50, x + w * 0.98, y + h * 1.46], 180, 360, fill=(70, 130, 190))
    # rocket body diagonal
    cx, cy = x + w * 0.46, y + h * 0.42
    rw, rh = w * 0.13, h * 0.52
    d.rounded_rectangle([cx - rw / 2, cy - rh / 2, cx + rw / 2, cy + rh / 2],
                        radius=max(1, int(rw * 0.28)), fill=(240, 242, 246))
    d.polygon([(cx - rw / 2, cy - rh / 2 + 4), (cx + rw / 2, cy - rh / 2 + 4), (cx, cy - rh / 2 - h * 0.10)],
              fill=RED)
    d.ellipse([cx - rw * 0.22, cy - rh * 0.22, cx + rw * 0.22, cy - rh * 0.22 + rw * 0.44], fill=NAVY2)
    d.polygon([(cx - rw / 2, cy + rh * 0.28), (cx - rw * 1.05, cy + rh / 2), (cx - rw / 2, cy + rh / 2)], fill=RED)
    d.polygon([(cx + rw / 2, cy + rh * 0.28), (cx + rw * 1.05, cy + rh / 2), (cx + rw / 2, cy + rh / 2)], fill=RED)
    d.polygon([(cx - rw * 0.28, cy + rh / 2), (cx + rw * 0.28, cy + rh / 2), (cx, cy + rh / 2 + h * 0.16)],
              fill=(255, 170, 50))
    # satellite fan
    for i, (sx, sy) in enumerate([(0.74, 0.22), (0.84, 0.32), (0.78, 0.44)]):
        px, py = x + w * sx, y + h * sy
        d.rectangle([px - 5, py - 5, px + 5, py + 5], fill=(230, 220, 160))
        d.line([px - 12, py, px - 6, py], fill=(180, 190, 220), width=3)
        d.line([px + 6, py, px + 12, py], fill=(180, 190, 220), width=3)


def sc_chess(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (238, 232, 216), (224, 214, 192))
    bx, by, bs = x + w * 0.10, y + h * 0.10, min(w * 0.62, h * 0.80)
    cell = bs / 8
    for r in range(8):
        for c in range(8):
            col = (240, 228, 200) if (r + c) % 2 == 0 else (150, 110, 70)
            d.rectangle([bx + c * cell, by + r * cell, bx + (c + 1) * cell, by + (r + 1) * cell], fill=col)
    d.rectangle([bx, by, bx + bs, by + bs], outline=INK, width=2)
    # pieces: king + pawn silhouettes
    def piece(cx, cy, s, col):
        d.polygon([(cx - s * 0.4, cy + s * 0.5), (cx + s * 0.4, cy + s * 0.5),
                   (cx + s * 0.22, cy - s * 0.1), (cx - s * 0.22, cy - s * 0.1)], fill=col)
        d.ellipse([cx - s * 0.2, cy - s * 0.42, cx + s * 0.2, cy - s * 0.02], fill=col)
        d.rectangle([cx - s * 0.07, cy - s * 0.62, cx + s * 0.07, cy - s * 0.40], fill=col)
    piece(bx + bs * 0.30, by + bs * 0.42, bs * 0.30, INK)
    piece(bx + bs * 0.68, by + bs * 0.60, bs * 0.26, (250, 248, 240))
    # score panel
    px, py = x + w * 0.79, y + h * 0.30
    pw = w * 0.38
    d.rounded_rectangle([px - pw / 2, py - h * 0.16, px + pw / 2, py + h * 0.20],
                        radius=6, fill=NAVY)
    t = "5.5-3.5"
    fsize = max(11, h * 0.13)
    fnt = font(SANS_B, fsize)
    while d.textlength(t, font=fnt) > pw - 4 and fsize > 7:
        fsize -= 0.5
        fnt = font(SANS_B, fsize)
    d.text((px - d.textlength(t, font=fnt) / 2, py - h * 0.08), t, font=fnt, fill=WHITE)


def sc_thermometer(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (250, 226, 190), (244, 196, 140))
    _sun(d, x + w * 0.78, y + h * 0.24, min(w, h) * 0.13)
    # outback ground
    d.rectangle([x, y + h * 0.78, x + w, y + h], fill=(196, 110, 70))
    d.polygon([(x + w * 0.55, y + h * 0.78), (x + w * 0.72, y + h * 0.60),
               (x + w * 0.90, y + h * 0.78)], fill=(170, 90, 58))
    # thermometer
    cx = x + w * 0.30
    top, bot = y + h * 0.12, y + h * 0.80
    tw = max(10, w * 0.07)
    d.rounded_rectangle([cx - tw / 2, top, cx + tw / 2, bot], radius=int(tw / 2),
                        fill=WHITE, outline=GREY, width=2)
    level = top + (bot - top) * 0.18
    d.rectangle([cx - tw / 2 + 2, level, cx + tw / 2 - 2, bot - 2], fill=RED)
    r = tw * 0.95
    d.ellipse([cx - r, bot - r * 0.6, cx + r, bot + r * 1.4], fill=RED)
    for i in range(5):
        ty = top + (bot - top) * (0.12 + i * 0.18)
        d.line([cx + tw / 2, ty, cx + tw / 2 + 7, ty], fill=GREY, width=2)
    fnt = font(SANS_B, max(13, h * 0.14))
    d.text((cx + tw, top + h * 0.02), "46C", font=fnt, fill=RED)


def sc_storm(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (90, 104, 128), (60, 74, 100))
    # clouds
    for cx, cy, rw in [(0.30, 0.26, 0.34), (0.62, 0.20, 0.30), (0.48, 0.34, 0.40)]:
        d.ellipse([x + w * (cx - rw / 2), y + h * (cy - 0.10), x + w * (cx + rw / 2), y + h * (cy + 0.10)],
                  fill=(52, 62, 82))
    # tornado funnel
    tx = x + w * 0.50
    for i in range(6):
        yy = y + h * (0.40 + i * 0.085)
        ww = w * (0.30 - i * 0.038)
        d.line([tx - ww / 2, yy, tx + ww / 2, yy], fill=(200, 208, 222), width=max(3, int(h * 0.03)))
    d.line([tx, y + h * 0.88, tx, y + h * 0.97], fill=(200, 208, 222), width=3)
    # rain streaks
    for i in range(7):
        rx = x + w * (0.10 + i * 0.13)
        d.line([rx, y + h * 0.55, rx - 5, y + h * 0.68], fill=(170, 196, 230), width=2)
    # warning polygon
    d.polygon([(x + w * 0.72, y + h * 0.62), (x + w * 0.94, y + h * 0.70),
               (x + w * 0.88, y + h * 0.90), (x + w * 0.70, y + h * 0.84)],
              outline=(255, 90, 80), width=3)


def sc_temple(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (246, 228, 196), (238, 206, 158))
    _sun(d, x + w * 0.16, y + h * 0.18, min(w, h) * 0.09)
    # gopuram tower
    cx = x + w * 0.50
    base = y + h * 0.92
    tiers = 6
    for i in range(tiers):
        tw = w * (0.46 - i * 0.055)
        th = h * 0.115
        ty = base - (i + 1) * th
        col = (196, 120, 66) if i % 2 == 0 else (216, 150, 84)
        d.rectangle([cx - tw / 2, ty, cx + tw / 2, ty + th], fill=col)
        for k in range(-2, 3):
            d.ellipse([cx + k * tw * 0.16 - 3, ty + th * 0.30, cx + k * tw * 0.16 + 3, ty + th * 0.30 + 6],
                      fill=(120, 66, 30))
    d.polygon([(cx - w * 0.05, base - tiers * h * 0.115), (cx + w * 0.05, base - tiers * h * 0.115),
               (cx, base - tiers * h * 0.115 - h * 0.10)], fill=(150, 84, 40))
    d.rectangle([cx - w * 0.05, base - h * 0.16, cx + w * 0.05, base], fill=(70, 40, 24))
    d.rectangle([x, base, x + w, y + h], fill=(150, 100, 60))


def sc_ballot(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (226, 238, 246), (202, 222, 238))
    # ballot box
    bx, by, bw, bh = x + w * 0.28, y + h * 0.46, w * 0.44, h * 0.42
    d.rounded_rectangle([bx, by, bx + bw, by + bh], radius=6, fill=NAVY2)
    d.rectangle([bx + bw * 0.18, by + bh * 0.10, bx + bw * 0.82, by + bh * 0.20], fill=INK)
    # paper going in
    px = bx + bw * 0.32
    d.rectangle([px, by - h * 0.26, px + bw * 0.36, by + bh * 0.12], fill=WHITE, outline=GREY)
    for i in range(3):
        ly = by - h * 0.20 + i * h * 0.07
        d.line([px + 5, ly, px + bw * 0.36 - 5, ly], fill=GREY, width=2)
    # check mark
    cx, cy = bx + bw * 0.50, by + bh * 0.58
    s = min(bw, bh) * 0.22
    d.line([cx - s, cy, cx - s * 0.3, cy + s * 0.7], fill=(120, 220, 150), width=max(3, int(s * 0.22)))
    d.line([cx - s * 0.3, cy + s * 0.7, cx + s * 1.1, cy - s * 0.8], fill=(120, 220, 150), width=max(3, int(s * 0.22)))
    # queue dots
    for i in range(4):
        qx = x + w * (0.08 + i * 0.05)
        d.ellipse([qx, y + h * 0.62, qx + 8, y + h * 0.62 + 8], fill=NAVY2)
        d.rectangle([qx + 1, y + h * 0.62 + 8, qx + 7, y + h * 0.62 + 22], fill=NAVY2)


def sc_stadium(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (36, 54, 96), (70, 100, 150))
    # floodlights
    for fx in (0.12, 0.88):
        d.line([x + w * fx, y + h * 0.30, x + w * fx, y + h * 0.62], fill=(200, 206, 220), width=3)
        d.ellipse([x + w * fx - 7, y + h * 0.24, x + w * fx + 7, y + h * 0.24 + 10], fill=(255, 246, 200))
    # stands
    d.pieslice([x + w * 0.06, y + h * 0.28, x + w * 0.94, y + h * 0.86], 180, 360, fill=(96, 116, 156))
    d.pieslice([x + w * 0.16, y + h * 0.38, x + w * 0.84, y + h * 0.86], 180, 360, fill=(120, 140, 178))
    # pitch
    d.ellipse([x + w * 0.14, y + h * 0.58, x + w * 0.86, y + h * 0.94], fill=(64, 150, 80))
    d.ellipse([x + w * 0.40, y + h * 0.68, x + w * 0.60, y + h * 0.86], outline=WHITE, width=2)
    d.line([x + w * 0.50, y + h * 0.60, x + w * 0.50, y + h * 0.92], fill=WHITE, width=2)
    # ball
    bx, by, br = x + w * 0.50, y + h * 0.76, min(w, h) * 0.055
    d.ellipse([bx - br, by - br, bx + br, by + br], fill=WHITE, outline=INK, width=1)
    d.ellipse([bx - br * 0.35, by - br * 0.35, bx + br * 0.35, by + br * 0.35], fill=INK)


def sc_trophy(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (30, 44, 84), (58, 84, 132))
    for sx, sy in [(0.10, 0.14), (0.88, 0.10), (0.76, 0.26)]:
        d.ellipse([x + w * sx, y + h * sy, x + w * sx + 3, y + h * sy + 3], fill=WHITE)
    cx, cy = x + w * 0.50, y + h * 0.34
    cw, ch = w * 0.34, h * 0.34
    gold = (244, 190, 60)
    d.pieslice([cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch * 0.9], 0, 180, fill=gold)
    d.rectangle([cx - cw / 2, cy - ch / 2, cx + cw / 2, cy], fill=gold)
    d.arc([cx - cw * 0.72, cy - ch * 0.42, cx - cw * 0.30, cy + ch * 0.30], 90, 270, fill=gold, width=5)
    d.arc([cx + cw * 0.30, cy - ch * 0.42, cx + cw * 0.72, cy + ch * 0.30], 270, 90, fill=gold, width=5)
    d.rectangle([cx - cw * 0.08, cy + ch * 0.42, cx + cw * 0.08, cy + ch * 0.66], fill=gold)
    d.rectangle([cx - cw * 0.30, cy + ch * 0.66, cx + cw * 0.30, cy + ch * 0.78], fill=(190, 140, 34))
    # bat + ball
    d.line([x + w * 0.20, y + h * 0.88, x + w * 0.34, y + h * 0.62], fill=(220, 190, 140), width=max(4, int(w * 0.03)))
    bx, by, br = x + w * 0.78, y + h * 0.74, min(w, h) * 0.06
    d.ellipse([bx - br, by - br, bx + br, by + br], fill=(200, 50, 44))
    d.arc([bx - br * 0.6, by - br, bx + br * 0.6, by + br], 90, 270, fill=WHITE, width=1)


def sc_waves(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (250, 232, 200), (240, 214, 170))
    _sun(d, x + w * 0.82, y + h * 0.20, min(w, h) * 0.11)
    # palm
    px = x + w * 0.16
    d.line([px, y + h * 0.88, px + w * 0.04, y + h * 0.40], fill=(110, 80, 50), width=5)
    for a in (-50, -20, 15, 45):
        rad = math.radians(a - 90)
        ex = px + w * 0.04 + math.cos(rad) * w * 0.16
        ey = y + h * 0.40 + math.sin(rad) * h * 0.16
        d.line([px + w * 0.04, y + h * 0.40, ex, ey], fill=(60, 140, 70), width=4)
    # flood water
    wy = y + h * 0.62
    d.rectangle([x, wy, x + w, y + h], fill=(80, 140, 190))
    for i in range(3):
        yy = wy + h * (0.08 + i * 0.10)
        pts = []
        for k in range(25):
            pts.append((x + w * k / 24, yy + math.sin(k * 1.4 + i) * 2.5))
        d.line(pts, fill=(200, 228, 248), width=2)
    # gauge post
    gx = x + w * 0.62
    d.rectangle([gx, y + h * 0.30, gx + w * 0.05, y + h * 0.92], fill=(240, 240, 240), outline=GREY)
    for i in range(4):
        ty = y + h * (0.36 + i * 0.12)
        d.line([gx, ty, gx + w * 0.05, ty], fill=RED if i == 1 else GREY, width=2)


def sc_globe(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (214, 232, 246), (190, 216, 240))
    cx, cy, r = x + w * 0.50, y + h * 0.50, min(w, h) * 0.36
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(110, 170, 215), outline=NAVY2, width=2)
    for fx, fy, fw, fh in [(0.30, 0.34, 0.22, 0.16), (0.52, 0.58, 0.16, 0.22),
                           (0.58, 0.30, 0.20, 0.14), (0.40, 0.62, 0.12, 0.10)]:
        d.ellipse([cx - r + fx * 2 * r - fw * r, cy - r + fy * 2 * r - fh * r,
                   cx - r + fx * 2 * r + fw * r, cy - r + fy * 2 * r + fh * r], fill=(120, 180, 110))
    for t in (-0.5, 0, 0.5):
        d.arc([cx - r, cy + t * r - r * 0.3, cx + r, cy + t * r + r * 0.3], 0, 360, fill=(150, 195, 230), width=1)
    d.ellipse([cx - r * 0.45, cy - r, cx + r * 0.45, cy + r], outline=(150, 195, 230), width=1)


def sc_parliament(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (232, 238, 248), (210, 222, 240))
    base = y + h * 0.88
    d.rectangle([x + w * 0.14, y + h * 0.48, x + w * 0.86, base], fill=(226, 218, 196), outline=GREY)
    d.pieslice([x + w * 0.36, y + h * 0.16, x + w * 0.64, y + h * 0.52], 180, 360, fill=NAVY2)
    d.rectangle([x + w * 0.49, y + h * 0.10, x + w * 0.51, y + h * 0.20], fill=NAVY2)
    for i in range(6):
        cxp = x + w * (0.20 + i * 0.12)
        d.rectangle([cxp, y + h * 0.56, cxp + w * 0.035, base - h * 0.06], fill=(200, 190, 165))
    d.rectangle([x, base, x + w, y + h], fill=(170, 160, 135))


def sc_factory(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (236, 230, 218), (222, 212, 194))
    base = y + h * 0.88
    d.rectangle([x + w * 0.12, y + h * 0.52, x + w * 0.62, base], fill=(150, 140, 128))
    for i, fx in enumerate((0.20, 0.34, 0.48)):
        d.rectangle([x + w * fx, y + h * 0.24, x + w * fx + w * 0.07, y + h * 0.52], fill=(120, 110, 100))
        d.ellipse([x + w * fx - 3, y + h * 0.16 - i * 2, x + w * fx + w * 0.07 + 6, y + h * 0.26],
                  fill=(200, 198, 192))
    d.rectangle([x + w * 0.66, y + h * 0.62, x + w * 0.90, base], fill=(170, 158, 140))
    d.rectangle([x, base, x + w, y + h], fill=(140, 128, 110))


def sc_hospital(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (230, 240, 246), (208, 228, 240))
    base = y + h * 0.90
    d.rectangle([x + w * 0.24, y + h * 0.26, x + w * 0.76, base], fill=WHITE, outline=GREY, width=2)
    cx, cy, s = x + w * 0.50, y + h * 0.44, min(w, h) * 0.11
    d.rectangle([cx - s * 0.32, cy - s, cx + s * 0.32, cy + s], fill=RED)
    d.rectangle([cx - s, cy - s * 0.32, cx + s, cy + s * 0.32], fill=RED)
    for r in range(2):
        for c in range(3):
            wx = x + w * (0.32 + c * 0.14)
            wy = y + h * (0.62 + r * 0.12)
            d.rectangle([wx, wy, wx + w * 0.08, wy + h * 0.07], fill=(170, 205, 230))
    d.rectangle([x, base, x + w, y + h], fill=(150, 160, 150))


def sc_ship(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (216, 234, 248), (190, 220, 242))
    wy = y + h * 0.66
    d.rectangle([x, wy, x + w, y + h], fill=(80, 140, 190))
    hx, hy = x + w * 0.50, wy
    d.polygon([(hx - w * 0.30, hy - h * 0.10), (hx + w * 0.30, hy - h * 0.10),
               (hx + w * 0.22, hy + h * 0.08), (hx - w * 0.22, hy + h * 0.08)], fill=(60, 70, 90))
    d.rectangle([hx - w * 0.16, hy - h * 0.26, hx + w * 0.10, hy - h * 0.10], fill=(240, 240, 240))
    for i, col in enumerate((RED, TEAL, AMBER)):
        d.rectangle([hx - w * 0.14 + i * w * 0.09, hy - h * 0.20, hx - w * 0.06 + i * w * 0.09, hy - h * 0.12], fill=col)
    d.line([hx + w * 0.16, hy - h * 0.10, hx + w * 0.16, hy - h * 0.34], fill=GREY, width=3)


def sc_plane(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (210, 232, 248), (184, 218, 242))
    cx, cy = x + w * 0.50, y + h * 0.46
    d.ellipse([cx - w * 0.34, cy - h * 0.07, cx + w * 0.34, cy + h * 0.07], fill=(240, 242, 246), outline=GREY)
    d.polygon([(cx - w * 0.02, cy), (cx - w * 0.16, cy - h * 0.20), (cx + w * 0.06, cy - h * 0.02)], fill=NAVY2)
    d.polygon([(cx - w * 0.02, cy), (cx - w * 0.16, cy + h * 0.20), (cx + w * 0.06, cy + h * 0.02)], fill=NAVY2)
    d.polygon([(cx - w * 0.34, cy), (cx - w * 0.40, cy - h * 0.16), (cx - w * 0.26, cy - h * 0.02)], fill=RED)
    for i in range(5):
        wx = cx - w * 0.10 + i * w * 0.09
        d.ellipse([wx, cy - h * 0.025, wx + w * 0.04, cy + h * 0.025], fill=(120, 170, 215))
    d.line([x + w * 0.08, y + h * 0.82, x + w * 0.92, y + h * 0.82], fill=GREY, width=3)
    for i in range(6):
        rx = x + w * (0.12 + i * 0.14)
        d.line([rx, y + h * 0.82, rx + w * 0.06, y + h * 0.82], fill=WHITE, width=3)


def sc_fire(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (60, 44, 40), (40, 30, 30))
    cx, base = x + w * 0.50, y + h * 0.88
    for s, col in [(0.42, (220, 90, 40)), (0.30, (244, 150, 50)), (0.18, (255, 205, 90))]:
        fh = h * s * 1.9
        fw = w * s * 0.8
        d.polygon([(cx - fw / 2, base), (cx - fw * 0.18, base - fh * 0.55),
                   (cx, base - fh), (cx + fw * 0.22, base - fh * 0.5),
                   (cx + fw / 2, base)], fill=col)
    d.line([cx - w * 0.22, base, cx + w * 0.22, base - h * 0.05], fill=(90, 60, 36), width=5)
    d.line([cx - w * 0.22, base - h * 0.05, cx + w * 0.22, base], fill=(90, 60, 36), width=5)


def sc_gavel(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (238, 232, 218), (224, 214, 194))
    cx, cy = x + w * 0.44, y + h * 0.38
    d.rounded_rectangle([cx - w * 0.20, cy - h * 0.10, cx + w * 0.20, cy + h * 0.10],
                        radius=6, fill=(140, 96, 54))
    d.line([cx + w * 0.10, cy + h * 0.04, cx + w * 0.30, cy + h * 0.30], fill=(120, 80, 44), width=max(5, int(w * 0.035)))
    d.ellipse([x + w * 0.24, y + h * 0.74, x + w * 0.76, y + h * 0.88], fill=(110, 74, 40))
    d.rectangle([x + w * 0.30, y + h * 0.86, x + w * 0.70, y + h * 0.92], fill=(90, 60, 32))


def sc_chartup(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (238, 246, 238), (220, 238, 224))
    gx, gy, gw, gh = x + w * 0.10, y + h * 0.14, w * 0.80, h * 0.68
    d.line([gx, gy + gh, gx + gw, gy + gh], fill=GREY, width=2)
    d.line([gx, gy, gx, gy + gh], fill=GREY, width=2)
    for i, v in enumerate((0.30, 0.45, 0.40, 0.62, 0.80)):
        bx = gx + gw * (0.06 + i * 0.19)
        bh = gh * v
        d.rectangle([bx, gy + gh - bh, bx + gw * 0.11, gy + gh], fill=TEAL if i < 4 else GREEN)
    pts = [(gx + gw * (0.11 + i * 0.19), gy + gh * (1 - v) - 4) for i, v in enumerate((0.30, 0.45, 0.40, 0.62, 0.80))]
    d.line(pts, fill=NAVY2, width=3)
    d.polygon([(pts[-1][0], pts[-1][1] - 8), (pts[-1][0] - 6, pts[-1][1] + 2), (pts[-1][0] + 6, pts[-1][1] + 2)], fill=NAVY2)


def sc_f1(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (38, 34, 78), (96, 70, 110))
    # twilight sun + marina skyline
    _sun(d, x + w * 0.82, y + h * 0.22, min(w, h) * 0.10, (250, 170, 80))
    for i, (fx, fh) in enumerate([(0.06, 0.30), (0.14, 0.42), (0.24, 0.26), (0.62, 0.34), (0.70, 0.24)]):
        d.rectangle([x + w * fx, y + h * (0.62 - fh), x + w * fx + w * 0.055, y + h * 0.62],
                    fill=(30, 30, 58))
    # track
    d.rectangle([x, y + h * 0.62, x + w, y + h], fill=(52, 54, 64))
    for i in range(8):
        d.rectangle([x + w * (0.03 + i * 0.12), y + h * 0.80, x + w * (0.03 + i * 0.12) + w * 0.06, y + h * 0.84],
                    fill=WHITE)
    # F1 car, side profile: body, wings, halo, wheels
    cy = y + h * 0.70
    d.polygon([(x + w * 0.14, cy), (x + w * 0.34, cy - h * 0.10), (x + w * 0.58, cy - h * 0.12),
               (x + w * 0.84, cy - h * 0.04), (x + w * 0.88, cy + h * 0.03),
               (x + w * 0.16, cy + h * 0.03)], fill=(200, 40, 44))
    d.polygon([(x + w * 0.42, cy - h * 0.12), (x + w * 0.54, cy - h * 0.12),
               (x + w * 0.58, cy - h * 0.22), (x + w * 0.46, cy - h * 0.22)], fill=(160, 30, 34))
    d.arc([x + w * 0.40, cy - h * 0.24, x + w * 0.56, cy - h * 0.08], 180, 360, fill=INK, width=3)
    d.rectangle([x + w * 0.80, cy - h * 0.20, x + w * 0.84, cy - h * 0.04], fill=INK)
    d.rectangle([x + w * 0.78, cy - h * 0.22, x + w * 0.88, cy - h * 0.19], fill=INK)
    d.rectangle([x + w * 0.08, cy + h * 0.01, x + w * 0.16, cy + h * 0.05], fill=INK)
    for wx in (0.26, 0.72):
        cx, r = x + w * wx, min(w, h) * 0.085
        d.ellipse([cx - r, cy + h * 0.02 - r * 0.4, cx + r, cy + h * 0.02 + r * 1.6], fill=(18, 18, 22))
        d.ellipse([cx - r * 0.4, cy + h * 0.02 + r * 0.2, cx + r * 0.4, cy + h * 0.02 + r], fill=(150, 150, 160))


def sc_marbles(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (240, 236, 222), (228, 218, 196))
    # Gambian flag stripes top-right
    fx, fy, fw, fh = x + w * 0.66, y + h * 0.06, w * 0.28, h * 0.20
    for i, col in enumerate([(200, 40, 44), (30, 60, 140), (40, 140, 70)]):
        d.rectangle([fx, fy + fh * i / 3, fx + fw, fy + fh * (i + 1) / 3], fill=col)
    d.rectangle([fx, fy, fx + fw, fy + fh], outline=GREY, width=1)
    # voting drums: two barrels with candidate colours
    for i, col in enumerate([(30, 90, 170), (220, 170, 40)]):
        bx = x + w * (0.10 + i * 0.34)
        by, bw, bh = y + h * 0.34, w * 0.26, h * 0.52
        d.rounded_rectangle([bx, by, bx + bw, by + bh], radius=6, fill=col)
        d.ellipse([bx, by - h * 0.05, bx + bw, by + h * 0.05], fill=tuple(min(255, c + 40) for c in col))
        d.rectangle([bx + bw * 0.38, by + bh * 0.16, bx + bw * 0.62, by + bh * 0.24], fill=INK)
        # marbles inside, counted rows
        for r in range(3):
            for c in range(4):
                mx = bx + bw * (0.18 + c * 0.20)
                my = by + bh * (0.40 + r * 0.18)
                d.ellipse([mx - 4, my - 4, mx + 4, my + 4], fill=WHITE)
    # marble dropping into left drum
    d.ellipse([x + w * 0.20, y + h * 0.12, x + w * 0.20 + 10, y + h * 0.12 + 10], fill=(240, 240, 240), outline=GREY)
    d.line([x + w * 0.20 + 5, y + h * 0.12 + 12, x + w * 0.20 + 5, y + h * 0.30], fill=GREY, width=2)
    # counting tray bottom-right
    d.rounded_rectangle([x + w * 0.66, y + h * 0.62, x + w * 0.94, y + h * 0.88], radius=5,
                        fill=(200, 190, 165), outline=GREY)
    for r in range(2):
        for c in range(5):
            mx = x + w * (0.70 + c * 0.05)
            my = y + h * (0.68 + r * 0.10)
            d.ellipse([mx - 3, my - 3, mx + 3, my + 3], fill=(90, 90, 100))


def sc_mine(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (246, 216, 170), (232, 190, 138))
    _sun(d, x + w * 0.16, y + h * 0.18, min(w, h) * 0.09, (250, 190, 90))
    # desert hills + terraced pit
    d.polygon([(x, y + h * 0.52), (x + w * 0.30, y + h * 0.34), (x + w * 0.55, y + h * 0.52)],
              fill=(206, 160, 105))
    d.polygon([(x + w * 0.45, y + h * 0.52), (x + w * 0.75, y + h * 0.30), (x + w, y + h * 0.52)],
              fill=(196, 146, 92))
    base = y + h * 0.94
    for i in range(4):
        tw = w * (0.80 - i * 0.16)
        ty = y + h * (0.56 + i * 0.10)
        d.rectangle([x + w * 0.50 - tw / 2, ty, x + w * 0.50 + tw / 2, ty + h * 0.085],
                    fill=(170 - i * 14, 122 - i * 10, 76 - i * 6))
    # silent camp: tents + lowered flag
    for fx in (0.10, 0.22):
        tx, ty = x + w * fx, y + h * 0.80
        d.polygon([(tx, ty), (tx + w * 0.05, ty - h * 0.12), (tx + w * 0.10, ty)], fill=(240, 238, 230))
    px = x + w * 0.86
    d.line([px, y + h * 0.34, px, base], fill=(90, 70, 50), width=3)
    d.polygon([(px, y + h * 0.52), (px + w * 0.11, y + h * 0.56), (px, y + h * 0.60)], fill=(120, 120, 130))
    d.rectangle([x, base, x + w, y + h], fill=(176, 130, 84))


def sc_dam(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (40, 52, 84), (70, 90, 128))
    # air-defence trails
    for i, (x0, y0) in enumerate([(0.10, 0.80), (0.30, 0.86), (0.62, 0.84)]):
        pts = [(x + w * (x0 + k * 0.03), y + h * (y0 - k * 0.055 - (k * k) * 0.004)) for k in range(9)]
        d.line(pts, fill=(255, 200, 120), width=2)
        d.ellipse([pts[-1][0] - 4, pts[-1][1] - 4, pts[-1][0] + 4, pts[-1][1] + 4], fill=(255, 220, 150))
    # dam wall across the middle
    dy = y + h * 0.58
    d.rectangle([x + w * 0.06, dy, x + w * 0.94, dy + h * 0.16], fill=(150, 156, 168))
    for i in range(5):
        gx = x + w * (0.14 + i * 0.17)
        d.rectangle([gx, dy + h * 0.03, gx + w * 0.07, dy + h * 0.13], fill=(90, 100, 120))
    # reservoir + river
    d.rectangle([x, dy - h * 0.10, x + w, dy], fill=(80, 140, 190))
    d.rectangle([x, dy + h * 0.16, x + w, y + h], fill=(60, 110, 160))
    # darkened city blocks right, few lit windows
    for i, (fx, fh) in enumerate([(0.74, 0.30), (0.83, 0.40), (0.91, 0.26)]):
        bx, bw = x + w * fx, w * 0.07
        d.rectangle([bx, dy - h * fh, bx + bw, dy], fill=(26, 32, 52))
        for r in range(3):
            if (i + r) % 3 == 0:
                d.rectangle([bx + 3, dy - h * fh + 5 + r * 9, bx + 8, dy - h * fh + 10 + r * 9],
                            fill=(255, 214, 120))


def sc_golf(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (150, 200, 235), (190, 225, 245))
    _sun(d, x + w * 0.14, y + h * 0.16, min(w, h) * 0.09, (250, 220, 120))
    # fairway sweeping to the green
    d.polygon([(x, y + h * 0.55), (x + w * 0.45, y + h * 0.42), (x + w, y + h * 0.50),
               (x + w, y + h), (x, y + h)], fill=(86, 160, 80))
    d.polygon([(x + w * 0.30, y + h), (x + w * 0.55, y + h * 0.52), (x + w * 0.72, y + h * 0.52),
               (x + w * 0.62, y + h)], fill=(120, 190, 100))
    # green + flag
    gx, gy = x + w * 0.72, y + h * 0.66
    d.ellipse([gx - w * 0.16, gy - h * 0.07, gx + w * 0.16, gy + h * 0.07], fill=(140, 205, 110))
    d.line([gx, gy, gx, gy - h * 0.30], fill=WHITE, width=3)
    d.polygon([(gx, gy - h * 0.30), (gx + w * 0.11, gy - h * 0.255), (gx, gy - h * 0.21)],
              fill=(200, 40, 44))
    d.ellipse([gx - 4, gy - 3, gx + 4, gy + 3], fill=INK)
    # golfer mid-swing, left
    px, py = x + w * 0.30, y + h * 0.86
    d.ellipse([px - 5, py - h * 0.34, px + 5, py - h * 0.34 + 10], fill=(240, 205, 170))
    d.line([px, py - h * 0.28, px + w * 0.03, py - h * 0.12], fill=(30, 60, 140), width=5)
    d.line([px + w * 0.03, py - h * 0.12, px - w * 0.04, py], fill=(30, 60, 140), width=4)
    d.line([px + w * 0.03, py - h * 0.12, px + w * 0.09, py], fill=(30, 60, 140), width=4)
    d.line([px, py - h * 0.24, px + w * 0.12, py - h * 0.38], fill=(30, 60, 140), width=4)
    d.line([px + w * 0.12, py - h * 0.38, px + w * 0.20, py - h * 0.46], fill=GREY, width=3)
    # leaderboard board top-right
    bx, by = x + w * 0.60, y + h * 0.08
    d.rounded_rectangle([bx, by, bx + w * 0.34, by + h * 0.24], radius=4, fill=(24, 34, 54))
    for i, frac in enumerate((0.80, 0.45)):
        d.rectangle([bx + w * 0.04, by + h * (0.05 + i * 0.10),
                     bx + w * 0.04 + w * 0.26 * frac, by + h * (0.09 + i * 0.10)],
                    fill=(120, 220, 140) if i == 0 else (200, 205, 215))


def sc_marathon(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (250, 214, 160), (240, 190, 140))
    _sun(d, x + w * 0.84, y + h * 0.18, min(w, h) * 0.10, (250, 190, 90))
    # skyline behind
    for i, (fx, fh) in enumerate([(0.04, 0.34), (0.13, 0.48), (0.23, 0.28), (0.68, 0.40), (0.78, 0.30), (0.88, 0.44)]):
        d.rectangle([x + w * fx, y + h * (0.60 - fh), x + w * fx + w * 0.06, y + h * 0.60],
                    fill=(120, 110, 140))
    # road
    d.rectangle([x, y + h * 0.60, x + w, y + h], fill=(70, 72, 82))
    for i in range(6):
        d.rectangle([x + w * (0.04 + i * 0.16), y + h * 0.80, x + w * (0.04 + i * 0.16) + w * 0.08, y + h * 0.84],
                    fill=WHITE)
    # finish arch centre
    ax = x + w * 0.50
    d.rectangle([ax - w * 0.20, y + h * 0.30, ax - w * 0.16, y + h * 0.80], fill=(30, 90, 170))
    d.rectangle([ax + w * 0.16, y + h * 0.30, ax + w * 0.20, y + h * 0.80], fill=(30, 90, 170))
    d.rounded_rectangle([ax - w * 0.23, y + h * 0.22, ax + w * 0.23, y + h * 0.33], radius=5,
                        fill=(200, 40, 44))
    d.rectangle([ax - w * 0.16, y + h * 0.255, ax + w * 0.16, y + h * 0.295], fill=WHITE)
    # runners under the arch
    for i, col in enumerate([(220, 170, 40), (40, 140, 70), (200, 40, 44)]):
        rx = ax - w * 0.10 + i * w * 0.10
        ry = y + h * 0.80
        d.ellipse([rx - 4, ry - h * 0.26, rx + 4, ry - h * 0.26 + 8], fill=(240, 205, 170))
        d.line([rx, ry - h * 0.20, rx, ry - h * 0.08], fill=col, width=5)
        d.line([rx, ry - h * 0.08, rx - w * 0.035, ry], fill=col, width=4)
        d.line([rx, ry - h * 0.08, rx + w * 0.035, ry - h * 0.03], fill=col, width=4)
        d.line([rx, ry - h * 0.17, rx + w * 0.045, ry - h * 0.11], fill=col, width=3)


def sc_strike(d, x, y, w, h, story):
    _bg(d, x, y, w, h, (26, 30, 58), (52, 52, 86))
    # stars + moon
    d.ellipse([x + w * 0.82, y + h * 0.06, x + w * 0.90, y + h * 0.06 + w * 0.08], fill=(240, 234, 205))
    for sx, sy in [(0.08, 0.12), (0.22, 0.20), (0.38, 0.08), (0.55, 0.16)]:
        d.ellipse([x + w * sx, y + h * sy, x + w * sx + 3, y + h * sy + 3], fill=WHITE)
    # Gaza City skyline silhouettes
    base = y + h * 0.86
    for i, (fx, fh) in enumerate([(0.04, 0.42), (0.14, 0.58), (0.25, 0.36), (0.58, 0.50),
                                  (0.69, 0.34), (0.79, 0.56), (0.90, 0.40)]):
        bx, bw = x + w * fx, w * 0.075
        d.rectangle([bx, base - h * fh, bx + bw, base], fill=(18, 20, 38))
        for r in range(3):
            if (i + r) % 2 == 0:
                d.rectangle([bx + 3, base - h * fh + 5 + r * 9, bx + 8, base - h * fh + 10 + r * 9],
                            fill=(255, 214, 120))
    # strike flash + smoke over the centre tower
    cx, cy = x + w * 0.46, y + h * 0.30
    for ang in range(0, 360, 30):
        rad = math.radians(ang)
        d.line([cx, cy, cx + math.cos(rad) * w * 0.075, cy + math.sin(rad) * h * 0.11],
               fill=(255, 190, 90), width=3)
    d.ellipse([cx - w * 0.035, cy - h * 0.06, cx + w * 0.035, cy + h * 0.06], fill=(255, 226, 150))
    d.ellipse([cx - w * 0.05, cy - h * 0.20, cx + w * 0.06, cy - h * 0.10], fill=(120, 122, 140))
    d.rectangle([x, base, x + w, y + h], fill=(14, 16, 30))


SCENES = {
    "seatchart": sc_seatchart, "chartdown": sc_chartdown, "chartup": sc_chartup,
    "concert": sc_concert, "rainmap": sc_rainmap, "rocket": sc_rocket,
    "chess": sc_chess, "thermometer": sc_thermometer, "storm": sc_storm,
    "temple": sc_temple, "ballot": sc_ballot, "stadium": sc_stadium,
    "trophy": sc_trophy, "waves": sc_waves, "globe": sc_globe,
    "parliament": sc_parliament, "factory": sc_factory,
    "hospital": sc_hospital, "ship": sc_ship, "plane": sc_plane,
    "fire": sc_fire, "gavel": sc_gavel,
    "f1": sc_f1, "marbles": sc_marbles, "mine": sc_mine, "dam": sc_dam,
    "golf": sc_golf, "marathon": sc_marathon, "strike": sc_strike,
}

SCENE_RULES = [
    (("gaza", "hamas", "strike flash"), "strike"),
    (("golf fairway", "niemann", "kingston heath", "leaderboard board"), "golf"),
    (("marathon", "finish arch", "runners at dawn", "selection race"), "marathon"),
    (("yas marina", "pole car", "hadjar", "f1 finale"), "f1"),
    (("marble", "gambia", "counting trays"), "marbles"),
    (("reko diq", "desert mine", "empty camp"), "mine"),
    (("dam and darkened", "air-defence", "power-cut"), "dam"),
    (("seat chart", "knesset"), "seatchart"),
    (("bitcoin", "chart cliff", "fear gauge"), "chartdown"),
    (("concert", "menorah", "clay bowls", "choir", "stage", "festival of lights",
      "cathedral lit", "dancers", "premiere", "singer"), "concert"),
    (("rain", "flood warning", "siaga", "provinces"), "rainmap"),
    (("falcon", "satellite", "launch", "orbit", "rocket"), "rocket"),
    (("chess",), "chess"),
    (("thermometer", "46c", "43c", "degrees", "heat", "bakes", "heatwave"), "thermometer"),
    (("tornado", "storm", "winds"), "storm"),
    (("temple", "gopuram", "palace", "spires", "minar"), "temple"),
    (("ballot", "voters", "election", "draw bowls", "votes"), "ballot"),
    (("stadium", "derby", "scarves", "crowd"), "stadium"),
    (("trophy", "cup", "batsman", "pitch", "cricket"), "trophy"),
    (("flooded", "river gauge", "palm"), "waves"),
    (("airport", "station", "departure"), "plane"),
    (("hospital", "laboratory", "dna", "drug"), "hospital"),
    (("ship", "boats", "port", "sea"), "ship"),
    (("court", "trial", "gavel"), "gavel"),
    (("fire", "flares"), "fire"),
    (("index", "market", "loans", "economy"), "chartup"),
    (("parliament", "government", "conference hall"), "parliament"),
    (("factory", "oil", "energy"), "factory"),
    (("fish", "chefs", "dishes"), "ship"),
    (("skiers", "alpine", "gondola"), "thermometer"),
]


def scene_for(story):
    text = (story.get("scene", "") + " " + story.get("headline", "")).lower()
    for keys, name in SCENE_RULES:
        if any(k in text for k in keys):
            return SCENES[name]
    cat = story.get("category", "").lower()
    if "sport" in cat or "football" in cat or "cricket" in cat:
        return SCENES["stadium"]
    if "culture" in cat:
        return SCENES["concert"]
    if "weather" in cat or "climate" in cat:
        return SCENES["storm"]
    return SCENES["globe"]


# ---- layout -------------------------------------------------------------
CARD_PICK = [0, 13, 14, 27, 22, 26, 1, 2, 4]  # F1, Gambia, Reko, Ukraine, Valencia, Golf, OneWeb, Chess, NLD

# Honest timing badges for Saturday events carried into Sunday.
BADGES = {
    "reko diq": "OVERNIGHT VERDICT",
    "ukraine downs": "SUN DRONES / SAT TOLL",
    "gambia count": "PARTIAL COUNT 49.06%",
}


def badge_for(story):
    head = story.get("headline", "").lower()
    for key, badge in BADGES.items():
        if key in head:
            return badge
    return None


def short_source(source):
    return safe(source).split(" via ")[0].strip()


def source_line(d, story, x, y, max_w, size=11.0):
    t = f"{short_source(story['source'])} - {DATE_STR}"
    fnt, t = fit_one_line(d, t, SANS_SB, size, 9.5, max_w)
    d.text((x, y), t, font=fnt, fill=NAVY2)
    return y + size + 2


def kicker(d, story, n, x, y, max_w):
    t = f"{n}  {story.get('category', '').upper()}"
    fnt, t = fit_one_line(d, t, SANS_B, 10.5, 9.5, max_w)
    d.text((x, y), t, font=fnt, fill=RED)
    return y + 14


def draw_lead(d, story, x, y, w, h):
    d.rounded_rectangle([x, y, x + w, y + h], radius=8, fill=PAPER, outline=NAVY, width=2)
    scene_h = 104
    scene_for(story)(d, x + 3, y + 3, w - 6, scene_h, story)
    d.rectangle([x + 3, y + 3, x + w - 3, y + 3 + scene_h], outline=NAVY, width=1)
    tx, tw = x + 12, w - 24
    cy = y + 3 + scene_h + 6
    rects = []
    y0 = cy
    cy = kicker(d, story, 1, tx, cy, tw)
    rects.append((tx, y0, tx + tw, cy))
    fnt, lines = fit_font(d, story["headline"], SERIF_B, 30, 20, tw, 2)
    y0 = cy
    cy = draw_lines(d, tx, cy, lines, fnt, INK, 30)
    rects.append((tx, y0, tx + tw, cy))
    fact, why = fact_and_why(story["text"], 1)
    fnt, lines = fit_fact(d, fact, SANS, 13.5, FLOOR_BODY, tw, 2)
    y0 = cy + 2
    cy = draw_lines(d, tx, y0, lines, fnt, INK, 16)
    rects.append((tx, y0, tx + tw, cy))
    if why:
        wy = cy + 4
        d.rounded_rectangle([tx, wy, tx + tw, wy + 34], radius=5, fill=LIGHT)
        fnt, lines = fit_fact(d, "Why it matters: " + why, SANS_M, 12.5, 11.0, tw - 12, 2)
        draw_lines(d, tx + 6, wy + 4, lines, fnt, NAVY, 14)
        rects.append((tx, wy, tx + tw, wy + 34))
        cy = wy + 34
    source_line(d, story, tx, y + h - 18, tw, 11.5)
    check_siblings(rects, "lead")


def draw_hero(d, story, n, x, y, w, h):
    d.rounded_rectangle([x, y, x + w, y + h], radius=8, fill=PAPER, outline=(190, 184, 168), width=1)
    sw = h - 6
    scene_for(story)(d, x + 3, y + 3, sw, h - 6, story)
    tx, tw = x + 3 + sw + 8, w - sw - 20
    cy = y + 3
    rects = []
    y0 = cy
    cy = kicker(d, story, n, tx, cy, tw) - 2
    rects.append((tx, y0, tx + tw, cy))
    fnt, lines = fit_font(d, story["headline"], SERIF_B, 16, 13.5, tw, 2)
    y0 = cy
    cy = draw_lines(d, tx, cy, lines, fnt, INK, 14.5)
    rects.append((tx, y0, tx + tw, cy))
    fact, why = fact_and_why(story["text"], 1)
    fnt, lines = fit_fact(d, fact, SANS, 12.5, 11.5, tw, 2)
    y0 = cy
    cy = draw_lines(d, tx, y0, lines, fnt, INK, 12)
    rects.append((tx, y0, tx + tw, cy))
    src_y = y + h - 13
    if why and cy + 11 <= src_y - 1:
        fnt, t = shorten_one_line(d, "Why: " + why, SANS_M, 11.5, 10.5, tw)
        d.text((tx, cy), t, font=fnt, fill=NAVY)
        rects.append((tx, cy, tx + tw, cy + 11))
        cy += 11
    source_line(d, story, tx, src_y, tw, 10)
    rects.append((tx, src_y, tx + tw, src_y + 11))
    if cy > src_y - 1:
        AUDIT["overlaps"] += 1
        print(f"SOURCE CLIP hero{n}: text ends {cy}, source at {src_y}", file=sys.stderr)
    check_siblings(rects, f"hero{n}")


def draw_card(d, story, n, x, y, w, h):
    d.rounded_rectangle([x, y, x + w, y + h], radius=7, fill=PAPER, outline=(190, 184, 168), width=1)
    sw = 72
    scene_for(story)(d, x + 3, y + 3, sw, h - 6, story)
    tx, tw = x + 3 + sw + 7, w - sw - 17
    cy = y + 3
    rects = []
    y0 = cy
    cy = kicker(d, story, n, tx, cy, tw) - 3
    badge = badge_for(story)
    if badge:
        fb = font(SANS_B, 8.5)
        bw = d.textlength(badge, font=fb) + 10
        bx = tx + tw - bw
        d.rounded_rectangle([bx, y0, bx + bw, y0 + 13], radius=4, fill=AMBER)
        d.text((bx + 5, y0 + 1.5), badge, font=fb, fill=INK)
    rects.append((tx, y0, tx + tw, cy))
    fnt, lines = fit_font(d, story["headline"], SERIF_B, 16.5, 13.0, tw, 2)
    y0 = cy
    cy = draw_lines(d, tx, cy, lines, fnt, INK, 14.5)
    rects.append((tx, y0, tx + tw, cy))
    fact, _why = fact_and_why(story["text"], 1)
    # Reserve the bottom strip for the source line: cap fact lines so the
    # fact block can never push the source past the card border.
    src_y = y + h - 14
    max_fact = max(1, min(3, int((src_y - 2 - cy) // 11.5)))
    fnt, lines = fit_fact(d, fact, SANS, 12.5, 11.5, tw, max_fact)
    y0 = cy
    cy = draw_lines(d, tx, y0, lines, fnt, INK, 11.5)
    rects.append((tx, y0, tx + tw, cy))
    source_line(d, story, tx, src_y, tw, 10.5)
    rects.append((tx, src_y, tx + tw, src_y + 11))
    if src_y + 11 > y + h - 2 or cy > src_y - 1:
        AUDIT["overlaps"] += 1
        print(f"SOURCE CLIP card{n}: fact ends {cy}, source {src_y}..{src_y + 11}, card bottom {y + h}",
              file=sys.stderr)
    check_siblings(rects, f"card{n}")


def number_ref(num, numbered):
    """Find story number a numbers-strip entry points at, by keywords.

    Returns None when no numbered card matches, so the strip never
    prints a pointer to the wrong story.
    """
    label = (num["label"] + " " + num["value"]).lower()
    best, best_score = None, 1
    for n, s in numbered:
        hay = (s["headline"] + " " + s["text"]).lower()
        score = 0
        for tok in ("bitcoin", "knesset", "birdsville", "oneweb", "chess",
                    "gukesh", "bowls", "bondi", "seats", "red bull", "mclaren",
                    "gambia", "voters", "marble", "f1", "constructors",
                    "ukraine", "drones", "gaza", "hamas"):
            if tok in label and tok in hay:
                score += 2
        if num["value"].replace(",", "").replace("$", "")[:4] in hay.replace(",", ""):
            score += 1
        if score > best_score:
            best, best_score = n, score
    return best


ALSO_PICK_KEYS = ["water-cannon", "Bondi", "Fukuoka", "Cheptegei",
                  "Alemu", "Doha Forum", "Somalia bars", "SMAT",
                  "storm watch", "Birdsville", "Bangkok", "Manchester Airport",
                  "Big Blue", "Euro 2028", "Tyne-Wear"]

NUMBER_LABEL_SHORT = {
    "$43,978": "Bitcoin 08:58 UTC Sunday",
    "48 vs 53": "Knesset seats; 61 a majority",
    "54.41%": "Barrow, Gambia 49% counted",
    "456\u2013456": "Red Bull = McLaren, P3 fight",
    "5.5\u20133.5": "Sindarov leads Gukesh",
    "117 of 127": "drones downed over Ukraine",
}


def pick_also(items, limit=15):
    picked, used = [], set()
    for key in ALSO_PICK_KEYS:
        for i, it in enumerate(items):
            if i not in used and key.lower() in it["headline"].lower():
                picked.append(it)
                used.add(i)
                break
    for i, it in enumerate(items):
        if len(picked) >= limit:
            break
        if i not in used:
            picked.append(it)
            used.add(i)
    return picked[:limit]


# Simplified continents as (lon, lat) polygons, equirectangular.
# Deliberately blobby: readable at strip height, not survey-accurate.
CONTINENTS = [
    # North America
    [(-166, 65), (-150, 70), (-135, 69), (-120, 71), (-105, 68), (-92, 66),
     (-82, 62), (-78, 56), (-70, 50), (-64, 45), (-70, 42), (-74, 38),
     (-76, 34), (-81, 31), (-81, 25), (-84, 29), (-90, 29), (-95, 28),
     (-97, 24), (-96, 19), (-91, 19), (-87, 21), (-90, 16), (-84, 10),
     (-78, 8), (-84, 13), (-88, 17), (-92, 15), (-97, 16), (-104, 20),
     (-108, 23), (-112, 28), (-116, 32), (-120, 35), (-123, 41), (-124, 47),
     (-129, 53), (-138, 58), (-150, 59), (-160, 58)],
    # South America
    [(-77, 7), (-70, 11), (-61, 9), (-51, 4), (-44, -3), (-35, -8),
     (-38, -14), (-40, -21), (-47, -25), (-51, -32), (-56, -36), (-61, -40),
     (-64, -44), (-66, -49), (-67, -53), (-70, -54), (-73, -47), (-73, -38),
     (-70, -29), (-70, -20), (-74, -15), (-77, -11), (-80, -5), (-80, 1)],
    # Africa
    [(-16, 16), (-10, 29), (-4, 35), (4, 37), (11, 34), (20, 32), (29, 31),
     (33, 27), (36, 22), (39, 16), (43, 12), (49, 11), (51, 11), (47, 4),
     (41, -2), (40, -9), (37, -17), (34, -24), (29, -31), (22, -34),
     (18, -33), (15, -27), (13, -19), (12, -11), (9, -3), (8, 4), (3, 6),
     (-3, 5), (-8, 5), (-13, 8), (-16, 13)],
    # Europe (mainland, with Scandinavia and the Mediterranean rim)
    [(-9, 37), (-9, 43), (-4, 44), (-2, 47), (-4, 48), (0, 49), (2, 51),
     (5, 53), (8, 54), (10, 57), (12, 56), (14, 54), (18, 56), (21, 55),
     (21, 59), (23, 60), (25, 60), (23, 64), (25, 66), (28, 71), (32, 70),
     (35, 67), (34, 64), (30, 60), (29, 56), (28, 52), (24, 50), (19, 50),
     (14, 50), (10, 50), (7, 50), (6, 49), (7, 47), (10, 46), (13, 45),
     (14, 42), (16, 40), (18, 40), (16, 38), (15, 40), (12, 42), (8, 44),
     (3, 43), (3, 42), (0, 39), (-2, 37), (-6, 36), (-9, 37)],
    # Britain + Ireland
    [(-5, 50), (-3, 53), (-5, 55), (-3, 56), (-2, 58), (-5, 58), (-7, 57),
     (-8, 55), (-10, 52), (-8, 51), (-6, 50)],
    # Japan
    [(130, 31), (133, 34), (137, 35), (140, 36), (141, 40), (142, 43),
     (141, 45), (140, 42), (139, 38), (136, 35), (132, 33), (130, 32)],
    # Iberia + Italy + Greece hints merged into Europe blob above; Asia:
    [(28, 41), (30, 36), (36, 36), (42, 37), (44, 30), (48, 30), (50, 25),
     (54, 24), (57, 22), (59, 22), (61, 25), (66, 25), (70, 22), (72, 19),
     (75, 13), (77, 8), (80, 10), (80, 14), (84, 18), (87, 21), (91, 22),
     (93, 17), (95, 16), (97, 11), (99, 7), (101, 3), (103, 1), (104, 6),
     (106, 10), (108, 13), (106, 18), (108, 20), (111, 21), (114, 22),
     (117, 24), (120, 27), (121, 30), (120, 33), (121, 36), (119, 39),
     (122, 40), (125, 40), (128, 41), (131, 42), (134, 44), (137, 46),
     (139, 49), (141, 52), (142, 56), (140, 59), (144, 60), (149, 60),
     (154, 55), (158, 52), (161, 57), (166, 61), (172, 64), (178, 65),
     (178, 69), (155, 69), (135, 71), (115, 73), (95, 75), (75, 72),
     (58, 69), (45, 67), (38, 64), (33, 59), (30, 50), (28, 44)],
    # Indonesia / Papua
    [(95, 5), (99, 2), (103, -2), (105, -6), (109, -7), (113, -8),
     (117, -9), (122, -9), (127, -8), (131, -4), (136, -2), (141, -3),
     (146, -6), (149, -9), (145, -9), (140, -8), (135, -6), (130, -3),
     (125, -2), (119, -2), (113, -3), (107, -3), (101, 0), (97, 3)],
    # Australia
    [(114, -22), (113, -26), (115, -33), (118, -35), (124, -33), (129, -32),
     (132, -32), (135, -35), (138, -36), (140, -38), (145, -38), (149, -37),
     (152, -33), (153, -28), (151, -24), (149, -20), (146, -19), (143, -14),
     (142, -11), (141, -13), (140, -17), (136, -15), (135, -12), (132, -11),
     (129, -13), (126, -14), (122, -17), (118, -20), (115, -21)],
]

# story number -> (lon, lat): 1 lead Israel, 2 Gaza, 3 BTC, 4 Indonesia,
# 5 Abu Dhabi, 6 Gambia, 7 Reko Diq, 8 Ukraine, 9 Valencia, 10 Melbourne,
# 11 Vandenberg, 12 Geneva, 13 London
PINS = {
    1: (35, 32), 2: (34, 31), 3: (114, 22), 4: (107, -6), 5: (54, 24),
    6: (-15, 13), 7: (62, 29), 8: (31, 50), 9: (0, 39), 10: (145, -38),
    11: (-120, 35), 12: (6, 46), 13: (0, 51),
}


def draw_map(d, x, y, w, h):
    d.rectangle([x, y, x + w, y + h], fill=PAPER, outline=(190, 184, 168))
    d.rectangle([x, y, x + 118, y + h], fill=TEAL)
    d.text((x + 10, y + 8), "WHERE IT", font=font(SANS_B, 14), fill=WHITE)
    d.text((x + 10, y + 27), "HAPPENED", font=font(SANS_B, 14), fill=WHITE)
    mx, mw = x + 122, w - 126
    d.rectangle([mx, y + 3, mx + mw, y + h - 3], fill=(214, 232, 246))

    # Mercator-style projection: longitude compressed to 62% of the
    # strip width and latitude through the Mercator function, so
    # continents keep recognisable proportions instead of stretching
    # flat across the full strip. Pins use the same projection.
    def _merc(lat):
        lat = max(-42.0, min(74.0, float(lat)))
        return math.log(math.tan(math.radians(45 + lat / 2)))

    _m_top, _m_bot = _merc(74), _merc(-42)
    _x0 = mx + mw * 0.19
    _xw = mw * 0.62

    def proj(lon, lat):
        px = _x0 + (lon + 180) / 360 * _xw
        py = y + 3 + (_m_top - _merc(lat)) / (_m_top - _m_bot) * (h - 6)
        return px, py

    # faint graticule
    for lon in range(-150, 181, 30):
        gx, _ = proj(lon, 0)
        d.line([gx, y + 3, gx, y + h - 3], fill=(190, 212, 232), width=1)
    for lat in (45, 15, -15):
        _, gy2 = proj(0, lat)
        d.line([mx, gy2, mx + mw, gy2], fill=(190, 212, 232), width=1)
    for poly in CONTINENTS:
        pts = [proj(lon, lat) for lon, lat in poly]
        d.polygon(pts, fill=(199, 188, 158), outline=(140, 130, 105))
    # pixel nudges so dense Europe/Mideast pins stay separable
    offsets = {13: (-7, -4), 12: (6, 4), 9: (-6, 5), 8: (7, -5), 1: (6, -5), 2: (-6, 5), 5: (2, -7), 7: (7, 4)}
    fp = font(SANS_B, 8.5)
    for n, (lon, lat) in PINS.items():
        px, py = proj(lon, lat)
        dx, dy = offsets.get(n, (0, 0))
        px, py = px + dx, py + dy
        r = 7
        d.ellipse([px - r, py - r, px + r, py + r], fill=RED, outline=WHITE, width=1)
        t = str(n)
        d.text((px - d.textlength(t, font=fp) / 2, py - 5), t, font=fp, fill=WHITE)


def render(data):
    img = Image.new("RGB", (W, H), CREAM)
    d = ImageDraw.Draw(img)
    lead = data["lead"]
    heroes = data["heroes"][:3]
    stories = data["stories"]
    cards = [stories[i] for i in CARD_PICK if i < len(stories)]
    card_ids = set(CARD_PICK)
    also_pool = [s for i, s in enumerate(stories) if i not in card_ids] + data["also"]
    also_items = pick_also(also_pool, 15)
    total = 1 + len(heroes) + len(cards) + len(also_items)
    numbered = [(1, lead)] + [(i + 2, h) for i, h in enumerate(heroes)] + \
               [(i + 5, c) for i, c in enumerate(cards)]

    # masthead
    d.rectangle([0, 0, W, 60], fill=NAVY)
    fnt = font(SERIF_B, 36)
    d.text((MARGIN, 11), "Sunday, 6 December 2026", font=fnt, fill=WHITE)
    t1 = "THE SUNDAY WORLD PAGE"
    f1 = font(SANS_B, 16)
    d.text((W - MARGIN - d.textlength(t1, font=f1), 9), t1, font=f1, fill=(255, 214, 120))
    t2 = "world news in one page"
    f2 = font(SANS, 12.5)
    d.text((W - MARGIN - d.textlength(t2, font=f2), 32), t2, font=f2, fill=(200, 214, 238))
    sub = (f"{total} stories for Sunday 6 December 2026 (UTC), as reported by 10:00 UTC "
           f"- source named on every card - Saturday events labelled as Saturday")
    fs, sub = fit_one_line(d, sub, SANS_SB, 13, 11.5, W - 2 * MARGIN)
    d.text((MARGIN, 66), sub, font=fs, fill=NAVY)
    d.line([MARGIN, 86, W - MARGIN, 86], fill=NAVY, width=2)

    # lead + heroes
    ly, lh = 90, 282
    draw_lead(d, lead, MARGIN, ly, 512, lh)
    hx, hw = 534, W - MARGIN - 534
    hh = (lh - 8) / 3
    for i, hero in enumerate(heroes):
        draw_hero(d, hero, i + 2, hx, ly + i * (hh + 4), hw, hh)

    # numbers strip
    ny, nh = 378, 42
    d.rectangle([MARGIN, ny, W - MARGIN, ny + nh], fill=PAPER, outline=(190, 184, 168))
    d.rectangle([MARGIN, ny, MARGIN + 118, ny + nh], fill=NAVY)
    d.text((MARGIN + 10, ny + 4), "IN", font=font(SANS_B, 15), fill=WHITE)
    d.text((MARGIN + 10, ny + 22), "NUMBERS", font=font(SANS_B, 15), fill=WHITE)
    nums = data["numbers"][:6]
    cell_w = (W - 2 * MARGIN - 118) / 6
    for i, num in enumerate(nums):
        cx = MARGIN + 118 + i * cell_w
        if i:
            d.line([cx, ny + 5, cx, ny + nh - 5], fill=LIGHT, width=2)
        ref = number_ref(num, numbered)
        val = f"{num['value']}"
        fv, val = fit_one_line(d, val, SERIF_B, 19, 13, cell_w - 18)
        d.text((cx + 8, ny + 2), val, font=fv, fill=NAVY)
        if ref is not None:
            fr = font(SANS_B, 10.5)
            d.text((cx + cell_w - 8 - d.textlength(str(ref), font=fr), ny + 4), str(ref), font=fr, fill=RED)
        label = NUMBER_LABEL_SHORT.get(num["value"], num["label"])
        fl, lines = fit_font(d, label, SANS, 10.5, 10.0, cell_w - 14, 2)
        draw_lines(d, cx + 8, ny + 23, lines, fl, INK, 10.5)

    # illustrated cards 3x3
    gy, gh, gap = 426, 88, 5
    cw = (W - 2 * MARGIN - 2 * gap) / 3
    for i, card in enumerate(cards[:9]):
        r, c = divmod(i, 3)
        draw_card(d, card, i + 5, MARGIN + c * (cw + gap), gy + r * (gh + gap), cw, gh)

    # world map strip
    my = gy + 3 * gh + 2 * gap + 6
    draw_map(d, MARGIN, my, W - 2 * MARGIN, 80)

    # also-list, 3 columns x 5 rows, full headlines
    ay = my + 80 + 5
    d.text((MARGIN, ay), "ALSO ON SUNDAY 6 DECEMBER 2026", font=font(SANS_B, 14), fill=NAVY)
    d.line([MARGIN, ay + 19, W - MARGIN, ay + 19], fill=NAVY, width=1)
    col_w = (W - 2 * MARGIN - 16) / 3
    per_col = 5
    for idx, item in enumerate(also_items[:15]):
        col, row = divmod(idx, per_col)
        x = MARGIN + col * (col_w + 8)
        y = ay + 22 + row * 31
        cat = item.get("category", "").upper()
        fc = font(SANS_B, 10)
        d.text((x, y), cat, font=fc, fill=RED)
        cat_w = d.textlength(cat + "  ", font=fc)
        fh, lines = fit_font(d, item["headline"], SANS_SB, 11.5, 10.0, col_w - cat_w, 1)
        draw_lines(d, x + cat_w, y - 1, lines, fh, INK, 10.5)
        src = f"{short_source(item['source'])} - {DATE_STR}"
        fsrc, src = fit_one_line(d, src, SANS, 9.5, 9.0, col_w)
        d.text((x, y + 16), src, font=fsrc, fill=GREY)

    # named date-check strip + footer
    fy = H - 50
    # Rule sits below the last also-list source line (last row source ends
    # near ay+167); fy-3 keeps a clear gap so it never strikes text.
    d.line([MARGIN, fy - 3, W - MARGIN, fy - 3], fill=NAVY, width=1)
    check1 = ("DATE CHECK - checked and excluded as not Sunday 6 December: Gambia voting day (5 Dec) - "
              "Fujian tunnel fire, 26 dead (first reported 5 Dec) -")
    check2 = ("Fort Hood execution (5 Dec) - SpiceJet flight halt (5 Dec) - Hormuz F-16 and tanker reports (4-5 Dec). "
              "Saturday events above are labelled Saturday.")
    fc2, check1 = fit_one_line(d, check1, SANS_SB, 11, 10.0, W - 2 * MARGIN)
    d.text((MARGIN, fy), check1, font=fc2, fill=NAVY)
    fc3, check2 = fit_one_line(d, check2, SANS_SB, 11, 10.0, W - 2 * MARGIN)
    d.text((MARGIN, fy + 14), check2, font=fc3, fill=NAVY)
    foot = ("Illustrations are drawn editorial artwork. Sunday fixtures are previews, not results. "
            "Times are UTC. Every card names its source and the date 6 December 2026.")
    ff, foot = fit_one_line(d, foot, SANS, 10.5, 9.5, W - 2 * MARGIN)
    d.text((MARGIN, fy + 29), foot, font=ff, fill=GREY)
    return img


def save(img, path):
    """Pick the encoding closest to the 200-320KB winner band.

    Palette + Floyd-Steinberg dither keeps gradients smooth and lands
    mid-band; flat palette and full RGB are the fallbacks. All three
    are deterministic for a fixed input image.
    """
    candidates = {}
    rgb_path = path + ".rgb.png"
    img.save(rgb_path, optimize=True)
    candidates[rgb_path] = os.path.getsize(rgb_path)
    pal = img.quantize(colors=256, method=Image.MEDIANCUT, dither=Image.NONE)
    pal_path = path + ".pal.png"
    pal.save(pal_path, optimize=True)
    candidates[pal_path] = os.path.getsize(pal_path)
    dit = img.quantize(colors=256, method=Image.MEDIANCUT, dither=Image.FLOYDSTEINBERG)
    dit_path = path + ".dit.png"
    dit.save(dit_path, optimize=True)
    candidates[dit_path] = os.path.getsize(dit_path)
    print("save candidates:", candidates)
    in_band = [p for p, s in candidates.items() if 200_000 <= s <= 320_000]
    if in_band:
        chosen = min(in_band, key=lambda p: abs(candidates[p] - 260_000))
    else:
        chosen = min(candidates, key=lambda p: abs(candidates[p] - 260_000))
        if candidates[chosen] > 1_048_576:
            chosen = min(candidates, key=lambda p: candidates[p])
    os.replace(chosen, path)
    for p in candidates:
        if os.path.exists(p):
            os.remove(p)
    return path


def main():
    with open(os.path.join(HERE, "stories.json"), encoding="utf-8") as f:
        data = json.load(f)
    img = render(data)
    out = os.path.join(HERE, "entry.png")
    save(img, out)
    size = os.path.getsize(out)
    digest = hashlib.sha256(open(out, "rb").read()).hexdigest()
    print(f"entry.png bytes={size} sha256={digest}")
    print("AUDIT:", json.dumps(AUDIT))
    assert img.size == (1024, 1024)
    assert size <= 1_048_576, "over 1 MiB gate"
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
