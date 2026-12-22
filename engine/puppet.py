"""Cartoon characters drawn entirely in code (cairo vectors).

A character is a small dict ("spec") that the story engine can invent on its own:

    {"name": "Marie", "build": "curvy", "skin": "#7a4a2e", "hair": "braids", "hair_color": "#1c120f",
     "outfit": "scrubs", "top": "#1f2b4d", "bottom": "#1f2b4d", "shoes": "#2d3b5c",
     "lips": "#7d2f38", "extras": ["steth", "badge", "hoops"]}

render(spec, pose, expr, mouth, blink, look, height) -> (RGBA numpy array, anchors)
  pose:  stand, hip, crossed, point, shrug, phone, hands_up, wave, clipboard, pockets
  expr:  neutral, happy, angry, sad, shocked, smug, flirty, worried, crying, laugh
  mouth: 0 closed .. 3 wide open (lip-sync)
  look:  -1 (looks to the left of the screen) .. 1 (right)
anchors: "feet" (x, y) and "mouth" (x, y) in pixels inside the image (for speech-bubble tails).
"""
from __future__ import annotations

import math
import random
import re
from functools import lru_cache

import cairocffi as cairo
import numpy as np

POSES = ["stand", "hip", "crossed", "point", "shrug", "phone", "hands_up", "wave", "clipboard", "pockets"]
EXPRS = ["neutral", "happy", "angry", "sad", "shocked", "smug", "flirty", "worried", "crying", "laugh"]
BUILDS = ["curvy", "slim", "male", "male_big"]
HAIRS = ["braids", "long", "bun", "afro", "ponytail", "curly", "fade", "waves", "buzz", "bald", "bob", "locs"]
OUTFITS = ["scrubs", "coat", "casual", "dress", "suit", "date_dress", "hoodie", "gown"]
EXTRAS = ["steth", "badge", "hoops", "studs", "glasses", "beard", "goatee", "necklace", "watch"]

UW, UH = 900, 1120            # unit canvas: x -450..450, y -90..1030 (feet at y=1000)
OX, OY = 450, 90


# ------------------------------------------------------------------ helpers
def hx(h: str, a: float = 1.0):
    """'#rrggbb' -> (r, g, b, a). Anything invalid (e.g. 'light blue' from the writer) -> neutral grey."""
    h = str(h or "").strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        h = "8a8a8a"
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)) + (a,)


def sh(c, f):
    return tuple(max(0.0, min(1.0, v * f)) for v in c[:3]) + (c[3],)


def mix(a, b, t):
    return tuple(a[i] * (1 - t) + b[i] * t for i in range(4))


def lin(x0, y0, x1, y1, stops):
    g = cairo.LinearGradient(x0, y0, x1, y1)
    for o, c in stops:
        g.add_color_stop_rgba(o, *c)
    return g


def smooth(ctx, pts, close=True, t=1.0):
    n = len(pts)
    if close:
        P = [pts[-1]] + pts + pts[:2]
    else:
        P = [pts[0]] + pts + [pts[-1]]
    ctx.move_to(*P[1])
    for i in range(1, n + (1 if close else 0)):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        c1 = (p1[0] + (p2[0] - p0[0]) * t / 6, p1[1] + (p2[1] - p0[1]) * t / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) * t / 6, p2[1] - (p3[1] - p1[1]) * t / 6)
        ctx.curve_to(*c1, *c2, *p2)
    if close:
        ctx.close_path()


def poly(ctx, pts, close=True):
    ctx.move_to(*pts[0])
    for p in pts[1:]:
        ctx.line_to(*p)
    if close:
        ctx.close_path()


def paint(ctx, fill, line=None, lw=4.0):
    if isinstance(fill, cairo.Pattern):
        ctx.set_source(fill)
    else:
        ctx.set_source_rgba(*fill)
    if line is not None:
        ctx.fill_preserve()
        ctx.set_source_rgba(*line)
        ctx.set_line_width(lw)
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        ctx.stroke()
    else:
        ctx.fill()


def stroke(ctx, col, lw):
    ctx.set_source_rgba(*col)
    ctx.set_line_width(lw)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)
    ctx.stroke()


def ellipse(ctx, x, y, rx, ry, rot=0.0):
    ctx.save()
    ctx.translate(x, y)
    ctx.rotate(rot)
    ctx.scale(rx, ry)
    ctx.arc(0, 0, 1, 0, 2 * math.pi)
    ctx.restore()


INK = hx("#2a1a16")
SOLE_ACCENT = hx("#e8d84a")        # little colour pop on the heel of running shoes            # anime line art: warm dark brown, a little lighter than black


def limb(ctx, pts, w, col, outline=INK):
    for lw, c in ((w + 8, outline), (w, col)):
        smooth(ctx, pts, close=False)
        stroke(ctx, c, lw)


# ------------------------------------------------------------------ body shapes
BODY = {   # half-widths at key heights
    "curvy":    dict(sh=104, chest=112, waist=72, hip=138, thigh=74, knee=44, ankle=28, neck=26, arm=40, female=True, hem=560),
    "slim":     dict(sh=98, chest=96, waist=70, hip=102, thigh=60, knee=40, ankle=26, neck=25, arm=36, female=True, hem=555),
    "male":     dict(sh=132, chest=126, waist=106, hip=106, thigh=62, knee=46, ankle=30, neck=32, arm=46, female=False, hem=590),
    "male_big": dict(sh=142, chest=142, waist=140, hip=126, thigh=72, knee=52, ankle=32, neck=36, arm=52, female=False, hem=600),
}


def torso_pts(b):
    if b["female"]:
        half = [(b["neck"] + 16, 214), (b["sh"], 232), (b["chest"] - 4, 285), (b["chest"], 330),
                (b["waist"] + 12, 388), (b["waist"], 432), (b["hip"] - 10, 500), (b["hip"], b["hem"])]
    else:
        half = [(b["neck"] + 18, 214), (b["sh"], 236), (b["chest"], 300), (b["chest"] - 6, 380),
                (b["waist"], 470), (b["hip"], b["hem"])]
    right = list(half)
    left = [(-x, y) for x, y in reversed(half)]
    return right + left


def legs(ctx, b, col, line=INK, skirt=False):
    top = b["hem"] - 30
    for s in (-1, 1):
        pts = [(s * 4, top), (s * b["hip"], top), (s * (b["hip"] - 6), top + 60), (s * (b["thigh"] + 40), 680),
               (s * (b["knee"] + 34), 790), (s * (b["ankle"] + 30), 960), (s * 12, 960), (s * 12, 790), (s * 8, 650)]
        if not b["female"]:
            pts = [(s * 4, top), (s * b["hip"], top), (s * (b["thigh"] + 46), 700), (s * (b["knee"] + 38), 800),
                   (s * (b["ankle"] + 36), 962), (s * 14, 962), (s * 14, 800), (s * 8, 660)]
        smooth(ctx, pts, t=0.6)
        paint(ctx, lin(-140, 0, 140, 0, [(0, sh(col, 1.08)), (1, sh(col, 0.82))]), line, 5)
        ctx.save(); smooth(ctx, pts, t=0.6); ctx.clip()      # cel shadow on the inner side of each leg
        ctx.rectangle(-30 if s > 0 else -10, top, 40, 1000 - top); paint(ctx, sh(col, 0.72)[:3] + (0.6,))
        ctx.new_path(); ctx.move_to(s * (b["knee"] + 10), 770); ctx.curve_to(s * (b["knee"] + 24), 786, s * (b["knee"] + 30), 800, s * (b["knee"] + 26), 812)
        stroke(ctx, sh(col, 0.65), 2.2)
        ctx.restore()


