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

import math
import random
import re

import cairocffi as cairo
import numpy as np

from . import res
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
    "hospital_outside": ("the hospital building from outside",
                      r"outside the hospital|hospital entrance|front doors|the building|St\.? Aurelia|across the street",
                      "street"),
    "driving":       ("a car driving down a city road",
                      r"driv(e|es|ing|ove)|drove|on the road|highway|traffic|commute|uber|taxi|cab|pulled out|headed home",
                      "engine"),
    "car_inside":    ("inside a car: hands on the wheel, the road ahead",
                      r"behind the wheel|in (her|his|the) car|steering wheel|parked|sat in the car|dashboard|red light",
                      "engine"),
    "subway":        ("a subway train rushing past",
                      r"subway|train|\bMTA\b|metro|platform|station",
                      "train"),
    "phone_call":    ("a phone ringing with an incoming call",
                      r"phone (rang|buzzed|call)|called|calling|voicemail|answered|hung up|on the phone|ringing",
                      "phone_ring"),
    "phone_text":    ("a phone screen with text messages appearing",
                      r"text(ed|s)?\b|message|DM|notification|group chat|screenshot",
                      "text_ping"),
    "clock":         ("a wall clock with the hands racing (time passing)",
                      r"hours? (later|passed|went by)|minutes? (later|passed)|clock|o'clock|end of (the|her) shift|shift (ended|change)|long night|all night",
                      "tick"),
    "charting":      ("a computer screen with patient charts and hands typing",
                      r"chart(ing|ed)?|computer|document(ed|ing)|paperwork|report|incident report|write-?up|email|orders",
                      "typing"),
    "meds":          ("a medication tray with pills, a med cup and a syringe",
                      r"meds?\b|medication|pills?|dose|syringe|injection|insulin|morphine|med pass|pharmacy|narcotic",
                      "pills"),
    "coffee":        ("a steaming cup of coffee in the break room",
                      r"coffee|break room|on (her|his) break|lunch|vending|snack",
                      "pour"),
    "sleeping":      ("someone asleep in bed at home",
                      r"slept|asleep|couldn't sleep|bed at home|woke up|alarm clock|tossed and turned|in bed",
                      "quiet"),
    "rain_street":   ("a city street at night in the rain",
                      r"rain(ing|ed)?|storm|thunder|wet street|downpour",
                      "rain"),
    "elevator":      ("elevator doors with the floor numbers changing",
                      r"elevator|lift|floor \d|went up|went down to",
                      "elevator_ding"),
    "waiting_room":  ("a waiting room with worried family in chairs",
                      r"waiting room|family (waited|was waiting|members)|loved ones|visitors|lobby",
                      "murmur"),
    "restaurant":    ("a table for two with candles at a restaurant",
                      r"restaurant|dinner|date night|candle|wine|reservation|table for two",
                      "glass_clink"),
    "heart":         ("two silhouettes and a heart (a romantic moment)",
                      r"\bkiss(ed)?\b|held hands|hug(ged)?|romantic|fell for|in love|butterflies|chemistry",
                      "kiss"),
}
# Drama pictures from the older shows: this study channel never uses them, whoever asks (writer or word search).
NOT_FOR_STUDY = {"driving", "car_inside", "subway", "coffee", "sleeping", "rain_street", "elevator", "restaurant", "heart",
                 "hospital_outside", "phone_text"}
NAMES = [m for m in MOMENTS if m not in NOT_FOR_STUDY]


# when both match, the more specific / more active picture wins
_BEATS = {"monitor_alarm": ("heart_monitor", "patient_bed", "clock"), "code_blue": ("hallway", "monitor_alarm", "heart_monitor", "patient_bed"),
          "stretcher": ("hallway", "patient_bed"), "ambulance": ("driving", "hospital_outside"), "iv_drip": ("meds",),
          "driving": ("clock", "hallway"), "car_inside": ("clock", "driving"), "subway": ("clock",), "phone_call": ("clock",),
          "phone_text": ("clock", "phone_call"), "sleeping": ("clock",), "restaurant": ("clock", "heart"), "rain_street": ("clock", "driving")}


def pick_moment(text: str) -> str | None:
    """The moment the narration describes, from its words (used when the writer didn't pick one).
    Action beats background (driving beats 'hours later'), specific beats general (an alarm beats a monitor)."""
    found = {}
    for name, (_, rx, _) in MOMENTS.items():
        if name in NOT_FOR_STUDY:
            continue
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


