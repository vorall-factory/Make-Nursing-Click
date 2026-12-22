"""Story moments drawn in code - the picture follows the narration.

OWNER RULE: when the narration (or a line) talks about something happening - a patient in a bed, an IV,
a monitor alarm, a code blue, driving, an ambulance, a phone call, time passing - the screen must SHOW it.
The puppets can only stand and talk, so these full-screen moments fill the gap: each one is drawn here in
code, moves (drips fall, monitors trace, cars drive, rain falls), follows the story's time of day
(night sky and lit windows on a graveyard shift, daylight in the morning) and comes with its own sound.

The writer picks one per line with "moment": "<name>" (see MOMENTS). If it forgets, pick_moment() finds
one from the words of the narration. render(name, t, opts) -> RGB frame at WORLD size (engine/res.py), t = seconds into it.
opts: time (day|evening|night), hour, minute, skin, scrubs, text (for phone_text), seed.
"""
from __future__ import annotations

import json
import math
import random
import re
from functools import lru_cache

import cairocffi as cairo
import cv2
import numpy as np

from . import puppet, res
from .puppet import ellipse, hx, lin, paint, poly, smooth, stroke

W, H = 1920, 1080
INK = hx("#24140f")
SKINS = ["#8d5524", "#c68642", "#e0ac69", "#f1c27d", "#5c3a1e", "#a0662f"]

# name -> (what it shows, words in the narration that call for it, sound effect played with it)
MOMENTS = {
    "patient_bed":   ("a patient lying in a hospital bed with a monitor and IV",
                      r"patient|in (the )?bed|bedside|room \d+|admitted|sedated|asleep in|unconscious|resting|post-?op|vitals",
                      "monitor_beep"),
    "iv_drip":       ("close-up of an IV bag dripping into a patient's arm",
                      r"\bIVs?\b|drip|infusion|line in|fluids|saline|antibiotic|cannula|catheter|blown vein|start(ed)? a line",
                      "drip"),
    "heart_monitor": ("close-up of a heart monitor tracing a heartbeat",
                      r"monitor|heart ?rate|heartbeat|pulse|vitals|blood pressure|oxygen|sats|telemetry|EKG|ECG",
                      "monitor_beep"),
    "monitor_alarm": ("a monitor flashing red and alarming",
                      r"alarm|flatline|crash(ed|ing)|desat|dropping|plummet|arrest|no pulse|v-?fib|going down",
                      "monitor_alarm"),
    "code_blue":     ("a hospital hallway with red flashing lights and a crash cart rushing",
                      r"code blue|rapid response|crash cart|code team|chest compressions|CPR|defib",
                      "code_alarm"),
    "stretcher":     ("a patient on a stretcher being rushed down a hallway",
                      r"stretcher|gurney|rushed (in|down)|wheeled|transport(ed)?|brought in|ER doors|trauma bay",
                      "wheels"),
    "hallway":       ("someone hurrying down a hospital hallway",
                      r"hallway|corridor|rushed|ran down|hurried|raced|walked down|down the hall|rounds",
                      "footsteps"),
    "ambulance":     ("an ambulance with flashing lights pulling up to the hospital",
                      r"ambulance|EMS|paramedic|siren|911|en route|incoming",
                      "siren"),
    "phone_call":    ("a phone ringing with an incoming call",
                      r"phone (rang|buzzed|call)|called|calling|voicemail|answered|hung up|on the phone|ringing",
                      "phone_ring"),
    "clock":         ("a wall clock with the hands racing (time passing)",
                      r"hours? (later|passed|went by)|minutes? (later|passed)|clock|o'clock|end of (the|her) shift|shift (ended|change)|long night|all night",
                      "tick"),
    "charting":      ("a computer screen with patient charts and hands typing",
                      r"chart(ing|ed)?|computer|document(ed|ing)|paperwork|report|incident report|write-?up|email|orders",
                      "typing"),
    "meds":          ("a medication tray with pills, a med cup and a syringe",
                      r"meds?\b|medication|pills?|dose|syringe|injection|insulin|morphine|med pass|pharmacy|narcotic",
                      "pills"),
    "waiting_room":  ("a waiting room with worried family in chairs",
                      r"waiting room|family (waited|was waiting|members)|loved ones|visitors|lobby",
                      "murmur"),
}
NAMES = list(MOMENTS)


# when both match, the more specific / more active picture wins
_BEATS = {"monitor_alarm": ("heart_monitor", "patient_bed", "clock"), "code_blue": ("hallway", "monitor_alarm", "heart_monitor", "patient_bed"),
          "stretcher": ("hallway", "patient_bed"), "iv_drip": ("meds",), "phone_call": ("clock",)}


def pick_moment(text: str) -> str | None:
    """The moment the narration describes, from its words (used when the writer didn't pick one).
    Action beats background, specific beats general (an alarm beats a monitor)."""
    found = {}
    for name, (_, rx, _) in MOMENTS.items():
        m = re.search(rf"\b(?:{rx})", text, re.I)            # from the start of a word: "milliliters" is not "liters"
        if m:
            found[name] = m.start()
    for winner, losers in _BEATS.items():
        if winner in found:
            for l in losers:
                found.pop(l, None)
    return min(found, key=found.get) if found else None


def sound_for(name: str) -> str:
    return MOMENTS.get(name, ("", "", ""))[2]


# ------------------------------------------------------------------ shared drawing helpers
def _sky(ctx, time, y1, hour=None):
    top, bot = {"night": ("#0b1233", "#2b3270"), "evening": ("#43307a", "#f6956b")}.get(time, ("#5fb0ff", "#cfeaff"))
    ctx.rectangle(0, 0, W, y1); paint(ctx, lin(0, 0, 0, y1, [(0, hx(top)), (1, hx(bot))]))
    if time == "night":
        rnd = random.Random(7)
        for _ in range(70):
            ctx.arc(rnd.random() * W, rnd.random() * y1 * 0.7, rnd.random() * 1.8 + 0.6, 0, 6.3); paint(ctx, hx("#ffffff", 0.7))
        ctx.arc(1600, 150, 46, 0, 6.3); paint(ctx, hx("#fff4c8"))
    elif time == "day":
        ctx.arc(1600, 140, 60, 0, 6.3); paint(ctx, hx("#fff3b0"))


def _skyline(ctx, time, ground, seed=3, offset=0.0):
    rnd = random.Random(seed)
    x = -200 - (offset % 1600)
    while x < W + 200:
        w, h = rnd.randint(140, 260), rnd.randint(180, 480)
        col = hx("#1b2240") if time == "night" else (hx("#5b4a6e") if time == "evening" else hx("#8aa2bf"))
        ctx.rectangle(x, ground - h, w, h); paint(ctx, col)
        for yy in range(int(ground - h + 20), int(ground - 20), 38):
            for xx in range(int(x + 14), int(x + w - 20), 34):
                lit = rnd.random() < (0.55 if time == "night" else 0.15)
                ctx.rectangle(xx, yy, 16, 20)
                paint(ctx, hx("#ffd77a" if lit and time != "day" else ("#2a3358" if time == "night" else "#b9d2ea")))
        x += w + rnd.randint(10, 40)


def _wall(ctx, col="#cfe4e0", floor="#d5cbb9", horizon=720):
    ctx.rectangle(0, 0, W, horizon); paint(ctx, hx(col))
    ctx.rectangle(0, horizon - 30, W, 30); paint(ctx, hx("#86b0a9"))
    ctx.rectangle(0, horizon, W, H - horizon); paint(ctx, hx(floor))


def _night_tint(ctx, time):
    if time == "night":
        ctx.rectangle(0, 0, W, H); ctx.set_source_rgba(0.04, 0.05, 0.16, 0.22); ctx.fill()
    elif time == "evening":
        ctx.rectangle(0, 0, W, H); ctx.set_source_rgba(1, 0.55, 0.25, 0.08); ctx.fill()


def _window(ctx, x, y, w, h, time):
    ctx.rectangle(x, y, w, h); paint(ctx, hx("#efe9dc"), INK, 4)
    ctx.save(); ctx.rectangle(x + 10, y + 10, w - 20, h - 20); ctx.clip()
    _sky(ctx, time, y + h)
    _skyline(ctx, time, y + h - 10, seed=x)
    ctx.restore()
    ctx.new_path(); ctx.move_to(x + w / 2, y); ctx.line_to(x + w / 2, y + h); stroke(ctx, hx("#efe9dc"), 8)


def _wall_clock(ctx, x, y, r, hour, minute, spin=0.0):
    ctx.arc(x, y, r, 0, 6.3); paint(ctx, hx("#ffffff"), hx("#3b3b3b"), max(4, r * 0.08))
    for k in range(12):
        a = k * math.pi / 6
        ctx.new_path(); ctx.move_to(x + math.cos(a) * r * 0.82, y + math.sin(a) * r * 0.82)
        ctx.line_to(x + math.cos(a) * r * 0.92, y + math.sin(a) * r * 0.92); stroke(ctx, hx("#333"), max(2, r * 0.04))
    m = (minute + spin * 60) % 60
    h = (hour % 12) + m / 60 + spin
    for ang, ln, wd in ((-math.pi / 2 + 2 * math.pi * h / 12, 0.5, 0.07), (-math.pi / 2 + 2 * math.pi * m / 60, 0.78, 0.045)):
        ctx.new_path(); ctx.move_to(x, y); ctx.line_to(x + ln * r * math.cos(ang), y + ln * r * math.sin(ang))
        stroke(ctx, hx("#1d1d1d"), max(3, r * wd))
    ctx.arc(x, y, r * 0.05, 0, 6.3); paint(ctx, hx("#b3202b"))