def bare_legs(ctx, b, skin):
    for s in (-1, 1):
        limb(ctx, [(s * 50, 640), (s * (b["knee"] + 20), 800), (s * (b["ankle"] + 22), 958)], 50, skin)


def shoes(ctx, b, kind, col):
    for s in (-1, 1):
        x = s * (b["ankle"] + 22)
        if kind == "socks":                                  # hospital non-skid socks (patients in bed)
            smooth(ctx, [(x - s * 26, 996), (x - s * 26, 930), (x + s * 2, 920), (x + s * 24, 940), (x + s * 40, 975),
                         (x + s * 36, 1000)], t=0.7)
            paint(ctx, lin(0, 920, 0, 1000, [(0, sh(col, 1.08)), (1, sh(col, 0.88))]), INK, 3.5)
            for k in range(4):
                ctx.arc(x + s * (k * 14 - 12), 994, 3.2, 0, 6.3); paint(ctx, sh(col, 0.6))
            continue
        if kind == "heels":
            smooth(ctx, [(x - s * 20, 984), (x - s * 18, 952), (x + s * 8, 948), (x + s * 34, 980), (x + s * 40, 1000),
                         (x + s * 4, 996)], t=0.7)
            paint(ctx, col, INK, 4)
            ctx.rectangle(x - s * 20 - 4, 984, 8, 16)
            paint(ctx, sh(col, 0.6), INK, 2)
        else:
            smooth(ctx, [(x - s * 30, 990), (x - s * 32, 960), (x - s * 4, 940), (x + s * 26, 954), (x + s * 46, 978),
                         (x + s * 42, 994)], t=0.7)
            paint(ctx, lin(0, 940, 0, 995, [(0, sh(col, 1.08)), (1, sh(col, 0.86))]), INK, 3.5)
            ctx.new_path()                                   # laces
            for k in range(3):
                ctx.move_to(x - s * (4 - k * 9), 948 + k * 5); ctx.line_to(x + s * (10 + k * 9), 952 + k * 5)
            stroke(ctx, sh(col, 0.7), 2)
            smooth(ctx, [(x - s * 36, 986), (x + s * 50, 982), (x + s * 50, 1004), (x - s * 36, 1006)], t=0.3)
            paint(ctx, hx("#fbfbf8"), INK, 2.5)              # thick cushioned sole
            ctx.rectangle(min(x - s * 36, x - s * 18), 998, 18, 6); paint(ctx, SOLE_ACCENT)


# ------------------------------------------------------------------ hair
def braid(ctx, pts, color, seed, cuffs=True, w=9.5, tip=None):
    """One braid along pts. tip = colour at the end (ombre braids blend from `color` at the roots to `tip`)."""
    rnd = random.Random(seed)
    path = []
    for (x0, y0), (x1, y1) in zip(pts[:-1], pts[1:]):
        n = max(2, int(math.hypot(x1 - x0, y1 - y0) / 11))
        path += [(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n) for i in range(n)]
    path.append(pts[-1])
    marks = {int(len(path) * f) for f in ((0.3, 0.68) if rnd.random() < 0.6 else (0.5,))} if cuffs else set()
    for i, (x, y) in enumerate(path):
        nx, ny = path[min(i + 1, len(path) - 1)]
        ang = math.atan2(ny - y, nx - x) if i < len(path) - 1 else math.pi / 2
        c = mix(color, tip, min(1.0, max(0.0, (i / max(1, len(path) - 1) - 0.35) / 0.55))) if tip else color
        ellipse(ctx, x, y, w, w * 0.62, ang + (0.45 if i % 2 else -0.45))
        paint(ctx, c, sh(c, 0.45), 1.8)
        # cel highlight on each plait
        ellipse(ctx, x - w * 0.25, y - w * 0.18, w * 0.42, w * 0.2, ang + (0.45 if i % 2 else -0.45))
        paint(ctx, sh(c, 1.45)[:3] + (0.55,))
        if i in marks:
            ctx.save(); ctx.translate(x, y); ctx.rotate(ang)
            ctx.rectangle(-7, -w - 1, 14, 2 * w + 2); ctx.restore()
            paint(ctx, lin(x, y - 10, x, y + 10, [(0, hx("#ffe9a0")), (0.5, hx("#f0bd3c")), (1, hx("#b07a12"))]), hx("#7a5208"), 1.6)
    x, y = path[-1]
    ellipse(ctx, x, y + 5, w * 0.6, w * 0.8)
    paint(ctx, tip or color)


SIDE_BRAIDS = [  # (start x, start y, sway) - long braids gathered over the left shoulder (screen left)
    (-34, 150, 0.0), (-42, 152, 0.5), (-50, 156, 1.0), (-28, 156, -0.4), (-46, 160, 0.2), (-38, 162, 0.8), (-54, 164, -0.2)]


def side_braids(ctx, spec, front: bool):
    """braids_side: long ombre braids pulled to one side, falling over the shoulder onto the chest."""
    col, tip = hx(spec.get("hair_color", "#2a1810")), hx(spec.get("hair_tip", spec.get("hair_color", "#2a1810")))
    strands = SIDE_BRAIDS if front else [(x + 30, y - 10, s) for x, y, s in SIDE_BRAIDS[:4]]
    for k, (x, y, sway) in enumerate(strands):
        drop = 0 if front else -60
        pts = [(x, y), (x - 34 - sway * 6, y + 70), (x - 56 - sway * 10, y + 170), (x - 62 - sway * 12, y + 270 + drop),
               (x - 58 - sway * 14, y + 350 + k * 6 + drop)]
        braid(ctx, pts, col, 90 + k + (0 if front else 20), cuffs=(k % 3 == 0), w=8.2, tip=tip)


def hair_back(ctx, spec, b):
    st, col = spec.get("hair", "short"), hx(spec.get("hair_color", "#1c120f"))
    if st == "braids_side":
        side_braids(ctx, spec, front=False)
    elif st == "braids":
        for i in range(-8, 9):
            if abs(i) < 3:
                continue
            s = 1 if i > 0 else -1
            x = i * 9
            braid(ctx, [(x * 0.9, 50), (x * 1.3 + s * 26, 170), (x * 1.4 + s * 40, 300), (x * 1.35 + s * 42, 360 + abs(i) * 16)], col, i + 40)
    elif st == "locs":
        for i in range(-7, 8):
            s = 1 if i >= 0 else -1
            x = i * 10
            braid(ctx, [(x, 40), (x * 1.3 + s * 20, 160), (x * 1.4 + s * 30, 270 + abs(i) * 6)], col, i + 70, cuffs=False, w=11)
    elif st == "long":
        smooth(ctx, [(-70, 30), (-92, 140), (-100, 300), (-84, 380), (0, 360), (84, 380), (100, 300), (92, 140), (70, 30), (0, 0)], t=0.8)
        paint(ctx, lin(-100, 0, 100, 0, [(0, sh(col, 1.1)), (1, sh(col, 0.85))]), sh(col, 0.5), 3)
    elif st == "afro":
        ellipse(ctx, 0, 80, 132, 124)
        paint(ctx, col, sh(col, 0.55), 3)
        rnd = random.Random(3)
        for _ in range(40):
            a, r = rnd.uniform(0, 6.28), rnd.uniform(60, 120)
            ellipse(ctx, r * math.cos(a), 84 + r * 0.94 * math.sin(a), 10, 10)
            paint(ctx, sh(col, 1.25))
    elif st == "ponytail":
        smooth(ctx, [(30, 30), (90, 70), (110, 180), (96, 300), (70, 330), (76, 200), (50, 90)], t=0.8)
        paint(ctx, col, sh(col, 0.5), 3)
    elif st == "bob":
        smooth(ctx, [(-76, 40), (-88, 150), (-70, 200), (0, 190), (70, 200), (88, 150), (76, 40)], t=0.8)
        paint(ctx, col, sh(col, 0.5), 3)