def _text(ctx, s, x, y, size, col, bold=True, center=True, maxw=None):
    ctx.select_font_face("DejaVu Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    ctx.set_font_size(size)
    xb, yb, tw, th, _, _ = ctx.text_extents(s)
    if maxw and tw > maxw:                                   # shrink to fit (e.g. long names on a phone screen)
        ctx.set_font_size(size * maxw / tw)
        xb, yb, tw, th, _, _ = ctx.text_extents(s)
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


def _person_side(ctx, x, ground, t, scrubs="#4a8fd6", skin="#8d5524", run=False, scale=1.0, hair="#1d120c"):
    """A simple side-view figure walking/running (legs and arms swing)."""
    sp = 9 if run else 5.5
    ph = t * sp
    sw = math.sin(ph) * (0.75 if run else 0.45)
    s = scale
    hip = (x, ground - 210 * s)
    sh_ = (x + (14 if run else 4) * s, ground - 400 * s)
    for k, sign in ((0, 1), (1, -1)):                       # legs
        a = sw * sign
        knee = (hip[0] + math.sin(a) * 95 * s, hip[1] + math.cos(a) * 95 * s)
        foot = (knee[0] + math.sin(a - 0.3 * (1 if run else 0.5)) * 100 * s, ground)
        ctx.new_path(); ctx.move_to(*hip); ctx.line_to(*knee); ctx.line_to(*foot)
        stroke(ctx, hx(scrubs) if k else hx(scrubs, 0.85), 34 * s)
        ellipse(ctx, foot[0] + 12 * s, ground - 6 * s, 26 * s, 12 * s); paint(ctx, hx("#f2f2f2"), INK, 3)
    ctx.new_path(); ctx.move_to(*hip); ctx.line_to(*sh_); stroke(ctx, hx(scrubs), 70 * s)  # torso
    for sign in (1, -1):                                    # arms
        a = -sw * sign * 1.1
        el = (sh_[0] + math.sin(a) * 80 * s, sh_[1] + math.cos(a) * 80 * s)
        hd = (el[0] + math.sin(a + 0.8) * 70 * s, el[1] + math.cos(a + 0.8) * 70 * s)
        ctx.new_path(); ctx.move_to(*sh_); ctx.line_to(*el); ctx.line_to(*hd); stroke(ctx, hx(scrubs), 24 * s)
        ctx.arc(hd[0], hd[1], 13 * s, 0, 6.3); paint(ctx, hx(skin))
    ellipse(ctx, sh_[0] + 8 * s, sh_[1] - 60 * s, 42 * s, 48 * s); paint(ctx, hx(skin), INK, 3)  # head
    smooth(ctx, [(sh_[0] - 36 * s, sh_[1] - 60 * s), (sh_[0] - 20 * s, sh_[1] - 112 * s), (sh_[0] + 40 * s, sh_[1] - 112 * s),
                 (sh_[0] + 48 * s, sh_[1] - 74 * s), (sh_[0] + 10 * s, sh_[1] - 88 * s)], t=0.4)
    paint(ctx, hx(hair))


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


def _phone(ctx, x, y, w, h, skin):
    ellipse(ctx, x + w * 0.5, y + h + 40, w * 0.7, 120); paint(ctx, hx(skin), INK, 4)          # hand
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
    smooth(ctx, [(x, 720), (x + 40, 900), (1150, 960), (1350, 820)], close=False, t=0.4); stroke(ctx, hx("#a8d8ff"), 10)
    smooth(ctx, [(1180, 700), (1900, 620), (1920, 900), (1200, 960)], t=0.3); paint(ctx, hx(o["skin"]), INK, 5)  # forearm
    ctx.save(); ctx.translate(1360, 810); ctx.rotate(-0.15)
    ctx.rectangle(-70, -40, 140, 80); paint(ctx, hx("#ffffff", 0.95), INK, 3)                    # dressing
    ctx.rectangle(-20, -12, 40, 24); paint(ctx, hx("#f6c84c"), INK, 3)                           # hub
    ctx.restore()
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
    _person_side(ctx, x - 140, 960, t, o["scrubs"], o["skin"], run=True, scale=1.05)
    _person_side(ctx, x + 430, 960, t + 0.3, "#3aa05a", SKINS[(o["seed"] + 2) % 6], run=True, scale=1.0)
    ctx.rectangle(560, 40, 800, 120); paint(ctx, hx("#0b0b0b", 0.85))
    if (t * 2) % 1 < 0.6:
        _text(ctx, "CODE BLUE", 960, 128, 84, hx("#ff4040"))


def _m_stretcher(ctx, t, o):
    _hall(ctx, o["time"], offset=t * 0.6)
    x = 1500 - (t * 300) % (W + 1100)
    ctx.rectangle(x - 380, 700, 760, 40); paint(ctx, hx("#c9cfd6"), INK, 4)
    for wx in (x - 340, x + 320):
        ctx.new_path(); ctx.move_to(wx, 740); ctx.line_to(wx, 880); stroke(ctx, hx("#9aa3ab"), 10)
        ctx.arc(wx, 895, 18, 0, 6.3); paint(ctx, hx("#222"))
    ellipse(ctx, x - 300, 660, 46, 52); paint(ctx, hx(SKINS[o["seed"] % 6]), INK, 4)
    smooth(ctx, [(x - 250, 690), (x + 360, 670), (x + 370, 705), (x - 250, 705)], t=0.3); paint(ctx, hx("#ffffff"), INK, 4)
    _iv_pole(ctx, x - 430, 380, 880, t)
    _person_side(ctx, x + 520, 960, t, o["scrubs"], o["skin"], run=True)


def _m_hallway(ctx, t, o):
    _hall(ctx, o["time"], offset=t * 0.5)
    _person_side(ctx, 960 + math.sin(t * 0.4) * 30, 980, t, o["scrubs"], o["skin"], run=False, scale=1.25)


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


def _m_driving(ctx, t, o):
    _street(ctx, o["time"], t, speed=520)
    _car(ctx, 860 + math.sin(t * 1.3) * 12, 900, ["#c0392b", "#2d6cdf", "#2f9e62", "#f2c94c", "#444"][o["seed"] % 5],
         o["time"], wheel_t=t, scale=1.35)


def _m_ambulance(ctx, t, o):
    _street(ctx, o["time"], t, speed=0, ground=800)
    ctx.rectangle(1240, 260, 600, 540); paint(ctx, hx("#e8e2d6"), INK, 5)                        # hospital entrance
    ctx.rectangle(1240, 240, 600, 70); paint(ctx, hx("#b3202b"), INK, 4)
    _text(ctx, "EMERGENCY", 1540, 292, 52, hx("#ffffff"))
    ctx.rectangle(1400, 520, 280, 280); paint(ctx, hx("#bfe4ff", 0.8), INK, 4)
    x = min(980, -300 + t * 420)
    _car(ctx, x, 920, time=o["time"], wheel_t=t if x < 980 else 0, scale=1.3, ambulance=True, t=t)


def _m_hospital_outside(ctx, t, o):
    _sky(ctx, o["time"], 820)
    _skyline(ctx, o["time"], 820, seed=5)
    ctx.rectangle(420, 180, 1080, 640); paint(ctx, hx("#e8e2d6"), INK, 6)
    rnd = random.Random(2)
    for yy in range(220, 700, 80):
        for xx in range(460, 1460, 90):
            lit = o["time"] == "night" and rnd.random() < 0.55
            ctx.rectangle(xx, yy, 56, 50); paint(ctx, hx("#ffd77a" if lit else ("#2a3358" if o["time"] == "night" else "#9fc6e6")), INK, 2)
    ctx.rectangle(420, 120, 1080, 80); paint(ctx, hx("#b3202b"), INK, 5)
    _text(ctx, o.get("hospital") or "ST. AURELIA MEDICAL CENTER", 960, 178, 52, hx("#ffffff"))
    ctx.rectangle(820, 700, 280, 120); paint(ctx, hx("#bfe4ff", 0.85), INK, 4)
    ctx.rectangle(0, 820, W, H - 820); paint(ctx, hx("#4a4d55"))
    _night_tint(ctx, "evening" if o["time"] == "evening" else "day")


def _m_car_inside(ctx, t, o):
    _street(ctx, o["time"], t, speed=380, ground=640)
    ctx.rectangle(0, 0, W, H); ctx.rectangle(140, 90, 1640, 560); ctx.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
    ctx.set_source_rgba(*hx("#1e1e24")); ctx.fill(); ctx.set_fill_rule(cairo.FILL_RULE_WINDING)
    smooth(ctx, [(0, 700), (W, 700), (W, H), (0, H)], t=0.2); paint(ctx, hx("#2b2b33"), INK, 4)   # dashboard
    ctx.rectangle(1240, 760, 300, 110); paint(ctx, hx("#0f1a14"), INK, 3)
    _text(ctx, f"{(o['hour'] % 12) or 12}:{o['minute']:02d}", 1390, 840, 64, hx("#3dff7a"))
    turn = math.sin(t * 0.8) * 0.12
    ctx.save(); ctx.translate(700, 930); ctx.rotate(turn)
    ctx.new_path(); ctx.arc(0, 0, 250, 0, 6.3); stroke(ctx, hx("#151515"), 40)
    ctx.new_path(); ctx.move_to(-250, 0); ctx.line_to(250, 0); stroke(ctx, hx("#151515"), 30)
    for side in (-1, 1):
        ellipse(ctx, side * 245, -40, 55, 70); paint(ctx, hx(o["skin"]), INK, 4)                   # hands on the wheel
    ctx.restore()


def _m_subway(ctx, t, o):
    ctx.rectangle(0, 0, W, H); paint(ctx, hx("#3b3b44"))
    ctx.rectangle(0, 800, W, 280); paint(ctx, hx("#8a8a8a"))
    ctx.rectangle(0, 790, W, 22); paint(ctx, hx("#f2d45c"))
    x = W - (t * 1600) % (W * 3)
    for k in range(4):
        cx = x + k * 980
        ctx.rectangle(cx, 260, 950, 520); paint(ctx, hx("#c8ccd2"), INK, 5)
        ctx.rectangle(cx, 560, 950, 26); paint(ctx, hx("#2d6cdf"))
        for wk in range(4):
            ctx.rectangle(cx + 50 + wk * 225, 320, 170, 180); paint(ctx, hx("#ffe9a0" if o["time"] != "day" else "#bfe4ff"), INK, 3)
    ctx.rectangle(80, 80, 420, 110); paint(ctx, hx("#111"))
    _text(ctx, "DOWNTOWN", 290, 150, 40, hx("#ffffff"))
    ctx.arc(560, 135, 44, 0, 6.3); paint(ctx, hx("#ff6319"))
    _text(ctx, "4", 560, 152, 48, hx("#ffffff"))


def _m_phone_call(ctx, t, o):
    ctx.rectangle(0, 0, W, H); paint(ctx, lin(0, 0, 0, H, [(0, hx("#2a2140")), (1, hx("#5a3e6e"))]))
    sx, sy, sw, shh = _phone(ctx, 760, 120, 400, 780, o["skin"])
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


def _m_phone_text(ctx, t, o):
    ctx.rectangle(0, 0, W, H); paint(ctx, lin(0, 0, 0, H, [(0, hx("#1f2a3a")), (1, hx("#3a5068"))]))
    sx, sy, sw, shh = _phone(ctx, 740, 90, 440, 840, o["skin"])
    ctx.rectangle(sx, sy, sw, 90); paint(ctx, hx("#e9ecf3"))
    _text(ctx, o.get("caller") or "Messages", sx + sw / 2, sy + 58, 34, hx("#222"), maxw=sw - 30)
    msgs = [m for m in re.split(r"(?<=[.!?])\s+", o.get("text") or "") if m][:3] or ["You there?", "We need to talk."]
    y = sy + 130
    for k, m in enumerate(msgs):
        if t < 0.5 + k * 1.1:
            break
        words, line, lines = m.split(), "", []
        for w_ in words:
            if len(line + " " + w_) > 22:
                lines.append(line); line = w_
            else:
                line = (line + " " + w_).strip()
        lines.append(line)
        bh = 30 + 40 * len(lines)
        mine = k % 2 == 1
        bx = sx + (sw - 340 - 20 if mine else 20)
        ctx.rectangle(bx, y, 340, bh); paint(ctx, hx("#2d8cff" if mine else "#e5e5ea"))
        for li, l in enumerate(lines):
            _text(ctx, l, bx + 20, y + 48 + li * 40, 28, hx("#ffffff" if mine else "#111"), bold=False, center=False)
        y += bh + 24
    if int(t * 3) % 2 == 0:
        _text(ctx, "typing…", sx + 30, sy + shh - 30, 26, hx("#888"), bold=False, center=False)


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
    for k, side in enumerate((-1, 1)):
        bob = abs(math.sin(t * 9 + k)) * 18
        ellipse(ctx, 960 + side * 260, 1000 - bob, 110, 60); paint(ctx, hx(o["skin"]), INK, 4)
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


def _m_coffee(ctx, t, o):
    ctx.rectangle(0, 0, W, H); paint(ctx, hx("#e9dcc9"))
    _window(ctx, 1260, 120, 480, 340, o["time"])
    _wall_clock(ctx, 400, 220, 90, o["hour"], o["minute"])
    ctx.rectangle(0, 640, W, H - 640); paint(ctx, hx("#8a5a36"))
    ctx.rectangle(0, 640, W, 26); paint(ctx, hx("#6d4428"))
    smooth(ctx, [(760, 520), (1060, 520), (1040, 880), (780, 880)], t=0.15); paint(ctx, hx("#ffffff"), INK, 6)  # mug
    ctx.new_path(); ctx.arc(1080, 680, 70, -1.2, 1.2); stroke(ctx, INK, 20)
    ellipse(ctx, 910, 525, 150, 26); paint(ctx, hx("#4a2c17"), INK, 4)
    _text(ctx, "5 EAST", 910, 720, 46, hx("#b3202b"))
    for k in range(3):                                                                         # steam
        ph = (t * 0.6 + k / 3) % 1
        x0 = 860 + k * 50
        smooth(ctx, [(x0, 500 - ph * 60), (x0 + 30, 420 - ph * 120), (x0 - 20, 330 - ph * 160), (x0 + 20, 250 - ph * 180)], close=False, t=0.5)
        stroke(ctx, hx("#ffffff", 0.6 * (1 - ph)), 10)
    _night_tint(ctx, o["time"])


def _m_sleeping(ctx, t, o):
    night = o["time"] != "day"
    ctx.rectangle(0, 0, W, H); paint(ctx, hx("#2b2f4a" if night else "#d8cbe6"))
    _window(ctx, 1260, 140, 460, 360, o["time"])
    ctx.rectangle(0, 760, W, H - 760); paint(ctx, hx("#5a4a3e" if night else "#a88866"))
    _bed(ctx, 300, 600, 900, o["skin"], blanket="#c77d9e", t=t * 0.7)
    ctx.rectangle(1300, 640, 200, 160); paint(ctx, hx("#6d4428"), INK, 4)                    # night stand
    ctx.rectangle(1340, 590, 120, 60); paint(ctx, hx("#111"), INK, 3)
    _text(ctx, f"{(o['hour'] % 12) or 12}:{o['minute']:02d}", 1400, 635, 38, hx("#ff4d4d"))
    for k in range(3):
        ph = (t * 0.5 + k / 3) % 1
        _text(ctx, "z", 560 + ph * 160, 520 - ph * 220, 40 + ph * 50, hx("#ffffff", 1 - ph))
    if night:
        ctx.rectangle(0, 0, W, H); ctx.set_source_rgba(0.03, 0.04, 0.15, 0.25); ctx.fill()


def _m_rain_street(ctx, t, o):
    _street(ctx, o["time"] if o["time"] != "day" else "evening", t, speed=60, rain=True)
    _person_side(ctx, 600 + t * 40, 900, t, "#3a3a3a", o["skin"], run=False, scale=1.0)
    smooth(ctx, [(520 + t * 40, 470), (600 + t * 40, 400), (700 + t * 40, 470)], t=0.5); paint(ctx, hx("#222"), INK, 3)  # umbrella


def _m_elevator(ctx, t, o):
    ctx.rectangle(0, 0, W, H); paint(ctx, hx("#cfe4e0"))
    ctx.rectangle(0, 880, W, 200); paint(ctx, hx("#d5cbb9"))
    ctx.rectangle(560, 140, 800, 740); paint(ctx, hx("#8c959c"), INK, 6)
    ctx.rectangle(580, 160, 760, 720); paint(ctx, lin(0, 160, 0, 880, [(0, hx("#fff8e6")), (1, hx("#d9cfb8"))]))   # lit inside
    ctx.rectangle(600, 380, 720, 14); paint(ctx, hx("#b8b0a0"))                                                     # handrail
    gap = max(0, min(380, (t - 0.8) * 300)) if t > 0.8 else 0
    ctx.rectangle(580, 160, 380 - gap, 720); paint(ctx, hx("#b8c0c6"), INK, 4)
    ctx.rectangle(960 + gap, 160, 380 - gap if gap < 380 else 0, 720); paint(ctx, hx("#b8c0c6"), INK, 4)
    ctx.rectangle(860, 50, 200, 80); paint(ctx, hx("#20262b"), INK, 3)
    floor = 1 + min(3, int(t * 1.5))
    _text(ctx, f"{floor} ▲", 960, 110, 54, hx("#ff6a3d"))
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
            sk = SKINS[(o["seed"] + k) % 6]
            ctx.rectangle(x + 60, 470, 110, 190); paint(ctx, hx(["#7a5c99", "#c0392b", "#2f9e62", "#444", "#e08a3c"][k]), INK, 4)
            bob = math.sin(t * 1.2 + k) * 4
            ellipse(ctx, x + 115, 420 + bob, 46, 52); paint(ctx, hx(sk), INK, 4)
            ctx.new_path(); ctx.arc(x + 115, 450 + bob, 12, math.pi + 0.4, 2 * math.pi - 0.4); stroke(ctx, INK, 3)
    _night_tint(ctx, o["time"])


def _m_restaurant(ctx, t, o):
    ctx.rectangle(0, 0, W, H); paint(ctx, lin(0, 0, 0, H, [(0, hx("#3a1f2b")), (1, hx("#6b2f3a"))]))
    for k in range(7):
        ctx.arc(200 + k * 260, 120, 18, 0, 6.3); paint(ctx, hx("#ffd77a", 0.9))
        ctx.arc(200 + k * 260, 120, 60, 0, 6.3); paint(ctx, hx("#ffd77a", 0.12))
    ellipse(ctx, 960, 760, 720, 170); paint(ctx, hx("#f4efe6"), INK, 5)
    for px in (620, 1300):
        ellipse(ctx, px, 760, 140, 40); paint(ctx, hx("#ffffff"), INK, 3)
        ellipse(ctx, px, 752, 70, 18); paint(ctx, hx("#d98c3c"))
    for gx in (800, 1120):
        poly(ctx, [(gx - 40, 520), (gx + 40, 520), (gx + 20, 610), (gx - 20, 610)]); paint(ctx, hx("#ffffff", 0.5), INK, 3)
        poly(ctx, [(gx - 30, 560), (gx + 30, 560), (gx + 18, 606), (gx - 18, 606)]); paint(ctx, hx("#8e1b2f", 0.9))
        ctx.new_path(); ctx.move_to(gx, 610); ctx.line_to(gx, 700); stroke(ctx, INK, 5)
    ctx.rectangle(940, 560, 40, 150); paint(ctx, hx("#fff6de"), INK, 3)
    fl = math.sin(t * 9) * 4
    ellipse(ctx, 960 + fl * 0.5, 535, 14, 28 + fl); paint(ctx, hx("#ffb627"))
    ctx.arc(960, 540, 160, 0, 6.3); paint(ctx, hx("#ffd77a", 0.10))


def _m_heart(ctx, t, o):
    ctx.rectangle(0, 0, W, H); paint(ctx, lin(0, 0, 0, H, [(0, hx("#ff9a8b")), (1, hx("#ff6a88"))]))
    gap = max(0.0, 220 - t * 110)
    for side, col in ((-1, "#2b1a3a"), (1, "#3a1a2b")):
        x = 960 + side * (150 + gap)
        ellipse(ctx, x, 380, 90, 100); paint(ctx, hx(col))
        smooth(ctx, [(x - 150, 1080), (x - 130, 560), (x, 480), (x + 130, 560), (x + 150, 1080)], t=0.4); paint(ctx, hx(col))
    beat = 1 + 0.08 * math.sin(t * 6)
    ctx.save(); ctx.translate(960, 220); ctx.scale(beat, beat)
    ctx.new_path(); ctx.move_to(0, 60)
    ctx.curve_to(-140, -40, -60, -140, 0, -60); ctx.curve_to(60, -140, 140, -40, 0, 60)
    paint(ctx, hx("#ff2e63"), hx("#ffffff"), 6); ctx.restore()


DRAW = {
    "patient_bed": _m_patient_bed, "iv_drip": _m_iv_drip, "heart_monitor": _m_heart_monitor,
    "monitor_alarm": _m_monitor_alarm, "code_blue": _m_code_blue, "stretcher": _m_stretcher, "hallway": _m_hallway,
    "ambulance": _m_ambulance, "hospital_outside": _m_hospital_outside, "driving": _m_driving,
    "car_inside": _m_car_inside, "subway": _m_subway, "phone_call": _m_phone_call, "phone_text": _m_phone_text,
    "clock": _m_clock, "charting": _m_charting, "meds": _m_meds, "coffee": _m_coffee, "sleeping": _m_sleeping,
    "rain_street": _m_rain_street, "elevator": _m_elevator, "waiting_room": _m_waiting_room,
    "restaurant": _m_restaurant, "heart": _m_heart,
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
    DRAW.get(name, _m_hospital_outside)(ctx, t, o)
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
BACKGROUNDS = ["hospital_room", "hallway", "nurses_station", "street", "park", "home", "bedroom", "office",
               "restaurant", "store", "church", "parking_lot", "sky", "plain"]
PARTS = {   # part -> what it is (shown to Gemini)
    "person": "a person; pose stand|walk|run|sit|lie|arms_up|kneel; color = clothes; skin = hex; facing left|right",
    "nurse": "a nurse in scrubs (same poses as person)", "doctor": "a doctor in a white coat (same poses)",
    "patient_in_bed": "a patient lying in a hospital bed", "bed": "an empty bed", "wheelchair": "a wheelchair (optional person in it: text='occupied')",
    "chair": "a chair", "couch": "a couch", "table": "a table", "desk": "a desk", "counter": "a counter / reception desk",
    "door": "a door", "window": "a window with the sky outside (follows the time of day)", "wall_clock": "a wall clock showing the story time",
    "tv": "a TV on the wall", "computer": "a computer screen", "phone": "a phone (text = what's on screen)",
    "monitor": "a heart monitor", "iv_pole": "an IV pole with a dripping bag", "crash_cart": "a red crash cart",
    "med_cup": "a cup of pills", "syringe": "a syringe", "clipboard": "a clipboard", "bag": "a bag / purse",
    "box": "a box or package (text = label)", "flowers": "a vase of flowers", "balloons": "balloons", "gift": "a gift box",
    "cake": "a cake with candles", "plate": "a plate of food", "cup": "a cup of coffee (steaming)", "bottle": "a bottle",
    "candle": "a candle (flickering)", "lamp": "a lamp", "plant": "a potted plant", "tree": "a tree",
    "car": "a car (motion drive_left/drive_right)", "ambulance": "an ambulance (flashing)", "police_car": "a police car (flashing)",
    "bus": "a city bus", "taxi": "a yellow taxi", "bike": "a bicycle", "building": "a building (text = sign)",
    "house": "a house", "sign": "a sign with text", "banner": "a banner with text", "speech": "a speech bubble with text",
    "thought": "a thought bubble with text", "text": "big on-screen words", "arrow": "an arrow pointing (angle in degrees)",
    "heart": "a heart", "star": "a star", "question": "a big question mark", "exclamation": "a big exclamation mark",
    "money": "a stack of cash", "envelope": "a letter / envelope", "badge": "an ID badge", "keys": "a set of keys",
    "suitcase": "a suitcase", "photo_frame": "a framed photo", "cross": "a cross on the wall", "rain": "rain falling",
    "snow": "snow falling", "sun": "the sun", "moon": "the moon", "lightning": "a lightning flash", "spotlight": "a spotlight glow",
}
MOTIONS = ["none", "bob", "shake", "pulse", "blink", "walk_left", "walk_right", "drive_left", "drive_right", "fall", "rise", "spin", "sway"]
SFX_OK = ["", "door", "phone_ring", "text_ping", "footsteps", "heels", "monitor_alarm", "monitor_beep", "pager", "overhead_page",
          "slam", "gasp", "dramatic_sting", "crowd_gasp", "car_horn", "rain", "kiss", "glass_clink", "cash_register", "heartbeat",
          "siren", "engine", "train", "tick", "typing", "pour", "elevator_ding", "murmur", "street", "drip", "wheels"]


def kit_text() -> str:
    """The drawing kit, as Gemini sees it."""
    return ("BACKGROUNDS: " + ", ".join(BACKGROUNDS) + "\nPARTS:\n" + "\n".join(f"- {k}: {v}" for k, v in PARTS.items())
            + "\nMOTIONS: " + ", ".join(MOTIONS) + "\nSOUNDS: " + ", ".join(s for s in SFX_OK if s))


def clean_spec(spec) -> dict | None:
    """Keeps only what the kit can draw, inside the frame. None if nothing usable."""
    if not isinstance(spec, dict):
        return None
    num = lambda v, lo, hi, d: max(lo, min(hi, float(v))) if isinstance(v, (int, float)) else d
    hexc = lambda v, d: v if isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v) else d
    parts = []
    for p in (spec.get("parts") or [])[:14]:
        if not isinstance(p, dict) or p.get("type") not in PARTS:
            continue
        parts.append({"type": p["type"], "x": num(p.get("x"), 0.0, 1.0, 0.5), "y": num(p.get("y"), 0.15, 1.0, 0.85),
                      "size": num(p.get("size"), 0.2, 3.0, 1.0), "color": hexc(p.get("color"), None), "skin": hexc(p.get("skin"), None),
                      "pose": p.get("pose") if p.get("pose") in ("stand", "walk", "run", "sit", "lie", "arms_up", "kneel") else "stand",
                      "facing": "left" if p.get("facing") == "left" else "right",
                      "motion": p.get("motion") if p.get("motion") in MOTIONS else "none",
                      "text": re.sub(r"[<>]", "", str(p.get("text") or ""))[:60], "angle": num(p.get("angle"), -360, 360, 0)})
    if not parts:
        return None
    return {"background": spec.get("background") if spec.get("background") in BACKGROUNDS else "plain",
            "parts": parts, "sound": spec.get("sound") if spec.get("sound") in SFX_OK else "",
            "caption": re.sub(r"[<>]", "", str(spec.get("caption") or ""))[:40]}


def _bg_custom(ctx, name, t, o):
    time = o["time"]
    if name == "hallway":
        _hall(ctx, time)
    elif name in ("street", "parking_lot"):
        _street(ctx, time, t, speed=0, ground=820)
        if name == "parking_lot":
            for k in range(8):
                ctx.rectangle(80 + k * 240, 900, 10, 160); paint(ctx, hx("#f2f2f2"))
    elif name == "park":
        _sky(ctx, time, 760)
        for k in range(7):
            ellipse(ctx, 100 + k * 300, 640, 190, 150); paint(ctx, hx("#3f8f55" if time == "day" else "#1d3b2a"), INK, 3)
        ctx.rectangle(0, 740, W, H - 740); paint(ctx, hx("#6fb36a" if time == "day" else "#2a4a2e"))
    elif name == "sky":
        _sky(ctx, time, H)
    elif name == "plain":
        ctx.rectangle(0, 0, W, H); paint(ctx, lin(0, 0, 0, H, [(0, hx("#f4efe6")), (1, hx("#e2d6c2"))]))
        _night_tint(ctx, time)
    else:
        walls = {"hospital_room": ("#d9ebe6", "#d5cbb9"), "nurses_station": ("#cfe4e0", "#d5cbb9"), "home": ("#efe0c8", "#a8794e"),
                 "bedroom": ("#d8cbe6", "#8a6a50"), "office": ("#e4e6ea", "#7c8290"), "restaurant": ("#6b2f3a", "#4a2a20"),
                 "store": ("#f2f2f2", "#cfcfcf"), "church": ("#efe7d6", "#8a5a36")}.get(name, ("#efe0c8", "#a8794e"))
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
    if p["facing"] == "left" and ty in ("person", "nurse", "doctor", "car", "ambulance", "police_car", "bus", "taxi", "bike", "wheelchair"):
        ctx.scale(-1, 1)
    if ty in ("person", "nurse", "doctor"):
        clothes = col or {"nurse": o.get("scrubs", "#1f2b4d"), "doctor": "#f4f4f4"}.get(ty, "#5a6b8c")
        pose = p["pose"]
        if pose == "lie":
            _bed(ctx, -380 * s, -250 * s, 760 * s, skin, blanket=clothes, t=t)
        elif pose in ("sit", "kneel"):
            ctx.scale(s * 0.9, s * 0.9)
            ctx.rectangle(-60, -330, 120, 200); paint(ctx, hx(clothes), INK, 4)                       # torso
            ctx.rectangle(-60, -150, 190, 60); paint(ctx, hx(clothes, 0.9), INK, 4)                   # thighs
            ctx.rectangle(100, -150, 50, 150 if pose == "sit" else 60); paint(ctx, hx(clothes, 0.9), INK, 4)
            ellipse(ctx, 0, -400, 50, 58); paint(ctx, hx(skin), INK, 4)
            smooth(ctx, [(-50, -410), (-30, -470), (40, -470), (52, -420), (10, -440)], t=0.4); paint(ctx, hx("#1d120c"))
            ctx.new_path(); ctx.move_to(40, -300); ctx.line_to(110, -200); stroke(ctx, hx(clothes), 26)
        else:
            _person_side(ctx, 0, 0, t if pose in ("walk", "run") or "walk" in m else 0.0, clothes, skin,
                         run=(pose == "run"), scale=s)
            if pose == "arms_up":
                for side in (-1, 1):
                    ctx.new_path(); ctx.move_to(10 * s, -400 * s); ctx.line_to(side * 90 * s, -560 * s); stroke(ctx, hx(clothes), 24 * s)
                    ctx.arc(side * 90 * s, -570 * s, 13 * s, 0, 6.3); paint(ctx, hx(skin))
            if ty == "doctor":
                ctx.new_path(); ctx.move_to(-20 * s, -380 * s); ctx.line_to(-30 * s, -220 * s); stroke(ctx, hx("#ffffff"), 30 * s)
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
            ctx.save(); ctx.translate(0, -60 * s); ctx.scale(0.8, 0.8)
            _part(ctx, dict(p, type="person", pose="sit", x=0, y=0, motion="none", facing="right", color=None), t, o); ctx.restore()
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
    elif ty in ("car", "ambulance", "police_car", "taxi"):
        _car(ctx, 0, 0, col or {"taxi": "#f2c94c", "police_car": "#1d2b5c"}.get(ty, "#c0392b"), o["time"], wheel_t=t if "drive" in m else 0,
             scale=s, ambulance=(ty == "ambulance"), t=t)
        if ty == "police_car":
            on = (t * 4) % 1 < 0.5
            ctx.rectangle(-60 * s, -215 * s, 50 * s, 20 * s); paint(ctx, hx("#ff2a2a" if on else "#5a1010"))
            ctx.rectangle(10 * s, -215 * s, 50 * s, 20 * s); paint(ctx, hx("#2a6bff" if not on else "#10205a"))
    elif ty == "bus":
        ctx.rectangle(-420 * s, -300 * s, 840 * s, 260 * s); paint(ctx, hx(col or "#2d6cdf"), INK, 5)
        for k in range(6):
            ctx.rectangle((-390 + k * 130) * s, -270 * s, 100 * s, 90 * s); paint(ctx, hx("#bfe4ff"), INK, 3)
        for wx in (-280, 280):
            ctx.arc(wx * s, -40 * s, 44 * s, 0, 6.3); paint(ctx, hx("#1f1f1f"), INK, 4)
    elif ty == "bike":
        for wx in (-90, 90):
            ctx.new_path(); ctx.arc(wx * s, -60 * s, 60 * s, 0, 6.3); stroke(ctx, INK, 6 * s)
        poly(ctx, [(-90 * s, -60 * s), (0, -150 * s), (90 * s, -60 * s)], close=False); stroke(ctx, hx(col or "#c0392b"), 10 * s)
    elif ty in ("building", "house"):
        if ty == "building":
            ctx.rectangle(-300 * s, -700 * s, 600 * s, 700 * s); paint(ctx, hx(col or "#e8e2d6"), INK, 5)
            rnd = random.Random(7)
            for yy in range(-660, -120, 80):
                for xx in range(-260, 260, 90):
                    lit = o["time"] == "night" and rnd.random() < 0.55
                    ctx.rectangle(xx * s, yy * s, 56 * s, 50 * s); paint(ctx, hx("#ffd77a" if lit else "#9fc6e6"), INK, 2)
            if p["text"]:
                ctx.rectangle(-300 * s, -760 * s, 600 * s, 70 * s); paint(ctx, hx("#b3202b"), INK, 4)
                _text(ctx, p["text"].upper(), 0, -712 * s, 40 * s, hx("#ffffff"), maxw=560 * s)
        else:
            ctx.rectangle(-220 * s, -320 * s, 440 * s, 320 * s); paint(ctx, hx(col or "#e9c9a0"), INK, 5)
            poly(ctx, [(-260 * s, -320 * s), (260 * s, -320 * s), (0, -520 * s)]); paint(ctx, hx("#8a3b2f"), INK, 5)
            ctx.rectangle(-50 * s, -170 * s, 100 * s, 170 * s); paint(ctx, hx("#6d4428"), INK, 4)
            for wx in (-150, 110):
                ctx.rectangle(wx * s, -260 * s, 80 * s, 70 * s); paint(ctx, hx("#ffd77a" if o["time"] != "day" else "#bfe4ff"), INK, 3)
    elif ty in ("sign", "banner", "text"):
        if ty == "text":
            _text(ctx, p["text"] or "…", 0, 0, 90 * s, hx(col or "#ffffff"), maxw=W * 0.9)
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
    elif ty == "heart":
        ctx.scale(s * 1.4, s * 1.4); ctx.new_path(); ctx.move_to(0, 60)
        ctx.curve_to(-140, -40, -60, -140, 0, -60); ctx.curve_to(60, -140, 140, -40, 0, 60); paint(ctx, hx(col or "#ff2e63"), INK, 4)
    elif ty == "star":
        pts = [(math.cos(k * math.pi / 5 - math.pi / 2) * (120 if k % 2 == 0 else 50) * s,
                math.sin(k * math.pi / 5 - math.pi / 2) * (120 if k % 2 == 0 else 50) * s) for k in range(10)]
        poly(ctx, pts); paint(ctx, hx(col or "#ffd23f"), INK, 4)
    elif ty in ("question", "exclamation"):
        _text(ctx, "?" if ty == "question" else "!", 0, 0, 300 * s, hx(col or "#ffd23f"))
    elif ty == "money":
        for k in range(4):
            ctx.rectangle(-160 * s, (-40 - k * 30) * s, 320 * s, 34 * s); paint(ctx, hx(col or "#6fbf73"), INK, 3)
        _text(ctx, "$", 0, -80 * s, 60 * s, hx("#1d5e2a"))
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
    elif ty == "cross":
        ctx.rectangle(-20 * s, -300 * s, 40 * s, 300 * s); paint(ctx, hx(col or "#8a5a36"), INK, 3)
        ctx.rectangle(-90 * s, -230 * s, 180 * s, 40 * s); paint(ctx, hx(col or "#8a5a36"), INK, 3)
    elif ty == "balloons":
        for k in range(3):
            bx, by = (-80 + k * 80) * s, (-420 - (k % 2) * 60 + math.sin(t * 2 + k) * 10) * s
            ctx.new_path(); ctx.move_to(0, 0); ctx.line_to(bx, by + 60 * s); stroke(ctx, INK, 2)
            ellipse(ctx, bx, by, 55 * s, 68 * s); paint(ctx, hx(["#ff6b8b", "#ffd23f", "#7bdff2"][k]), INK, 3)
    elif ty == "tree":
        ctx.rectangle(-25 * s, -260 * s, 50 * s, 260 * s); paint(ctx, hx("#6d4428"), INK, 3)
        ellipse(ctx, 0, -380 * s, 170 * s, 160 * s); paint(ctx, hx(col or ("#3f8f55" if o["time"] == "day" else "#1d3b2a")), INK, 3)
    elif ty in ("rain", "snow"):
        ctx.restore(); ctx.save()
        rnd = random.Random(int(t * 24) if ty == "rain" else 3)
        for _ in range(240 if ty == "rain" else 140):
            x, y = rnd.random() * W, (rnd.random() * H + (0 if ty == "rain" else t * 80)) % H
            if ty == "rain":
                ctx.move_to(x, y); ctx.line_to(x - 10, y + 34)
            else:
                ctx.new_sub_path(); ctx.arc(x + math.sin(t + y) * 10, y, 5, 0, 6.3)
        if ty == "rain":
            ctx.set_source_rgba(0.8, 0.85, 1, 0.45); ctx.set_line_width(2); ctx.stroke()
        else:
            ctx.set_source_rgba(1, 1, 1, 0.9); ctx.fill()
    elif ty in ("sun", "moon"):
        ctx.arc(0, 0, 80 * s, 0, 6.3); paint(ctx, hx("#fff3b0" if ty == "sun" else "#fff4c8"))
    elif ty == "lightning":
        if (t * 1.3) % 1 < 0.12:
            ctx.restore(); ctx.save(); ctx.rectangle(0, 0, W, H); ctx.set_source_rgba(1, 1, 1, 0.5); ctx.fill()
    elif ty == "spotlight":
        ctx.arc(0, 0, 300 * s, 0, 6.3); paint(ctx, hx("#fff3c0", 0.22))
    ctx.restore()


def render_custom(spec: dict, t: float, opts: dict | None = None) -> np.ndarray:
    """A picture the bot designed itself (spec from clean_spec), drawn in the show's style."""
    o = {"time": "day", "hour": 14, "minute": 0, "skin": "#8d5524", "scrubs": "#4a8fd6", "text": "", "seed": 0}
    o.update({k: v for k, v in (opts or {}).items() if v is not None})
    surf = cairo.ImageSurface(cairo.FORMAT_RGB24, res.WORLD_W, res.WORLD_H)   # owner rule: drawn sharp at full size
    ctx = cairo.Context(surf)
    ctx.scale(res.WORLD, res.WORLD)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND); ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    _bg_custom(ctx, spec.get("background", "plain"), t, o)
    for p in sorted(spec.get("parts", []), key=lambda p: p["y"]):      # far things first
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
