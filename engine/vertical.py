"""The vertical edition of a lesson: one full 9:16 mini-case (up to 2:50) for Instagram Reels and YouTube Shorts.

OWNER RULE (Dec 22, 2026): framed for a tall screen, never the wide video shrunk into the middle. People are staged two at a
time so nobody is cut off, captions are big, and the title and every word stay clear of Instagram's and YouTube's buttons.

It reuses the lesson's own voices and timing (episode.Episode), so nothing is recorded twice:
  hook (Marsha asks) -> the hospital scene up to "your call" -> the exam question with countdown, answer and why -> where to
  find the full lesson. Layout in pixels of the 1080 x 1920 picture:
    0-215      kept empty (the app's own top bar)
    225-405    the title            (also inside the 3:4 crop of the Instagram profile grid)
    412-420    progress line
    420-1920   the stage; faces around 850-1150, captions 1245-1490, nothing to read below 1500 or right of 965
"""
from __future__ import annotations

import math
import os
import subprocess
import wave
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import clinical, res, sound, voices
from .episode import (BRAND_CORAL, BRAND_DEEP, BRAND_MINT, FONTS, Episode, _tag, halo, hexrgb, paste, paste_px, person,
                      scale_of, vignette_dim, wrap)
from .lesson import MARSHA
from .story import NARRATOR

VW, VH = 1080, 1920
STAGE_Y = 420
STAGE_H = VH - STAGE_Y
VIEW_H = 1080.0                              # the stage shows the full height of the room...
VIEW_W = VIEW_H * VW / STAGE_H               # ...and this many design units across (about 778)
LEFT, RIGHT = 55, 965                        # everything readable stays between these
LIMIT = 170.0                                # OWNER RULE: 2 minutes 50 at most
SHORTEST = 45.0
OUTRO = "The full lesson is free on YouTube. Search Make Nursing Click, and let's make nursing click together!"
WHITE = (255, 255, 255, 255)


@lru_cache(maxsize=64)
def F(size: int, name: str = "Inter-ExtraBold.otf"):
    return ImageFont.truetype(os.path.join(FONTS, name), size)


_M = ImageDraw.Draw(Image.new("RGB", (4, 4)))


def _fit(text: str, width: int, height: int, big: int, small: int, max_lines: int, name="Inter-ExtraBold.otf", lead=1.12):
    """The biggest letters that keep the whole text inside the box: (font size, lines). Never cuts a word off."""
    for size in range(big, small - 1, -2):
        lines = wrap(text, F(size, name), width, _M)
        if len(lines) <= max_lines and len(lines) * size * lead <= height and max(_M.textlength(x, font=F(size, name)) for x in lines) <= width:
            return size, lines
    return small, wrap(text, F(small, name), width, _M)


def _img(w, h):
    return Image.new("RGBA", (int(w), int(h)), (0, 0, 0, 0))


# ------------------------------------------------------------------ cards
@lru_cache(maxsize=8)
def title_band(title: str) -> np.ndarray:
    im = Image.new("RGBA", (VW, STAGE_Y), BRAND_DEEP + (255,))
    d = ImageDraw.Draw(im)
    size, lines = _fit(title.upper(), RIGHT - LEFT + 40, 186, 78, 40, 3)
    step = size * 1.12
    y = 222 + (186 - step * len(lines)) / 2
    for i, l in enumerate(lines):
        w = d.textlength(l, font=F(size))
        d.text(((VW - w) / 2, y), l, font=F(size), fill=BRAND_MINT if i == len(lines) - 1 and len(lines) > 1 else WHITE)
        y += step
    return np.asarray(im)