def scrub_cap(ctx, spec):
    """Fitted surgical/scrub cap that covers the hair down to the forehead, with a band and gathered fabric."""
    c = hx(spec.get("cap_color", spec.get("top", "#4f8fd6")))
    ctx.save(); ctx.translate(0, -22)     # band sits on the upper forehead, well above the brows
    dark, light = sh(c, 0.72), sh(c, 1.18)
    smooth(ctx, [(-70, -16), (-74, -64), (-50, -104), (-8, -120), (40, -114), (72, -82), (76, -36), (70, -14), (0, -30)], t=0.85)
    paint(ctx, lin(-70, -120, 70, -10, [(0, light), (0.55, c), (1, dark)]), INK, 3.2)
    # cel shadow on the right side of the dome
    ctx.save()
    smooth(ctx, [(-70, -16), (-74, -64), (-50, -104), (-8, -120), (40, -114), (72, -82), (76, -36), (70, -14), (0, -30)], t=0.85)
    ctx.clip()
    smooth(ctx, [(20, -130), (90, -120), (90, 0), (30, -24), (44, -70)], t=0.8); paint(ctx, dark[:3] + (0.55,))
    # gathered fabric / seams
    ctx.new_path()
    for k, (x0, x1) in enumerate(((-40, -30), (-14, -6), (12, 18), (38, 42))):
        ctx.move_to(x0, -112 + abs(k - 1.5) * 4); ctx.curve_to(x0 - 4, -84, x1 - 2, -60, x1, -40)
    stroke(ctx, dark[:3] + (0.8,), 2.2)
    ctx.restore()
    # front band across the forehead
    smooth(ctx, [(-72, -22), (-40, -38), (0, -44), (40, -38), (74, -20), (72, -8), (40, -24), (0, -30), (-40, -24), (-70, -10)], t=0.7)
    paint(ctx, sh(c, 0.92), INK, 2.6)
    # highlight
    smooth(ctx, [(-46, -88), (-28, -106), (-6, -112), (-24, -98)], t=0.8); paint(ctx, hx("#ffffff", 0.35))
    ctx.restore()


def hair_front(ctx, spec):
    st, col = spec.get("hair", "short"), hx(spec.get("hair_color", "#1c120f"))
    dark = sh(col, 0.5)
    if "scrub_cap" in spec.get("extras", []):
        scrub_cap(ctx, spec)
        return
    if st in ("braids", "locs", "bun"):
        smooth(ctx, [(-70, 8), (-66, -52), (-34, -90), (0, -97), (34, -90), (66, -52), (70, 8), (56, -26), (24, -52), (0, -55), (-24, -52), (-56, -26)])
        paint(ctx, col, dark, 3)
        ctx.new_path()
        for k in range(-5, 6):
            ctx.move_to(k * 6, -92); ctx.curve_to(k * 10, -74, k * 13, -56, k * 14, -44)
        stroke(ctx, sh(col, 1.9), 2.4)
        ellipse(ctx, 6, -104, 34, 28)
        paint(ctx, col, dark, 3)
        if st == "braids":
            ctx.rectangle(-10, -84, 32, 10); paint(ctx, hx("#f0bd3c"), hx("#9a6a0c"), 1.5)
            braid(ctx, [(-62, -12), (-74, 70), (-82, 170), (-88, 270), (-86, 340)], col, 3)
            braid(ctx, [(62, -12), (76, 70), (84, 160), (90, 240)], col, 4)
        elif st == "locs":
            braid(ctx, [(-60, -10), (-74, 80), (-80, 190)], col, 5, cuffs=False, w=11)
    elif st == "afro":
        smooth(ctx, [(-66, -4), (-62, -60), (-22, -92), (22, -92), (62, -60), (66, -4), (50, -36), (0, -50), (-50, -36)], t=0.8)
        paint(ctx, col, dark, 3)
    elif st == "long":
        smooth(ctx, [(-74, 30), (-70, -50), (-30, -94), (20, -96), (66, -60), (76, 20), (60, -24), (10, -54), (-30, -30), (-56, 10)], t=0.8)
        paint(ctx, lin(0, -96, 0, 30, [(0, sh(col, 1.2)), (1, col)]), dark, 3)
        smooth(ctx, [(-70, 0), (-84, 120), (-74, 230), (-62, 120)], t=0.8)
        paint(ctx, col, dark, 3)
    elif st in ("ponytail", "bob"):
        smooth(ctx, [(-72, 20), (-68, -56), (-24, -96), (28, -96), (68, -56), (72, 20), (52, -26), (0, -44), (-52, -26)], t=0.8)
        paint(ctx, lin(0, -96, 0, 20, [(0, sh(col, 1.2)), (1, col)]), dark, 3)
        if st == "ponytail":
            ctx.rectangle(56, -50, 18, 14); paint(ctx, hx(spec.get("accent", "#e04a6a")))
    elif st == "curly":
        for i in range(26):
            a = math.pi + i / 25 * math.pi
            ellipse(ctx, 64 * math.cos(a), -20 + 70 * math.sin(a), 22, 20)
            paint(ctx, col, dark, 2)
    elif st in ("fade", "waves", "buzz"):
        top = -96 if st != "buzz" else -84
        smooth(ctx, [(-66, -6), (-64, -56), (-26, top), (26, top), (64, -56), (66, -6), (52, -40), (0, -58), (-52, -40)], t=0.8)
        paint(ctx, col, dark, 3)
        if st == "waves":
            ctx.new_path()
            for k in range(4):
                y = -84 + k * 11
                ctx.move_to(-46, y)
                for j in range(1, 9):
                    ctx.line_to(-46 + j * 11.5, y + (4 if j % 2 else -2))
            stroke(ctx, sh(col, 2.2), 2)


