"""Turns a Make Nursing Click lesson script into the finished video.

Timeline: brand bumper -> Nurse Marsha's intro (teaching room) -> for each case: case card, hospital scenes,
"how it's tested" (narrator + subtitles), exam questions (read aloud, countdown, answer lights up, the why)
-> Marsha's "think like a nurse" recap -> end card (with the AI / study-use note).
Each line is voiced (each character's own voice), mouths follow the audio, everyone blinks and breathes,
listeners look at the speaker, the camera drifts. Dialogue shows in speech bubbles; teaching narration in
subtitles; whatever a line describes is drawn full-screen (engine/moments.py).
"""
from __future__ import annotations

import math
import random
import os
import re
import subprocess
import wave
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import clinical, moments, puppet, res, sets, sound, voices
from .story import NARRATOR, parse_clock
from .lesson import BANNED_VOICES, CLASSES, MARSHA, STAND_IN_VOICE

CLASS_NAMES = {k: v[0] for k, v in CLASSES.items()}

W, H = res.DESIGN_W, res.DESIGN_H     # every position below is in these design units (engine/res.py)
UI = res.OUTPUT                        # cards, captions and bubbles are drawn at this scale (1440p)
SR = voices.SR
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = os.path.join(ROOT, "assets", "fonts")
CHAR_H = 700
BRAND_DEEP, BRAND_MINT, BRAND_CORAL = (11, 60, 73), (127, 224, 201), (255, 107, 91)
GAP, NGAP = 0.28, 0.4
MAX_ON_SCREEN = 5                   # people in one scene (everyone who speaks comes first)
TEACH_TEXT_W = 1150                 # intro title width: ends well left of Marsha (she stands at 0.76 of the screen)
YOUR_CALL = 4.0                     # seconds the viewer gets to make the call in a case


@lru_cache(maxsize=128)
def font(name: str, size: int):
    """A font of `size` design pixels, drawn at full 1440p size (measure it through a Pen)."""
    return ImageFont.truetype(os.path.join(FONTS, name), max(1, round(size * UI)))


def _sc(v):
    """Design units -> UI pixels, for numbers, points and boxes."""
    if isinstance(v, (list, tuple)):
        return type(v)(_sc(x) for x in v) if isinstance(v, tuple) else [_sc(x) for x in v]
    return v * UI


class Pen:
    """ImageDraw that takes design units and draws at full 1440p size (owner rule: crystal clear on a big TV)."""

    def __init__(self, img):
        self.d = ImageDraw.Draw(img)

    def textlength(self, text, font):
        return self.d.textlength(text, font=font) / UI

    def text(self, xy, text, font, fill, stroke_width=0, stroke_fill=None):
        self.d.text(_sc(xy), text, font=font, fill=fill, stroke_width=round(stroke_width * UI), stroke_fill=stroke_fill)

    def rounded_rectangle(self, box, radius, fill=None, outline=None, width=1):
        self.d.rounded_rectangle(_sc(box), radius=radius * UI, fill=fill, outline=outline, width=round(width * UI))

    def rectangle(self, box, fill=None, outline=None, width=1):
        self.d.rectangle(_sc(box), fill=fill, outline=outline, width=round(width * UI))

    def ellipse(self, box, fill=None, outline=None, width=1):
        self.d.ellipse(_sc(box), fill=fill, outline=outline, width=round(width * UI))

    def polygon(self, pts, fill=None, outline=None, width=1):
        self.d.polygon(_sc(pts), fill=fill, outline=outline, width=round(width * UI))

    def line(self, pts, fill=None, width=1):
        self.d.line(_sc(pts), fill=fill, width=round(width * UI))

    def arc(self, box, start, end, fill=None, width=1):
        self.d.arc(_sc(box), start, end, fill=fill, width=round(width * UI))


def canvas(w, h, mode="RGBA"):
    """A transparent image of w x h design units at full 1440p size."""
    return Image.new(mode, (max(1, round(w * UI)), max(1, round(h * UI))), (0, 0, 0, 0) if mode == "RGBA" else 0)


_MEASURE = Pen(Image.new("RGB", (4, 4)))     # measuring text only


def dims(img) -> tuple[float, float]:
    """(width, height) of a card in design units."""
    return img.shape[1] / UI, img.shape[0] / UI


def scale_of(frame) -> float:
    """Pixels per design unit of a frame (WORLD before the camera, UI after it)."""
    return frame.shape[1] / W


def person(spec, pose, expr, mouth, blink, look, height, k, flip=False):
    """A character drawn at scale k; anchors in design units."""
    img, an = puppet.render(spec, pose, expr, mouth, blink, look, height * k, flip=flip)
    return img, {key: (v[0] / k, v[1] / k) for key, v in an.items()}


def hexrgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def paste(frame, rgba, x, y):
    """Alpha-paste an image drawn at the frame's own scale; x, y in design units."""
    k = scale_of(frame)
    paste_px(frame, rgba, x * k, y * k)


def paste_px(frame, rgba, x, y):
    """Alpha-paste at pixel position x, y."""
    h, w = rgba.shape[:2]
    x, y = int(round(x)), int(round(y))
    x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + w, frame.shape[1]), min(y + h, frame.shape[0])
    if x0 >= x1 or y0 >= y1:
        return
    src = rgba[y0 - y:y1 - y, x0 - x:x1 - x]
    a = src[..., 3:4].astype(np.uint16)
    dst = frame[y0:y1, x0:x1]
    dst[:] = ((src[..., :3].astype(np.uint16) * a + dst.astype(np.uint16) * (255 - a) + 127) // 255).astype(np.uint8)


def wrap(text, f, maxw, draw):
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=f) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


# ------------------------------------------------------------------ bubbles & cards
@lru_cache(maxsize=256)
def _tag(name: str) -> str:
    """Name on a speech bubble: "Nurse Marsha" -> "Marsha"; doctors and patients keep their title ("Dr. Reyes")."""
    if name.lower().startswith("dr"):
        return name
    if name.lower().startswith(("mr", "ms")):            # patients keep "Mrs. Alvarez"
        return name
    parts = [w for w in name.split() if w.lower() != "nurse"]
    return (parts or name.split())[0]