@lru_cache(maxsize=512)
def caption(text: str, on: int, name: str, color: str, right: bool = False) -> np.ndarray:
    """Two or three big lines; the word being said is mint, words still to come are soft."""
    wide = RIGHT - LEFT
    size, lines = _fit(text, wide - 60, 210, 58, 42, 3)
    for narrow in range(wide - 100, wide // 2, -40):        # even lines, never one lonely word
        even = wrap(text, F(size), narrow, _M)
        if len(even) != len(lines):
            break
        lines = even
    step = int(size * 1.2)
    top = 50 if name else 0
    im = _img(wide, top + step * len(lines) + 44)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, top, wide - 1, im.height - 1), radius=28, fill=(6, 26, 34, 240))
    k = 0
    for i, l in enumerate(lines):
        x = (wide - d.textlength(l, font=F(size))) / 2
        for w in l.split():
            d.text((x, top + 18 + i * step), w, font=F(size), fill=BRAND_MINT + (255,) if k == on - 1 else WHITE if k < on else (128, 152, 160, 255))
            x += d.textlength(w + " ", font=F(size))
            k += 1
    if name:
        w = d.textlength(name.upper(), font=F(34)) + 44
        at = wide - 26 - w if right else 26              # the name sits under the person: patients are on the right
        d.rounded_rectangle((at, 8, at + w, 66), radius=16, fill=hexrgb(color) + (255,))
        d.text((at + 22, 16), name.upper(), font=F(34), fill=WHITE)
    return np.asarray(im)


ABBR = {"Dr.", "Mr.", "Mrs.", "Ms.", "St.", "vs."}
# pictures worth the whole screen on a phone; other ones leave the people on screen
SHOWN = clinical.BOARDS | set(clinical.SCENES) | {"code_blue", "stretcher", "ambulance", "iv_drip"}


def pages(words: list[str]) -> list[tuple[int, int]]:
    """Short caption pages that end at a comma or full stop when they can, and never leave one word alone."""
    out, a, n = [], 0, len(words)
    while a < n:
        b, size = a, 0
        while b < n and b - a < 9 and size + len(words[b]) + 1 <= 46:
            size += len(words[b]) + 1
            b += 1
        b = max(b, a + 1)
        if b < n:
            stop = next((k for k in range(b, a + 3, -1) if words[k - 1][-1:] in ",.!?;:" and words[k - 1] not in ABBR), None)
            b = stop or b
            if n - b == 1 and b - a > 3:               # never one word alone on the last page
                b -= 1
            if words[b - 1] in ABBR and b - a > 2:     # "Mrs." stays with the name
                b -= 1
        out.append((a, b))
        a = b
    return out


@lru_cache(maxsize=64)
def quiz_card(stem: str, options: tuple, answer: tuple, sata: bool, reveal: bool, high: int = 740) -> np.ndarray:
    """The whole question and every option, always. Long questions get smaller letters."""
    wide = 990
    head = 62 if sata else 0
    if reveal:                                     # the question was read: the answer and the why take its place
        stem, head, sata, high = "Answer: " + (", ".join("ABCDEF"[a] for a in answer[:-1]) + " and " if len(answer) > 1 else "") + "ABCDEF"[answer[-1]], 0, False, 500
    for s in range(100, 58, -3):
        k = s / 100
        fq, fo = F(round(43 * k)), F(round(39 * k), "Inter-Bold.otf")
        ql = wrap(stem, fq, wide - 84, _M)
        ol = [wrap(o, fo, wide - 220, _M) for o in options]
        qs, os_, pad, gap = 43 * k * 1.2, 39 * k * 1.2, 34 * k, 14 * k
        need = 34 + head + qs * len(ql) + 22 + sum(os_ * len(l) + pad + gap for l in ol) + 16
        if need <= high:
            break
    im = _img(wide, max(need, 300))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, wide - 1, im.height - 1), radius=36, fill=BRAND_DEEP + (250,), outline=BRAND_MINT + (255,), width=5)
    y = 30
    if sata:
        w = d.textlength("SELECT ALL THAT APPLY", font=F(34))
        d.rounded_rectangle((42, y, 42 + w + 36, y + 50), radius=12, fill=BRAND_CORAL + (255,))
        d.text((60, y + 5), "SELECT ALL THAT APPLY", font=F(34), fill=WHITE)
        y += head
    for l in ql:
        d.text((42, y), l, font=fq, fill=WHITE)
        y += qs
    y += 22
    for i, lines in enumerate(ol):
        right, dim = reveal and i in answer, reveal and i not in answer
        h = os_ * len(lines) + pad
        d.rounded_rectangle((36, y, wide - 36, y + h), radius=20, fill=(34, 160, 90, 255) if right else (24, 72, 86, 255) if dim else (44, 92, 105, 255),
                            outline=WHITE if right else (110, 150, 160, 255), width=4 if right else 2)
        r = min(29 * k + 2, h / 2 - 5)
        d.ellipse((82 - r, y + h / 2 - r, 82 + r, y + h / 2 + r), fill=(255, 255, 255, 130 if dim else 255))
        lf = F(round(r * 1.35))
        lw = d.textlength("ABCDEF"[i], font=lf)
        d.text((82 - lw / 2, y + h / 2 - r * 0.83), "ABCDEF"[i], font=lf, fill=BRAND_DEEP + (255,))
        for j, l in enumerate(lines):
            d.text((130, y + pad * 0.38 + j * os_), l, font=fo, fill=(190, 205, 210, 255) if dim else WHITE)
        if right:
            cx, cy = wide - 76, y + h / 2
            d.line([(cx - 18, cy), (cx - 4, cy + 14), (cx + 22, cy - 16)], fill=WHITE, width=9)
        y += h + gap
    return np.asarray(im)


