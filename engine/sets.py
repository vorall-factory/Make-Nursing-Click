"""Locations drawn entirely in code. The story engine invents new ones as "set" settings:

    {"id": "nurses_station", "name": "5 East nurses' station", "kind": "hospital",
     "wall": "#cfe4e0", "trim": "#86b0a9", "floor": "tile", "time": "night", "light": "fluorescent",
     "window": "city", "sign": "5 EAST", "back": ["double_doors", "clock", "board"],
     "left": ["patient_doors"], "right": ["curtain"], "front": "station_counter"}

kind:   hospital | room | street | beach | car | park
floor:  tile | wood | carpet | concrete | marble
time:   day | night | evening
light:  fluorescent | warm | dim | neon | sunset | candle
back/left/right items and front pieces come from PROPS below.
render(spec) -> RGB numpy array at WORLD size (engine/res.py; laid out in 1920x1080 design units), cached per spec.
"""
from __future__ import annotations

import json
import math
import random
from functools import lru_cache

import cairocffi as cairo
import numpy as np

from . import res
from .puppet import ellipse, hx, lin, paint, poly, sh, smooth, stroke

W, H = 1920, 1080
VP = (960, 470)
BL, BR, BT, BB = 470, 1450, 190, 690     # back wall box
INK = hx("#2b2320")

BACK_PROPS = ["double_doors", "door", "clock", "board", "window", "tv", "shelves", "painting", "lockers",
              "vending", "fridge", "kitchen", "bar_shelves", "bed", "desk", "couch", "elevator", "counter",
              "plants", "coffee_machine", "bookcase", "cross", "family_photos", "ivpole", "monitor_cart",
              "sign_board", "whiteboard", "window_big", "booth", "chairs_row"]
SIDE_PROPS = ["patient_doors", "curtain", "windows", "doors", "art", "lockers_side", "shelves_side", "neon_sign"]
FRONT_PROPS = ["station_counter", "table", "bar_counter", "desk_front", "kitchen_island", "sofa_back", "bed_front", "none"]

PALETTE = {
    "hospital": dict(wall="#d4e8e3", trim="#86b0a9", floor="tile"),
    "room": dict(wall="#efe2cc", trim="#b98f62", floor="wood"),
}


def to_vp(x, y, d):
    return (x + (VP[0] - x) * d, y + (VP[1] - y) * d)


def side_pt(side, d, y):
    """Point on a side wall: d=0 at the screen edge, d=1 at the back wall."""
    ex, bx = (0, BL) if side == "L" else (W, BR)
    x = ex + (bx - ex) * d
    t = (x - VP[0]) / (bx - VP[0])
    return (x, VP[1] + (y - VP[1]) * t)


def side_quad(side, d0, d1, yt, yb):
    return [side_pt(side, d0, yt), side_pt(side, d1, yt), side_pt(side, d1, yb), side_pt(side, d0, yb)]