def bubble(text: str, shown: int, style: str, name: str, color: str, tail_dx: int, tail_up: bool):
    """Speech bubble image (RGBA) with only the first `shown` words visible. Returns (array, tail tip)."""
    words = text.split()
    size = 36 if len(words) < 30 else 31
    f = font("Inter-Bold.otf", size)
    d0 = _MEASURE
    lines = wrap(text, f, 640, d0)
    tw = int(max(d0.textlength(l, font=f) for l in lines))
    lh = int(size * 1.28)
    pad = 34 if style != "shout" else 70
    bw, bh = tw + 2 * pad, len(lines) * lh + 2 * pad - (8 if style != "shout" else -30)
    tail = 70
    total_h = bh + tail + 60
    img = canvas(bw + 40, total_h)
    ty0 = pad - 6 + (24 if style == "shout" else 0)
    d = Pen(img)
    ox, oy = 20, 46
    fill = (255, 255, 255, 250) if style != "thought" else (245, 248, 255, 245)
    edge = (20, 20, 24, 255)
    box = (ox, oy, ox + bw, oy + bh)
    cx = ox + bw / 2 + tail_dx
    cx = min(max(cx, ox + 40), ox + bw - 40)
    tip = (cx + (24 if tail_dx >= 0 else -24), oy + bh + tail)
    if style == "shout":
        pts = []
        n = 26
        for i in range(n):
            a = 2 * math.pi * i / n
            r = 1.0 if i % 2 == 0 else 0.88
            pts.append((ox + bw / 2 + math.cos(a) * (bw / 2 + 4) * r * 1.0, oy + bh / 2 + math.sin(a) * (bh / 2 + 4) * r * 1.0))
        d.polygon(pts, fill=fill, outline=edge, width=5)
        d.polygon([(cx - 20, oy + bh - 6), (cx + 20, oy + bh - 6), tip], fill=fill, outline=edge, width=5)
        d.polygon([(cx - 15, oy + bh - 12), (cx + 15, oy + bh - 12), (tip[0], tip[1] - 10)], fill=fill)
    elif style == "thought":
        d.rounded_rectangle(box, radius=min(bh // 2, 60), fill=fill, outline=edge, width=4)
        for k, r in enumerate((16, 11, 7)):
            px = cx + (tip[0] - cx) * (k + 1) / 3.2
            py = oy + bh + 10 + k * 22
            d.ellipse((px - r, py - r, px + r, py + r), fill=fill, outline=edge, width=3)
    else:
        d.rounded_rectangle(box, radius=min(bh // 2, 44), fill=fill, outline=edge,
                            width=4 if style == "say" else 3)
        d.polygon([(cx - 22, oy + bh - 4), (cx + 22, oy + bh - 4), tip], fill=fill, outline=edge, width=4)
        d.polygon([(cx - 17, oy + bh - 10), (cx + 17, oy + bh - 10), (tip[0], tip[1] - 9)], fill=fill)
        if style == "whisper":     # dashed look: punch gaps into the outline
            for x in range(ox + 20, ox + bw - 20, 26):
                d.line((x, oy, x + 10, oy), fill=fill, width=6)
                d.line((x, oy + bh, x + 10, oy + bh), fill=fill, width=6)
    # name tag in the character's color
    nf = font("Inter-ExtraBold.otf", 24)
    nw = int(d.textlength(name.upper(), font=nf)) + 28
    d.rounded_rectangle((ox + 18, oy - 34, ox + 18 + nw, oy + 4), radius=10, fill=hexrgb(color) + (255,))
    d.text((ox + 32, oy - 31), name.upper(), font=nf, fill=(255, 255, 255, 255))
    # text, word by word
    k = 0
    col = (25, 25, 30, 255) if style != "whisper" else (70, 70, 80, 255)
    for i, l in enumerate(lines):
        x = ox + pad
        for w in l.split():
            if k < shown:
                d.text((x, oy + ty0 + i * lh), w, font=f, fill=col)
            x += d.textlength(w + " ", font=f)
            k += 1
    arr = np.asarray(img)
    if not tail_up:
        return arr, tip
    return arr[::-1].copy(), (tip[0], total_h - tip[1])


@lru_cache(maxsize=64)
def big_card(text: str, sub: str = "", color: str = "#14A3A3", size: int = 120, maxw: int = 1600):
    """Big title card. Everything stays within maxw design units: the title wraps (and gets smaller past 3 lines),
    the colored line under it gets smaller until it fits."""
    d0 = _MEASURE
    while True:
        f = font("Inter-ExtraBold.otf", int(size * 0.8))
        lines = wrap(text.upper(), f, maxw - 120, d0)
        if len(lines) <= 3 or size <= 60:
            break
        size -= 6
    ss = 40
    while sub and ss > 22 and d0.textlength(sub.upper(), font=font("Inter-ExtraBold.otf", ss)) > maxw - 168:
        ss -= 2
    fs = font("Inter-ExtraBold.otf", ss)
    w = int(max([d0.textlength(l, font=f) for l in lines] + [d0.textlength(sub.upper(), font=fs) + 48 if sub else 0])) + 120
    h = len(lines) * int(size * 1.05) + (80 if sub else 0) + 60
    img = canvas(w, h)
    d = Pen(img)
    y = 20
    for l in lines:
        lw = d.textlength(l, font=f)
        d.text(((w - lw) / 2, y), l, font=f, fill=(255, 255, 255, 255), stroke_width=8, stroke_fill=(6, 38, 48, 255))
        y += int(size * 1.05)
    if sub:
        sw = d.textlength(sub.upper(), font=fs)
        d.rounded_rectangle(((w - sw) / 2 - 24, y + 4, (w + sw) / 2 + 24, y + 64), radius=12, fill=hexrgb(color) + (255,))
        d.text(((w - sw) / 2, y + 10 + (40 - ss) / 2), sub.upper(), font=fs, fill=(255, 255, 255, 255))
    return np.asarray(img)


@lru_cache(maxsize=64)
def lower_third(title: str, sub: str):
    f, fs = font("Inter-ExtraBold.otf", 40), font("Inter-Bold.otf", 26)
    d0 = _MEASURE
    w = int(max(d0.textlength(title.upper(), font=f), d0.textlength(sub.upper(), font=fs))) + 80
    img = canvas(w, 120)
    d = Pen(img)
    d.rectangle((0, 0, w, 120), fill=(12, 16, 30, 215))
    d.rectangle((0, 0, 12, 120), fill=BRAND_CORAL + (255,))
    d.text((34, 14), title.upper(), font=f, fill=(255, 255, 255, 255))
    d.text((36, 70), sub.upper(), font=fs, fill=BRAND_MINT + (255,))
    return np.asarray(img)


@lru_cache(maxsize=4)
def show_bug():
    f = font("Inter-ExtraBold.otf", 26)
    img = canvas(520, 60)
    d = Pen(img)
    d.rectangle((0, 8, 8, 52), fill=BRAND_CORAL + (230,))
    d.text((20, 14), "MAKE NURSING CLICK", font=f, fill=(255, 255, 255, 210),
           stroke_width=3, stroke_fill=(0, 0, 0, 160))
    return np.asarray(img)


def pages(words: list[str], limit: int) -> list[tuple[int, int]]:
    """Split a long line into short pages (bubble-sized), preferring to break after punctuation."""
    out, a, n = [], 0, len(words)
    while a < n:
        b = min(n, a + limit)
        if b < n:
            for k in range(b, a + max(4, limit // 2), -1):     # break after , . ! ? if possible
                if words[k - 1][-1:] in ",.!?;:":
                    b = k
                    break
        out.append((a, b))
        a = b
    return out


_HALO: dict = {}


def halo(img: np.ndarray, color: str) -> np.ndarray:
    """Soft glow in the character's color around their outline (cached per sprite)."""
    key = (id(img), color)
    if key not in _HALO:
        if len(_HALO) > 200:
            _HALO.clear()
        a = img[..., 3]
        small = cv2.resize(a, (a.shape[1] // 4, a.shape[0] // 4), interpolation=cv2.INTER_AREA)
        small = cv2.dilate(small, np.ones((5, 5), np.uint8))
        small = cv2.GaussianBlur(small, (0, 0), 4)
        glow = cv2.resize(small, (a.shape[1], a.shape[0]), interpolation=cv2.INTER_LINEAR).astype(np.float32)
        glow = np.clip(glow * 1.6, 0, 235).astype(np.uint8)
        out = np.zeros_like(img)
        out[..., :3] = hexrgb(color)
        out[..., 3] = glow
        _HALO[key] = (img, out)              # keep img alive so its id stays unique
    return _HALO[key][1]


def vignette_dim(frame, amount):
    if amount > 0:
        frame[:] = (frame.astype(np.uint16) * int(256 * (1 - amount)) >> 8).astype(np.uint8)


QUIZ_W, QUIZ_H = 1240, 900
QUIZ_NOTE_ROOM = 130          # the card's bottom stays free for the "Pause the video" note


def _quiz_layout(d, stem: str, options: tuple, sata: bool, scale: float):
    """Fonts and wrapped lines at one text size, and where the options end (bottom y)."""
    fq, fo = font("Inter-Bold.otf", round(44 * scale)), font("Inter-Bold.otf", round(36 * scale))
    q_step, o_step = round(56 * scale), round(46 * scale)
    stem_lines = wrap(stem, fq, QUIZ_W - 330, d)
    opt_lines = [wrap(o, fo, QUIZ_W - 304, d) for o in options]
    y = (150 if sata else 100) + q_step * len(stem_lines) + 22
    y += sum(round(34 * scale) + o_step * len(ls) + 16 for ls in opt_lines)
    return fq, fo, q_step, o_step, stem_lines, opt_lines, y


@lru_cache(maxsize=512)
def quiz_card(stem: str, options: tuple, answer: tuple, label: str, sata: bool, reveal: bool, seconds_left: int, total: int):
    """The exam question panel: stem, four options (A-D), countdown ring; after the reveal the right answers turn
    green with a check and the others fade. Owner rule: the WHOLE question and every option always show - a long
    question gets smaller letters (never cut off), leaving the bottom free for the pause note."""
    Wp, Hp = QUIZ_W, QUIZ_H
    img = canvas(Wp, Hp)
    d = Pen(img)
    d.rounded_rectangle((14, 14, Wp, Hp), radius=34, fill=(0, 0, 0, 90))
    d.rounded_rectangle((0, 0, Wp - 14, Hp - 14), radius=34, fill=BRAND_DEEP + (244,), outline=BRAND_MINT + (255,), width=4)
    size = 30                                               # the heading fits beside the countdown ring
    while size > 20 and d.textlength(label.upper(), font=font("Inter-ExtraBold.otf", size)) > Wp - 330:
        size -= 1
    fl = font("Inter-ExtraBold.otf", size)
    d.text((48, 36 + (30 - size) // 2), label.upper(), font=fl, fill=BRAND_MINT + (255,))
    if sata:
        fs = font("Inter-ExtraBold.otf", 30)
        tw = d.textlength("SELECT ALL THAT APPLY", font=fs)
        d.rounded_rectangle((48, 84, 48 + tw + 32, 130), radius=10, fill=BRAND_CORAL + (255,))
        d.text((64, 90), "SELECT ALL THAT APPLY", font=fs, fill=(255, 255, 255, 255))
    def tint(a: int, over=BRAND_DEEP) -> tuple:              # a solid color: a see-through one would let the room show in
        return tuple(round(c + (255 - c) * a / 255) for c in over) + (255,)
    scale = 1.0
    while True:
        fq, fo, q_step, o_step, stem_lines, opt_lines, bottom = _quiz_layout(d, stem, options, sata, scale)
        if bottom <= Hp - 14 - QUIZ_NOTE_ROOM or scale <= 0.55:
            break
        scale -= 0.03
    y = 150 if sata else 100
    for ln in stem_lines:
        d.text((48, y), ln, font=fq, fill=(255, 255, 255, 255))
        y += q_step
    y += 22
    for i, lines in enumerate(opt_lines):
        right = reveal and i in answer
        dim = reveal and i not in answer
        h = round(34 * scale) + o_step * len(lines)
        box = (48, y, Wp - 62, y + h)
        fill = (39, 174, 96, 255) if right else tint(14 if dim else 34)
        d.rounded_rectangle(box, radius=18, fill=fill, outline=tint(90 if not right else 255), width=3)
        r = min(28, h / 2 - 6)
        d.ellipse((98 - r, y + h / 2 - r, 98 + r, y + h / 2 + r), fill=tint(255 if not dim else 120))
        fl_ = font("Inter-ExtraBold.otf", round(40 * r / 28))
        letter = "ABCD"[i]
        lw = d.textlength(letter, font=fl_)
        d.text((98 - lw / 2, y + h / 2 - 25 * r / 28), letter, font=fl_, fill=BRAND_DEEP + (255,))
        for k, l in enumerate(lines):
            d.text((150, y + round(17 * scale) + k * o_step), l, font=fo, fill=tint(255 if not dim else 120))
        if right:
            cx, cy = Wp - 110, y + h / 2
            d.line([(cx - 18, cy), (cx - 4, cy + 14), (cx + 22, cy - 16)], fill=(255, 255, 255, 255), width=8)
        y += h + 16
    # countdown ring (top right)
    cx, cy, r = Wp - 130, 120, 70
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=tint(25), outline=tint(60), width=10)
    if not reveal:
        frac = seconds_left / max(1, total)
        d.arc((cx - r, cy - r, cx + r, cy + r), -90, -90 + 360 * frac, fill=BRAND_CORAL + (255,), width=12)
        txt = str(seconds_left)
    else:
        d.ellipse((cx - r + 6, cy - r + 6, cx + r - 6, cy + r - 6), fill=(39, 174, 96, 255))
        txt = "✓"
    fbig = font("Inter-ExtraBold.otf", 64)
    tw = d.textlength(txt, font=fbig)
    d.text((cx - tw / 2, cy - 40), txt, font=fbig, fill=(255, 255, 255, 255))
    return np.asarray(img)


@lru_cache(maxsize=256)
def subtitle(text: str, shown: int, width: int = 1500):
    """Narrator subtitle bar (used where the narrator teaches: 'how it's tested', the rationale)."""
    f = font("Inter-Bold.otf", 40)
    d0 = _MEASURE
    lines = wrap(text, f, width - 80, d0)[:3]
    h = 40 + 54 * len(lines)
    img = canvas(width, h)
    d = Pen(img)
    d.rounded_rectangle((0, 0, width - 1, h - 1), radius=22, fill=(6, 30, 38, 225))
    d.rectangle((0, 18, 8, h - 18), fill=BRAND_CORAL + (255,))
    k = 0
    for i, l in enumerate(lines):
        x = 40
        for w in l.split():
            d.text((x, 20 + i * 54), w, font=f, fill=(255, 255, 255, 255) if k < shown else (255, 255, 255, 70))
            x += d.textlength(w + " ", font=f)
            k += 1
    return np.asarray(img)


# ------------------------------------------------------------------ timeline
class Episode:
    def __init__(self, script: dict, bible: dict, fps: int = 24):
        self.s, self.b, self.fps = script, bible, fps
        self.chars = {c["id"]: c for c in list(bible["characters"]) + list(script.get("guests") or [])}
        self.sets = {st["id"]: st for st in bible["sets"]}
        self._quiz_bgs: dict = {}
        self._blurred: dict = {}
        self.hospital = bible.get("hospital", {}).get("name", "")
        self.events: list[dict] = []        # lines and cards in time order
        self.scenes: list[dict] = []        # visual blocks with start/end
        self.audio_parts: list[tuple] = []  # (t, array, gain)
        self.t = 0.0

    # -- building
    def _voice_of(self, who):
        if who == NARRATOR:
            return self.b.get("narrator_voice", "am_echo"), 1.0
        c = self.chars[who]
        voice = c.get("voice", "af_bella")
        return (STAND_IN_VOICE if voice in BANNED_VOICES else voice), c.get("speed", 1.0)

    # -- "show what is narrated": pick a set / characters for a narrator line
    _PLACE_WORDS = {"er bay": ("emergency", " er ", "triage", "ambulance", "trauma bay", "waiting room"),
                    "station": ("nurses' station", "nurses station", "desk", "charting", "computer"),
                    "patient": ("patient room", "bedside", "room 5", "in bed", "the patient"),
                    "med": ("med room", "medication room", "pyxis", "med cart", "dispensing"),
                    "hallway": ("hallway", "hall", "corridor"),
                    "labor": ("labor", "delivery", "l&d", "contraction"),
                    "peds": ("pediatric", "peds", "child", "toddler"),
                    "behavioral": ("behavioral", "psych unit", "mental health unit"),
                    "clinic": ("clinic", "community", "home visit", "health department"),
                    "conference": ("conference", "meeting", "huddle"),
                    "teaching": ("classroom", "lesson", "study")}

    def _show_for(self, ln: dict, block: dict):
        """(set id, [character ids]) the picture should show while the narrator speaks, or (None, None)."""
        show = ln.get("show") if isinstance(ln.get("show"), dict) else {}
        sid = show.get("set") if show.get("set") in self.sets else None
        chars = [c for c in (show.get("characters") or []) if c in self.chars]
        text = " " + ln["text"].lower() + " "
        if not chars:                         # characters named in the narration
            for c in self.chars.values():
                parts = [p.strip(".,").lower() for p in c["name"].split() if p.strip(".,").lower() not in ("dr", "nurse", "mr", "mrs", "ms")]
                if any(len(p) > 2 and re.search(rf"\b{re.escape(p)}\b", text) for p in parts):
                    chars.append(c["id"])
            chars = chars[:3]
        if not sid and block.get("kind") != "scene":   # a place named in the narration (a case stays in its own room)
            best, score = None, 0
            for st in self.sets.values():
                name = (st.get("name", "") + " " + st["id"].replace("_", " ")).lower()
                sc = 0
                for key, words in self._PLACE_WORDS.items():
                    if any(w in text for w in words) and (key in name or any(w in name for w in words)):
                        sc += 2 if key != "hospital" else 1
                if sc > score:
                    best, score = st["id"], sc
            if best and best != block.get("set"):
                sid = best
        on_stage = set(block.get("chars") or [])
        if block.get("kind") == "scene" and not sid and set(chars) <= on_stage:
            return None, None                 # already on screen: no cut
        if not sid and not chars:
            return None, None
        return sid or block.get("set"), chars or [c for c in block.get("chars", []) if c in self.chars][:3]

    def _line(self, ln: dict, block: dict):
        v, sp = self._voice_of(ln["who"])
        a, words = voices.speak(ln["text"], v, sp, ln.get("style", "say"))
        start = self.t + 0.05
        if ln.get("sfx"):
            fx = sound.sfx(ln["sfx"], len(self.events))
            self.audio_parts.append((max(0.0, start - 0.15), fx, 0.75))
            if ln["sfx"] in ("monitor_alarm", "phone_ring", "heartbeat"):
                start += min(1.0, len(fx) / SR * 0.5)
        self.audio_parts.append((start, a, 1.0))
        end = start + len(a) / SR
        ev = dict(ln, kind="line", start=start, end=end, words=[(w, start + s, start + e) for w, s, e in words],
                  mouth=voices.mouth_track(a, self.fps), block=block)
        # OWNER RULE: show what is narrated - the writer's "moment", or one found from the words
        mom = ln.get("moment") if ln.get("moment") in moments.MOMENTS else None
        if str(ln.get("moment") or "").startswith("pic:") and ln["moment"][4:] in (self.b.get("pictures") or {}):
            mom = ln["moment"]                     # a picture the bot designed itself
        if (mom == "lab_results" and not clinical.has_labs(ln["text"])) or (
                mom == "patient_bed" and block.get("kind") == "scene"):
            mom = None
        if ln["who"] == NARRATOR and not ln.get("no_moment"):
            if not mom and not (isinstance(ln.get("show"), dict) and ln["show"].get("set") in self.sets):
                mom = moments.pick_moment(ln["text"])
                if (mom == "lab_results" and not clinical.has_labs(ln["text"])) or (mom == "patient_bed" and block.get("kind") == "scene"):
                    mom = None                         # nothing to show on the board / the patient is already on screen
            if not mom:
                ev["show_set"], ev["show_chars"] = self._show_for(ln, block)
        ev["moment"] = mom                             # None: the scene itself stays on screen
        if mom:
            snd = (self.b["pictures"][mom[4:]]["spec"].get("sound") if mom.startswith("pic:") else moments.sound_for(mom))
            if not ln.get("sfx") and snd:
                self.audio_parts.append((max(0.0, start - 0.1), sound.sfx(snd, len(self.events)), 0.55))
        self.events.append(ev)
        self.t = end + (NGAP if ln["who"] == NARRATOR else GAP)
        return ev

    def _block(self, kind, set_id=None, time="day", chars=(), clock=None, **kw):
        hm = parse_clock(clock) or {"night": (2, 40), "evening": (19, 0)}.get(time, (10, 0))
        b = dict(kind=kind, set=set_id, time=time, chars=list(chars), start=self.t, hour=hm[0], minute=hm[1], **kw)
        self.scenes.append(b)
        return b

    def _close(self, b):
        b["end"] = self.t

    def build(self):
        """Make Nursing Click timeline: bumper -> Marsha's intro -> for each case: case card, scenes, how it's
        tested, exam questions (countdown + answer + why) -> Marsha's 'think like a nurse' recap -> end card."""
        s = self.s
        teach = "teaching_room" if "teaching_room" in self.sets else next(iter(self.sets))
        host = ["marsha"] if "marsha" in self.chars else []
        # 1. bumper
        b = self._block("bumper", teach, "day")
        self.audio_parts.append((0.0, sound.theme(5.0), 0.85))
        self.t = 4.2
        self._close(b)
        # 2. Marsha's intro
        classes = " · ".join(CLASS_NAMES.get(c, c) for c in s.get("classes", [])[:3])
        b = self._block("teach", teach, "day", host, card=(s["title"], classes), live=True, ambience="quiet")
        self.audio_parts.append((self.t, sound.sfx("whoosh"), 0.45))
        self.t += 2.6
        self._say_all(s.get("intro", []), b, host)
        self._close(b)
        # 3. cases
        for k, case in enumerate(s.get("cases", [])):
            b = self._block("casecard", teach, "day", card=(f"Case {k + 1}", case.get("title", "")),
                            sub=CLASS_NAMES.get(case.get("class"), ""))
            self.audio_parts.append((self.t, sound.sfx("whoosh", k + 3), 0.5))
            self.t += 2.8
            self._close(b)
            # OWNER RULE: the case plays out live; right after each decision, its NCLEX-style question - then the
            # story continues. No classroom cutaway.
            qs = case.get("questions", [])
            for i, sc in enumerate(case.get("scenes", [])):
                self._scene(sc, i)
                self.scenes[-1]["patient"] = (case.get("patient_char") or {}).get("id")
                for j, q in enumerate(qs):
                    if q.get("after_scene", 0) == i or (i == len(case["scenes"]) - 1 and q.get("after_scene", 0) > i):
                        self._question(q, k, j, case.get("class"), sc.get("set"))
        # 4. recap
        b = self._block("teach", teach, "day", host, card=("Marsha's key points" if s.get("website") else "Think like a nurse", ""),
                        live=True, ambience="quiet")
        self.audio_parts.append((self.t, sound.sfx("whoosh", 8), 0.45))
        self.t += 2.2
        self._say_all(s.get("recap", []), b, host)
        self._close(b)
        # 5. end card
        card = (("Study day done", "Download today's practice set and log your score") if s.get("website")
                else ("Subscribe", "Make Nursing Click · study nursing without the pain"))
        b = self._block("end", teach, "day", card=card)
        self.audio_parts.append((self.t, sound.theme(6.0), 0.8))
        self.t += 8.0
        self._close(b)
        self.total = self.t
        n_lines = sum(1 for e in self.events if e["kind"] == "line")
        print(f"[episode] timeline {self.total / 60:.1f} min, {n_lines} lines, "
              f"{sum(len(c.get('questions', [])) for c in s.get('cases', []))} exam questions")
        return self

    def _say_all(self, lines, b, host):
        state = {c: ("happy", "stand") for c in host}
        for ln in lines:
            if not str(ln.get("text", "")).strip():
                continue
            ln = dict(ln)
            if ln.get("who") not in self.chars:
                ln["who"] = NARRATOR
            if ln["who"] in state:
                state[ln["who"]] = (ln.get("expr", "happy"), ln.get("pose", "stand"))
            ev = self._line(ln, b)
            ev["state"] = dict(state)

    def _scene(self, sc: dict, i: int):
        st = self.sets.get(sc.get("set")) or next(iter(self.sets.values()))
        hm = parse_clock(sc.get("clock")) or (10, 0)
        time = "night" if hm[0] >= 21 or hm[0] < 6 else ("evening" if hm[0] >= 18 else "day")
        b = self._block("scene", st["id"], time, self._cast(sc),
                        clock=sc.get("clock"), title=st.get("name", ""), card_text=sc.get("card", ""),
                        ambience=st.get("ambience", "hospital"), live=True)
        self.audio_parts.append((self.t, sound.sfx("whoosh", i), 0.4))
        self.t += 1.0 + (1.4 if sc.get("card") else 0)
        state = {c: ("neutral", "stand") for c in b["chars"]}
        for ln in sc.get("lines", []):
            if not str(ln.get("text", "")).strip():
                continue
            if ln.get("who") not in self.chars:
                ln = dict(ln, who=NARRATOR)
            if ln["who"] != NARRATOR:
                state[ln["who"]] = (ln.get("expr", "neutral"), ln.get("pose", "stand"))
            ev = self._line(ln, b)
            ev["state"] = dict(state)
            if ln.get("pause"):                   # owner rule: the viewer makes the call before anyone answers
                ev["your_call"] = (self.t, self.t + YOUR_CALL)
                for k in range(int(YOUR_CALL)):
                    self.audio_parts.append((self.t + k, sound.sfx("tick", k), 0.35))
                self.t += YOUR_CALL
        self.t += 0.6
        self._close(b)

    def _cast(self, sc: dict) -> list[str]:
        """Who is on screen. Owner rule: everyone who speaks in the scene is there (no bubble without its person);
        people who only stand around fill the spots left, up to MAX_ON_SCREEN."""
        listed = [c for c in sc.get("characters", []) if c in self.chars]
        speakers = list(dict.fromkeys(ln.get("who") for ln in sc.get("lines", [])
                                      if ln.get("who") in self.chars and str(ln.get("text", "")).strip()))
        cast = [c for c in listed if c in speakers] + [c for c in speakers if c not in listed]
        cast = cast[:MAX_ON_SCREEN] + [c for c in listed if c not in cast][:max(0, MAX_ON_SCREEN - len(cast))]
        return sorted(cast, key=lambda c: (listed + speakers).index(c))      # the writer's left-to-right order

    def _question(self, q: dict, k: int, j: int, cls: str | None, set_id: str | None = None):
        """Exam question - owner rule: Nurse Marsha is shown beside the card; the narrator's voice reads the question,
        a countdown runs (pause if you need more time), the answer lights up and the narrator explains why."""
        letters = "ABCD"
        b = self._block("quiz", set_id if set_id in self.sets else next(iter(self.sets)), "day", q=q,
                        label=f"How it could show up on an exam · {CLASS_NAMES.get(cls, '')}".rstrip(" ·"))
        self.audio_parts.append((self.t, sound.sfx("elevator_ding", 2), 0.35))
        self.t += 1.0
        sata = q.get("type") == "sata"
        read = (q["stem"] + (" Select all that apply." if sata and "select all" not in q["stem"].lower() else "") + " " +
                " ".join(f"{letters[i]}: {o}." for i, o in enumerate(q["options"])))
        self._line({"who": NARRATOR, "text": read, "no_moment": True, "quiz": True}, b)
        b["cd_start"] = self.t
        cd = 10 if sata else 8
        for sec in range(cd):
            self.audio_parts.append((self.t + sec, sound.sfx("tick", sec), 0.5))
        self.t += cd
        b["reveal"] = self.t
        self.audio_parts.append((self.t, sound.sfx("elevator_ding"), 0.55))
        self.t += 0.6
        ans = " and ".join(letters[a] for a in q["answer"])
        self._line({"who": NARRATOR, "text": f"The answer is {ans}. {q.get('rationale', '')}", "no_moment": True, "quiz": True}, b)
        self.t += 1.0
        self._close(b)

    # -- audio
    def write_audio(self, path: str):
        n = int(self.total * SR) + SR
        mix = np.zeros(n, np.float32)
        for b in self.scenes:
            if b.get("live"):
                amb = sound.ambience(b.get("ambience", "hospital"), b["end"] - b["start"] + 1.0, hash(b["set"]) % 1000)
                fade = np.ones(len(amb), np.float32)
                k = min(len(amb) // 3, SR)
                fade[:k] = np.linspace(0, 1, k); fade[-k:] = np.linspace(1, 0, k)
                sound.place(mix, amb * fade * 1.4, b["start"])
        dlg = np.zeros(n, np.float32)
        for t, a, g in self.audio_parts:
            sound.place(dlg, a * g, t)
        mix += dlg
        peak = float(np.abs(mix).max()) or 1.0
        mix = mix / peak * 0.92
        with wave.open(path, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
            w.writeframes((np.clip(mix, -1, 1) * 32767).astype(np.int16).tobytes())

    # -- video
    def _bg(self, set_id, time, hour=None, minute=None, no_bed=False):
        if set_id is None or set_id not in self.sets:
            return np.full((res.WORLD_H, res.WORLD_W, 3), (14, 16, 28), np.uint8), None
        st = self.sets[set_id]
        spec = dict(st["spec"], time=time)
        if no_bed:                                 # a patient is in the scene's own bed: draw only that one
            spec["back"] = [p for p in spec.get("back", []) if p != "bed"]
            spec["id"] = set_id + "_nobed"
        if hour is not None:                       # the wall clock shows the story time
            spec.update(hour=int(hour), minute=int(minute or 0) // 5 * 5)
        spec.setdefault("id", set_id)
        return sets.render(spec, self.hospital)

    def _faces(self, b: dict, pos: dict, M, skip=None) -> list[tuple[float, float, float, float]]:
        """Screen boxes of every patient's face in this scene (in bed or standing), after the camera move."""
        boxes = []
        bedded = self._bedded(b)
        for c in b.get("chars", []):
            if c == skip or not self.chars.get(c, {}).get("guest") or c not in pos:
                continue
            x, feet = pos[c]
            if c in bedded:
                k = clinical.bed_height(self.chars[c]["spec"]) / 1000
                top = clinical.BED_TOP + 70 - ((puppet.OY + 600) * k - 15) + (puppet.OY - 30) * k
                size, x = k * 300, min(max(x, 520), W - 520)
            else:
                tall = CHAR_H * (clinical.CHILD_SIZE if self.chars[c]["spec"].get("child") else 1)
                top, size = feet - tall * 0.98, tall * 0.27
            x0, x1 = M[0, 0] * (x - size / 2) + M[0, 2], M[0, 0] * (x + size / 2) + M[0, 2]
            y0, y1 = M[1, 1] * top + M[1, 2], M[1, 1] * (top + size) + M[1, 2]
            boxes.append((x0 - 20, y0 - 20, x1 + 20, y1 + 20))
        return boxes

    def _clear_faces(self, b, pos, M, bx, by, w, h, mx, standing=None):
        """OWNER RULE: a speech bubble never covers a patient's face - it moves to the side of the face."""
        faces = self._faces(b, pos, M, standing)       # a standing speaker: the bubble sits above their own head

        def hits(x, y):
            return any(x < f[2] and x + w > f[0] and y < f[3] and y + h > f[1] for f in faces)
        if not hits(bx, by):
            return bx, by
        for f in faces:                                # to the side: right of the face first, then left
            for x in (f[2] + 10, f[0] - w - 10):
                if 10 <= x <= W - w - 10 and not hits(x, by):
                    return x, by
        return bx, 10 if not hits(bx, 10) else by

    BED_SETS = {"patient_room", "er_bay", "labor_room", "peds_room", "nursing_home_room", "rehab_room"}

    def _bedded(self, b: dict) -> set:
        """Patients (guests in a gown) on screen in a room with a bed: they are drawn sitting up in it."""
        if b.get("kind") != "scene" or b.get("set") not in self.BED_SETS:
            return set()
        return {c for c in b.get("chars", []) if self.chars.get(c, {}).get("guest")}

    def _positions(self, chars, kind, block_kind="", bedded=()):
        """Where everyone stands. OWNER RULE: nobody who speaks is hidden - with a patient in bed, the others stand in the
        free space beside the bed, in the writer's left-to-right order."""
        n = len(chars)
        bed = next((c for c in chars if c in bedded), None)
        if bed and n > 1:
            i = chars.index(bed)
            left, right = chars[:i], chars[i + 1:]
            if len(left) > 2 or len(right) > 2 or not left or not right:      # the bed goes to one side
                on_left = len(right) >= len(left)
                x, others = (520, left + right) if on_left else (W - 520, left + right)
                m = len(others)
                edge = 250 if m < 3 else 170                     # clear of the screen edge, also when the camera moves in
                a, z = (1060, W - edge) if on_left else (edge, W - 1060)
                xs = [(a + z) / 2] if m == 1 else [a + (z - a) * j / (m - 1) for j in range(m)]
                return {bed: (x, 1060)} | {c: (int(p), 1060) for c, p in zip(others, xs)}
            side = {1: [310], 2: [185, 440]}
            return ({bed: (W // 2, 1060)} | {c: (p, 1060) for c, p in zip(left, side[len(left)])}
                    | {c: (W - p, 1060) for c, p in zip(right, reversed(side[len(right)]))})
        xs = {1: [0.5], 2: [0.33, 0.67], 3: [0.22, 0.5, 0.78], 4: [0.16, 0.39, 0.61, 0.84],
              5: [0.11, 0.305, 0.5, 0.695, 0.89]}.get(n, [])
        if block_kind == "teach" and n == 1:
            xs = [0.76]                               # Marsha stands to the right of the title card, never under it
        feet = 1060 if kind != "car" else 1240
        return {c: (int(W * x), feet) for c, x in zip(chars, xs)}

    @staticmethod
    def _camera(world: np.ndarray, z: float, tx: float, ty: float) -> np.ndarray:
        """The full-size world picture -> the 1440p output frame. The camera is the design-unit move
        screen = z * point + (tx, ty); drawn from the bigger world picture it is always a shrink
        (owner rule: never stretched - res.HEADROOM covers the biggest zoom in the show)."""
        a = z * res.OUTPUT / scale_of(world)
        M = np.float32([[a, 0, res.OUTPUT * tx], [0, a, res.OUTPUT * ty]])
        return cv2.warpAffine(world, M, (res.OUT_W, res.OUT_H), flags=cv2.INTER_AREA if a < 0.999 else cv2.INTER_LINEAR,
                              borderMode=cv2.BORDER_REPLICATE)

    def render(self, out_mp4: str, wav: str, seconds: float | None = None):
        dur = min(self.total, seconds) if seconds else self.total
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{res.OUT_W}x{res.OUT_H}",
               "-r", str(self.fps), "-i", "-", "-i", wav, "-t", f"{dur:.2f}",
               "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",   # owner rule: max quality
               "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
               "-movflags", "+faststart", out_mp4]
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        nframes = int(dur * self.fps)
        bi = li = 0
        lines = [e for e in self.events if e["kind"] == "line"]
        for fi in range(nframes):
            t = fi / self.fps
            while bi + 1 < len(self.scenes) and t >= self.scenes[bi + 1]["start"]:
                bi += 1
            while li + 1 < len(lines) and t >= lines[li + 1]["start"]:
                li += 1
            hold = lines[li].get("your_call", (0, 0))[1] if lines else 0
            ln = lines[li] if lines and lines[li]["start"] <= t <= max(lines[li]["end"] + 0.6, hold) and lines[li]["block"] is self.scenes[bi] else None
            p.stdin.write(self.frame(t, self.scenes[bi], ln).tobytes())
            if fi % (self.fps * 60) == 0:
                print(f"[render] {t / 60:.1f}/{dur / 60:.1f} min")
        p.stdin.close()
        if p.wait() != 0:
            raise RuntimeError("ffmpeg failed")

    def _moment_frame(self, t: float, b: dict, ln: dict) -> np.ndarray:
        """Full-screen moment (engine/moments.py) while the narrator describes it, with a slow push-in."""
        host = self.chars.get("marsha", {}).get("spec", {})
        k = abs(hash(ln["text"])) % 997
        opts = {"time": b.get("time", "day"), "hour": b.get("hour", 10), "minute": b.get("minute", 0),
                "skin": moments.SKINS[k % len(moments.SKINS)] if ln["moment"] in ("patient_bed", "iv_drip", "stretcher") else host.get("skin", "#6b4128"),
                "scrubs": host.get("top", "#5b8fd6"), "text": ln["text"] if ln.get("who") != NARRATOR else "",
                "caller": ln.get("caller"), "seed": k, "cast": {c: v["spec"] for c, v in self.chars.items() if not c.startswith("patient")},
                "here": [c for c in (b.get("chars") or []) if isinstance(c, str)], "hospital": (self.hospital or "").upper()}
        sick = self.chars.get(b.get("patient"), {}).get("spec")
        if sick and ln["moment"] in ("patient_bed", "iv_drip", "stretcher"):
            opts["skin"], opts["patient"] = sick["skin"], sick     # the case's own patient, not a stranger
        opts["vitals"] = clinical.vitals([e["text"] for e in self.events if e.get("block") is b and e.get("text") and e["start"] <= ln["start"]])
        lt = max(0.0, t - ln["start"] + 0.2)
        if ln["moment"] in clinical.SCENES or ln["moment"] in clinical.BOARDS:
            # OWNER RULE: real hospital, whole people - the case's own nurse and patient in the show's set
            set_id = clinical.SCENES.get(ln["moment"], ("teaching_room",))[0]
            if b.get("set") in clinical.ELDER_SETS and set_id in ("patient_room", "er_bay"):
                set_id = b["set"]                               # the case is at the nursing home: stay there
            opts["elder"] = b.get("set") in clinical.ELDER_SETS
            sid = set_id if set_id in self.sets else b.get("set")
            if clinical.SCENES.get(ln["moment"], ("", ""))[1] == "bed" and sid in self.sets:   # one bed only: the clinical one
                spec = dict(self.sets[sid]["spec"], time=b.get("time", "day"), id=sid + "_nobed")
                spec["back"] = [p for p in spec.get("back", []) if p != "bed"]
                bg, _ = sets.render(spec, self.hospital)
            else:
                bg, _ = self._bg(sid, b.get("time", "day"), b.get("hour"), b.get("minute"))
            nurse_id = next((c for c in (b.get("chars") or []) if c in self.chars and not c.startswith(("dr_", "patient"))), "marsha")
            if ln["moment"] in clinical.BOARDS:
                nurse_id = "marsha"
            opts["seed"] = int(b.get("start", 0) * 10)          # the same patient through the whole case
            opts["patient"] = self.chars.get(b.get("patient"), {}).get("spec")     # the case's own patient, never a stranger
            opts["text"] = opts["said"] = ln["text"]               # the numbers said are the numbers shown, narrator too
            f = clinical.compose(ln["moment"], lt, opts, bg, self.chars.get(nurse_id, self.chars.get("marsha"))["spec"])
        elif ln["moment"].startswith("pic:"):
            pic = self.b["pictures"][ln["moment"][4:]]
            f = moments.render_custom(pic["spec"], lt, dict(opts, desc=pic.get("desc", "")))
        else:
            f = moments.render(ln["moment"], lt, opts)
        # OWNER RULE: the same picture never looks the same twice - each line gets its own camera:
        # a different starting zoom, focus point and direction (push in or pull back)
        cr = random.Random(k * 31 + 7)
        z0, cx, cy = cr.uniform(1.0, 1.1), W / 2 + cr.uniform(-110, 110), H / 2 + cr.uniform(-60, 60)
        z = z0 + (0.05 if cr.random() < 0.7 else -0.04) * min(1.0, lt / 6.0)
        z = max(1.0, z)
        f = self._camera(f, z, cx - cx * z, cy - cy * z)
        if b["kind"] == "scene":
            paste(f, show_bug(), 30, 26)
        return f

    def _quiz_frame(self, t: float, b: dict, ln: dict | None) -> np.ndarray:
        if b["set"] not in self._quiz_bgs:                 # the blurred room behind the card, made once per room
            bg, _ = self._bg(b["set"], "day")
            out = cv2.resize(bg, (res.OUT_W, res.OUT_H), interpolation=cv2.INTER_AREA)
            out = cv2.GaussianBlur(out, (0, 0), 8 * UI)
            vignette_dim(out, 0.25)
            self._quiz_bgs[b["set"]] = out
        f = self._quiz_bgs[b["set"]].copy()
        q = b["q"]
        cd_start, reveal = b.get("cd_start", b["end"]), b.get("reveal", b["end"])
        total = int(round(reveal - cd_start)) or 8
        left = total if t < cd_start else max(0, int(math.ceil(reveal - t)))
        card = quiz_card(q["stem"], tuple(q["options"]), tuple(q["answer"]), b.get("label", "Exam question"),
                         q.get("type") == "sata", t >= reveal, left, total)
        slide = max(0.0, 1 - (t - b["start"]) / 0.4)
        card_w, card_h = dims(card)
        paste(f, card, 60 - slide * 300, (H - card_h) // 2 - 40)
        if MARSHA in self.chars:               # owner rule: Marsha is shown beside every exam question (narrator's voice)
            pose = "point" if t < cd_start else ("clipboard" if t < reveal else "stand")
            expr = "neutral" if t < reveal else "happy"
            img, an = person(self.chars[MARSHA]["spec"], pose, expr, 0, ((t % 3.3) < 0.12), -0.6, 860, UI, flip=True)
            paste(f, img, 1610 - an["feet"][0], 1100 - an["feet"][1])
        if cd_start <= t < reveal:
            c = subtitle("Pause the video if you need more time", 99, 760)
            cy = (H - card_h) // 2 - 40                                # inside the card's empty bottom, under the options
            paste(f, c, 60 + 36, cy + card_h - dims(c)[1] - 30)
        if ln and t >= reveal and t <= ln["end"] + 0.6:     # the 'why' as subtitles
            self._subtitle(f, ln, t, y=H - 230, width=1240, x=60)
        return f

    def _subtitle(self, f, ln, t, y=860, width=1500, x=None):
        shown = max(1, sum(1 for _, st, _ in ln["words"] if st <= t + 0.05))
        words = ln["text"].split()
        pg = pages(words, 22)
        a, bnd = next(((a, b_) for a, b_ in pg if shown <= b_), pg[-1])
        img = subtitle(" ".join(words[a:bnd]), min(shown - a, bnd - a), width)
        paste(f, img, (W - width) // 2 if x is None else x, y)

    def frame(self, t: float, b: dict, ln: dict | None) -> np.ndarray:
        if b["kind"] == "quiz":
            return self._quiz_frame(t, b, ln)
        if ln and ln.get("show_set") and ln["start"] - 0.2 <= t <= ln["end"] + 0.3 and ln["show_set"] in self.sets:
            b = dict(b, set=ln["show_set"], chars=ln.get("show_chars") or [], live=True, title=self.sets[ln["show_set"]].get("name", ""),
                     start=ln["start"] - 3.3, card_text="")      # start offset: no lower-third, no entry slide
        kind = b["kind"]
        if ln and ln.get("moment") and ln["start"] - 0.2 <= t <= ln["end"] + 0.3:
            try:
                return self._moment_frame(t, b, ln)
            except Exception as e:               # a picture that fails to draw never stops the episode
                print(f"[moments] '{ln['moment']}' could not be drawn ({e}) - showing the scene instead")
                ln["moment"] = None                  # don't try this picture again for the rest of the line
        bedded = self._bedded(b)
        bg, fg = self._bg(b["set"], b["time"], b.get("hour"), b.get("minute"), no_bed=bool(bedded))
        f = bg.copy()
        lt = t - b["start"]
        speaker = ln["who"] if ln else None
        cam_target = None
        live = bool(b.get("live")) and b["set"] in self.sets
        if live:
            pos = self._positions(b["chars"], self.sets[b["set"]]["spec"].get("kind"), b["kind"], bedded)
            state = (ln or {}).get("state") or {c: ("neutral", "stand") for c in b["chars"]}
            for idx, c in enumerate(b["chars"]):
                if c not in self.chars or c not in pos:
                    continue
                x, feet = pos[c]
                expr, pose = state.get(c, ("neutral", "stand"))
                talking = speaker == c and ln["start"] <= t <= ln["end"]
                mouth = 0
                if talking:
                    k = int((t - ln["start"]) * self.fps)
                    mouth = int(ln["mouth"][min(k, len(ln["mouth"]) - 1)])
                if c in bedded:                        # owner rule: a patient in bed sits up in it, never stands on it
                    tx = pos.get(speaker, (W / 2, 0))[0] if speaker and speaker != c and speaker in pos else x - 400
                    clinical.patient_in_scene(f, self.chars[c]["spec"], int(min(max(x, 520), W - 520)), t, expr, mouth,
                                              max(-1.0, min(1.0, (tx - x) / 500)))
                    continue
                if ln and ln.get("style") == "thought" and speaker == c:
                    mouth = 0
                blink = ((t + idx * 1.3) % 3.7) < 0.13
                tx = pos.get(speaker, (W / 2, 0))[0] if speaker and speaker != c and speaker in pos else W / 2
                look = max(-1.0, min(1.0, (tx - x) / 500))
                img, an = person(self.chars[c]["spec"], pose, expr, mouth, blink, look,
                                 CHAR_H * (clinical.CHILD_SIZE if self.chars[c]["spec"].get("child") else 1), scale_of(f))
                bob = math.sin(t * (7 if talking else 1.6) + idx) * (5 if talking else 2.5)
                enter = max(0.0, 1 - lt / 0.35) if lt < 0.35 else 0
                someone_else = speaker and speaker != NARRATOR and speaker != c and speaker in pos
                if speaker == c:                       # who is talking: a soft halo in their color
                    paste(f, halo(img, self.chars[c].get("color", "#b3202b")),
                          x - an["feet"][0] + (enter * (-300 if x < W / 2 else 300)), feet - an["feet"][1] + bob)
                elif someone_else:                     # everyone else steps back a little
                    img = img.copy()
                    img[..., :3] = (img[..., :3].astype(np.uint16) * 190 >> 8).astype(np.uint8)
                paste(f, img, x - an["feet"][0] + (enter * (-300 if x < W / 2 else 300)), feet - an["feet"][1] + bob)
                if talking or (speaker == c):
                    cam_target = (x, feet - CHAR_H * 0.85)
        elif kind in ("bumper", "casecard", "end"):            # the blurred room behind a card, made once per room
            key = (b["set"], b["time"], b.get("hour"), b.get("minute"))
            if key not in self._blurred:
                blur = cv2.GaussianBlur(f, (0, 0), 9 * scale_of(f))
                vignette_dim(blur, 0.5)
                self._blurred[key] = blur
            f = self._blurred[key].copy()
        if fg is not None and live:
            paste(f, fg, 0, 0)
        # camera: slow drift, push in on big moments
        z = 1.0 + 0.035 * (0.5 - 0.5 * math.cos(min(1.0, lt / 12.0) * math.pi))
        cx, cy = W / 2, H / 2
        if ln and live and (ln.get("style") == "shout" or ln.get("expr") in ("shocked", "angry", "crying")) and cam_target:
            k = min(1.0, (t - ln["start"]) / 0.5)
            z += 0.12 * k
            cx += (cam_target[0] - cx) * 0.5 * k
            cy += (cam_target[1] - cy) * 0.3 * k
        M = np.float32([[z, 0, W / 2 - cx * z], [0, z, H / 2 - cy * z]])   # the camera in design units (bubbles, faces)
        f = self._camera(f, z, M[0, 2], M[1, 2])                           # world -> 1440p, always a shrink
        # overlays
        if kind == "scene":
            paste(f, show_bug(), 30, 26)
            if lt < 3.2:
                hh = b.get("hour", 10)
                clock_txt = f"{(hh % 12) or 12}:{b.get('minute', 0):02d} {'AM' if hh < 12 else 'PM'} · "
                lt3 = lower_third(b.get("title", ""), clock_txt + {"night": "Night", "evening": "Evening"}.get(b["time"], "Day") +
                                  (" · " + self.hospital if self.sets[b["set"]]["spec"].get("kind") == "hospital" else ""))
                paste(f, lt3, 0 if lt > 0.3 else -dims(lt3)[0] * (1 - lt / 0.3), 860)
            if b.get("card_text") and 0.2 < lt < 2.6:
                c = big_card(b["card_text"], "", size=110)
                cw, ch = dims(c)
                paste(f, c, (W - cw) / 2, (H - ch) / 2 - 80)
        if kind == "bumper":
            c = big_card("Make Nursing Click", "study nursing without the pain", size=150, maxw=1260)   # left of Marsha
            if "marsha" in self.chars:
                img, an = person(self.chars["marsha"]["spec"], "wave" if lt < 2.4 else "stand", "happy", 0,
                                 ((t % 3.1) < 0.12), -0.5, 840, UI)
                paste(f, img, 1500 - an["feet"][0], 1110 - an["feet"][1])
            paste(f, c, 80, (H - dims(c)[1]) / 2 - 40 + max(0, 1 - lt / 0.5) * 60)
        if "card" in b and kind not in ("scene", "bumper"):
            title, sub = b["card"]
            show = kind in ("casecard", "end") or lt < {"teach": 2.55}.get(kind, 2.0)   # title clears before the first word
            if show:
                if kind == "casecard":
                    sub = " · ".join(x for x in (b.get("sub"), sub) if x)
                    c = big_card(title, sub, size=150)
                elif kind == "teach":                  # owner rule: the title stays left of Marsha, never over her
                    c = big_card(title, sub, size=100, maxw=TEACH_TEXT_W)
                else:
                    c = big_card(title, sub, size=120)
                cw, ch = dims(c)
                if kind == "teach":
                    paste(f, c, max(30, (TEACH_TEXT_W - cw) / 2 + 30), (H - ch) / 2 - 120)
                else:
                    paste(f, c, (W - cw) / 2, (H - ch) / 2)
            if kind == "end":
                note = subtitle("Lessons are made with AI tools for study purposes only. Always follow your program and facility policies.", 999, 1300)
                paste(f, note, (W - 1300) // 2, H - 170)
        if ln and ln.get("your_call") and ln["your_call"][0] - 0.3 <= t <= ln["your_call"][1]:
            a0, a1 = ln["your_call"]
            left = max(1, int(math.ceil(a1 - t)))
            c = big_card("Your call", f"{left}", color="#FF6B5B", size=120)
            paste(f, c, (W - dims(c)[0]) / 2, 120)
        # dialogue / narration
        if ln and t <= ln["end"] + 0.6:
            shown = sum(1 for _, s, _ in ln["words"] if s <= t + 0.05)
            shown = max(shown, 1)
            words = ln["text"].split()
            limit = 24 if ln["who"] == NARRATOR else 14
            pg = pages(words, limit)
            a, bnd = next(((a, b_) for a, b_ in pg if shown <= b_), pg[-1])
            more = bnd < len(words)
            text = " ".join(words[a:bnd]) + (" …" if more else "")
            shown = min(shown - a, bnd - a) + (1 if more and shown >= bnd else 0)
            if ln["who"] == NARRATOR:                  # the narrator is heard and read (subtitles)
                self._subtitle(f, ln, t)
            elif live:
                c = self.chars[ln["who"]]
                pos = self._positions(b["chars"], self.sets[b["set"]]["spec"].get("kind"), b["kind"], self._bedded(b))
                x, feet = pos.get(ln["who"], (W // 2, 1060))
                head_top = feet - CHAR_H * 0.98 * (clinical.CHILD_SIZE if c["spec"].get("child") else 1)
                mx = M[0, 0] * x + M[0, 2]
                my = M[1, 1] * (head_top + CHAR_H * 0.05) + M[1, 2]
                img, tip = bubble(text, shown, ln.get("style", "say"), _tag(c["name"]), c.get("color", "#b3202b"),
                                  0, False)
                iw, ih = dims(img)
                bx = min(max(mx - tip[0], 20), W - iw - 20)
                if abs(bx + tip[0] - mx) > 4:              # pushed in from the edge: the tail still points at the speaker
                    img, tip = bubble(text, shown, ln.get("style", "say"), _tag(c["name"]), c.get("color", "#b3202b"),
                                      int(mx - bx - iw / 2), False)
                by = max(my - tip[1] - 30, 70)
                if ln["who"] in self._bedded(b):       # patient in bed: bubble beside the head, tail pointing at the mouth
                    bk = clinical.bed_height(c["spec"]) / 1000
                    right = mx + 120 + iw < W - 20
                    img, tip = bubble(text, shown, ln.get("style", "say"), _tag(c["name"]), c.get("color", "#b3202b"),
                                      int((-1 if right else 1) * (iw / 2 - 70)), False)
                    iw, ih = dims(img)
                    tx, ty = mx + (70 if right else -70), clinical.BED_TOP + 70 - int((puppet.OY + 600) * bk) + int(298 * bk)
                    bx, by = tx - tip[0], max(10, ty - tip[1])
                bx, by = self._clear_faces(b, pos, M, bx, by, iw, ih, mx,
                                           None if ln["who"] in self._bedded(b) else ln["who"])
                paste(f, img, bx, by)
        return f


# ------------------------------------------------------------------ thumbnail
def _px_font(name: str, size: int):
    return ImageFont.truetype(os.path.join(FONTS, name), size)


def thumbnail(script: dict, bible: dict, out_jpg: str):
    """Brand thumbnail: a case's hospital room behind, Nurse Marsha big on the right, 2-4 punchy words, an
    NCLEX-style tag, the MNC badge."""
    chars = {c["id"]: c for c in bible["characters"]}
    sc = script["scenes"][0] if script.get("scenes") else None
    st = next((x for x in bible["sets"] if sc and x["id"] == sc.get("set")), bible["sets"][0])
    bg, _ = sets.render(dict(st["spec"], time="day"), bible.get("hospital", {}).get("name", ""))
    arr = np.asarray(Image.fromarray(bg).filter(ImageFilter.GaussianBlur(5)).resize((1280, 720))).copy()
    vignette_dim(arr, 0.35)
    grad = np.linspace(0.85, 0.0, 760)[None, :, None]            # teal wash behind the words
    arr[:, :760] = (arr[:, :760] * (1 - grad) + np.array(BRAND_DEEP) * grad).astype(np.uint8)
    if "marsha" in chars:
        a, an = puppet.render(chars["marsha"]["spec"], "point", "happy", 1, False, -0.6, 1180, flip=True)
        paste_px(arr, a, 1010 - an["feet"][0], 720 + 510 - an["feet"][1])
    im = Image.fromarray(arr)
    d = ImageDraw.Draw(im)                                       # the thumbnail is laid out in its own 1280x720 pixels
    font = _px_font
    text = str((script.get("youtube") or {}).get("thumb_text") or script["title"]).upper()
    f = font("Inter-ExtraBold.otf", 104)
    lines = wrap(text, f, 680, d)[:3]
    y = 120 if len(lines) < 3 else 70
    for i, l in enumerate(lines):
        d.text((48, y), l, font=f, fill=BRAND_MINT if i == len(lines) - 1 else (255, 255, 255), stroke_width=8,
               stroke_fill=(4, 24, 30))
        y += 116
    ef = font("Inter-ExtraBold.otf", 36)
    tag = "NCLEX-STYLE CASE"
    w = d.textlength(tag, font=ef)
    d.rounded_rectangle((48, 600, 48 + w + 40, 660), radius=12, fill=BRAND_CORAL)
    d.text((68, 610), tag, font=ef, fill=(255, 255, 255))
    d.ellipse((1150, 28, 1250, 128), fill=BRAND_DEEP, outline=BRAND_MINT, width=5)
    mf = font("Inter-ExtraBold.otf", 34)
    mw = d.textlength("MNC", font=mf)
    d.text((1200 - mw / 2, 56), "MNC", font=mf, fill=(255, 255, 255))
    im.convert("RGB").save(out_jpg, quality=90)
    return out_jpg


# ------------------------------------------------------------------ vertical Short
def short(mp4: str, start: float, length: float, title: str, out: str) -> str:
    def esc(x):
        return x.replace("\\", "\\\\").replace(":", "\\:").replace("'", "’").replace("%", "\\%")
    fint = os.path.join(FONTS, "Inter-ExtraBold.otf")
    vf = ("[0:v]split[a][b];[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=30:2,eq=brightness=-0.2[bg];"
          "[b]scale=-2:1080:flags=lanczos,crop=1080:1080:(iw-1080)/2*0.15:0[fg];[bg][fg]overlay=0:420,"
          f"drawtext=fontfile='{fint}':text='{esc(title.upper()[:34])}':fontsize=70:fontcolor=white:borderw=6:bordercolor=0x0B3C49:x=(w-tw)/2:y=220,"
          f"drawtext=fontfile='{fint}':text='FULL LESSON ON THE CHANNEL':fontsize=44:fontcolor=white:box=1:boxcolor=0xFF6B5B@1:boxborderw=18:x=(w-tw)/2:y=1600[v]")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{max(0, start):.2f}", "-t", f"{length:.2f}", "-i", mp4,
                    "-filter_complex", vf, "-map", "[v]", "-map", "0:a", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                    "-c:a", "aac", "-b:a", "160k", "-af", f"afade=t=in:d=0.4,afade=t=out:st={length - 1.0:.2f}:d=1.0",
                    "-movflags", "+faststart", out], check=True)
    return out


SHORT_MIN, SHORT_MAX = 75.0, 170.0     # owner rule: long enough to understand; YouTube Shorts and IG Reels allow 3:00


def short_window(ep: "Episode", which: int = 0, cap: float = SHORT_MAX) -> tuple[float, float]:
    """A Short = one whole mini-case a viewer can follow cold: the case card, the hospital scene where the question
    comes up, "Your call", the answer and the why, then one exam question with its rationale.
    Runs SHORT_MIN..cap seconds (cap 90 for Facebook's Reels API); cut at a block edge so no line is chopped."""
    blocks = ep.scenes
    cards = [i for i, b in enumerate(blocks) if b["kind"] == "casecard"]
    if not cards:
        q = [b for b in blocks if b["kind"] == "quiz"]
        if not q:
            return 0.0, min(cap, 60.0)
        b = q[min(which, len(q) - 1)]
        return b["start"], min(cap, b["end"] - b["start"])
    i0 = cards[min(which, len(cards) - 1)]
    start, end = blocks[i0]["start"], blocks[i0]["end"]
    for b in blocks[i0 + 1:]:
        if b["kind"] in ("casecard", "teach", "end"):
            break
        if b["end"] - start > cap:
            break
        end = b["end"]
        if b["kind"] == "quiz" and end - start >= SHORT_MIN:
            break                               # one question answered is a complete Short
    return start, max(min(cap, end - start), min(cap, SHORT_MIN))