@lru_cache(maxsize=64)
def ring(left: int, total: int, done: bool) -> np.ndarray:
    im = _img(210, 210)
    d = ImageDraw.Draw(im)
    d.ellipse((8, 8, 202, 202), fill=(34, 160, 90, 255) if done else BRAND_DEEP + (255,), outline=(255, 255, 255, 255), width=6)
    if done:
        d.line([(62, 108), (94, 140), (150, 74)], fill=WHITE, width=18)
    else:
        d.arc((20, 20, 190, 190), -90, -90 + 360 * left / max(1, total), fill=BRAND_CORAL + (255,), width=18)
        w = d.textlength(str(left), font=F(96))
        d.text((105 - w / 2, 46), str(left), font=F(96), fill=WHITE)
    return np.asarray(im)


@lru_cache(maxsize=32)
def pill(text: str, size: int = 44, color=BRAND_CORAL) -> np.ndarray:
    size, _ = _fit(text, RIGHT - LEFT - 60, 200, size, 24, 1)
    w = _M.textlength(text, font=F(size))
    im = _img(w + 60, size * 1.9)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, im.width - 1, im.height - 1), radius=int(size * 0.6), fill=color + (255,))
    d.text((30, size * 0.33), text, font=F(size), fill=WHITE)
    return np.asarray(im)


@lru_cache(maxsize=16)
def big_words(text: str, sub: str = "", height: int = 420) -> np.ndarray:
    wide = 980
    size, lines = _fit(text.upper(), wide - 80, height, 118, 56, 4)
    step = size * 1.1
    im = _img(wide, step * len(lines) + (100 if sub else 0) + 70)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, wide - 1, im.height - 1), radius=40, fill=BRAND_DEEP + (238,), outline=BRAND_MINT + (255,), width=6)
    y = 24
    for i, l in enumerate(lines):
        w = d.textlength(l, font=F(size))
        d.text(((wide - w) / 2, y), l, font=F(size), fill=BRAND_MINT if i == len(lines) - 1 and len(lines) > 1 else WHITE)
        y += step
    if sub:
        s, _ = _fit(sub, wide - 100, 70, 50, 26, 1)
        w = d.textlength(sub, font=F(s))
        d.rounded_rectangle(((wide - w) / 2 - 28, y + 12, (wide + w) / 2 + 28, y + 26 + s * 1.35), radius=18, fill=BRAND_CORAL + (255,))
        d.text(((wide - w) / 2, y + 17), sub, font=F(s), fill=WHITE)
    return np.asarray(im)


def _center(f, img, y):
    paste_px(f, img, (VW - img.shape[1]) / 2, y)