# ------------------------------------------------------------------ face
def face(ctx, spec, expr, mouth, blink, look):
    skin = hx(spec["skin"])
    female = BODY[spec.get("build", "slim")]["female"]
    lips = hx(spec.get("lips", "#8a4a44" if female else "#6e3b33"))
    dark = sh(skin, 0.72)
    lx = look * 5
    # cheeks / blush
    if female or expr in ("flirty",):
        for s in (-1, 1):
            ellipse(ctx, s * 40, 26, 13, 6)
            paint(ctx, hx("#e0605a", 0.14 if expr != "flirty" else 0.3))
    # eyes
    open_ = {"shocked": 1.3, "angry": 0.62, "smug": 0.55, "sad": 0.78, "flirty": 0.6, "worried": 0.95,
             "crying": 0.5, "laugh": 0.15, "happy": 0.85}.get(expr, 1.0)
    if blink:
        open_ = 0.08
    EYE = [(-23, 3), (-12, -16), (6, -18), (22, -6), (24, 2), (10, 13), (-10, 12)]   # big anime almond
    for s in (-1, 1):
        x, y = s * 29, -4
        o = max(open_, 0.08)
        def eye_path():
            ctx.save(); ctx.translate(x, y); ctx.scale(1 if s > 0 else -1, o)   # mirror the left eye
            smooth(ctx, EYE, t=0.9)
            ctx.restore()
        eye_path(); paint(ctx, hx("#fffdf8"))
        if open_ > 0.2:
            eye_path(); ctx.save(); ctx.clip()
            ix = x + lx + (4 if expr == "smug" else 0)
            iris = hx(spec.get("eyes", "#5a3216"))
            ctx.arc(ix, y + 1, 13.5, 0, 2 * math.pi)
            paint(ctx, lin(0, y - 13, 0, y + 14, [(0, sh(iris, 0.35)), (0.55, iris), (1, sh(iris, 1.55))]))
            ctx.new_path(); ctx.arc(ix, y + 1, 13.5, 0, 2 * math.pi); stroke(ctx, sh(iris, 0.3), 1.6)
            ctx.arc(ix, y + 2, 6.5, 0, 2 * math.pi); paint(ctx, hx("#0b0503"))
            ellipse(ctx, ix + 5, y - 5, 5.2, 4.2); paint(ctx, hx("#ffffff"))            # main shine
            ctx.arc(ix - 5, y + 7, 2.2, 0, 2 * math.pi); paint(ctx, hx("#ffffff", 0.85))  # second shine
            # shadow of the upper lid on the eyeball
            ctx.save(); ctx.translate(x, y - 15 * o); ctx.scale(1, 0.5)
            ctx.arc(0, 0, 26, 0, 2 * math.pi); ctx.restore(); paint(ctx, hx("#3a2418", 0.22))
            ctx.restore()
        if expr == "laugh" and not blink:
            ctx.new_path(); ctx.move_to(x - 20, y + 2); ctx.curve_to(x - 8, y - 14, x + 8, y - 14, x + 20, y + 2)
            stroke(ctx, INK, 5)
        # thick upper lash line with a small wing, thin lower line, eyelid crease
        ctx.save(); ctx.translate(x, y); ctx.scale(1 if s > 0 else -1, o)
        ctx.new_path(); ctx.move_to(-24, 3); ctx.curve_to(-14, -18, 8, -21, 24, -5)
        ctx.restore()
        stroke(ctx, INK, 5.6 if female else 4.2)
        if female and open_ > 0.2:
            ctx.save(); ctx.translate(x, y); ctx.scale(1 if s > 0 else -1, 1)
            ctx.new_path(); ctx.move_to(22, -5 * o); ctx.line_to(31, -12 * o - 2)
            ctx.move_to(16, -13 * o); ctx.line_to(23, -20 * o - 2)
            ctx.restore(); stroke(ctx, INK, 3.4)
        if open_ > 0.3:
            ctx.save(); ctx.translate(x, y); ctx.scale(1 if s > 0 else -1, o)
            ctx.new_path(); ctx.move_to(-14, 13); ctx.curve_to(-2, 16, 10, 15, 18, 9)
            ctx.restore(); stroke(ctx, sh(skin, 0.55), 1.6)
            ctx.save(); ctx.translate(x, y); ctx.scale(1 if s > 0 else -1, 1)
            ctx.new_path(); ctx.move_to(-16, -19 * o - 5); ctx.curve_to(-4, -27 * o - 6, 10, -26 * o - 6, 20, -14 * o - 5)
            ctx.restore(); stroke(ctx, sh(skin, 0.6), 1.8)
        # tears
        if expr == "crying":
            smooth(ctx, [(x + s * 10, y + 10), (x + s * 14, y + 30), (x + s * 10, y + 46), (x + s * 6, y + 30)], t=0.8)
            paint(ctx, hx("#7fd0ff", 0.85), hx("#3a8fd0"), 1.5)
        # brows
        tilt = {"angry": 0.38, "sad": -0.32, "worried": -0.3, "crying": -0.35, "shocked": -0.08, "smug": 0.16, "flirty": -0.1}.get(expr, -0.04)
        lift = {"shocked": -13, "sad": -4, "worried": -6, "flirty": -5, "angry": 3}.get(expr, 0)
        ctx.save(); ctx.translate(x, -30 + lift)
        rot = -s * tilt
        if expr == "smug":
            rot = -0.2 if s < 0 else 0.12
        ctx.rotate(rot)
        smooth(ctx, [(-20, 4), (-6, -6), (12, -5), (21, 2), (8, 1), (-8, 2)], t=0.8)
        ctx.restore()
        paint(ctx, hx(spec.get("brow", "#1a0d09")), hx(spec.get("brow", "#1a0d09")), 2.5 if female else 4.5)
    # nose
    ctx.new_path()
    ctx.move_to(-2, 12); ctx.curve_to(-11, 28, -9, 34, -1, 35); ctx.curve_to(7, 36, 12, 32, 11, 28)
    stroke(ctx, dark, 3.4)
    ellipse(ctx, -6, 33, 4, 2.5); paint(ctx, sh(skin, 0.6))
    ellipse(ctx, 7, 33, 4, 2.5); paint(ctx, sh(skin, 0.6))
    # mouth
    my = 54
    curve = {"happy": 9, "laugh": 10, "smug": 5, "flirty": 6, "sad": -8, "crying": -9, "angry": -5, "worried": -4}.get(expr, 2)
    if expr in ("shocked",):
        mouth = max(mouth, 2)
    if expr == "laugh":
        mouth = max(mouth, 2)
    if mouth == 0:
        if female:
            smooth(ctx, [(-21, my), (-8, my - 7), (0, my - 5), (8, my - 7), (21, my - (4 if expr == "smug" else 0)),
                         (8, my + 9 + max(curve, 0) * 0.3), (-8, my + 9 + max(curve, 0) * 0.3)], t=0.8)
            paint(ctx, lin(0, my - 8, 0, my + 10, [(0, sh(lips, 1.05)), (1, sh(lips, 0.8))]), sh(lips, 0.55), 2)
            ctx.new_path(); ctx.arc(6, my + 3, 3, 0, 6.3); paint(ctx, hx("#ffffff", 0.35))
        ctx.new_path()
        ctx.move_to(-19, my - curve * 0.2)
        ctx.curve_to(-7, my + curve, 8, my + curve * (1.5 if expr == "smug" else 1), 20, my - (7 if expr == "smug" else curve * 0.2))
        stroke(ctx, INK, 3.2)
    else:
        o = {1: 7, 2: 14, 3: 22}[min(mouth, 3)]
        wdt = 18 if mouth < 3 else 21
        up = max(curve, 0) * 0.5
        smooth(ctx, [(-wdt, my - up), (0, my - 5), (wdt, my - up), (wdt * 0.6, my + o * 0.7), (0, my + o), (-wdt * 0.6, my + o * 0.7)], t=0.9)
        paint(ctx, hx("#4a1416"), INK, 2.4)
        ctx.save()
        smooth(ctx, [(-wdt, my - up), (0, my - 5), (wdt, my - up), (wdt * 0.6, my + o * 0.7), (0, my + o), (-wdt * 0.6, my + o * 0.7)], t=0.9)
        ctx.clip()
        ctx.rectangle(-wdt, my - 8, 2 * wdt, 7 if mouth > 1 else 5); paint(ctx, hx("#fbfbf6"))
        ellipse(ctx, 0, my + o + 2, wdt * 0.55, o * 0.45); paint(ctx, hx("#c2474f"))
        ctx.restore()
        if female:
            ctx.new_path(); ctx.move_to(-wdt - 2, my - up); ctx.curve_to(-8, my - 12, 8, my - 12, wdt + 2, my - up)
            stroke(ctx, lips, 6)
            ctx.new_path(); ctx.move_to(-wdt * 0.7, my + o * 0.8); ctx.curve_to(-6, my + o + 6, 6, my + o + 6, wdt * 0.7, my + o * 0.8)
            stroke(ctx, lips, 5)