def text(ctx, s, x, y, size, col=(1, 1, 1, 1), bold=True, center=True):
    ctx.select_font_face("Inter", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    ctx.set_font_size(size)
    e = ctx.text_extents(s)
    ctx.move_to(x - (e[2] / 2 + e[0] if center else 0), y)
    ctx.set_source_rgba(*col)
    ctx.show_text(s)
    ctx.new_path()


# ------------------------------------------------------------------ room shell
FLOORS = {"tile": ("#d5cbb9", "#ece4d4", True), "wood": ("#8a5a36", "#b07a4c", False), "carpet": ("#5a5f7a", "#6f7594", None),
          "concrete": ("#8d8f92", "#a9abae", True), "marble": ("#e7e2da", "#faf7f1", True)}


def shell(ctx, spec, rnd):
    wall = hx(spec.get("wall", "#d4e8e3"))
    trim = hx(spec["trim"]) if spec.get("trim") else sh(wall, 0.72)
    ceil = hx(spec.get("ceiling", "#ece7de"))
    # ceiling
    poly(ctx, [(0, 0), (W, 0), (BR, BT), (BL, BT)])
    paint(ctx, lin(0, 0, 0, BT, [(0, sh(ceil, 0.88)), (1, ceil)]))
    if spec.get("light", "fluorescent") == "fluorescent":
        for d0, d1 in ((0.1, 0.3), (0.45, 0.6), (0.7, 0.8)):
            for xa, xb in ((640, 860), (1060, 1280)):
                poly(ctx, [to_vp(xa, -40, d0), to_vp(xb, -40, d0), to_vp(xb, -40, d1), to_vp(xa, -40, d1)])
                paint(ctx, hx("#fffbea"), hx("#c9c2b4"), 3)
    else:   # pendant lamps
        for x in (760, 1160):
            ctx.new_path(); ctx.move_to(x, 0); ctx.line_to(x, 120); stroke(ctx, hx("#333"), 3)
            poly(ctx, [(x - 40, 150), (x + 40, 150), (x + 20, 112), (x - 20, 112)])
            paint(ctx, hx("#3a3330"), INK, 2)
            ellipse(ctx, x, 152, 34, 8); paint(ctx, hx("#ffe6a8", 0.95))
    # floor
    f0, f1, lines = FLOORS.get(spec.get("floor", "tile"), FLOORS["tile"])
    poly(ctx, [(0, H), (W, H), (BR, BB), (BL, BB)])
    paint(ctx, lin(0, BB, 0, H, [(0, hx(f0)), (1, hx(f1))]))
    ctx.new_path()
    if lines is True:
        for i in range(-14, 15):
            ctx.move_to(960 + i * 150, H); ctx.line_to(BL + (BR - BL) * (i + 14) / 28, BB)
        for k in range(1, 9):
            y = BB + (H - BB) * (1 - 0.72 ** k) / (1 - 0.72 ** 9)
            ctx.move_to(0, y); ctx.line_to(W, y)
        stroke(ctx, hx("#000", 0.12), 2)
    elif lines is False:           # wood planks
        for i in range(-22, 23):
            ctx.move_to(960 + i * 95, H); ctx.line_to(BL + (BR - BL) * (i + 22) / 44, BB)
        stroke(ctx, hx("#000", 0.18), 2)
    poly(ctx, [(700, H), (1220, H), (1040, BB), (880, BB)])
    paint(ctx, lin(0, BB, 0, H, [(0, hx("#ffffff", 0.0)), (1, hx("#ffffff", 0.14))]))
    # walls
    poly(ctx, [(0, 0), (BL, BT), (BL, BB), (0, H)])
    paint(ctx, lin(0, 0, BL, 0, [(0, sh(wall, 0.86)), (1, sh(wall, 0.97))]))
    poly(ctx, [(W, 0), (BR, BT), (BR, BB), (W, H)])
    paint(ctx, lin(BR, 0, W, 0, [(0, sh(wall, 0.97)), (1, sh(wall, 0.84))]))
    ctx.rectangle(BL, BT, BR - BL, BB - BT)
    paint(ctx, lin(0, BT, 0, BB, [(0, wall), (1, sh(wall, 0.93))]))
    # wainscot + rail + baseboard (all three walls)
    if spec.get("wainscot", spec.get("kind") == "hospital"):
        band(ctx, 560, BB, trim)
        band(ctx, 548, 560, sh(hx("#f1e6d0"), 1.0))
    band(ctx, BB - 12, BB, sh(trim, 0.7))


def band(ctx, y0, y1, col):
    for side in ("L", "R"):
        poly(ctx, side_quad(side, 0, 1, y0, y1))
        paint(ctx, col)
    ctx.rectangle(BL, y0, BR - BL, y1 - y0)
    paint(ctx, col)


# ------------------------------------------------------------------ back-wall props (x = centre on back wall)
def window(ctx, x, w, h, y, time, view="city", rnd=None):
    rnd = rnd or random.Random(1)
    sky = {"night": ("#121c44", "#3a3f7a"), "evening": ("#3b2a6b", "#f08a5d"), "day": ("#7fc3ff", "#d6efff")}.get(time, ("#7fc3ff", "#d6efff"))
    ctx.rectangle(x - w / 2, y, w, h)
    paint(ctx, lin(0, y, 0, y + h, [(0, hx(sky[0])), (1, hx(sky[1]))]))
    ctx.save(); ctx.rectangle(x - w / 2, y, w, h); ctx.clip()
    if view in ("city", "street"):
        bx = x - w / 2 - 10
        while bx < x + w / 2:
            bw, bh = rnd.randint(30, 64), rnd.randint(int(h * 0.3), int(h * 0.85))
            ctx.rectangle(bx, y + h - bh, bw, bh); paint(ctx, hx("#0d1430" if time == "night" else "#7d8aa6"))
            for yy in range(int(y + h - bh + 10), int(y + h), 16):
                for xx in range(int(bx + 6), int(bx + bw - 6), 12):
                    if rnd.random() < (0.45 if time == "night" else 0.2):
                        ctx.rectangle(xx, yy, 5, 7); paint(ctx, hx("#ffd77a" if time == "night" else "#c6d8ef", 0.9))
            bx += bw + 4
        if time == "night":
            ctx.arc(x + w * 0.3, y + h * 0.22, 16, 0, 6.3); paint(ctx, hx("#fff4cf"))
    elif view == "trees":
        for i in range(6):
            ellipse(ctx, x - w / 2 + i * w / 5, y + h * 0.75, 50, 60); paint(ctx, hx("#3f8f55" if time == "day" else "#1d3b2a"))
    elif view == "sea":
        ctx.rectangle(x - w / 2, y + h * 0.6, w, h * 0.4); paint(ctx, hx("#2b8fc7" if time != "night" else "#102a4a"))
    ctx.restore()
    ctx.rectangle(x - w / 2, y, w, h); paint(ctx, hx("#000", 0), hx("#efe9dc"), 12)
    ctx.new_path(); ctx.move_to(x, y); ctx.line_to(x, y + h); stroke(ctx, hx("#efe9dc"), 8)


def door(ctx, x, w=150, top=350, col="#c9a27a", glass=True, label=None):
    ctx.rectangle(x - w / 2 - 8, top - 8, w + 16, BB - top + 8); paint(ctx, sh(hx(col), 0.7))
    ctx.rectangle(x - w / 2, top, w, BB - top - 12); paint(ctx, lin(x - w / 2, 0, x + w / 2, 0, [(0, hx(col)), (1, sh(hx(col), 0.88))]), INK, 3)
    if glass:
        ctx.rectangle(x - w / 4, top + 40, w / 2, 80); paint(ctx, hx("#a9cfe6"), INK, 2)
    ctx.arc(x + w / 2 - 22, (top + BB) / 2 + 20, 7, 0, 6.3); paint(ctx, hx("#c7c7c7"), INK, 2)
    if label:
        ctx.rectangle(x - 40, top - 52, 80, 32); paint(ctx, hx("#2f4f6e"))
        text(ctx, label, x, top - 29, 18)


def back_prop(ctx, name, x, spec, rnd, hospital_name):
    time = spec.get("time", "day")
    if name == "double_doors":
        dw, dt = 220, 330
        ctx.rectangle(x - dw / 2 - 10, dt - 10, dw + 20, BB - dt + 10); paint(ctx, hx("#6d8f8a"))
        for i in range(2):
            xx = x - dw / 2 + i * dw / 2
            ctx.rectangle(xx + 3, dt, dw / 2 - 6, BB - dt - 12)
            paint(ctx, lin(xx, 0, xx + dw / 2, 0, [(0, hx("#e7eef0")), (1, hx("#cfdade"))]), hx("#7b8f93"), 3)
            ctx.rectangle(xx + 22, dt + 40, dw / 2 - 50, 90); paint(ctx, hx("#8fb9e0"), hx("#7b8f93"), 3)
            ctx.rectangle(xx + (dw / 2 - 30 if i == 0 else 10), dt + 190, 16, 70); paint(ctx, hx("#b9c4c7"))
        sign = spec.get("sign", "")
        if sign:
            ctx.rectangle(x - 90, dt - 72, 180, 46); paint(ctx, hx("#b3202b"), hx("#7d141c"), 3)
            text(ctx, sign.upper()[:14], x, dt - 40, 26)
    elif name == "door":
        door(ctx, x, label=spec.get("door_label"))
    elif name == "elevator":
        ctx.rectangle(x - 110, 320, 220, BB - 332); paint(ctx, hx("#b8c0c6"), INK, 3)
        ctx.new_path(); ctx.move_to(x, 320); ctx.line_to(x, BB - 12); stroke(ctx, hx("#7c868d"), 4)
        ctx.rectangle(x - 30, 290, 60, 22); paint(ctx, hx("#20262b"))
        text(ctx, "4", x, 308, 18, hx("#ff6a3d"))
    elif name == "clock":
        ctx.arc(x, 285, 40, 0, 6.3); paint(ctx, hx("#ffffff"), hx("#3b3b3b"), 6)
        # OWNER RULE: the wall clock shows the story's real time (spec hour/minute from the scene clock)
        mn = int(spec.get("minute", 6) or 0)
        hr = (spec["hour"] % 12 + mn / 60) if spec.get("hour") is not None else {"night": 11, "evening": 7, "day": 2}.get(time, 9)
        for a, l in ((-math.pi / 2 + 2 * math.pi * hr / 12, 21), (-math.pi / 2 + 2 * math.pi * mn / 60, 31)):
            ctx.new_path(); ctx.move_to(x, 285); ctx.line_to(x + l * math.cos(a), 285 + l * math.sin(a)); stroke(ctx, hx("#222"), 5)
    elif name == "board":
        ctx.rectangle(x - 105, 380, 210, 130); paint(ctx, hx("#c69c6d"), hx("#8a6440"), 6)
        for col in ("#fff6a8", "#ffffff", "#ffc9d6", "#bfe6ff", "#ffffff"):
            px, py = x - 90 + rnd.random() * 140, 390 + rnd.random() * 70
            ctx.save(); ctx.translate(px + 25, py + 22); ctx.rotate(rnd.uniform(-0.15, 0.15))
            ctx.rectangle(-25, -22, 50, 44); paint(ctx, hx(col)); ctx.restore()
            ctx.arc(px + 25, py + 4, 4, 0, 6.3); paint(ctx, hx("#d8312f"))
    elif name == "whiteboard":
        ctx.rectangle(x - 140, 300, 280, 170); paint(ctx, hx("#fbfbfb"), hx("#9aa3ab"), 6)
        text(ctx, "ASSIGNMENTS", x, 334, 20, hx("#2b4a7a"))
        for i in range(5):
            ctx.rectangle(x - 120, 350 + i * 22, 90 + rnd.randint(0, 120), 6); paint(ctx, hx(["#2b4a7a", "#c0392b", "#2f7d4b"][i % 3], 0.8))
    elif name in ("window", "window_big"):
        w = 230 if name == "window" else 420
        window(ctx, x, w, 230, 250, time, spec.get("window", "city"), rnd)
    elif name == "tv":
        ctx.rectangle(x - 120, 300, 240, 140); paint(ctx, hx("#16181c"), INK, 4)
        ctx.rectangle(x - 110, 310, 220, 120); paint(ctx, lin(0, 310, 0, 430, [(0, hx("#3a6fb0")), (1, hx("#1d3557"))]))
    elif name == "shelves" or name == "bookcase":
        ctx.rectangle(x - 110, 330, 220, BB - 342); paint(ctx, hx("#8a5a36"), INK, 3)
        for k in range(4):
            y = 350 + k * 80
            ctx.rectangle(x - 104, y + 60, 208, 8); paint(ctx, hx("#6b4428"))
            bx = x - 100
            while bx < x + 90:
                bw = rnd.randint(10, 22)
                ctx.rectangle(bx, y + 60 - rnd.randint(36, 56), bw, 60); paint(ctx, hx(rnd.choice(["#c0392b", "#2f6fb3", "#e2b13c", "#3f8f55", "#7d5ba6", "#ececec"])))
                bx += bw + 2
    elif name == "painting":
        ctx.rectangle(x - 80, 290, 160, 110); paint(ctx, hx("#f3c96b"), hx("#7a5a24"), 8)
        ellipse(ctx, x - 20, 360, 60, 26); paint(ctx, hx("#3f8f55"))
        ctx.arc(x + 40, 320, 16, 0, 6.3); paint(ctx, hx("#e8743b"))
    elif name == "family_photos":
        for i, (dx, dy) in enumerate(((-90, 300), (0, 280), (80, 320), (-40, 400), (60, 410))):
            ctx.rectangle(x + dx - 30, dy, 60, 74); paint(ctx, hx("#fff"), hx("#5a3b22"), 5)
            ctx.rectangle(x + dx - 24, dy + 6, 48, 62); paint(ctx, hx(["#8fb3d9", "#f2b134", "#9dd3a8", "#e48a8a", "#c9a7e3"][i]))
    elif name == "cross":
        ctx.rectangle(x - 8, 260, 16, 110); paint(ctx, hx("#6b4428"), INK, 2)
        ctx.rectangle(x - 40, 292, 80, 16); paint(ctx, hx("#6b4428"), INK, 2)
    elif name == "lockers":
        for i in range(5):
            xx = x - 150 + i * 60
            ctx.rectangle(xx, 330, 58, BB - 342); paint(ctx, hx("#7d93a8"), INK, 3)
            for k in range(3):
                ctx.rectangle(xx + 14, 350 + k * 12, 30, 4); paint(ctx, hx("#51657a"))
            ctx.rectangle(xx + 44, 470, 6, 30); paint(ctx, hx("#c7ccd1"))
    elif name == "vending":
        ctx.rectangle(x - 80, 310, 160, BB - 322); paint(ctx, hx("#c0392b"), INK, 4)
        ctx.rectangle(x - 66, 330, 96, 230); paint(ctx, hx("#1d2733"))
        for r in range(5):
            for c in range(3):
                ctx.rectangle(x - 60 + c * 30, 340 + r * 44, 22, 30); paint(ctx, hx(rnd.choice(["#f2b134", "#3f8f55", "#2f6fb3", "#e8743b", "#ececec"])))
        ctx.rectangle(x + 40, 400, 26, 50); paint(ctx, hx("#2b2b2b"))
    elif name == "fridge":
        ctx.rectangle(x - 70, 300, 140, BB - 312); paint(ctx, lin(x - 70, 0, x + 70, 0, [(0, hx("#eef1f3")), (1, hx("#c9cfd4"))]), INK, 4)
        ctx.new_path(); ctx.move_to(x - 70, 440); ctx.line_to(x + 70, 440); stroke(ctx, INK, 3)
        ctx.rectangle(x + 46, 340, 8, 70); paint(ctx, hx("#9aa3ab"))
        ctx.rectangle(x + 46, 470, 8, 90); paint(ctx, hx("#9aa3ab"))
    elif name == "kitchen":
        ctx.rectangle(x - 240, 300, 480, 90); paint(ctx, hx("#f0e6d6"), INK, 3)
        for i in range(4):
            ctx.rectangle(x - 236 + i * 120, 304, 112, 82); paint(ctx, hx("#d9c3a3"), INK, 2)
        ctx.rectangle(x - 250, 540, 500, 18); paint(ctx, hx("#3b3b3b"))
        ctx.rectangle(x - 240, 558, 480, BB - 570); paint(ctx, hx("#d9c3a3"), INK, 3)
        ctx.rectangle(x - 60, 500, 120, 40); paint(ctx, hx("#c4c9ce"), INK, 2)
    elif name == "coffee_machine":
        ctx.rectangle(x - 100, 520, 200, 16); paint(ctx, hx("#6b4428"))
        ctx.rectangle(x - 100, 536, 200, BB - 548); paint(ctx, hx("#8a5a36"), INK, 3)
        ctx.rectangle(x - 40, 440, 80, 80); paint(ctx, hx("#2b2b2b"), INK, 3)
        ctx.rectangle(x - 16, 490, 32, 30); paint(ctx, hx("#ffffff"))
        for i in range(3):
            ctx.rectangle(x + 50 + i * 14, 496, 10, 24); paint(ctx, hx(["#c0392b", "#f2b134", "#2f6fb3"][i]))
    elif name == "bar_shelves":
        ctx.rectangle(x - 300, 250, 600, 300); paint(ctx, hx("#2a1f1a"), INK, 3)
        for k in range(3):
            y = 340 + k * 90
            ctx.rectangle(x - 290, y, 580, 8); paint(ctx, hx("#6b4428"))
            for i in range(18):
                bx = x - 280 + i * 32
                c = hx(rnd.choice(["#b7d96b", "#e2b13c", "#a0522d", "#7fc3ff", "#e48a8a", "#f5f5f5"]), 0.9)
                ctx.rectangle(bx, y - 60, 16, 60); paint(ctx, c)
                ctx.rectangle(bx + 5, y - 74, 6, 16); paint(ctx, c)
        ctx.rectangle(x - 300, 250, 600, 300); paint(ctx, lin(0, 250, 0, 550, [(0, hx("#ff4fa0", 0.0)), (1, hx("#ff4fa0", 0.12))]))
    elif name == "bed":
        ctx.rectangle(x - 170, 470, 20, 150); paint(ctx, hx("#9aa3ab"), INK, 2)
        ctx.rectangle(x - 160, 520, 330, 70); paint(ctx, hx("#ffffff"), INK, 3)
        ctx.rectangle(x - 150, 540, 300, 60); paint(ctx, hx("#8fb3d9"), INK, 3)
        ellipse(ctx, x - 110, 516, 50, 20); paint(ctx, hx("#ffffff"), INK, 3)
        ctx.rectangle(x - 160, 600, 330, 18); paint(ctx, hx("#7c868d"), INK, 2)
        for dx in (-150, 150):
            ctx.rectangle(x + dx, 618, 10, 50); paint(ctx, hx("#5b636a"))
    elif name == "ivpole":
        ctx.new_path(); ctx.move_to(x, 360); ctx.line_to(x, BB - 10); stroke(ctx, hx("#9aa3ab"), 6)
        ctx.rectangle(x - 22, 360, 44, 64); paint(ctx, hx("#dff3ff", 0.8), hx("#7fb6d6"), 2)
        ctx.new_path(); ctx.move_to(x - 30, BB - 10); ctx.line_to(x + 30, BB - 10); stroke(ctx, hx("#7c868d"), 6)
    elif name == "monitor_cart":
        ctx.rectangle(x - 60, 420, 120, 90); paint(ctx, hx("#2a2f36"), INK, 3)
        ctx.rectangle(x - 50, 430, 100, 70); paint(ctx, hx("#0c2219"))
        ctx.new_path(); ctx.move_to(x - 44, 470)
        for k, dy in enumerate((0, 0, -22, 26, -4, 0, -18, 20, 0, 0)):
            ctx.line_to(x - 44 + k * 10, 470 + dy)
        stroke(ctx, hx("#46f08b"), 3)
        ctx.rectangle(x - 10, 510, 20, BB - 520); paint(ctx, hx("#7c868d"))
    elif name == "desk":
        ctx.rectangle(x - 160, 560, 320, 16); paint(ctx, hx("#6b4428"), INK, 2)
        ctx.rectangle(x - 150, 576, 300, BB - 588); paint(ctx, hx("#8a5a36"), INK, 3)
        ctx.rectangle(x - 60, 470, 120, 80); paint(ctx, hx("#2a2f36"), INK, 3)
        ctx.rectangle(x - 52, 478, 104, 64); paint(ctx, hx("#3a6fb0"))
    elif name == "couch":
        smooth(ctx, [(x - 220, 520), (x + 220, 520), (x + 230, 640), (x - 230, 640)], t=0.4)
        paint(ctx, hx(spec.get("couch", "#7d5ba6")), INK, 4)
        ctx.rectangle(x - 200, 580, 400, 50); paint(ctx, sh(hx(spec.get("couch", "#7d5ba6")), 1.15), INK, 3)
        for dx in (-120, 120):
            ellipse(ctx, x + dx, 560, 50, 30); paint(ctx, hx("#f2b134" if dx < 0 else "#ffffff"), INK, 3)
    elif name == "counter":
        ctx.rectangle(x - 260, 560, 520, 16); paint(ctx, hx("#f3efe6"), INK, 2)
        ctx.rectangle(x - 250, 576, 500, BB - 588); paint(ctx, hx("#4f6f8f"), INK, 3)
    elif name == "booth":
        ctx.rectangle(x - 200, 500, 400, 140); paint(ctx, hx("#8c2f39"), INK, 4)
        ctx.rectangle(x - 180, 560, 360, 20); paint(ctx, hx("#6b4428"))
        ellipse(ctx, x, 556, 30, 10); paint(ctx, hx("#ffe6a8", 0.8))
    elif name == "chairs_row":
        for i in range(4):
            xx = x - 180 + i * 120
            ctx.rectangle(xx - 40, 520, 80, 60); paint(ctx, hx("#2f6fb3"), INK, 3)
            ctx.rectangle(xx - 40, 580, 80, 14); paint(ctx, hx("#24578c"), INK, 2)
            ctx.rectangle(xx - 4, 594, 8, 60); paint(ctx, hx("#7c868d"))
    elif name == "plants":
        for dx in (-60, 60):
            ctx.rectangle(x + dx - 28, 600, 56, 60); paint(ctx, hx("#c98a5a"), INK, 3)
            for i in range(8):
                a = -math.pi / 2 + rnd.uniform(-1.1, 1.1); l = rnd.uniform(60, 120)
                x0, y0 = x + dx, 602
                x1, y1 = x0 + l * math.cos(a), y0 + l * math.sin(a)
                smooth(ctx, [(x0, y0), ((x0 + x1) / 2 - 14, (y0 + y1) / 2), (x1, y1), ((x0 + x1) / 2 + 14, (y0 + y1) / 2)])
                paint(ctx, hx("#3f9b5f" if i % 2 else "#2f7e4b"))
    elif name == "sign_board":
        half = max(150, len(hospital_name[:34]) * 9.5 + 24)      # as wide as the name, above the door sign and windows
        ctx.rectangle(x - half, 176, 2 * half, 52); paint(ctx, hx("#1f2b4d"), INK, 3)
        text(ctx, hospital_name.upper()[:34], x, 211, 24)


def side_prop(ctx, name, side, spec, rnd):
    if name in ("patient_doors", "doors"):
        for d0, num in ((0.28, rnd.randint(200, 230)), (0.7, rnd.randint(231, 260))):
            q = side_quad(side, d0, d0 + 0.17, 300, BB - 10)
            poly(ctx, q); paint(ctx, lin(q[0][0], 0, q[1][0], 0, [(0, hx("#c9a27a")), (1, hx("#b58b62"))]), hx("#6e5236"), 4)
            poly(ctx, side_quad(side, d0 + 0.04, d0 + 0.13, 360, 450)); paint(ctx, hx("#a9cfe6"), hx("#6e5236"), 3)
            if name == "patient_doors":
                poly(ctx, side_quad(side, d0 + 0.18, d0 + 0.24, 330, 370)); paint(ctx, hx("#2f4f6e"))
    elif name == "curtain":
        q = side_quad(side, 0.45, 0.85, 250, 640)
        poly(ctx, q); paint(ctx, lin(q[0][0], 0, q[1][0], 0, [(0, hx("#7fa7d6")), (1, hx("#a9c6ea"))]))
        for i in range(1, 9):
            a = side_quad(side, 0.45 + 0.4 * i / 9, 0.45 + 0.4 * i / 9, 250, 640)
            ctx.new_path(); ctx.move_to(*a[0]); ctx.line_to(*a[3]); stroke(ctx, hx("#5f88b8", 0.6), 3)
    elif name == "windows":
        for d0 in (0.15, 0.55):
            q = side_quad(side, d0, d0 + 0.25, 260, 500)
            poly(ctx, q); paint(ctx, hx({"night": "#18234f", "evening": "#e98a5d"}.get(spec.get("time"), "#9fd1ff")), hx("#efe9dc"), 10)
    elif name == "art":
        q = side_quad(side, 0.35, 0.6, 300, 450)
        poly(ctx, q); paint(ctx, hx("#e8743b"), hx("#2b2320"), 8)
    elif name == "lockers_side":
        for i in range(5):
            d = 0.2 + i * 0.12
            q = side_quad(side, d, d + 0.11, 320, BB - 12)
            poly(ctx, q); paint(ctx, hx("#7d93a8"), INK, 3)
    elif name == "shelves_side":
        q = side_quad(side, 0.3, 0.7, 300, BB - 12)
        poly(ctx, q); paint(ctx, hx("#8a5a36"), INK, 3)
        for k in range(4):
            a = side_quad(side, 0.3, 0.7, 360 + k * 80, 368 + k * 80)
            poly(ctx, a); paint(ctx, hx("#5b3a22"))
    elif name == "neon_sign":
        p = side_pt(side, 0.5, 320)
        ctx.new_path(); ctx.arc(p[0], p[1], 46, 0, 6.3)
        stroke(ctx, hx("#ff4fa0"), 8)
        ctx.new_path(); ctx.arc(p[0], p[1], 46, 0, 6.3); stroke(ctx, hx("#ff4fa0", 0.25), 22)


def front_prop(ctx, name, spec, rnd):
    if name == "station_counter":
        poly(ctx, [(1360, 830), (W + 20, 760), (W + 20, H + 10), (1360, H + 10)])
        paint(ctx, lin(1360, 0, W, 0, [(0, hx("#4f6f8f")), (1, hx("#34506d"))]))
        ctx.new_path()
        for i in range(1, 5):
            x = 1360 + i * 120
            ctx.move_to(x, 830 - i * 120 * 70 / 560); ctx.line_to(x, H)
        stroke(ctx, hx("#26405a"), 4)
        poly(ctx, [(1380, 760), (W + 20, 700), (W + 20, 760), (1360, 830)])
        paint(ctx, lin(0, 700, 0, 830, [(0, hx("#f3efe6")), (1, hx("#d9d2c4"))]), hx("#a69e8e"), 3)
        poly(ctx, [(1560, 560), (1780, 545), (1780, 700), (1560, 712)]); paint(ctx, hx("#2a2f36"), hx("#15181c"), 4)
        poly(ctx, [(1572, 572), (1768, 558), (1768, 688), (1572, 700)]); paint(ctx, lin(0, 560, 0, 700, [(0, hx("#163b2c")), (1, hx("#0c2219"))]))
        ctx.new_path(); poly(ctx, [(1580, 640), (1620, 638), (1635, 600), (1648, 670), (1660, 636), (1700, 634), (1712, 605), (1724, 662), (1738, 630), (1762, 628)], close=False)
        stroke(ctx, hx("#46f08b"), 4)
        poly(ctx, [(1660, 712), (1690, 710), (1700, 745), (1650, 748)]); paint(ctx, hx("#3a4048"))
        for i, col in enumerate(("#f0c75e", "#7cc6e8", "#f28c8c")):
            y = 752 - i * 10
            poly(ctx, [(1430, y), (1530, y - 8), (1540, y + 4), (1440, y + 12)]); paint(ctx, hx(col), hx("#8a7f6a"), 2)
        ctx.rectangle(1830, 690, 44, 52); paint(ctx, hx("#b3202b"), hx("#6d1218"), 3)
    elif name in ("table", "bar_counter", "desk_front", "kitchen_island"):
        top = {"table": "#f5efe6", "bar_counter": "#3a2a20", "desk_front": "#8a5a36", "kitchen_island": "#e9e2d2"}[name]
        body = {"table": "#f5efe6", "bar_counter": "#5a3b22", "desk_front": "#6b4428", "kitchen_island": "#9aa7b4"}[name]
        y = 860
        poly(ctx, [(330, y), (1590, y), (1640, y + 40), (280, y + 40)]); paint(ctx, hx(top), INK, 4)
        if name == "table":
            ctx.rectangle(280, y + 40, 1360, 30); paint(ctx, hx("#d9cfc0"), INK, 3)
            for x in (620, 1300):
                ellipse(ctx, x, y + 14, 70, 14); paint(ctx, hx("#ffffff"), INK, 2)
                ellipse(ctx, x, y + 12, 40, 8); paint(ctx, hx("#e8743b"))
            ctx.rectangle(940, y - 60, 40, 62); paint(ctx, hx("#f5f5f5", 0.7), INK, 2)
            ellipse(ctx, 960, y - 70, 6, 12); paint(ctx, hx("#ffcf5a"))
        else:
            ctx.rectangle(280, y + 40, 1360, H - y); paint(ctx, hx(body), INK, 4)
    elif name == "sofa_back":
        smooth(ctx, [(240, 880), (1680, 880), (1700, H + 20), (220, H + 20)], t=0.4)
        paint(ctx, hx(spec.get("couch", "#7d5ba6")), INK, 5)
    elif name == "bed_front":
        poly(ctx, [(1300, 820), (W + 20, 780), (W + 20, H + 10), (1260, H + 10)]); paint(ctx, hx("#ffffff"), INK, 4)
        poly(ctx, [(1320, 860), (W + 20, 830), (W + 20, H + 10), (1290, H + 10)]); paint(ctx, hx("#8fb3d9"), INK, 3)


# ------------------------------------------------------------------ exteriors
def sky(ctx, time, y1=700):
    top, bot = {"night": ("#0b1233", "#2b3270"), "evening": ("#43307a", "#f6956b"), "sunset": ("#5a3a8a", "#ffb067")}.get(time, ("#5fb0ff", "#cfeaff"))
    ctx.rectangle(0, 0, W, y1); paint(ctx, lin(0, 0, 0, y1, [(0, hx(top)), (1, hx(bot))]))
    rnd = random.Random(5)
    if time == "night":
        for _ in range(120):
            ctx.arc(rnd.uniform(0, W), rnd.uniform(0, y1 * 0.6), rnd.uniform(0.8, 2.2), 0, 6.3); paint(ctx, hx("#ffffff", rnd.uniform(0.4, 1)))
        ctx.arc(1560, 150, 46, 0, 6.3); paint(ctx, hx("#fff4cf"))
    else:
        ctx.arc(1560, 160, 60, 0, 6.3); paint(ctx, hx("#fff3b0" if time == "day" else "#ffd27a"))
        for cx, cy in ((400, 150), (900, 110), (1250, 220)):
            for dx, r in ((-50, 40), (0, 56), (50, 42)):
                ctx.arc(cx + dx, cy, r, 0, 6.3); paint(ctx, hx("#ffffff", 0.9 if time == "day" else 0.5))


def building(ctx, x, w, h, ground, col, time, rnd, gingerbread=False):
    ctx.rectangle(x, ground - h, w, h); paint(ctx, lin(x, 0, x + w, 0, [(0, hx(col)), (1, sh(hx(col), 0.85))]), INK, 3)
    rows, cols = max(1, int((h - 60) / 90)), max(1, int(w / 80))
    for r in range(rows):
        for c in range(cols):
            wx, wy = x + 20 + c * (w - 30) / cols, ground - h + 30 + r * 90
            lit = time == "night" and rnd.random() < 0.6
            ctx.rectangle(wx, wy, (w - 30) / cols - 20, 56)
            paint(ctx, hx("#ffd77a" if lit else ("#1d2440" if time == "night" else "#a9d3f0")), INK, 2)
            if gingerbread:
                ctx.rectangle(wx - 6, wy - 8, (w - 30) / cols - 8, 8); paint(ctx, hx("#ffffff"), INK, 1)
    if gingerbread:   # balcony railing + pointed roof
        ctx.rectangle(x - 10, ground - h + 20, w + 20, 10); paint(ctx, hx("#ffffff"), INK, 2)
        poly(ctx, [(x - 20, ground - h), (x + w / 2, ground - h - 70), (x + w + 20, ground - h)]); paint(ctx, hx("#b5452f"), INK, 3)
        for k in range(int(w / 24)):
            ctx.new_path(); ctx.move_to(x + k * 24, ground - h + 30); ctx.line_to(x + k * 24, ground - h + 70); stroke(ctx, hx("#ffffff"), 3)


def palm(ctx, x, ground, h=420):
    ctx.new_path(); ctx.move_to(x, ground); ctx.curve_to(x + 20, ground - h * 0.4, x - 10, ground - h * 0.7, x + 30, ground - h)
    stroke(ctx, INK, 30); ctx.new_path(); ctx.move_to(x, ground); ctx.curve_to(x + 20, ground - h * 0.4, x - 10, ground - h * 0.7, x + 30, ground - h)
    stroke(ctx, hx("#8a6440"), 22)
    tx, ty = x + 30, ground - h
    for a in range(8):
        ang = -math.pi + a * math.pi / 7 + 0.1
        ex, ey = tx + 170 * math.cos(ang), ty + 120 * math.sin(ang) + 60
        smooth(ctx, [(tx, ty), ((tx + ex) / 2, (ty + ey) / 2 - 40), (ex, ey), ((tx + ex) / 2, (ty + ey) / 2 - 10)], t=0.8)
        paint(ctx, hx("#3f9b5f" if a % 2 else "#2f7e4b"), INK, 2)


def car_side(ctx, x, ground, col):
    smooth(ctx, [(x - 200, ground - 30), (x - 190, ground - 90), (x - 90, ground - 100), (x - 40, ground - 160), (x + 100, ground - 160),
                 (x + 150, ground - 100), (x + 210, ground - 90), (x + 215, ground - 30)], t=0.6)
    paint(ctx, hx(col), INK, 4)
    poly(ctx, [(x - 30, ground - 150), (x + 95, ground - 150), (x + 130, ground - 102), (x - 70, ground - 102)]); paint(ctx, hx("#a9d3f0"), INK, 3)
    for wx in (x - 120, x + 130):
        ctx.arc(wx, ground - 26, 34, 0, 6.3); paint(ctx, hx("#1d1d1f"), INK, 3)
        ctx.arc(wx, ground - 26, 14, 0, 6.3); paint(ctx, hx("#b9c0c6"))


def exterior(ctx, spec, rnd, hospital_name):
    kind, time = spec["kind"], spec.get("time", "day")
    if kind == "beach":
        sky(ctx, time, 620)
        ctx.rectangle(0, 520, W, 220); paint(ctx, lin(0, 520, 0, 740, [(0, hx("#1d7fb8" if time != "night" else "#0d2347")), (1, hx("#4fc3e8" if time != "night" else "#1a3d6e"))]))
        ctx.new_path()
        for k in range(6):
            y = 560 + k * 30
            ctx.move_to(0, y)
            for i in range(1, 25):
                ctx.line_to(i * 80, y + (8 if i % 2 else -4))
        stroke(ctx, hx("#ffffff", 0.35), 3)
        smooth(ctx, [(0, 700), (600, 680), (1300, 710), (W, 690), (W, H), (0, H)], t=0.6)
        paint(ctx, lin(0, 690, 0, H, [(0, hx("#f0d9a0")), (1, hx("#e4c27e"))]))
        palm(ctx, 220, 760, 520); palm(ctx, 1700, 740, 460)
        return
    ground = 760
    sky(ctx, time, ground)
    if kind in ("street", "park"):
        if kind == "park":
            for i in range(8):
                ellipse(ctx, i * 260 + 60, ground - 120, 160, 140); paint(ctx, hx("#3f8f55" if time == "day" else "#1d3b2a"), INK, 3)
            ctx.rectangle(0, ground - 40, W, H); paint(ctx, hx("#6fb36a" if time == "day" else "#2a4a2e"))
            ctx.rectangle(0, ground + 90, W, 120); paint(ctx, hx("#d8c7a3"))
            ctx.rectangle(1300, ground + 20, 300, 20); paint(ctx, hx("#8a5a36"), INK, 3)
            ctx.rectangle(1300, ground - 30, 300, 14); paint(ctx, hx("#8a5a36"), INK, 3)
        else:
            cols = ["#9aa7b4", "#b5835a", "#7d8aa6", "#c9b38f", "#8c9ca8"]
            x = -40
            while x < W:
                w = rnd.randint(220, 340)
                h = rnd.randint(380, 640)
                building(ctx, x, w, h, ground, rnd.choice(cols), time, rnd, gingerbread=False)
                x += w + rnd.randint(0, 20)
            ctx.rectangle(0, ground, W, 60); paint(ctx, hx("#bdb8ae"), INK, 2)
            ctx.rectangle(0, ground + 60, W, H); paint(ctx, hx("#4a4d52" if kind == "street" else "#b39b74"))
            if kind == "street":
                for i in range(0, W, 220):
                    ctx.rectangle(i, ground + 180, 120, 14); paint(ctx, hx("#f2e5a0"))
                for x in (300, 1500):
                    ctx.new_path(); ctx.move_to(x, ground); ctx.line_to(x, 320); stroke(ctx, hx("#2b2f36"), 10)
                    ctx.new_path(); ctx.move_to(x, 330); ctx.line_to(x + 70, 320); stroke(ctx, hx("#2b2f36"), 8)
                    if time == "night":
                        ctx.arc(x + 70, 330, 90, 0, 6.3); paint(ctx, hx("#ffd77a", 0.18))
                    ctx.arc(x + 70, 330, 14, 0, 6.3); paint(ctx, hx("#fff1c2"))
                car_side(ctx, 1650, ground + 150, "#c0392b")
            else:
                palm(ctx, 120, ground + 10, 460)


def car_interior(ctx, spec, rnd):
    time = spec.get("time", "night")
    sky(ctx, time, 520)
    ex = dict(spec, kind="street")
    ctx.save(); ctx.rectangle(260, 140, 1400, 420); ctx.clip()
    ctx.translate(0, -180); exterior(ctx, ex, rnd, ""); ctx.restore()
    ctx.rectangle(0, 0, W, H); ctx.rectangle(260, 140, 1400, 420); ctx.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
    ctx.set_source_rgba(*hx("#1e1e24")); ctx.fill(); ctx.set_fill_rule(cairo.FILL_RULE_WINDING)
    poly(ctx, [(0, 600), (W, 600), (W, H), (0, H)]); paint(ctx, hx("#2b2b33"))
    smooth(ctx, [(0, 640), (700, 600), (1220, 600), (W, 640), (W, 720), (0, 720)], t=0.5); paint(ctx, hx("#3a3a44"), INK, 3)
    ctx.new_path(); ctx.arc(560, 700, 120, math.pi, 2 * math.pi); stroke(ctx, hx("#111"), 24)


# ------------------------------------------------------------------ public
def _lighting(ctx, spec):
    light, time = spec.get("light", "fluorescent"), spec.get("time", "day")
    tint = {"warm": (1, 0.8, 0.5, 0.10), "dim": (0.05, 0.05, 0.12, 0.30), "neon": (0.9, 0.2, 0.6, 0.12),
            "sunset": (1, 0.5, 0.2, 0.14), "candle": (1, 0.6, 0.2, 0.18)}.get(light)
    if tint:
        ctx.rectangle(0, 0, W, H); ctx.set_source_rgba(*tint); ctx.fill()
    if time == "night" and spec.get("kind") not in ("street", "beach", "park", "car"):
        ctx.rectangle(0, 0, W, H); ctx.set_source_rgba(0.05, 0.06, 0.15, 0.12); ctx.fill()
    g = cairo.RadialGradient(W / 2, 560, 300, W / 2, 560, 1300)
    g.add_color_stop_rgba(0, 0, 0, 0, 0)
    g.add_color_stop_rgba(1, 0.02, 0.02, 0.06, 0.38)
    ctx.rectangle(0, 0, W, H); ctx.set_source(g); ctx.fill()


def _draw(spec, hospital_name):
    surf = cairo.ImageSurface(cairo.FORMAT_RGB24, res.WORLD_W, res.WORLD_H)   # owner rule: drawn sharp at full size
    ctx = cairo.Context(surf)
    ctx.scale(res.WORLD, res.WORLD)
    rnd = random.Random(spec.get("id", "set"))
    kind = spec.get("kind", "room")
    if kind in ("street", "beach", "park"):
        exterior(ctx, spec, rnd, hospital_name)
    elif kind == "car":
        car_interior(ctx, spec, rnd)
    else:
        base = dict(PALETTE.get(kind, PALETTE["room"]))
        base.update({k: v for k, v in spec.items() if v is not None})
        spec = base
        shell(ctx, spec, rnd)
        backs = spec.get("back", [])
        n = len(backs)
        for i, name in enumerate(backs):
            x = BL + (BR - BL) * (i + 1) / (n + 1)
            back_prop(ctx, name, x, spec, rnd, hospital_name)
        for side in ("L", "R"):
            for name in spec.get("left" if side == "L" else "right", []):
                side_prop(ctx, name, side, spec, rnd)
    _lighting(ctx, spec)
    surf.flush()
    a = np.ndarray((res.WORLD_H, res.WORLD_W, 4), np.uint8, surf.get_data(), strides=(surf.get_stride(), 4, 1))
    return np.ascontiguousarray(a[..., [2, 1, 0]])


def _draw_front(spec):
    """Foreground layer (drawn over the characters), RGBA, or None."""
    name = spec.get("front", "none")
    if name in (None, "none") or spec.get("kind") in ("street", "beach", "park", "car"):
        return None
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, res.WORLD_W, res.WORLD_H)
    ctx = cairo.Context(surf)
    ctx.scale(res.WORLD, res.WORLD)
    front_prop(ctx, name, spec, random.Random(spec.get("id", "set")))
    surf.flush()
    a = np.ndarray((res.WORLD_H, res.WORLD_W, 4), np.uint8, surf.get_data(), strides=(surf.get_stride(), 4, 1)).copy()
    alpha = a[..., 3:4].astype(np.float32)
    rgb = np.where(alpha > 0, a[..., [2, 1, 0]].astype(np.float32) * 255.0 / np.maximum(alpha, 1), 0)
    return np.dstack([np.clip(rgb, 0, 255).astype(np.uint8), a[..., 3]])


@lru_cache(maxsize=64)
def _cached(key, hospital_name):
    spec = json.loads(key)
    return _draw(spec, hospital_name), _draw_front(spec)


def render(spec: dict, hospital_name: str = "") -> tuple[np.ndarray, np.ndarray | None]:
    """(background RGB, foreground RGBA or None)."""
    return _cached(json.dumps(spec, sort_keys=True), hospital_name)