# ------------------------------------------------------------------ which part of the lesson
def window(ep: Episode, room: float) -> tuple[float, float]:
    """(start, end) of the best mini-case that fits in `room` seconds and always ends with an answered question.
    A case that is too long starts later, at the beginning of a line - the question and the why are never cut."""
    best = None
    blocks, i = ep.scenes, 0
    while i < len(blocks):
        if blocks[i]["kind"] == "casecard":
            scene = None
            for b in blocks[i + 1:]:
                if b["kind"] in ("casecard", "teach", "end"):
                    break
                if b["kind"] == "scene":
                    scene = b
                if b["kind"] == "quiz" and scene:
                    a, z = scene["start"], b["end"]
                    cut = max(0.0, (z - a) - room)
                    if cut:
                        starts = [e["start"] - 0.35 for e in ep.events if e["kind"] == "line" and e["block"] is scene and z - e["start"] + 0.35 <= room]
                        a = min(starts) if starts else b["start"]
                    if z - a <= room and (best is None or cut < best[0]):
                        best = (cut, a, z)
        i += 1
    if not best:
        raise RuntimeError("no case with an exam question fits a vertical video")
    return best[1], best[2]


# ------------------------------------------------------------------ the video
class Vertical:
    def __init__(self, ep: Episode, title: str, end_note: str = "FREE ON YOUTUBE"):
        self.ep, self.title, self.end_note = ep, title.strip(), end_note
        self.host = ep.chars.get(MARSHA)
        self._bgs: dict = {}
        hook = self.title if self.title[-1:] in ".!?" else self.title + "."
        self.hook = self._say(hook)
        self.out = self._say(OUTRO)
        self.t_hook = max(2.6, len(self.hook[0]) / voices.SR + 0.5)
        self.t_out = len(self.out[0]) / voices.SR + 1.4
        self.a, self.z = window(ep, LIMIT - 0.2 - self.t_hook - self.t_out)
        self.total = self.t_hook + (self.z - self.a) + self.t_out

    def _say(self, text):
        v, sp = self.ep._voice_of(MARSHA if self.host else NARRATOR)
        a, words = voices.speak(text, v, sp, "say")
        return a, words, voices.mouth_track(a, self.ep.fps), text

    # -- audio: the lesson's own mix for the case, with the hook in front and the outro behind
    def audio(self, lesson_wav: str, path: str):
        sr = voices.SR
        with wave.open(lesson_wav, "rb") as w:
            w.setpos(min(w.getnframes(), int(self.a * sr)))
            mid = np.frombuffer(w.readframes(int((self.z - self.a) * sr)), np.int16).astype(np.float32) / 32767
        k = min(len(mid) // 4, int(0.12 * sr))
        mid = mid.copy()
        mid[:k] *= np.linspace(0, 1, k)
        mid[-k:] *= np.linspace(1, 0, k)
        mix = np.zeros(int(self.total * sr) + sr, np.float32)
        loud = float(np.sqrt(np.mean(mid[np.abs(mid) > 0.02] ** 2))) if (np.abs(mid) > 0.02).any() else 0.12
        for clip, at in ((self.hook[0], 0.15), (self.out[0], self.total - self.t_out + 0.3)):
            on = clip[np.abs(clip) > 0.02]
            g = loud / float(np.sqrt(np.mean(on ** 2))) if len(on) else 1.0
            sound.place(mix, clip * min(3.0, g), at)
        sound.place(mix, sound.sfx("whoosh"), max(0.0, self.t_hook - 0.2))
        sound.place(mix, mid, self.t_hook)
        mix = np.clip(mix / max(1.0, float(np.abs(mix).max())) * 0.95, -1, 1)
        with wave.open(path, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
            w.writeframes((mix * 32767).astype(np.int16).tobytes())

    # -- pictures
    def _view(self, world, cx, zoom=1.0, cy=None):
        """The stage: a tall window on the full-size room picture around design x = cx. Always a shrink, so it stays sharp."""
        k = scale_of(world)
        vw, vh = VIEW_W / zoom, VIEW_H / zoom
        x0 = min(max(cx - vw / 2, 0), res.DESIGN_W - vw)
        y0 = min(max((cy if cy is not None else VIEW_H / 2) - vh / 2, 0), VIEW_H - vh)
        a = VW / (vw * k)
        return cv2.warpAffine(world, np.float32([[a, 0, -x0 * k * a], [0, a, -y0 * k * a]]), (VW, STAGE_H), flags=cv2.INTER_AREA,
                              borderMode=cv2.BORDER_REPLICATE)

    def _blur(self, set_id, dim=0.35):
        key = ("blur", set_id, dim)
        if key not in self._bgs:
            bg, _ = self.ep._bg(set_id, "day")
            f = cv2.GaussianBlur(self._view(bg, res.DESIGN_W / 2), (0, 0), 14)
            vignette_dim(f, dim)
            self._bgs[key] = f
        return self._bgs[key].copy()

    def _pair(self, b, ln):
        """(patient in bed or None, [people standing]) - two people at most, always including who is talking."""
        ep, bedded = self.ep, self.ep._bedded(b)
        chars = [c for c in b.get("chars", []) if c in ep.chars]
        said = [e["who"] for e in ep.events if e["kind"] == "line" and e["block"] is b and e["start"] <= (ln["start"] if ln else b["start"]) + 0.01
                and e["who"] in chars]
        recent = list(dict.fromkeys(reversed(said))) + [c for c in chars if c not in said]
        bed = next((c for c in chars if c in bedded), None)
        stand = [c for c in recent if c != bed][:1 if bed else 2]
        return bed, sorted(stand, key=chars.index)

    def _on_right(self, ln) -> bool:
        bed, stand = self._pair(ln["block"], ln)
        return ln["who"] == bed or (not bed and len(stand) == 2 and ln["who"] == stand[1])

    def _scene(self, t, b, ln):
        ep = self.ep
        if ln and (ln.get("moment") in SHOWN or (ln.get("moment") in ("heart_monitor", "monitor_alarm") and any(c.isdigit() for c in ln["text"]))
                   or str(ln.get("moment")).startswith("pic:")) and ln["start"] - 0.2 <= t <= ln["end"] + 0.3:
            try:
                return self._picture(t, b, ln)
            except Exception as e:
                print(f"[vertical] '{ln['moment']}' not drawn ({e}) - showing the scene")
        bed, stand = self._pair(b, ln)
        bg, _ = ep._bg(b["set"], b["time"], b.get("hour"), b.get("minute"), no_bed=bool(bed))
        f = bg.copy()
        speaker = ln["who"] if ln else None
        state = (ln or {}).get("state") or {}
        cx = 900.0
        spots = {bed: 1055.0} if bed else {}
        if bed:
            for c in stand:
                spots[c] = 668.0
        elif len(stand) == 2:
            spots.update({stand[0]: cx - 185, stand[1]: cx + 185})
        elif stand:
            spots[stand[0]] = cx
        for idx, c in enumerate([x for x in (bed, *stand) if x]):
            x = spots[c]
            expr, pose = state.get(c, ("neutral", "stand"))
            talking = bool(ln) and speaker == c and ln["start"] <= t <= ln["end"]
            mouth = int(ln["mouth"][min(int((t - ln["start"]) * ep.fps), len(ln["mouth"]) - 1)]) if talking and ln.get("style") != "thought" else 0
            other = next((spots[o] for o in spots if o != c), cx)
            look = 0.0 if len(spots) < 2 else (0.8 if other > x else -0.8)
            spec = ep.chars[c]["spec"]
            if c == bed:
                clinical.patient_in_scene(f, spec, int(x), t, expr, mouth, look)
                continue
            img, an = person(spec, pose, expr, mouth, ((t + idx * 1.3) % 3.7) < 0.13, look,
                             740 * (clinical.CHILD_SIZE if spec.get("child") else 1), scale_of(f))
            y = 1066 + math.sin(t * (7 if talking else 1.6) + idx) * (5 if talking else 2.5)
            if speaker == c:
                paste(f, halo(img, ep.chars[c].get("color", "#b3202b")), x - an["feet"][0], y - an["feet"][1])
            paste(f, img, x - an["feet"][0], y - an["feet"][1])
        near = 0.0
        if speaker in spots and ln:                    # the camera leans gently toward whoever is talking
            near = min(1.0, max(0.0, (t - ln["start"]) / 0.6))
        z = 1.0 + 0.06 * near
        return self._view(f, cx + (spots.get(speaker, cx) - cx) * 0.05 * near, z, VIEW_H / 2 - 14 * near)

    def _picture(self, t, b, ln):
        """A full picture (monitor, lab board...) shown whole, as wide as the screen, over a soft copy of itself."""
        wide = self.ep._moment_frame(t, dict(b, kind="moment"), ln)
        back = cv2.GaussianBlur(cv2.resize(wide, (VW // 4, STAGE_H // 4), interpolation=cv2.INTER_AREA), (0, 0), 9)
        f = cv2.resize(back, (VW, STAGE_H), interpolation=cv2.INTER_LINEAR)
        vignette_dim(f, 0.3)
        if ln["moment"] in clinical.SCENES:            # nurse + patient + close-up: fills more of the tall screen
            cut = wide[:, int(wide.shape[1] * 0.09):int(wide.shape[1] * 0.995)]
        else:
            cut = wide
        h = round(VW * cut.shape[0] / cut.shape[1])
        y = max(60, (800 - h) // 2)
        f[y:y + h] = cv2.resize(cut, (VW, h), interpolation=cv2.INTER_AREA)
        cv2.rectangle(f, (0, y - 5), (VW, y - 1), BRAND_MINT, -1)
        cv2.rectangle(f, (0, y + h), (VW, y + h + 4), BRAND_MINT, -1)
        return f

    def _marsha(self, f, t, feet_y, height, x, pose, expr, mouth=0, look=0.0, flip=False):
        if self.host:
            img, an = person(self.host["spec"], pose, expr, mouth, (t % 3.3) < 0.12, look, height, 1.0, flip=flip)
            paste_px(f, img, x - an["feet"][0], feet_y - an["feet"][1])

    def _quiz(self, t, b, ln):
        f = self._blur(b["set"])
        q = b["q"]
        cd, rev = b.get("cd_start", b["end"]), b.get("reveal", b["end"])
        total = int(round(rev - cd)) or 8
        left = total if t < cd else max(0, int(math.ceil(rev - t)))
        clean = f.copy()
        # Marsha looks over the top of the card (owner rule: she is beside every exam question)
        self._marsha(f, t, 1195, 1080, 745, "stand", "neutral" if t < rev else "happy", look=-0.4)
        paste_px(f, ring(left, total, t >= rev), 120, 62)
        card = quiz_card(q["stem"], tuple(q["options"]), tuple(q["answer"]), q.get("type") == "sata", t >= rev)
        slide = max(0.0, 1 - (t - b["start"]) / 0.35) * 200
        f[330 + card.shape[0] // 2:] = clean[330 + card.shape[0] // 2:]            # only the part above the card
        paste_px(f, card, (VW - card.shape[1]) / 2, 318 + slide)
        return f

    def _caption(self, f, ln, t, y_end=1490):
        words = ln["text"].split()
        shown = max(1, min(len(words), sum(1 for _, s, _ in ln["words"] if s <= t + 0.05)))
        a, z = next(((a, z) for a, z in pages(words) if shown <= z), (0, len(words)))
        who = self.ep.chars.get(ln["who"])
        img = caption(" ".join(words[a:z]), shown - a, _tag(who["name"]) if who else "", who.get("color", "#14A3A3") if who else "", bool(who) and self._on_right(ln))
        paste_px(f, img, LEFT, y_end - img.shape[0])

    def frame(self, t: float) -> np.ndarray:
        out = np.empty((VH, VW, 3), np.uint8)
        t0, t1 = self.t_hook, self.total - self.t_out
        if t < t0 or t >= t1:
            first = t < t0
            clip, at = (self.hook, 0.15) if first else (self.out, t1 + 0.3)
            stage = self._blur("teaching_room" if "teaching_room" in self.ep.sets else next(iter(self.ep.sets)), 0.2)
            k = int((t - at) * self.ep.fps)
            mouth = int(clip[2][k]) if 0 <= k < len(clip[2]) else 0
            big = max(0.0, 1 - (t - (0 if first else t1)) / 0.3)
            self._marsha(stage, t, 1640, 1330, 540, "point" if first else "wave", "happy", mouth)
            out[STAGE_Y:] = stage
            out[:STAGE_Y] = title_band("Make Nursing Click")[..., :3]
            if first:
                _center(out, big_words(self.title, "A real nursing case", 330), 1010 + big * 120)
            else:
                _center(out, big_words("Watch the full lesson", self.end_note, 300), 1010 + big * 120)
                _center(out, pill("Search: Make Nursing Click", 50, (20, 140, 140)), 1395)
        else:
            lt = self.a + (t - t0)
            b = next((x for x in self.ep.scenes if x["start"] <= lt < x["end"]), self.ep.scenes[-1])
            ln = next((e for e in self.ep.events if e["kind"] == "line" and e["block"] is b
                       and e["start"] <= lt <= max(e["end"] + 0.45, e.get("your_call", (0, 0))[1])), None)
            later = [e for e in self.ep.events if e["kind"] == "line" and e["block"] is b and e["start"] <= lt]
            ln = later[-1] if later and ln is not None and later[-1]["start"] > ln["start"] else ln
            out[STAGE_Y:] = self._quiz(lt, b, ln) if b["kind"] == "quiz" else self._scene(lt, b, ln)
            out[:STAGE_Y] = title_band(self.title)[..., :3]
            if b["kind"] == "scene" and lt - max(b["start"], self.a) < 3.0:
                hh = b.get("hour", 10)
                paste_px(out, pill(f"{b.get('title', '').split(' - ')[0].split(' (')[0]} · {(hh % 12) or 12}:{b.get('minute', 0):02d} {'AM' if hh < 12 else 'PM'}",
                                   38, BRAND_DEEP), LEFT, STAGE_Y + 34)
            call = (ln or {}).get("your_call")
            if call and call[0] - 0.2 <= lt <= call[1]:
                _center(out, big_words("Your call", f"What would you do? {max(1, math.ceil(call[1] - lt))}", 160), 1180)
            elif ln and lt <= ln["end"] + 0.45:
                if b["kind"] != "quiz":
                    self._caption(out, ln, lt)
                elif lt >= b.get("reveal", b["end"]):
                    self._caption(out, ln, lt)
        cv2.rectangle(out, (0, 412), (VW, STAGE_Y - 1), (30, 90, 104), -1)
        cv2.rectangle(out, (0, 412), (int(VW * t / self.total), STAGE_Y - 1), BRAND_CORAL, -1)
        return out

    def render(self, lesson_wav: str, out_mp4: str, seconds: float | None = None) -> float:
        """Writes the finished vertical video. Returns its length in seconds."""
        wav = out_mp4 + ".wav"
        self.audio(lesson_wav, wav)
        dur, fps = min(self.total, seconds or self.total), self.ep.fps
        p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{VW}x{VH}", "-r", str(fps),
                              "-i", "-", "-i", wav, "-t", f"{dur:.2f}", "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-maxrate", "8M",
                              "-bufsize", "12M", "-profile:v", "high", "-g", str(fps * 2), "-flags", "+cgop", "-pix_fmt", "yuv420p",
                              "-af", f"loudnorm=I=-14:TP=-1.5:LRA=11,afade=t=out:st={dur - 0.6:.2f}:d=0.6", "-c:a", "aac", "-b:a", "128k",
                              "-ar", "48000", "-ac", "2", "-movflags", "+faststart", out_mp4], stdin=subprocess.PIPE)
        for i in range(int(dur * fps)):
            p.stdin.write(self.frame(i / fps).tobytes())
        p.stdin.close()
        if p.wait() != 0:
            raise RuntimeError("ffmpeg failed on the vertical video")
        os.remove(wav)
        print(f"[vertical] {dur:.0f} s, 1080x1920: \"{self.title}\"")
        return dur