def head(ctx, spec, expr, mouth, blink, look):
    skin = hx(spec["skin"])
    female = BODY[spec.get("build", "slim")]["female"]
    ex = spec.get("extras", [])
    # ears
    for s in (-1, 1):
        ellipse(ctx, s * 64, 8, 13, 19)
        paint(ctx, sh(skin, 0.9), INK, 3)
        if "hoops" in ex:
            ctx.new_path(); ctx.arc(s * 66, 40, 14, 0, 6.3); stroke(ctx, hx("#e8b83a"), 4.5)
        elif "studs" in ex:
            ctx.arc(s * 66, 26, 4.5, 0, 6.3); paint(ctx, hx("#f2f2f2"), hx("#9aa"), 1)
    # head shape: softer jaw for women, squarer for men
    if female:
        pts = [(0, -82), (48, -68), (64, -24), (62, 24), (46, 64), (20, 84), (0, 88), (-20, 84), (-46, 64), (-62, 24), (-64, -24), (-48, -68)]
    else:
        pts = [(0, -84), (52, -70), (68, -24), (66, 28), (56, 66), (28, 88), (0, 92), (-28, 88), (-56, 66), (-66, 28), (-68, -24), (-52, -70)]
    smooth(ctx, pts)
    paint(ctx, lin(-66, 0, 66, 0, [(0, sh(skin, 1.07)), (0.55, skin), (1, sh(skin, 0.86))]), INK, 4.5)
    if "beard" in ex or "goatee" in ex:
        hc = hx(spec.get("hair_color", "#1a1110"))
        if "beard" in ex:
            smooth(ctx, [(-64, 20), (-56, 66), (-28, 90), (0, 96), (28, 90), (56, 66), (64, 20), (50, 50), (24, 74), (0, 78), (-24, 74), (-50, 50)], t=0.9)
        else:
            smooth(ctx, [(-22, 72), (0, 98), (22, 72), (0, 80)], t=0.8)
        paint(ctx, sh(hc, 1.0 if "beard" in ex else 1.0)[:3] + (0.9,))
    face(ctx, spec, expr, mouth, blink, look)
    if "glasses" in ex:
        for s in (-1, 1):
            ctx.new_path()
            ctx.rectangle(s * 29 - 24, -18, 48, 34)
            stroke(ctx, hx(spec.get("glasses_color", "#1f1f24")), 4)
        ctx.new_path(); ctx.move_to(-5, -4); ctx.line_to(5, -4); stroke(ctx, hx("#1f1f24"), 4)
    hair_front(ctx, spec)