def _text(ctx, s, x, y, size, col, bold=True, center=True, maxw=None, edge=False):
    ctx.select_font_face("DejaVu Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    ctx.set_font_size(size)
    xb, yb, tw, th, _, _ = ctx.text_extents(s)
    if maxw and tw > maxw:                                   # shrink to fit (e.g. long names on a phone screen)
        ctx.set_font_size(size * maxw / tw)
        xb, yb, tw, th, _, _ = ctx.text_extents(s)
    if edge:                                                 # an outline, so the words read on any background
        ctx.move_to(x - tw / 2 - xb if center else x, y); ctx.text_path(s)
        light = 0.3 * col[0] + 0.59 * col[1] + 0.11 * col[2] > 0.5
        ctx.set_source_rgba(*((0.06, 0.1, 0.16, 1) if light else (1, 1, 1, 1)))
        ctx.set_line_join(cairo.LINE_JOIN_ROUND); ctx.set_line_width(max(6, size * 0.16)); ctx.stroke()
    ctx.move_to(x - tw / 2 - xb if center else x, y)
    ctx.set_source_rgba(*col); ctx.show_text(s)
    ctx.new_path()                                          # or the next circle drawn gets a stray line from the text


def _ecg(ctx, x0, y0, w, h, t, col, speed=380, flat=False, fast=False, hr=None):
    """A heartbeat trace that scrolls left; the newest point glows. hr: the heart rate said, so slow looks slow."""
    period = 60 / min(180, max(30, hr)) if hr else (0.55 if fast else 0.95)
    ctx.new_path()
    pts = []
    for i in range(0, int(w), 4):
        tt = (t * speed - (w - i)) / speed
        ph = (tt % period) / period
        v = 0.0
        if not flat:
            if 0.10 < ph < 0.16: v = 0.12 * math.sin((ph - 0.10) / 0.06 * math.pi)
            elif 0.22 < ph < 0.25: v = -0.15
            elif 0.25 < ph < 0.29: v = 1.0 - abs(ph - 0.27) * 40
            elif 0.29 < ph < 0.32: v = -0.3
            elif 0.45 < ph < 0.58: v = 0.22 * math.sin((ph - 0.45) / 0.13 * math.pi)
        pts.append((x0 + i, y0 + h / 2 - v * h * 0.45))
    for k, (px, py) in enumerate(pts):
        (ctx.move_to if k == 0 else ctx.line_to)(px, py)
    stroke(ctx, col, 5)
    px, py = pts[-1]
    ctx.arc(px, py, 9, 0, 6.3); paint(ctx, hx("#ffffff", 0.9))


def _monitor(ctx, x, y, w, h, t, alarm=False, vitals=None):
    """OWNER RULE - accuracy: vitals = (heart rate, oxygen, blood pressure) as said in the scene; what was not said is "---"."""
    hr, sat, bp = vitals or ("---",) * 3
    ctx.rectangle(x, y, w, h); paint(ctx, hx("#2b2f36"), INK, 5)
    ctx.rectangle(x + 16, y + 16, w - 32, h - 32); paint(ctx, hx("#06120d"))
    flash = alarm and (t * 2.5) % 1 < 0.5
    if flash:
        ctx.rectangle(x + 16, y + 16, w - 32, h - 32); paint(ctx, hx("#ff2020", 0.35))
    _ecg(ctx, x + 26, y + 30, w * 0.62, h * 0.42, t, hx("#ff5050" if alarm else "#3dff7a"), flat=False, fast=alarm, hr=int(hr) if hr.isdigit() else None)
    sp = h * 0.18
    _text(ctx, hr, x + w * 0.84, y + h * 0.33, sp * 1.4, hx("#ff5050" if alarm else "#3dff7a"))
    _text(ctx, "HR", x + w * 0.84, y + h * 0.12 + 10, sp * 0.5, hx("#9fe8b5"))
    _text(ctx, sat + "%" if sat.isdigit() else sat, x + w * 0.84, y + h * 0.62, sp * 1.1, hx("#5fd0ff"))
    _text(ctx, "SpO2", x + w * 0.84, y + h * 0.45, sp * 0.45, hx("#9fd8ff"))
    _text(ctx, bp, x + w * 0.33, y + h * 0.86, sp * 0.9, hx("#ffd84d"))


def _iv_pole(ctx, x, top, bottom, t, drip=True):
    ctx.new_path(); ctx.move_to(x, top); ctx.line_to(x, bottom); stroke(ctx, hx("#9aa3ab"), 9)
    ctx.new_path(); ctx.move_to(x - 70, top + 10); ctx.line_to(x + 70, top + 10); stroke(ctx, hx("#9aa3ab"), 7)
    smooth(ctx, [(x - 55, top + 30), (x - 10, top + 30), (x - 5, top + 160), (x - 60, top + 160)], t=0.25)
    paint(ctx, hx("#e8f6ff", 0.9), hx("#7aa6c2"), 4)
    ctx.rectangle(x - 52, top + 95, 42, 60); paint(ctx, hx("#bfe4ff", 0.6))
    ctx.rectangle(x - 38, top + 162, 14, 50); paint(ctx, hx("#e8f6ff", 0.8), hx("#7aa6c2"), 3)
    if drip:
        dy = (t * 1.4 % 1) * 34
        ellipse(ctx, x - 31, top + 170 + dy, 4, 6); paint(ctx, hx("#7cc6ff"))
    return (x - 31, top + 212)                  # where the tube starts


def _bed(ctx, x, y, w, skin, blanket="#8fb8d8", t=0.0, eyes_closed=True):
    """A patient lying in a bed (head on the left), chest gently rising."""
    ctx.rectangle(x, y + 120, w, 40); paint(ctx, hx("#c9cfd6"), INK, 4)                 # frame
    for lx in (x + 30, x + w - 50):
        ctx.rectangle(lx, y + 160, 20, 140); paint(ctx, hx("#9aa3ab"), INK, 3)
        ctx.arc(lx + 10, y + 305, 16, 0, 6.3); paint(ctx, hx("#3a3a3a"))
    ctx.rectangle(x - 20, y - 40, 30, 200); paint(ctx, hx("#c9cfd6"), INK, 4)           # headboard
    ctx.rectangle(x + 10, y + 60, w - 10, 70); paint(ctx, hx("#ffffff"), INK, 3)        # mattress
    ellipse(ctx, x + 120, y + 52, 95, 38); paint(ctx, hx("#ffffff"), INK, 3)            # pillow
    breath = math.sin(t * 2.0) * 6
    ellipse(ctx, x + 125, y + 18, 52, 60, 0.0); paint(ctx, hx(skin), INK, 4)            # head
    smooth(ctx, [(x + 78, y + 0), (x + 100, y - 40), (x + 160, y - 38), (x + 176, y + 10), (x + 150, y - 12), (x + 95, y - 8)], t=0.4)
    paint(ctx, hx("#2b1a12"))                                                            # hair
    if eyes_closed:
        for ex in (x + 108, x + 142):
            ctx.new_path(); ctx.arc(ex, y + 14, 9, 0.2, math.pi - 0.2); stroke(ctx, INK, 3)
    else:
        for ex in (x + 108, x + 142):
            ellipse(ctx, ex, y + 14, 5, 6); paint(ctx, INK)
    ctx.new_path(); ctx.arc(x + 125, y + 42, 10, 0.3, math.pi - 0.3); stroke(ctx, INK, 3)
    smooth(ctx, [(x + 175, y + 40 - breath), (x + 420, y + 20 - breath * 1.6), (x + w - 30, y + 45 - breath * 0.4),
                 (x + w - 10, y + 115), (x + 175, y + 115)], t=0.3)
    paint(ctx, hx(blanket), INK, 4)                                                      # blanket over the body
    ctx.new_path(); ctx.move_to(x + 180, y + 62 - breath); ctx.line_to(x + w - 20, y + 70); stroke(ctx, hx("#ffffff", 0.6), 4)
    ellipse(ctx, x + 300, y + 70 - breath, 30, 16); paint(ctx, hx(skin), INK, 3)           # hand on the blanket
    return (x + 300, y + 70 - breath)                                                    # the hand (IV goes here)


# OWNER RULE (Dec 22, 2026): every person on screen is one of the show's own drawn characters (engine/puppet.py):
# a face, two arms, two legs. Never a stick figure, and never arms drawn on top of a body that already has arms.
STREET = ["#7a5c99", "#c0392b", "#2f7d62", "#3b5b8c", "#b0712e"]


@lru_cache(maxsize=96)
def _puppet_surface(key: str, pose: str, expr: str, blink: bool, look: float, px: int, flip: bool, seated: bool):
    img, an = puppet.render(json.loads(key), pose, expr, 0, blink, look, px, flip=flip)
    fx, fy = an["feet"]
    if seated:                                       # sitting, seen from the front: the thighs come toward us, so they look short
        hip, knee = int(fy - 0.45 * px), int(fy - 0.23 * px)
        thighs = cv2.resize(np.ascontiguousarray(img[hip:knee]), (img.shape[1], max(1, int((knee - hip) * 0.4))), interpolation=cv2.INTER_AREA)
        fy -= (knee - hip) - thighs.shape[0]
        img = np.vstack([img[:hip], thighs, img[knee:]])
    h, w = img.shape[:2]
    al = img[..., 3:4].astype(np.uint16)
    bgra = np.dstack([(img[..., 2::-1].astype(np.uint16) * al // 255).astype(np.uint8), img[..., 3]])
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    np.ndarray((h, w, 4), np.uint8, surf.get_data(), strides=(surf.get_stride(), 4, 1))[:] = bgra
    surf.mark_dirty()
    return surf, fx, fy


def _who(ctx, spec, x, ground, height, t=0.0, pose="stand", expr="neutral", look=0.0, flip=False, seated=False, walk=0.0):
    """One of the show's characters, feet at (x, ground), `height` tall. walk: 0 still, 1 walking, 1.6 running."""
    px = int(round(height * res.WORLD))
    surf, fx, fy = _puppet_surface(json.dumps(spec, sort_keys=True), pose, expr, ((t + x * 0.01) % 3.9) < 0.12, look, px, flip, seated)
    ctx.save()
    ellipse(ctx, x, ground, height * 0.17, height * 0.022); paint(ctx, hx("#000000", 0.22))
    ctx.translate(x, ground - abs(math.sin(t * 5 * max(walk, 0.01))) * 12 * walk)
    ctx.rotate(math.sin(t * 5 * walk) * 0.018 * walk)
    ctx.scale(1 / res.WORLD, 1 / res.WORLD)
    ctx.set_source_surface(surf, -fx, -fy); ctx.paint()
    ctx.restore()


def _staff(o, want: str = "", doctor: bool = False, skip: int = 0) -> dict:
    """A staff member's look: the one named in `want`, else someone in this scene, else Marsha (or a doctor)."""
    cast = {k: c for k, c in (o.get("cast") or {}).items() if isinstance(c, dict) and k != "patient"} or {"marsha": puppet.MARSHA}
    for cid, spec in cast.items():
        if any(w in want.lower().split() for w in cid.lower().split("_") if len(w) > 2):
            return spec
    pool = [k for k, c in cast.items() if (c.get("outfit") == "coat") == doctor and c.get("outfit") in ("scrubs", "coat")]
    if not pool:
        return dict(puppet.MARSHA, outfit="coat", extras=["steth"], hair="bun") if doctor else puppet.MARSHA
    here = [c for c in (o.get("here") or []) if c in pool]
    order = here + [c for c in pool if c not in here]
    return cast[order[skip % len(order)]]


def _visitor(seed: int, color: str | None = None, skin: str | None = None) -> dict:
    """A family member or visitor in street clothes."""
    from .clinical import patient_spec
    spec = dict(patient_spec(seed), outfit="casual", top=color or STREET[seed % len(STREET)], bottom="#3d4658", shoes="#4a4a50", extras=[])
    spec.pop("shoe_kind", None)
    return dict(spec, skin=skin) if skin else spec


def _car(ctx, x, ground, col="#c0392b", time="day", wheel_t=0.0, scale=1.0, ambulance=False, t=0.0):
    s = scale
    body = [(x - 230 * s, ground - 40 * s), (x - 230 * s, ground - 110 * s), (x - 120 * s, ground - 120 * s),
            (x - 70 * s, ground - 190 * s), (x + 110 * s, ground - 190 * s), (x + 170 * s, ground - 120 * s),
            (x + 240 * s, ground - 105 * s), (x + 240 * s, ground - 40 * s)]
    if ambulance:
        body = [(x - 260 * s, ground - 40 * s), (x - 260 * s, ground - 230 * s), (x + 120 * s, ground - 230 * s),
                (x + 190 * s, ground - 140 * s), (x + 250 * s, ground - 120 * s), (x + 250 * s, ground - 40 * s)]
    poly(ctx, body); paint(ctx, hx("#ffffff" if ambulance else col), INK, 5)
    if ambulance:
        ctx.rectangle(x - 260 * s, ground - 120 * s, 380 * s, 26 * s); paint(ctx, hx("#d62828"))
        ctx.rectangle(x - 120 * s, ground - 210 * s, 26 * s, 76 * s); paint(ctx, hx("#d62828"))
        ctx.rectangle(x - 145 * s, ground - 185 * s, 76 * s, 26 * s); paint(ctx, hx("#d62828"))
        on = (t * 4) % 1 < 0.5
        ctx.rectangle(x - 240 * s, ground - 252 * s, 70 * s, 22 * s); paint(ctx, hx("#ff2a2a" if on else "#5a1010"))
        ctx.rectangle(x + 40 * s, ground - 252 * s, 70 * s, 22 * s); paint(ctx, hx("#2a6bff" if not on else "#10205a"))
        if on:
            ctx.arc(x - 205 * s, ground - 241 * s, 90 * s, 0, 6.3); paint(ctx, hx("#ff2a2a", 0.18))
        else:
            ctx.arc(x + 75 * s, ground - 241 * s, 90 * s, 0, 6.3); paint(ctx, hx("#2a6bff", 0.18))
        poly(ctx, [(x + 125 * s, ground - 215 * s), (x + 180 * s, ground - 145 * s), (x + 125 * s, ground - 145 * s)])
        paint(ctx, hx("#bfe4ff"), INK, 3)
    else:
        poly(ctx, [(x - 55 * s, ground - 180 * s), (x + 15 * s, ground - 180 * s), (x + 15 * s, ground - 125 * s), (x - 100 * s, ground - 125 * s)])
        paint(ctx, hx("#bfe4ff"), INK, 3)
        poly(ctx, [(x + 30 * s, ground - 180 * s), (x + 100 * s, ground - 180 * s), (x + 150 * s, ground - 125 * s), (x + 30 * s, ground - 125 * s)])
        paint(ctx, hx("#bfe4ff"), INK, 3)
    for wx in (x - 140 * s, x + 150 * s):
        ctx.arc(wx, ground - 40 * s, 46 * s, 0, 6.3); paint(ctx, hx("#1f1f1f"), INK, 4)
        ctx.arc(wx, ground - 40 * s, 20 * s, 0, 6.3); paint(ctx, hx("#bdbdbd"))
        a = wheel_t * 10
        ctx.new_path(); ctx.move_to(wx + math.cos(a) * 20 * s, ground - 40 * s + math.sin(a) * 20 * s)
        ctx.line_to(wx - math.cos(a) * 20 * s, ground - 40 * s - math.sin(a) * 20 * s); stroke(ctx, hx("#777"), 4)
    if time != "day":                                   # headlights at night
        g = cairo.LinearGradient(x + 240 * s, 0, x + 700 * s, 0)
        g.add_color_stop_rgba(0, 1, 0.95, 0.7, 0.45); g.add_color_stop_rgba(1, 1, 0.95, 0.7, 0)
        poly(ctx, [(x + 240 * s, ground - 95 * s), (x + 700 * s, ground - 160 * s), (x + 700 * s, ground + 10 * s), (x + 240 * s, ground - 60 * s)])
        ctx.set_source(g); ctx.fill()
        ellipse(ctx, x + 232 * s, ground - 78 * s, 12 * s, 14 * s); paint(ctx, hx("#fff6c0"))


def _phone(ctx, x, y, w, h):
    ctx.rectangle(0, y + h - 30, W, H); paint(ctx, hx("#8a6a4c"), INK, 4)                       # it stands on a desk
    ctx.save(); ctx.new_path()
    r = 40
    ctx.arc(x + r, y + r, r, math.pi, 1.5 * math.pi); ctx.arc(x + w - r, y + r, r, 1.5 * math.pi, 0)
    ctx.arc(x + w - r, y + h - r, r, 0, 0.5 * math.pi); ctx.arc(x + r, y + h - r, r, 0.5 * math.pi, math.pi); ctx.close_path()
    paint(ctx, hx("#16161a"), INK, 5); ctx.restore()
    ctx.rectangle(x + 18, y + 40, w - 36, h - 80); paint(ctx, hx("#f4f6fb"))
    return (x + 18, y + 40, w - 36, h - 80)


# ------------------------------------------------------------------ the moments
def _m_patient_bed(ctx, t, o):
    _wall(ctx, "#d9ebe6", "#d5cbb9", 700)
    _window(ctx, 1240, 150, 460, 330, o["time"])
    _wall_clock(ctx, 980, 190, 62, o["hour"], o["minute"])
    ctx.rectangle(80, 120, 240, 560); paint(ctx, hx("#e9eef2", 0.85), INK, 3)                 # privacy curtain
    for k in range(6):
        ctx.new_path(); ctx.move_to(100 + k * 40, 130); ctx.line_to(100 + k * 40, 670); stroke(ctx, hx("#c7d0d8"), 3)
    _monitor(ctx, 1290, 520, 340, 240, t, vitals=o.get("vitals"))
    hand = _bed(ctx, 420, 560, 760, o["skin"], t=t)
    tube = _iv_pole(ctx, 1220, 300, 900, t)
    smooth(ctx, [tube, (tube[0] - 40, tube[1] + 220), (hand[0] + 160, hand[1] - 120), hand], close=False, t=0.4)
    stroke(ctx, hx("#bfe4ff"), 4)
    ctx.rectangle(hand[0] - 14, hand[1] - 10, 30, 16); paint(ctx, hx("#ffffff"), INK, 2)       # tape on the IV site


def _m_iv_drip(ctx, t, o):
    ctx.rectangle(0, 0, W, H); paint(ctx, lin(0, 0, 0, H, [(0, hx("#dfeef0")), (1, hx("#b9d6d2"))]))
    x = 700
    ctx.new_path(); ctx.move_to(x, 0); ctx.line_to(x, 120); stroke(ctx, hx("#9aa3ab"), 16)
    smooth(ctx, [(x - 160, 120), (x + 160, 120), (x + 170, 520), (x - 170, 520)], t=0.25); paint(ctx, hx("#eef8ff", 0.95), hx("#7aa6c2"), 6)
    lvl = 300 + (t * 3) % 30
    ctx.rectangle(x - 150, lvl, 300, 515 - lvl); paint(ctx, hx("#bfe4ff", 0.7))
    _text(ctx, "0.9% NaCl", x, 230, 46, hx("#2a5d7c"))
    _text(ctx, "1000 mL", x, 285, 34, hx("#2a5d7c"), bold=False)
    ctx.rectangle(x - 40, 530, 80, 190); paint(ctx, hx("#eef8ff", 0.9), hx("#7aa6c2"), 5)       # drip chamber
    ctx.rectangle(x - 34, 660, 68, 54); paint(ctx, hx("#bfe4ff", 0.7))
    for k in range(2):
        ph = (t * 1.3 + k * 0.5) % 1
        ellipse(ctx, x, 560 + ph * 100, 9, 13); paint(ctx, hx("#4aa8ff"))
    smooth(ctx, [(x, 720), (x + 40, 860), (1000, 900), (1245, 790)], close=False, t=0.4); stroke(ctx, hx("#a8d8ff"), 10)
    from .clinical import patient_spec                                                           # the whole patient, never just an arm
    _who(ctx, o.get("patient") or dict(patient_spec(o["seed"]), skin=o["skin"]), 1400, 1330, 1130, t, look=-1.0)
    _night_tint(ctx, o["time"])


def _m_heart_monitor(ctx, t, o, alarm=False):
    ctx.rectangle(0, 0, W, H); paint(ctx, hx("#141a20"))
    _monitor(ctx, 160, 110, 1600, 860, t, alarm=alarm, vitals=o.get("vitals"))
    if alarm and (t * 2.5) % 1 < 0.5:
        ctx.rectangle(0, 0, W, H); ctx.set_source_rgba(1, 0, 0, 0.12); ctx.fill()


def _m_monitor_alarm(ctx, t, o):
    _m_heart_monitor(ctx, t, o, alarm=True)


def _hall(ctx, time, red=0.0, offset=0.0):
    """A hospital corridor in perspective, doors scrolling past."""
    vp = (960, 430)
    ctx.rectangle(0, 0, W, H); paint(ctx, hx("#d9ebe6"))
    poly(ctx, [(0, H), (W, H), vp]); paint(ctx, hx("#d5cbb9"))
    poly(ctx, [(0, 0), (W, 0), vp]); paint(ctx, hx("#eef3f3"))
    for side in (-1, 1):
        for k in range(7):
            d = ((k + offset) % 7) / 7
            z = 0.12 + d ** 1.6 * 0.9
            x = vp[0] + side * z * 1050
            hgt = z * 900
            ctx.rectangle(x - (60 * z if side < 0 else 0) - (0 if side < 0 else 0), vp[1] - hgt * 0.45, 70 * z * side, hgt * 0.85)
            paint(ctx, hx("#c9a27a"), INK, max(1, 3 * z))
    for k in range(6):
        d = ((k + offset) % 6) / 6
        z = 0.1 + d ** 1.6 * 0.9
        ctx.rectangle(vp[0] - 160 * z, vp[1] - 420 * z, 320 * z, 30 * z); paint(ctx, hx("#ffffff"), hx("#c0c8cc"), 2)  # ceiling lights
    if red > 0:
        on = (red * 3) % 1 < 0.5
        ctx.rectangle(0, 0, W, H); ctx.set_source_rgba(1, 0.05, 0.05, 0.28 if on else 0.08); ctx.fill()
    _night_tint(ctx, time)


def _m_code_blue(ctx, t, o):
    _hall(ctx, o["time"], red=t, offset=t * 0.8)
    x = -400 + (t * 520) % (W + 900)
    ctx.rectangle(x, 650, 300, 220); paint(ctx, hx("#d62828"), INK, 5)                          # crash cart
    for k in range(3):
        ctx.rectangle(x + 15, 670 + k * 65, 270, 50); paint(ctx, hx("#b51f1f"), INK, 3)
    ctx.rectangle(x + 40, 600, 120, 50); paint(ctx, hx("#f2c94c"), INK, 3)                       # defibrillator
    for wx in (x + 30, x + 270):
        ctx.arc(wx, 890, 20, 0, 6.3); paint(ctx, hx("#222"))
    _who(ctx, _staff(o), x - 120, 965, 700, t, expr="worried", look=1.0, walk=1.6)
    _who(ctx, _staff(o, skip=1), x + 430, 965, 700, t + 0.3, expr="worried", look=1.0, walk=1.6)
    ctx.rectangle(560, 40, 800, 120); paint(ctx, hx("#0b0b0b", 0.85))
    if (t * 2) % 1 < 0.6:
        _text(ctx, "CODE BLUE", 960, 128, 84, hx("#ff4040"))


def _m_stretcher(ctx, t, o):
    _hall(ctx, o["time"], offset=t * 0.6)
    x = 1500 - (t * 300) % (W + 1100)
    _bed(ctx, x - 380, 580, 760, o["skin"], blanket="#ffffff", t=t)
    _iv_pole(ctx, x - 430, 380, 880, t)
    _who(ctx, _staff(o), x + 500, 965, 700, t, expr="worried", look=-1.0, walk=1.4)


def _m_hallway(ctx, t, o):
    _hall(ctx, o["time"], offset=t * 0.5)
    _who(ctx, _staff(o), 960 + math.sin(t * 0.4) * 30, 1010, 800 + min(t, 8) * 8, t, walk=1.0)


def _street(ctx, time, t, speed=0.0, ground=820, rain=False):
    _sky(ctx, time, ground)
    _skyline(ctx, time, ground - 120, seed=11, offset=t * speed * 0.25)
    _skyline(ctx, time, ground - 20, seed=29, offset=t * speed * 0.55)
    ctx.rectangle(0, ground, W, H - ground); paint(ctx, hx("#3a3d44"))
    ctx.rectangle(0, ground - 30, W, 30); paint(ctx, hx("#9a9a9a"))
    for k in range(10):
        x = (k * 260 - (t * speed) % 260)
        ctx.rectangle(x, ground + 120, 140, 14); paint(ctx, hx("#f2d45c"))
    for k in range(6):                                                    # street lamps
        x = (k * 420 - (t * speed * 0.9) % 420) + 100
        ctx.new_path(); ctx.move_to(x, ground - 30); ctx.line_to(x, ground - 380); stroke(ctx, hx("#2b2b2b"), 10)
        ellipse(ctx, x + 30, ground - 385, 34, 12); paint(ctx, hx("#ffe9a0" if time != "day" else "#cccccc"))
        if time != "day":
            ctx.arc(x + 30, ground - 360, 120, 0, 6.3); paint(ctx, hx("#ffe9a0", 0.12))
    if rain:
        rnd = random.Random(int(t * 24))
        ctx.set_line_width(2)
        for _ in range(260):
            x, y = rnd.random() * W, rnd.random() * H
            ctx.move_to(x, y); ctx.line_to(x - 10, y + 34)
        ctx.set_source_rgba(0.8, 0.85, 1, 0.45); ctx.stroke()
        ctx.rectangle(0, ground, W, H - ground); paint(ctx, hx("#ffffff", 0.06))
    _night_tint(ctx, time if time != "night" else "evening")




def _m_ambulance(ctx, t, o):
    _street(ctx, o["time"], t, speed=0, ground=800)
    ctx.rectangle(1240, 260, 600, 540); paint(ctx, hx("#e8e2d6"), INK, 5)                        # hospital entrance
    ctx.rectangle(1240, 240, 600, 70); paint(ctx, hx("#b3202b"), INK, 4)
    _text(ctx, "EMERGENCY", 1540, 292, 52, hx("#ffffff"))
    ctx.rectangle(1400, 520, 280, 280); paint(ctx, hx("#bfe4ff", 0.8), INK, 4)
    x = min(980, -300 + t * 420)
    _car(ctx, x, 920, time=o["time"], wheel_t=t if x < 980 else 0, scale=1.3, ambulance=True, t=t)








def _m_phone_call(ctx, t, o):
    ctx.rectangle(0, 0, W, H); paint(ctx, lin(0, 0, 0, H, [(0, hx("#2a2140")), (1, hx("#5a3e6e"))]))
    sx, sy, sw, shh = _phone(ctx, 760, 120, 400, 780)
    _text(ctx, "Incoming call", sx + sw / 2, sy + 110, 34, hx("#666"), bold=False)
    _text(ctx, o.get("caller") or "Unknown", sx + sw / 2, sy + 180, 46, hx("#111"), maxw=sw - 30)
    ctx.arc(sx + sw / 2, sy + 330, 80, 0, 6.3); paint(ctx, hx("#c7c9d1"))
    ctx.arc(sx + 90, sy + shh - 90, 46, 0, 6.3); paint(ctx, hx("#e74c3c"))
    ctx.arc(sx + sw - 90, sy + shh - 90, 46, 0, 6.3); paint(ctx, hx("#2ecc71"))
    shake = math.sin(t * 40) * 6 if (t % 1.2) < 0.8 else 0
    for k in range(3):                                                              # ringing waves
        r = 60 + ((t * 1.5 + k / 3) % 1) * 220
        a = 1 - ((t * 1.5 + k / 3) % 1)
        ctx.new_path(); ctx.arc(960 + shake, 500, 260 + r, -0.6, 0.6); stroke(ctx, hx("#ffffff", 0.5 * a), 6)
        ctx.new_path(); ctx.arc(960 + shake, 500, 260 + r, math.pi - 0.6, math.pi + 0.6); stroke(ctx, hx("#ffffff", 0.5 * a), 6)




def _m_clock(ctx, t, o):
    ctx.rectangle(0, 0, W, H); paint(ctx, hx("#d9ebe6"))
    _night_tint(ctx, o["time"])
    _wall_clock(ctx, 960, 520, 380, o["hour"], o["minute"], spin=min(t, 4) * 0.5)
    h = (o["hour"] + int(min(t, 4) * 0.5)) % 24
    _text(ctx, f"{(h % 12) or 12} {'AM' if h < 12 else 'PM'}", 960, 1000, 64, hx("#1d1d1d"))


def _m_charting(ctx, t, o):
    ctx.rectangle(0, 0, W, H); paint(ctx, hx("#cfe4e0"))
    ctx.rectangle(360, 80, 1200, 720); paint(ctx, hx("#2b2f36"), INK, 6)
    ctx.rectangle(390, 110, 1140, 660); paint(ctx, hx("#f7f9fc"))
    ctx.rectangle(390, 110, 1140, 70); paint(ctx, hx("#2a5d7c"))
    _text(ctx, "PATIENT CHART  ·  5 EAST", 960, 158, 36, hx("#ffffff"))
    rows = ["Vitals", "Medications", "Nursing notes", "Orders", "Allergies"]
    for k, r in enumerate(rows):
        ctx.rectangle(420, 210 + k * 105, 1080, 82); paint(ctx, hx("#eef3f8"), hx("#c9d4de"), 2)
        _text(ctx, r, 450, 262 + k * 105, 32, hx("#2a5d7c"), center=False)
        n = int(min(1, max(0, t * 0.6 - k * 0.25)) * 26)
        ctx.rectangle(760, 240 + k * 105, n * 26, 22); paint(ctx, hx("#9aa8b6"))
    ctx.rectangle(260, 880, 1400, 200); paint(ctx, hx("#3a3a44"), INK, 4)                   # keyboard
    for k in range(3):
        for j in range(14):
            ctx.rectangle(300 + j * 95, 905 + k * 55, 80, 42); paint(ctx, hx("#22222a"))
    k = int(t * 7)                                                                          # keys light up as she types
    for j, row in (((k * 5) % 14, k % 3), ((k * 3 + 7) % 14, (k + 1) % 3)):
        ctx.rectangle(300 + j * 95, 905 + row * 55, 80, 42); paint(ctx, hx("#7fd6cc"))
    _night_tint(ctx, o["time"])


def _m_meds(ctx, t, o):
    ctx.rectangle(0, 0, W, H); paint(ctx, hx("#cfe4e0"))
    ctx.rectangle(0, 620, W, H - 620); paint(ctx, hx("#bfa58a"))
    ctx.rectangle(260, 560, 1400, 300); paint(ctx, hx("#eef2f6"), INK, 5)                    # tray
    poly(ctx, [(420, 420), (560, 420), (540, 680), (440, 680)]); paint(ctx, hx("#ffffff", 0.9), INK, 4)  # med cup
    rnd = random.Random(o["seed"])
    for k in range(4):
        ellipse(ctx, 470 + k * 18, 650 - (k % 2) * 16, 14, 9, 0.4); paint(ctx, hx(rnd.choice(["#ffffff", "#f2c94c", "#e86a6a", "#6ab0e8"])), INK, 2)
    ctx.rectangle(700, 380, 180, 300); paint(ctx, hx("#e8a33a", 0.9), INK, 5)                # pill bottle
    ctx.rectangle(690, 340, 200, 60); paint(ctx, hx("#ffffff"), INK, 4)
    ctx.rectangle(720, 470, 140, 110); paint(ctx, hx("#ffffff"), INK, 2)
    _text(ctx, "Rx", 790, 540, 46, hx("#b3202b"))
    ctx.save(); ctx.translate(1250, 620); ctx.rotate(-0.25)                                   # syringe
    ctx.rectangle(-260, -30, 420, 60); paint(ctx, hx("#eef8ff", 0.9), INK, 4)
    ctx.rectangle(-260 + 40 + math.sin(t) * 20, -26, 200, 52); paint(ctx, hx("#bfe4ff", 0.8))
    ctx.rectangle(160, -6, 160, 12); paint(ctx, hx("#c0c0c0"), INK, 2)
    ctx.rectangle(-330, -45, 70, 90); paint(ctx, hx("#ffffff"), INK, 4)
    ctx.restore()
    _night_tint(ctx, o["time"])










def _m_waiting_room(ctx, t, o):
    _wall(ctx, "#e6dccb", "#cbbfa9", 700)
    _wall_clock(ctx, 960, 200, 70, o["hour"], o["minute"])
    _window(ctx, 1380, 140, 400, 300, o["time"])
    for k in range(5):
        x = 260 + k * 300
        ctx.rectangle(x, 640, 220, 40); paint(ctx, hx("#3a6ea5"), INK, 4)
        ctx.rectangle(x, 500, 220, 150); paint(ctx, hx("#3a6ea5"), INK, 4)
        ctx.new_path(); ctx.move_to(x + 20, 680); ctx.line_to(x + 20, 800); stroke(ctx, INK, 8)
        ctx.new_path(); ctx.move_to(x + 200, 680); ctx.line_to(x + 200, 800); stroke(ctx, INK, 8)
        if k in (1, 2, 4):                                                                 # worried family
            _who(ctx, _visitor(o["seed"] * 7 + k), x + 110, 850, 620, t, "pockets" if k == 2 else "stand", "worried", seated=True)
    _night_tint(ctx, o["time"])






DRAW = {
    "patient_bed": _m_patient_bed, "iv_drip": _m_iv_drip, "heart_monitor": _m_heart_monitor,
    "monitor_alarm": _m_monitor_alarm, "code_blue": _m_code_blue, "stretcher": _m_stretcher, "hallway": _m_hallway,
    "ambulance": _m_ambulance, 
    "phone_call": _m_phone_call, 
    "clock": _m_clock, "charting": _m_charting, "meds": _m_meds, 
    "waiting_room": _m_waiting_room,
    
}
assert set(DRAW) == set(MOMENTS)


def render(name: str, t: float, opts: dict | None = None) -> np.ndarray:
    """One full-screen frame of the moment, t seconds into it."""
    o = {"time": "day", "hour": 14, "minute": 0, "skin": "#8d5524", "scrubs": "#4a8fd6", "text": "", "seed": 0}
    o.update({k: v for k, v in (opts or {}).items() if v is not None})
    surf = cairo.ImageSurface(cairo.FORMAT_RGB24, res.WORLD_W, res.WORLD_H)   # owner rule: drawn sharp at full size
    ctx = cairo.Context(surf)
    ctx.scale(res.WORLD, res.WORLD)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND); ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    DRAW.get(name, _m_hallway)(ctx, t, o)
    g = cairo.RadialGradient(W / 2, H / 2, 380, W / 2, H / 2, 1250)                        # soft vignette
    g.add_color_stop_rgba(0, 0, 0, 0, 0); g.add_color_stop_rgba(1, 0.02, 0.02, 0.06, 0.35)
    ctx.rectangle(0, 0, W, H); ctx.set_source(g); ctx.fill()
    surf.flush()
    a = np.ndarray((res.WORLD_H, res.WORLD_W, 4), np.uint8, surf.get_data(), strides=(surf.get_stride(), 4, 1))
    return np.ascontiguousarray(a[..., [2, 1, 0]])


# ================================================================== NEW PICTURES THE BOT MAKES ITSELF
# OWNER RULE: the story is never limited to the pictures above. When a scene needs a picture the library
# doesn't have, the writer describes it ("moment": "custom", "picture": "..."), Gemini lays it out from the
# drawing kit below (a background + up to 14 parts, each with a position, size, color and motion), and
# this code draws it in the show's style. Gemini only arranges parts - it never writes code - so a bad
# answer can't break a run. Every new picture is saved in the show bible ("pictures") and reused later.
BACKGROUNDS = ["hospital_room", "hallway", "nurses_station", "home", "office", "plain"]
PARTS = {   # part -> what it is (shown to Gemini)
    "person": "a person; pose stand|walk|run|sit|lie|wave|point|clipboard|crossed; color = clothes; facing left|right",
    "nurse": "a nurse in scrubs (same poses as person; text = her name if she is one of the show's nurses)", "doctor": "a doctor in a white coat (same poses)",
    "patient_in_bed": "a patient lying in a hospital bed", "bed": "an empty bed", "wheelchair": "a wheelchair (optional person in it: text='occupied')",
    "chair": "a chair", "couch": "a couch", "table": "a table", "desk": "a desk", "counter": "a counter / reception desk",
    "door": "a door", "window": "a window with the sky outside (follows the time of day)", "wall_clock": "a wall clock showing the story time",
    "tv": "a TV on the wall", "computer": "a computer screen", "phone": "a phone (text = what's on screen)",
    "monitor": "a heart monitor", "iv_pole": "an IV pole with a dripping bag", "crash_cart": "a red crash cart",
    "med_cup": "a cup of pills", "syringe": "a syringe", "clipboard": "a clipboard",
    "box": "a box or package (text = label)", "flowers": "a vase of flowers",
    "cup": "a cup of coffee (steaming)", "bottle": "a bottle",
    "lamp": "a lamp", "plant": "a potted plant",
    "ambulance": "an ambulance (flashing)",
   
    "sign": "a sign with text", "banner": "a banner with text", "speech": "a speech bubble with text",
    "thought": "a thought bubble with text", "text": "big on-screen words", "arrow": "an arrow pointing (angle in degrees)",
    "star": "a star", "question": "a big question mark", "exclamation": "a big exclamation mark",
    "badge": "an ID badge",
    "photo_frame": "a framed photo",
   
}
MOTIONS = ["none", "bob", "shake", "pulse", "blink", "walk_left", "walk_right", "fall", "rise", "spin", "sway"]
SFX_OK = ["", "door", "phone_ring", "footsteps", "monitor_alarm", "monitor_beep", "pager", "overhead_page", "gasp", "heartbeat",
          "tick", "typing", "elevator_ding", "murmur", "drip", "wheels"]


def kit_text() -> str:
    """The drawing kit, as Gemini sees it."""
    return ("BACKGROUNDS: " + ", ".join(BACKGROUNDS) + "\nPARTS:\n" + "\n".join(f"- {k}: {v}" for k, v in PARTS.items())
            + "\nMOTIONS: " + ", ".join(MOTIONS) + "\nSOUNDS: " + ", ".join(s for s in SFX_OK if s))


def clean_spec(spec) -> dict | None:
    """Keeps only what the kit can draw, inside the frame. None if nothing usable."""
    if not isinstance(spec, dict):
        return None
    num = lambda v, lo, hi, d: max(lo, min(hi, float(v))) if isinstance(v, (int, float)) and v == v else d
    word = lambda v, ok, d: v if isinstance(v, str) and v in ok else d
    hexc = lambda v, d: v if isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v) else d
    parts = []
    for p in (spec["parts"] if isinstance(spec.get("parts"), list) else [])[:14]:
        if not isinstance(p, dict) or not word(p.get("type"), PARTS, ""):
            continue
        parts.append({"type": p["type"], "x": num(p.get("x"), 0.0, 1.0, 0.5), "y": num(p.get("y"), 0.15, 1.0, 0.85),
                      "size": num(p.get("size"), 0.2, 3.0, 1.0), "color": hexc(p.get("color"), None), "skin": hexc(p.get("skin"), None),
                      "pose": word(p.get("pose"), ("stand", "walk", "run", "sit", "lie", "arms_up", "wave", "point", "clipboard", "crossed"), "stand"),
                      "facing": "left" if p.get("facing") == "left" else "right",
                      "motion": word(p.get("motion"), MOTIONS, "none"),
                      "text": re.sub(r"[<>]", "", str(p.get("text") or ""))[:60], "angle": num(p.get("angle"), -360, 360, 0)})
    if not parts:
        return None
    return {"background": word(spec.get("background"), BACKGROUNDS, "plain"),
            "parts": parts, "sound": word(spec.get("sound"), SFX_OK, ""),
            "caption": re.sub(r"[<>]", "", str(spec.get("caption") or ""))[:40]}


def _bg_custom(ctx, name, t, o):
    time = o["time"]
    if name == "hallway":
        _hall(ctx, time)
    elif name == "plain":
        ctx.rectangle(0, 0, W, H); paint(ctx, lin(0, 0, 0, H, [(0, hx("#f4efe6")), (1, hx("#e2d6c2"))]))
        _night_tint(ctx, time)
    else:
        walls = {"hospital_room": ("#d9ebe6", "#d5cbb9"), "nurses_station": ("#cfe4e0", "#d5cbb9"), "home": ("#efe0c8", "#a8794e"),
                 "office": ("#e4e6ea", "#7c8290")}.get(name, ("#efe0c8", "#a8794e"))
        _wall(ctx, walls[0], walls[1], 720)
        _night_tint(ctx, time)


def _part(ctx, p, t, o):
    x0, y0, s = p["x"] * W, p["y"] * H, p["size"]
    m, ty = p["motion"], p["type"]
    dx = dy = rot = 0.0
    sc = 1.0
    if m == "bob": dy = math.sin(t * 3) * 10
    elif m == "shake": dx = math.sin(t * 40) * 8
    elif m == "pulse": sc = 1 + 0.08 * math.sin(t * 5)
    elif m == "sway": rot = math.sin(t * 1.5) * 0.08
    elif m == "spin": rot = t * 2
    elif m == "fall": dy = min(400, t * 220)
    elif m == "rise": dy = -min(300, t * 120)
    elif m in ("walk_left", "drive_left"): dx = -((t * (420 if "drive" in m else 120)) % (W + 600)) + (300 if "drive" in m else 0)
    elif m in ("walk_right", "drive_right"): dx = (t * (420 if "drive" in m else 120)) % (W + 600) - (300 if "drive" in m else 0)
    if m == "blink" and (t * 2) % 1 > 0.6:
        return
    col = p["color"]
    skin = p["skin"] or SKINS[int(p["x"] * 100) % len(SKINS)]
    ctx.save()
    ctx.translate(x0 + dx, y0 + dy)
    if rot: ctx.rotate(rot)
    if sc != 1.0: ctx.scale(sc, sc)
    if p["facing"] == "left" and ty in ("ambulance", "wheelchair"):
        ctx.scale(-1, 1)
    if ty in ("person", "nurse", "doctor"):
        clothes = col or "#8fb8d8"
        pose = p["pose"]
        if pose == "lie":
            _bed(ctx, -380 * s, -250 * s, 760 * s, skin, blanket=clothes, t=t)
        else:
            want = p["text"] + " " + str(o.get("desc") or "")
            nth = int(p.get("nth", 0))
            spec = (_staff(o, want if not nth else p["text"], ty == "doctor", nth) if ty != "person" else
                    _visitor(int(p["x"] * 997), col, p["skin"]))
            _who(ctx, spec, 0, 0, 640 * s, t, {"arms_up": "wave"}.get(pose, pose if pose in puppet.POSES else "stand"),
                 "happy" if pose in ("arms_up", "wave") else "neutral", look=-1.0 if p["facing"] == "left" else 1.0,
                 flip=p["facing"] == "left" and pose == "point", seated=pose == "sit",
                 walk=1.6 if pose == "run" else 1.0 if pose == "walk" or "walk" in m else 0.0)
    elif ty == "patient_in_bed":
        _bed(ctx, -380 * s, -250 * s, 760 * s, skin, blanket=col or "#8fb8d8", t=t)
    elif ty == "bed":
        ctx.rectangle(-380 * s, -130 * s, 760 * s, 70 * s); paint(ctx, hx("#ffffff"), INK, 3)
        ctx.rectangle(-380 * s, -60 * s, 760 * s, 40 * s); paint(ctx, hx(col or "#c9cfd6"), INK, 4)
    elif ty == "wheelchair":
        ctx.new_path(); ctx.arc(0, -110 * s, 110 * s, 0, 6.3); stroke(ctx, hx("#333"), 10 * s)
        ctx.rectangle(-90 * s, -260 * s, 180 * s, 30 * s); paint(ctx, hx(col or "#2d6cdf"), INK, 3)
        ctx.rectangle(-100 * s, -420 * s, 30 * s, 190 * s); paint(ctx, hx(col or "#2d6cdf"), INK, 3)
        if p["text"].lower().startswith("occ"):
            _who(ctx, _visitor(int(p["x"] * 997), None, p["skin"]), 0, -10 * s, 560 * s, t, seated=True)
    elif ty in ("chair", "couch"):
        wd = 160 if ty == "chair" else 520
        ctx.rectangle(-wd / 2 * s, -150 * s, wd * s, 40 * s); paint(ctx, hx(col or ("#3a6ea5" if ty == "chair" else "#8a4f6d")), INK, 4)
        ctx.rectangle(-wd / 2 * s, -320 * s, wd * s, 170 * s); paint(ctx, hx(col or ("#3a6ea5" if ty == "chair" else "#8a4f6d")), INK, 4)
        for lx in (-wd / 2 + 15, wd / 2 - 25):
            ctx.rectangle(lx * s, -110 * s, 12 * s, 110 * s); paint(ctx, INK)
    elif ty in ("table", "desk", "counter"):
        wd, hg = {"table": (520, 200), "desk": (640, 230), "counter": (900, 300)}[ty]
        ctx.rectangle(-wd / 2 * s, -hg * s, wd * s, 34 * s); paint(ctx, hx(col or "#8a5a36"), INK, 4)
        if ty == "table":
            for lx in (-wd / 2 + 30, wd / 2 - 46):
                ctx.rectangle(lx * s, -hg * s, 16 * s, hg * s); paint(ctx, hx(col or "#6d4428"), INK, 3)
        else:
            ctx.rectangle(-wd / 2 * s, -(hg - 34) * s, wd * s, (hg - 34) * s); paint(ctx, hx(col or "#6d4428"), INK, 4)
    elif ty == "door":
        ctx.rectangle(-90 * s, -420 * s, 180 * s, 420 * s); paint(ctx, hx(col or "#c9a27a"), INK, 5)
        ctx.arc(60 * s, -210 * s, 10 * s, 0, 6.3); paint(ctx, hx("#d4af37"))
    elif ty == "window":
        _window(ctx, -200 * s, -300 * s, 400 * s, 300 * s, o["time"])
    elif ty == "wall_clock":
        _wall_clock(ctx, 0, -80 * s, 80 * s, o["hour"], o["minute"])
    elif ty == "tv":
        ctx.rectangle(-220 * s, -260 * s, 440 * s, 260 * s); paint(ctx, hx("#111"), INK, 5)
        ctx.rectangle(-200 * s, -240 * s, 400 * s, 220 * s); paint(ctx, hx(col or "#3b6ea8"))
        if p["text"]: _text(ctx, p["text"], 0, -120 * s, 30 * s, hx("#ffffff"), maxw=380 * s)
    elif ty == "computer":
        ctx.rectangle(-200 * s, -300 * s, 400 * s, 250 * s); paint(ctx, hx("#2b2f36"), INK, 4)
        ctx.rectangle(-185 * s, -285 * s, 370 * s, 220 * s); paint(ctx, hx("#f7f9fc"))
        for k in range(4):
            ctx.rectangle(-160 * s, (-260 + k * 45) * s, (300 - k * 50) * s, 18 * s); paint(ctx, hx("#9aa8b6"))
        ctx.rectangle(-30 * s, -50 * s, 60 * s, 50 * s); paint(ctx, hx("#2b2f36"))
    elif ty == "phone":
        sx, sy, sw, sh_ = -110 * s, -440 * s, 220 * s, 420 * s
        ctx.rectangle(sx, sy, sw, sh_); paint(ctx, hx("#16161a"), INK, 4)
        ctx.rectangle(sx + 12 * s, sy + 30 * s, sw - 24 * s, sh_ - 60 * s); paint(ctx, hx("#f4f6fb"))
        if p["text"]: _text(ctx, p["text"], 0, sy + 120 * s, 24 * s, hx("#111"), maxw=sw - 40 * s)
    elif ty == "monitor":
        _monitor(ctx, -170 * s, -240 * s, 340 * s, 240 * s, t, alarm=(col == "#ff0000"))
    elif ty == "iv_pole":
        _iv_pole(ctx, 0, -700 * s, 0, t)
    elif ty == "crash_cart":
        ctx.rectangle(-150 * s, -260 * s, 300 * s, 230 * s); paint(ctx, hx("#d62828"), INK, 5)
        for k in range(3):
            ctx.rectangle(-135 * s, (-245 + k * 70) * s, 270 * s, 55 * s); paint(ctx, hx("#b51f1f"), INK, 3)
        ctx.rectangle(-110 * s, -320 * s, 120 * s, 60 * s); paint(ctx, hx("#f2c94c"), INK, 3)
    elif ty in ("med_cup", "cup", "bottle", "candle", "plate", "cake", "flowers", "plant", "lamp"):
        if ty == "med_cup":
            poly(ctx, [(-50 * s, -140 * s), (50 * s, -140 * s), (40 * s, 0), (-40 * s, 0)]); paint(ctx, hx("#ffffff", 0.9), INK, 3)
        elif ty == "cup":
            ctx.rectangle(-60 * s, -150 * s, 120 * s, 150 * s); paint(ctx, hx(col or "#ffffff"), INK, 4)
            for k in range(2):
                ph = (t * 0.6 + k / 2) % 1
                ctx.new_path(); ctx.move_to((-20 + k * 40) * s, (-170 - ph * 80) * s); ctx.line_to((-10 + k * 40) * s, (-230 - ph * 80) * s)
                stroke(ctx, hx("#ffffff", 0.7 * (1 - ph)), 8 * s)
        elif ty == "bottle":
            ctx.rectangle(-40 * s, -220 * s, 80 * s, 220 * s); paint(ctx, hx(col or "#2f7a4a", 0.85), INK, 4)
            ctx.rectangle(-16 * s, -300 * s, 32 * s, 80 * s); paint(ctx, hx(col or "#2f7a4a", 0.85), INK, 3)
        elif ty == "candle":
            ctx.rectangle(-20 * s, -160 * s, 40 * s, 160 * s); paint(ctx, hx("#fff6de"), INK, 3)
            ellipse(ctx, 0, -185 * s, 12 * s, (24 + math.sin(t * 9) * 4) * s); paint(ctx, hx("#ffb627"))
            ctx.arc(0, -180 * s, 110 * s, 0, 6.3); paint(ctx, hx("#ffd77a", 0.12))
        elif ty == "plate":
            ellipse(ctx, 0, -20 * s, 150 * s, 40 * s); paint(ctx, hx("#ffffff"), INK, 3)
            ellipse(ctx, 0, -28 * s, 80 * s, 20 * s); paint(ctx, hx(col or "#d98c3c"))
        elif ty == "cake":
            ctx.rectangle(-150 * s, -160 * s, 300 * s, 160 * s); paint(ctx, hx(col or "#f7c6d9"), INK, 4)
            for k in range(3):
                ctx.rectangle((-80 + k * 70) * s, -230 * s, 16 * s, 70 * s); paint(ctx, hx("#ffffff"), INK, 2)
                ellipse(ctx, (-72 + k * 70) * s, -245 * s, 8 * s, (14 + math.sin(t * 9 + k) * 3) * s); paint(ctx, hx("#ffb627"))
        elif ty == "flowers":
            poly(ctx, [(-50 * s, -150 * s), (50 * s, -150 * s), (35 * s, 0), (-35 * s, 0)]); paint(ctx, hx("#bfe4ff", 0.8), INK, 3)
            for k in range(5):
                fx, fy = (-80 + k * 40) * s, (-260 - (k % 2) * 40) * s
                ctx.new_path(); ctx.move_to(0, -150 * s); ctx.line_to(fx, fy); stroke(ctx, hx("#2f7a4a"), 6 * s)
                ctx.arc(fx, fy, 26 * s, 0, 6.3); paint(ctx, hx(col or ["#ff6b8b", "#ffd23f", "#c77dff"][k % 3]), INK, 2)
        elif ty == "plant":
            ctx.rectangle(-60 * s, -120 * s, 120 * s, 120 * s); paint(ctx, hx("#b5653a"), INK, 4)
            for k in range(5):
                ellipse(ctx, (-60 + k * 30) * s, (-200 - (k % 2) * 50) * s, 40 * s, 80 * s, (k - 2) * 0.3); paint(ctx, hx(col or "#3f8f55"), INK, 3)
        elif ty == "lamp":
            ctx.new_path(); ctx.move_to(0, 0); ctx.line_to(0, -300 * s); stroke(ctx, INK, 10 * s)
            poly(ctx, [(-80 * s, -300 * s), (80 * s, -300 * s), (50 * s, -400 * s), (-50 * s, -400 * s)]); paint(ctx, hx(col or "#f4e1a1"), INK, 4)
            ctx.arc(0, -320 * s, 200 * s, 0, 6.3); paint(ctx, hx("#ffe9a0", 0.15))
    elif ty == "ambulance":
        _car(ctx, 0, 0, col or "#c0392b", o["time"], wheel_t=t if "drive" in m else 0, scale=s, ambulance=True, t=t)
    elif ty in ("sign", "banner", "text"):
        if ty == "text":
            room = max(200, 2 * min(x0, W - x0) - 80)               # stays inside the picture, wherever it is placed
            _text(ctx, p["text"] or "…", 0, 0, 90 * s, hx(col or "#ffffff"), maxw=min(W * 0.9, room), edge=True)
        else:
            wd = 700 if ty == "banner" else 420
            ctx.rectangle(-wd / 2 * s, -120 * s, wd * s, 120 * s); paint(ctx, hx(col or ("#b3202b" if ty == "banner" else "#ffffff")), INK, 5)
            _text(ctx, p["text"] or "", 0, -45 * s, 48 * s, hx("#ffffff" if ty == "banner" else "#111"), maxw=(wd - 30) * s)
    elif ty in ("speech", "thought"):
        ellipse(ctx, 0, -80 * s, 300 * s, 110 * s); paint(ctx, hx("#ffffff"), INK, 4)
        if ty == "speech":
            poly(ctx, [(-40 * s, 10 * s), (20 * s, 10 * s), (-80 * s, 90 * s)]); paint(ctx, hx("#ffffff"), INK, 4)
        else:
            for k, r in enumerate((26, 16, 9)):
                ctx.arc((-60 - k * 40) * s, (60 + k * 40) * s, r * s, 0, 6.3); paint(ctx, hx("#ffffff"), INK, 3)
        _text(ctx, p["text"] or "…", 0, -70 * s, 40 * s, hx("#111"), maxw=520 * s)
    elif ty == "arrow":
        ctx.rotate(math.radians(p["angle"]))
        poly(ctx, [(-160 * s, -25 * s), (60 * s, -25 * s), (60 * s, -70 * s), (170 * s, 0), (60 * s, 70 * s), (60 * s, 25 * s), (-160 * s, 25 * s)])
        paint(ctx, hx(col or "#ffd23f"), INK, 5)
    elif ty == "star":
        pts = [(math.cos(k * math.pi / 5 - math.pi / 2) * (120 if k % 2 == 0 else 50) * s,
                math.sin(k * math.pi / 5 - math.pi / 2) * (120 if k % 2 == 0 else 50) * s) for k in range(10)]
        poly(ctx, pts); paint(ctx, hx(col or "#ffd23f"), INK, 4)
    elif ty in ("question", "exclamation"):
        _text(ctx, "?" if ty == "question" else "!", 0, 0, 300 * s, hx(col or "#ffd23f"))
    elif ty in ("envelope", "badge", "keys", "box", "gift", "bag", "suitcase", "photo_frame", "clipboard", "syringe"):
        if ty == "envelope":
            ctx.rectangle(-160 * s, -200 * s, 320 * s, 200 * s); paint(ctx, hx(col or "#f4efe6"), INK, 4)
            poly(ctx, [(-160 * s, -200 * s), (0, -90 * s), (160 * s, -200 * s)], close=False); stroke(ctx, INK, 4)
        elif ty == "badge":
            ctx.rectangle(-90 * s, -240 * s, 180 * s, 240 * s); paint(ctx, hx("#ffffff"), INK, 4)
            ctx.rectangle(-90 * s, -240 * s, 180 * s, 50 * s); paint(ctx, hx(col or "#2a5d7c"))
            ellipse(ctx, 0, -130 * s, 40 * s, 46 * s); paint(ctx, hx(skin), INK, 3)
            _text(ctx, p["text"] or "RN", 0, -30 * s, 30 * s, hx("#111"), maxw=160 * s)
        elif ty == "keys":
            ctx.new_path(); ctx.arc(0, -120 * s, 40 * s, 0, 6.3); stroke(ctx, hx("#b8b8b8"), 10 * s)
            ctx.rectangle(-10 * s, -80 * s, 20 * s, 120 * s); paint(ctx, hx(col or "#d4af37"), INK, 3)
        elif ty in ("box", "gift", "suitcase", "bag"):
            wd, hg = {"box": (300, 220), "gift": (240, 220), "suitcase": (300, 380), "bag": (260, 220)}[ty]
            ctx.rectangle(-wd / 2 * s, -hg * s, wd * s, hg * s); paint(ctx, hx(col or {"box": "#c69c6d", "gift": "#c0392b", "suitcase": "#3a3a44", "bag": "#8a3b2f"}[ty]), INK, 4)
            if ty == "gift":
                ctx.rectangle(-15 * s, -hg * s, 30 * s, hg * s); paint(ctx, hx("#ffd23f"))
            if ty in ("suitcase", "bag"):
                ctx.new_path(); ctx.arc(0, -hg * s, 50 * s, math.pi, 2 * math.pi); stroke(ctx, INK, 10 * s)
            if p["text"]:
                _text(ctx, p["text"], 0, -hg / 2 * s, 34 * s, hx("#111"), maxw=(wd - 20) * s)
        elif ty == "photo_frame":
            ctx.rectangle(-150 * s, -220 * s, 300 * s, 220 * s); paint(ctx, hx("#8a5a36"), INK, 4)
            ctx.rectangle(-125 * s, -195 * s, 250 * s, 170 * s); paint(ctx, hx("#bfe4ff"))
            for k in range(2):
                ellipse(ctx, (-40 + k * 80) * s, -130 * s, 26 * s, 30 * s); paint(ctx, hx(SKINS[k]), INK, 2)
        elif ty == "clipboard":
            ctx.rectangle(-110 * s, -300 * s, 220 * s, 300 * s); paint(ctx, hx("#c69c6d"), INK, 4)
            ctx.rectangle(-90 * s, -270 * s, 180 * s, 250 * s); paint(ctx, hx("#ffffff"))
            for k in range(5):
                ctx.rectangle(-70 * s, (-240 + k * 40) * s, 140 * s, 10 * s); paint(ctx, hx("#9aa8b6"))
        elif ty == "syringe":
            ctx.rectangle(-200 * s, -40 * s, 320 * s, 40 * s); paint(ctx, hx("#eef8ff", 0.9), INK, 3)
            ctx.rectangle(120 * s, -26 * s, 120 * s, 10 * s); paint(ctx, hx("#c0c0c0"))
    ctx.restore()


def _spread(parts: list) -> list:
    """Far things first; nobody stands in front of the words, on top of a bed or inside another person."""
    people = [p for p in parts if p["type"] in ("person", "nurse", "doctor") and p.get("pose") != "lie"]
    for kind in ("nurse", "doctor"):
        for n, p in enumerate([p for p in people if p["type"] == kind]):
            p["nth"] = n                                                # two nurses are two different nurses
    for c in [c for c in parts if c["type"] == "clipboard"]:              # a clipboard near someone goes in their hand
        near = min(people, key=lambda p: abs(p["x"] - c["x"]), default=None)
        if near and abs(near["x"] - c["x"]) < 0.15 and near.get("pose") in ("stand", "clipboard"):
            near["pose"] = "clipboard"
            parts.remove(c)
    box = lambda p, w: (p["x"] - w * p["size"], p["x"] + w * p["size"])
    busy = [(*box(p, 0.19 if p["type"] == "banner" else 0.115), p["y"] - 0.12 * p["size"], p["y"]) for p in parts
            if p["type"] in ("sign", "banner") and p["text"]]
    busy += [(p["x"] - w, p["x"] + w, p["y"] - 0.09 * p["size"], p["y"] + 0.02) for p in parts if p["type"] == "text" and p["text"]
             for w in [min(0.45, len(p["text"]) * 0.018 * p["size"])]]
    busy += [(*box(p, 0.05), 0.0, 1.0) for p in parts if p["type"] in ("plant", "crash_cart", "iv_pole", "lamp", "computer")]
    busy += [(*box(p, 0.2), 0.0, 1.0) for p in parts if p["type"] in ("patient_in_bed", "bed")]
    for p in people:
        p["size"] = min(p["size"], 1.35)
        w, top = 0.09 * p["size"], p["y"] - 0.62 * p["size"]
        def free(x):
            return all(x + w <= l or x - w >= r or top >= b or p["y"] <= a for l, r, a, b in busy)
        spots = sorted((i / 100 for i in range(8, 93)), key=lambda x: abs(x - p["x"]))
        p["x"] = p["x"] if free(p["x"]) else next((x for x in spots if free(x)), p["x"])
        busy.append((p["x"] - w, p["x"] + w, top, p["y"]))
    return sorted(parts, key=lambda p: p["y"])


def render_custom(spec: dict, t: float, opts: dict | None = None) -> np.ndarray:
    """A picture the bot designed itself (spec from clean_spec), drawn in the show's style."""
    o = {"time": "day", "hour": 14, "minute": 0, "skin": "#8d5524", "scrubs": "#4a8fd6", "text": "", "seed": 0}
    o.update({k: v for k, v in (opts or {}).items() if v is not None})
    surf = cairo.ImageSurface(cairo.FORMAT_RGB24, res.WORLD_W, res.WORLD_H)   # owner rule: drawn sharp at full size
    ctx = cairo.Context(surf)
    ctx.scale(res.WORLD, res.WORLD)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND); ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    _bg_custom(ctx, spec.get("background", "plain"), t, o)
    for p in _spread([dict(p) for p in spec.get("parts", [])]):
        try:
            _part(ctx, p, t, o)
        except Exception as e:                                          # one bad part never breaks the frame
            print(f"[moments] part {p.get('type')} skipped: {e}")
    if spec.get("caption"):
        ctx.rectangle(0, 0, W, 110); paint(ctx, hx("#000000", 0.55))
        _text(ctx, spec["caption"].upper(), W / 2, 75, 54, hx("#ffffff"), maxw=W - 100)
    g = cairo.RadialGradient(W / 2, H / 2, 380, W / 2, H / 2, 1250)
    g.add_color_stop_rgba(0, 0, 0, 0, 0); g.add_color_stop_rgba(1, 0.02, 0.02, 0.06, 0.35)
    ctx.rectangle(0, 0, W, H); ctx.set_source(g); ctx.fill()
    surf.flush()
    a = np.ndarray((res.WORLD_H, res.WORLD_W, 4), np.uint8, surf.get_data(), strides=(surf.get_stride(), 4, 1))
    return np.ascontiguousarray(a[..., [2, 1, 0]])


# Make Nursing Click clinical pictures (insulin, IV push, glucose, BP, triage...) - show, don't tell
from . import clinical as _clinical  # noqa: E402  (registers itself into MOMENTS / DRAW / NAMES)
_ = _clinical