# ------------------------------------------------------------------ outfits
def torso(ctx, spec, b):
    o = spec.get("outfit", "casual")
    skin = hx(spec["skin"])
    top = hx(spec.get("top", "#3d6fa8"))
    T = torso_pts(b)
    ctx.rectangle(-b["neck"], 150, 2 * b["neck"], 80)
    paint(ctx, sh(skin, 0.82))
    if o == "gown":                                      # hospital patient gown: knee length, diamond print, snap shoulders
        half = [(b["neck"] + 8, 214), (b["sh"] - 4, 232), (b["chest"] + 2, 290), (b["chest"] + 6, 360), (b["waist"] + 22, 430),
                (b["hip"] + 4, 520), (b["hip"] + 14, 640), (b["hip"] + 6, 720)]
        pts = half + [(-x, y) for x, y in reversed(half)]
        smooth(ctx, pts, t=0.6)
        paint(ctx, lin(-150, 0, 150, 0, [(0, sh(top, 1.1)), (0.55, top), (1, sh(top, 0.8))]), INK, 5)
        ctx.save(); smooth(ctx, pts, t=0.6); ctx.clip()
        ink = sh(top, 0.62)
        for yy in range(240, 730, 34):                    # the classic little diamond print
            for xx in range(-200, 201, 34):
                ox = 17 if (yy // 34) % 2 else 0
                poly(ctx, [(xx + ox, yy - 6), (xx + ox + 6, yy), (xx + ox, yy + 6), (xx + ox - 6, yy)]); paint(ctx, ink[:3] + (0.55,))
        for xx in (-60, 70):                              # soft fabric folds
            ctx.new_path(); ctx.move_to(xx, 460); ctx.curve_to(xx + 8, 560, xx - 6, 640, xx + 4, 715); stroke(ctx, sh(top, 0.72)[:3] + (0.5,), 3)
        ctx.restore()
        smooth(ctx, [(-44, 214), (0, 262), (44, 214), (30, 214), (0, 244), (-30, 214)], t=0.5); paint(ctx, sh(skin, 0.9))   # round-V neckline
        ctx.new_path(); ctx.move_to(-44, 214); ctx.curve_to(-20, 262, 20, 262, 44, 214); stroke(ctx, sh(top, 0.6), 3)
        for sx in (-1, 1):                                # snap buttons on the shoulders
            for k in range(3):
                ctx.arc(sx * (b["neck"] + 22 + k * 16), 226 + k * 3, 3.6, 0, 6.3); paint(ctx, hx("#f4f4f4"), INK, 1.5)
        return
    if o in ("dress", "date_dress"):
        hem = 760 if o == "dress" else 720
        half = [(b["neck"] + 6, 214), (b["sh"] - 6, 232), (b["chest"] - 4, 285), (b["chest"], 330), (b["waist"] + 10, 388),
                (b["waist"], 432), (b["hip"] - 8, 500), (b["hip"] + 2, 570), (b["hip"] - 10, hem)]
        pts = half + [(-x, y) for x, y in reversed(half)]
        smooth(ctx, pts, t=0.7)
        paint(ctx, lin(-140, 0, 140, 0, [(0, sh(top, 1.12)), (0.6, top), (1, sh(top, 0.78))]), INK, 5)
        if o == "date_dress":   # neckline + shoulder straps
            smooth(ctx, [(-50, 236), (0, 262), (50, 236), (60, 214), (0, 228), (-60, 214)], t=0.6)
            paint(ctx, sh(skin, 0.9))
        else:
            poly(ctx, [(-34, 212), (0, 250), (34, 212)]); paint(ctx, sh(skin, 0.82), INK, 3)
        ctx.new_path(); ctx.move_to(-b["waist"], 432); ctx.curve_to(-20, 440, 20, 440, b["waist"], 432)
        stroke(ctx, sh(top, 0.6), 6)
        return
    if o == "suit" or o == "coat":
        shirt = hx(spec.get("shirt", "#dfe8f2" if o == "suit" else "#8fb3d9"))
        smooth(ctx, T, t=0.6); paint(ctx, shirt, INK, 5)
        if not b["female"]:
            poly(ctx, [(0, 212), (-13, 236), (-8, 430), (0, 450), (8, 430), (13, 236)])
            paint(ctx, hx(spec.get("tie", "#2d4a7a")), INK, 3)
        jacket = hx("#f5f7f9") if o == "coat" else top
        long_ = 700 if o == "coat" else b["hem"] + 10
        for s in (-1, 1):
            pts = [(s * (b["neck"] + 10), 210), (s * b["sh"], 236), (s * (b["chest"] + 6), 310), (s * (b["waist"] + 14), 450),
                   (s * (b["hip"] + 10), long_), (s * 22, long_), (s * 20, 470), (s * 54, 320), (s * 16, 220)]
            poly(ctx, pts)
            paint(ctx, lin(-150, 0, 150, 0, [(0, sh(jacket, 1.05)), (1, sh(jacket, 0.84))]), INK, 5)
            poly(ctx, [(s * 18, 222), (s * 54, 320), (s * 40, 330), (s * (b["neck"] + 12), 214)])
            paint(ctx, sh(jacket, 0.9), INK, 3)
        if o == "coat":
            ctx.rectangle(-b["waist"] - 6, 520, 56, 48); paint(ctx, hx("#000", 0), hx("#9aa6ae"), 3)
            ctx.rectangle(b["chest"] - 52, 300, 40, 9); paint(ctx, hx("#2f6fb3"))
        return
    # scrubs / casual / hoodie: one-piece top
    smooth(ctx, T, t=0.6)
    paint(ctx, lin(-140, 0, 140, 0, [(0, sh(top, 1.14)), (0.6, top), (1, sh(top, 0.76))]), INK, 5)
    if o in ("scrubs", "casual", "hoodie"):          # anime cel shadow down the far side + under the chest
        ctx.save(); smooth(ctx, T, t=0.6); ctx.clip()
        smooth(ctx, [(b["chest"] * 0.38, 200), (b["sh"] + 30, 200), (b["hip"] + 30, b["hem"] + 10), (b["waist"] * 0.5, b["hem"] + 10),
                     (b["waist"] * 0.55, 420), (b["chest"] * 0.5, 320)], t=0.5)
        paint(ctx, sh(top, 0.74)[:3] + (0.75,))
        if b["female"]:
            ctx.new_path(); ctx.move_to(-b["chest"] + 10, 352); ctx.curve_to(-30, 372, 30, 372, b["chest"] - 10, 352)
            stroke(ctx, sh(top, 0.7)[:3] + (0.7,), 7)
        ctx.new_path()                                  # soft fabric folds
        for fx, fy in ((-46, 400), (30, 430), (-20, 470)):
            ctx.move_to(fx, fy); ctx.curve_to(fx + 10, fy + 14, fx + 22, fy + 18, fx + 34, fy + 16)
        stroke(ctx, sh(top, 0.68)[:3] + (0.8,), 2.2)
        ctx.restore()
    if o == "scrubs":
        poly(ctx, [(-36, 212), (0, 272), (36, 212)]); paint(ctx, sh(skin, 0.82), INK, 4)
        poly(ctx, [(-44, 210), (0, 282), (44, 210), (36, 212), (0, 272), (-36, 212)]); paint(ctx, sh(top, 0.68))
        ctx.new_path()
        ctx.move_to(-60, 310); ctx.curve_to(-54, 370, -60, 440, -70, b["hem"] - 30)
        ctx.move_to(60, 310); ctx.curve_to(54, 370, 60, 440, 70, b["hem"] - 30)
        stroke(ctx, sh(top, 0.62), 3)
        ctx.rectangle(-b["waist"] - 22, 470, 58, 48); paint(ctx, hx("#000", 0), sh(top, 0.62), 3)
    elif o == "hoodie":
        smooth(ctx, [(-70, 210), (0, 250), (70, 210), (60, 196), (0, 226), (-60, 196)], t=0.6); paint(ctx, sh(top, 0.8), INK, 3)
        ctx.rectangle(-60, 450, 120, 70); paint(ctx, sh(top, 0.88), INK, 3)
        ctx.new_path(); ctx.move_to(-18, 230); ctx.line_to(-20, 320); ctx.move_to(18, 230); ctx.line_to(20, 320)
        stroke(ctx, hx("#f2f2f2"), 4)
    else:  # casual tee / blouse
        smooth(ctx, [(-40, 212), (0, 240), (40, 212), (0, 228)], t=0.6); paint(ctx, sh(skin, 0.82), INK, 3)


def hand(ctx, arm, r, skin):
    """A simple anime hand at the end of an arm path: palm along the forearm, fingers together, a thumb."""
    (x0, y0), (x, y) = arm[-2], arm[-1]
    ang = math.atan2(y - y0, x - x0)
    ctx.save(); ctx.translate(x, y); ctx.rotate(ang - math.pi / 2)
    smooth(ctx, [(-r * 0.62, -r * 0.35), (r * 0.62, -r * 0.35), (r * 0.7, r * 0.55), (r * 0.42, r * 1.25),
                 (0, r * 1.42), (-r * 0.42, r * 1.25), (-r * 0.7, r * 0.55)], t=0.8)
    paint(ctx, lin(-r, 0, r, 0, [(0, sh(skin, 1.05)), (1, sh(skin, 0.86))]), INK, 3)
    ctx.new_path()                                      # finger separations
    for fx in (-0.22, 0.04, 0.3):
        ctx.move_to(r * fx, r * 0.72); ctx.line_to(r * fx * 1.05, r * 1.18)
    stroke(ctx, sh(skin, 0.68), 1.6)
    smooth(ctx, [(r * 0.52, -r * 0.05), (r * 0.98, r * 0.32), (r * 0.94, r * 0.62), (r * 0.6, r * 0.5)], t=0.8)   # thumb
    paint(ctx, skin, INK, 2.6)
    ctx.restore()


def arm_paths(pose, b):
    sh_x, sh_y = b["sh"] - 6, 244
    L, R = (-sh_x, sh_y), (sh_x, sh_y)
    w = b["waist"]
    P = {
        "stand":     ([L, (-sh_x - 26, 360), (-sh_x - 22, 470), (-sh_x - 14, 560)], [R, (sh_x + 26, 360), (sh_x + 22, 470), (sh_x + 14, 560)]),
        "hip":       ([L, (-sh_x - 70, 340), (-sh_x - 92, 410), (-w - 30, 470)], [R, (sh_x + 26, 360), (sh_x + 22, 470), (sh_x + 14, 560)]),
        "crossed":   ([L, (-sh_x - 18, 350), (-20, 400), (sh_x - 26, 370)], [R, (sh_x + 18, 350), (20, 412), (-sh_x + 34, 384)]),
        "point":     ([L, (-sh_x - 26, 360), (-sh_x - 22, 470), (-sh_x - 14, 560)], [R, (sh_x + 90, 250), (sh_x + 190, 214), (sh_x + 250, 196)]),
        "shrug":     ([L, (-sh_x - 60, 330), (-sh_x - 130, 300), (-sh_x - 150, 236)], [R, (sh_x + 60, 330), (sh_x + 130, 300), (sh_x + 150, 236)]),
        "phone":     ([L, (-sh_x - 26, 360), (-sh_x - 22, 470), (-sh_x - 14, 560)], [R, (sh_x + 40, 340), (sh_x + 16, 250), (70, 110)]),
        "hands_up":  ([L, (-sh_x - 50, 190), (-sh_x - 60, 110), (-sh_x - 40, 30)], [R, (sh_x + 50, 190), (sh_x + 60, 110), (sh_x + 40, 30)]),
        "wave":      ([L, (-sh_x - 26, 360), (-sh_x - 22, 470), (-sh_x - 14, 560)], [R, (sh_x + 70, 210), (sh_x + 96, 120), (sh_x + 90, 40)]),
        "clipboard": ([L, (-sh_x - 70, 340), (-sh_x - 92, 410), (-w - 30, 470)], [R, (sh_x + 36, 350), (sh_x + 50, 440), (sh_x - 10, 470)]),
        "pockets":   ([L, (-sh_x - 22, 360), (-sh_x - 30, 470), (-w - 8, 540)], [R, (sh_x + 22, 360), (sh_x + 30, 470), (w + 8, 540)]),
    }
    return P.get(pose, P["stand"])


def arms(ctx, spec, b, pose, front: bool):
    """front=False draws arms that sit behind the torso (crossed: none)."""
    o = spec.get("outfit", "casual")
    skin = hx(spec["skin"])
    top = hx(spec.get("top", "#3d6fa8"))
    left, right = arm_paths(pose, b)
    sleeve_col = {"coat": hx("#f5f7f9"), "suit": top, "hoodie": top}.get(o, top)
    full_sleeve = o in ("coat", "suit", "hoodie")
    for arm in (left, right):
        if full_sleeve:
            limb(ctx, arm, b["arm"] + 10, sleeve_col)
            if pose != "pockets":
                hand(ctx, arm, b["arm"] * 0.6, skin)
        else:
            under = "undershirt" in spec.get("extras", [])
            limb(ctx, arm, b["arm"] + (6 if under else 0), hx(spec.get("undershirt", "#5f9be0")) if under else skin)
            if under:                                        # fitted long sleeve: cel shadow + wrist cuff
                limb(ctx, arm[1:], b["arm"] * 0.35, sh(hx(spec.get("undershirt", "#5f9be0")), 0.8), outline=hx("#000", 0))
            if o not in ("date_dress",):
                (x0, y0), (x1, y1) = arm[0], arm[1]
                limb(ctx, [(x0, y0), (x0 + (x1 - x0) * 0.75, y0 + (y1 - y0) * 0.75)], b["arm"] + 10, sleeve_col)
            if pose != "pockets":
                hand(ctx, arm, b["arm"] * 0.6, skin)
    if "watch" in spec.get("extras", []) and pose != "pockets":
        x, y = left[-1]
        ctx.rectangle(x - 16, y - 34, 32, 14); paint(ctx, hx("#2b2b2b"), INK, 2)
    if pose == "phone":
        x, y = right[-1]
        ctx.save(); ctx.translate(x - 6, y - 6); ctx.rotate(-0.35)
        ctx.rectangle(-14, -40, 28, 64); paint(ctx, hx("#1d1d22"), INK, 3)
        ctx.restore()
    if pose == "point":
        x, y = right[-1]
        ctx.new_path(); ctx.move_to(x, y); ctx.line_to(x + 30, y - 6); stroke(ctx, INK, b["arm"] * 0.3 + 6)
        ctx.new_path(); ctx.move_to(x, y); ctx.line_to(x + 30, y - 6); stroke(ctx, skin, b["arm"] * 0.3)


def clipboard(ctx):
    ctx.save(); ctx.translate(160, 420); ctx.rotate(-0.16)
    ctx.rectangle(-14, -110, 124, 168); paint(ctx, hx("#a9783f"), INK, 4)
    ctx.rectangle(-2, -96, 100, 142); paint(ctx, hx("#ffffff"))
    for i in range(6):
        ctx.rectangle(10, -74 + i * 19, 72 - (i % 3) * 12, 5); paint(ctx, hx("#9fb6cc"))
    ctx.rectangle(26, -120, 46, 20); paint(ctx, hx("#c7ccd1"), INK, 3)
    ctx.restore()


def vest(ctx, spec, b):
    """Open fleece vest over the scrubs: two front panels, stand collar, zips, pockets, embroidered name."""
    c = hx(spec.get("vest_color", "#1c1c1f"))
    for s in (-1, 1):
        pts = [(s * 30, 206), (s * (b["neck"] + 22), 196), (s * (b["sh"] + 2), 232), (s * (b["chest"] + 8), 300),
               (s * (b["waist"] + 18), 440), (s * (b["hip"] + 8), b["hem"] + 30), (s * 30, b["hem"] + 36), (s * 26, 330)]
        smooth(ctx, pts, t=0.45)
        paint(ctx, lin(-160, 0, 160, 0, [(0, sh(c, 1.35)), (0.5, c), (1, sh(c, 0.8))]), INK, 4)
        ctx.save(); smooth(ctx, pts, t=0.45); ctx.clip()   # fleece sheen + far-side shadow
        smooth(ctx, [(s * (b["chest"] - 30), 200), (s * (b["sh"] + 40), 200), (s * (b["hip"] + 40), b["hem"] + 40),
                     (s * (b["hip"] - 30), b["hem"] + 40)], t=0.4)
        paint(ctx, hx("#000000", 0.28 if s > 0 else 0.1))
        ctx.restore()
        # zip tape and teeth along the open edge
        ctx.new_path(); ctx.move_to(s * 28, 214); ctx.curve_to(s * 27, 330, s * 29, 450, s * 31, b["hem"] + 32)
        stroke(ctx, hx("#3a3a40"), 5)
        ctx.new_path()
        for k in range(26):
            yy = 220 + k * (b["hem"] + 10 - 220) / 26
            ctx.move_to(s * 26, yy); ctx.line_to(s * 31, yy)
        stroke(ctx, hx("#8a8f96"), 1.2)
        # slit pocket
        ctx.new_path(); ctx.move_to(s * (b["waist"] - 6), 470); ctx.line_to(s * (b["hip"] - 22), 530)
        stroke(ctx, sh(c, 1.9), 2.4)
    # stand collar behind the neck
    smooth(ctx, [(-b["neck"] - 22, 196), (-b["neck"] - 14, 168), (0, 160), (b["neck"] + 14, 168), (b["neck"] + 22, 196), (0, 186)], t=0.6)
    paint(ctx, sh(c, 1.15), INK, 3)



def embroidery(ctx, spec):
    """Embroidered name on the vest's chest (screen-right panel), beside the zip."""
    name = spec.get("embroidery")
    if name:
        ctx.select_font_face("DejaVu Serif", cairo.FONT_SLANT_ITALIC, cairo.FONT_WEIGHT_BOLD)
        for k, line in enumerate(str(name).split("\n")[:2]):
            ctx.set_font_size(9.5 if k == 0 else 8.5)
            ctx.move_to(35, 282 + k * 12); ctx.set_source_rgba(0.93, 0.93, 0.95, 0.95); ctx.show_text(line)


def badge_reel(ctx, spec):
    """Retractable badge reel clipped at the neckline: ID card with an RN tag, plus pens."""
    for (x0, y0, x1, y1, col) in ((-50, 262, -96, 352, "#f2d230"), (-48, 266, -86, 366, "#f08a24"), (-46, 270, -74, 372, "#f4f4f0")):
        ctx.new_path(); ctx.move_to(x0, y0); ctx.line_to(x1, y1); stroke(ctx, INK, 11)
        ctx.new_path(); ctx.move_to(x0, y0); ctx.line_to(x1, y1); stroke(ctx, hx(col), 8)
        ctx.new_path(); ctx.move_to(x1, y1); ctx.line_to(x1 + (x1 - x0) * 0.08, y1 + (y1 - y0) * 0.08); stroke(ctx, hx("#3fa06a" if col == "#f4f4f0" else "#2a2a2a"), 6)
    ctx.arc(-40, 246, 13, 0, 6.3); paint(ctx, hx("#f7f7f7"), INK, 2.5)
    ctx.arc(-40, 246, 6, 0, 6.3); paint(ctx, hx("#e0473c"))
    ctx.new_path(); ctx.move_to(-40, 258); ctx.line_to(-44, 296); stroke(ctx, hx("#9aa3ab"), 2)
    ctx.save(); ctx.translate(-46, 340); ctx.rotate(-0.06)
    ctx.rectangle(-26, -44, 52, 86); paint(ctx, hx("#fdfdfd"), hx("#6b7680"), 2.5)
    ctx.rectangle(-18, -36, 22, 26); paint(ctx, hx("#c77a5a"))
    for yy in (-4, 6):
        ctx.rectangle(-18, yy, 34, 4); paint(ctx, hx("#9aa3ab"))
    ctx.rectangle(-26, 18, 52, 24); paint(ctx, hx("#e2187b"))
    ctx.select_font_face("DejaVu Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD); ctx.set_font_size(17)
    ctx.move_to(-13, 37); ctx.set_source_rgba(1, 1, 1, 1); ctx.show_text("RN")
    ctx.restore()


def accessories(ctx, spec, b):
    """Things worn on the clothes, under any vest."""
    ex = spec.get("extras", [])
    if "cross_necklace" in ex:
        ctx.new_path(); ctx.move_to(-28, 214); ctx.curve_to(-18, 254, 18, 254, 28, 214); stroke(ctx, hx("#e0b44a"), 2)
        ctx.rectangle(-2, 250, 4, 18); paint(ctx, hx("#e0b44a"))
        ctx.rectangle(-7, 255, 14, 4); paint(ctx, hx("#e0b44a"))
    if "necklace" in ex:
        ctx.new_path(); ctx.move_to(-30, 214); ctx.curve_to(-20, 250, 20, 250, 30, 214); stroke(ctx, hx("#e8b83a"), 3)
        ctx.arc(0, 248, 6, 0, 6.3); paint(ctx, hx("#e8b83a"))
    if "steth" in ex and "vest" not in ex:
        stethoscope(ctx)
    if "badge" in ex and "badge_reel" not in ex:
        id_badge(ctx, spec)


def stethoscope(ctx):
    """Stethoscope around the neck, chest piece hanging on the right."""
    ctx.new_path()
    ctx.move_to(-48, 206); ctx.curve_to(-74, 320, -20, 350, 12, 348)
    ctx.move_to(48, 206); ctx.curve_to(76, 280, 44, 320, 34, 378)
    stroke(ctx, hx("#1d2733"), 9)
    ctx.arc(34, 392, 17, 0, 6.3); paint(ctx, hx("#d3dae0"), hx("#4a5560"), 4)
    ctx.arc(34, 392, 8, 0, 6.3); paint(ctx, hx("#9aa4ad"))


def id_badge(ctx, spec):
    """Plain ID badge on a lanyard."""
    ctx.new_path(); ctx.move_to(-40, 210); ctx.line_to(-54, 300); stroke(ctx, hx(spec.get("lanyard", "#2b6cb0")), 4)
    ctx.rectangle(-82, 298, 54, 72); paint(ctx, hx("#ffffff"), hx("#6b7680"), 3)
    ctx.rectangle(-76, 306, 22, 26); paint(ctx, hx("#8fb3d9"))
    for yy in (340, 352):
        ctx.rectangle(-76, yy, 42, 5); paint(ctx, hx("#9aa3ab"))


# ------------------------------------------------------------------ public
def _draw(ctx, spec, pose, expr, mouth, blink, look):
    b = BODY[spec.get("build", "slim")]
    o = spec.get("outfit", "casual")
    # shadow
    ellipse(ctx, 0, 1000, 175, 24)
    paint(ctx, hx("#000000", 0.22))
    hair_back(ctx, spec, b)
    if pose == "crossed":
        pass
    # legs
    if o in ("dress", "date_dress", "gown"):
        bare_legs(ctx, b, hx(spec["skin"]))
    else:
        legs(ctx, b, hx(spec.get("bottom", "#2b3a55")))
        if o == "scrubs" and b["female"]:
            ctx.new_path(); ctx.move_to(-b["hip"] + 8, 650); ctx.line_to(-b["hip"] + 50, 652); ctx.line_to(-b["hip"] + 48, 722)
            stroke(ctx, sh(hx(spec.get("bottom", "#2b3a55")), 0.7), 2.4)
    shoes(ctx, b, "heels" if o in ("date_dress", "dress") else ("socks" if o == "gown" else spec.get("shoe_kind", "sneakers")), hx(spec.get("shoes", "#333a44")))
    torso(ctx, spec, b)
    accessories(ctx, spec, b)
    ex = spec.get("extras", [])
    if "vest" in ex:
        vest(ctx, spec, b)
        if "steth" in ex:
            stethoscope(ctx)
        embroidery(ctx, spec)
    if "badge_reel" in ex:
        badge_reel(ctx, spec)
    if spec.get("hair") == "braids_side":
        side_braids(ctx, spec, front=True)
    arms(ctx, spec, b, pose, True)
    if pose == "clipboard":
        clipboard(ctx)
        hand(ctx, arm_paths(pose, b)[1], b["arm"] * 0.6, hx(spec["skin"]))
    ctx.save(); ctx.translate(0, 100)
    head(ctx, spec, expr, mouth, blink, look)
    ctx.restore()


def _key(spec):
    return tuple(sorted((k, tuple(v) if isinstance(v, list) else v) for k, v in spec.items()))


@lru_cache(maxsize=300)
def _render_cached(key, pose, expr, mouth, blink, look, height):
    spec = {k: (list(v) if isinstance(v, tuple) else v) for k, v in key}
    s = height / 1000.0
    w, h = int(UW * s) + 2, int(UH * s) + 2
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    ctx = cairo.Context(surf)
    ctx.scale(s, s)
    ctx.translate(OX, OY)
    _draw(ctx, spec, pose, expr, mouth, blink, look)
    surf.flush()
    a = np.ndarray((h, w, 4), np.uint8, surf.get_data(), strides=(surf.get_stride(), 4, 1)).copy()
    # cairo gives premultiplied BGRA -> straight RGBA
    alpha = a[..., 3:4].astype(np.float32)
    rgb = a[..., [2, 1, 0]].astype(np.float32)
    rgb = np.where(alpha > 0, rgb * 255.0 / np.maximum(alpha, 1), 0)
    out = np.dstack([np.clip(rgb, 0, 255).astype(np.uint8), a[..., 3]])
    out.setflags(write=False)
    return out


def render(spec: dict, pose="stand", expr="neutral", mouth=0, blink=False, look=0.0, height=800, flip=False):
    """RGBA image of the character + anchors (feet, mouth) in image pixels."""
    look = round(max(-1.0, min(1.0, look)) * 2) / 2
    img = _render_cached(_key(spec), pose, expr, int(mouth), bool(blink), (-look if flip else look), int(height))
    s = height / 1000.0
    feet = ((OX) * s, (OY + 1000) * s)
    mouth_xy = ((OX) * s, (OY + 100 + 54) * s)
    if flip:
        img = img[:, ::-1]
        feet = (img.shape[1] - feet[0], feet[1])
        mouth_xy = (img.shape[1] - mouth_xy[0], mouth_xy[1])
    return img, {"feet": feet, "mouth": mouth_xy, "top": (OX * s, (OY - 20) * s)}


MARIE = {
    "name": "Marie Pierre", "build": "curvy", "skin": "#7a4a2e", "hair": "braids", "hair_color": "#1c120f",
    "outfit": "scrubs", "top": "#1f2b4d", "bottom": "#1f2b4d", "shoes": "#2d3b5c", "lips": "#7d2f38",
    "extras": ["steth", "badge", "hoops"],
}


# The face of Make Nursing Click (drawn from the owner's reference photo): ceil-blue scrubs and scrub cap, long-sleeve
# undershirt, black fleece vest with her embroidered name, all hair under the cap (no braids), stethoscope,
# RN badge reel with pens, small cross necklace, white running shoes.
MARSHA = {
    "name": "Nurse Marsha", "build": "curvy", "skin": "#6b4128", "lips": "#6a3631", "eyes": "#4a2a14", "brow": "#1d120c",
    "hair": "bald", "hair_color": "#2e1c12",          # owner choice: all hair tucked under the scrub cap
    "outfit": "scrubs", "top": "#5b8fd6", "bottom": "#5b8fd6", "undershirt": "#5e95dd", "cap_color": "#5a8fd8",
    "vest_color": "#1b1b1e", "shoes": "#f3f4f6", "embroidery": "Marsha G.\nBSN, RN",
    "extras": ["scrub_cap", "undershirt", "vest", "steth", "badge_reel", "cross_necklace"],
}

