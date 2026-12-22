"""Voices with Kokoro (free, runs on the CPU). Every character and the narrator has their own voice.

speak(text, voice, speed) -> (audio float32 @ 24 kHz, [(word, start, end)])
A voice like "af_bella,af_sarah" is a blend of two voices (used once the cast outgrows the list).
Without Kokoro installed (local previews) a silent track with estimated timings is returned.
"""
from __future__ import annotations

import re

import numpy as np

SR = 24000
_PIPES: dict = {}
_OK = None


def available() -> bool:
    global _OK
    if _OK is None:
        try:
            import kokoro  # noqa: F401
            _OK = True
        except Exception:
            _OK = False
    return _OK


def _pipe(lang: str):
    from kokoro import KPipeline
    if lang not in _PIPES:
        _PIPES[lang] = KPipeline(lang_code=lang, repo_id="hexgrad/Kokoro-82M")
    return _PIPES[lang]


# ---------------------------------------------------------------- OWNER RULE: websites are said "dot com"
# The voice can't read "." - so for the VOICE every website is rewritten with the word "dot"
# ("makenursingclick.com" -> "make nursing click dot com"), while captions / bubbles / descriptions keep the
# real ".com".
_SPOKEN_NAMES = {"makenursingclick": "make nursing click"}
_TLDS = "com|net|org|io|co|tv|app|ai|us|me|info|biz|dev|shop|store|online|site|nyc|ht"
DOMAIN_RE = re.compile(r"(?:https?://)?(?:www\.)?((?:[a-z0-9-]+\.)+(?:" + _TLDS + r"))\b(/[\w\-/?=&%#]*)?", re.I)


def say_domain(domain: str) -> str:
    return " dot ".join(_SPOKEN_NAMES.get(p.lower(), p.lower()) for p in domain.split("."))


# ---------------------------------------------------------------- OWNER RULE: nursing words said the way nurses say them
# Acronyms nurses say as a word are spelled out here for the VOICE only; captions, bubbles and cards keep the real
# word ("ADPIE" is heard "add pie", "NCLEX" is heard "N-clex", never letter by letter). Add new ones here.
SAY = {
    "NCLEX-RN": "en clex R N", "NCLEX-PN": "en clex P N", "NCLEX": "en clex",
    "ADPIE": "add pie", "SBAR": "ess bar", "SOAPIE": "soap ee", "QSEN": "cue sen", "NANDA": "nanda",
    "HIPAA": "hippa", "PERRLA": "perla", "MRSA": "mersa", "C. diff": "see diff", "C. difficile": "see difficile",
    "PICC": "pick", "CAUTI": "caw tee", "CLABSI": "clab see", "HELLP": "help", "AIDET": "ay det",
    # units are read in full, never as letters and slashes
    "mL/hr": "milliliters per hour", "mL/h": "milliliters per hour", "mL/kg": "milliliters per kilogram", "mL": "milliliters",
    "mEq/L": "milliequivalents per liter", "mEq/hr": "milliequivalents per hour", "mEq": "milliequivalents",
    "mmol/L": "millimoles per liter", "mg/dL": "milligrams per deciliter", "g/dL": "grams per deciliter",
    "mg/kg": "milligrams per kilogram", "mg/mL": "milligrams per milliliter", "mg": "milligrams",
    "mcg/min": "micrograms per minute", "mcg/kg/min": "micrograms per kilogram per minute", "mcg/mL": "micrograms per milliliter",
    "mcg": "micrograms", "units/hr": "units per hour", "units/mL": "units per milliliter", "gtt/min": "drops per minute",
    "gtt/mL": "drops per milliliter", "L/min": "liters per minute", "beats/min": "beats per minute",
    "breaths/min": "breaths per minute", "mm Hg": "millimeters of mercury", "mmHg": "millimeters of mercury", "kg": "kilograms",
    "lb": "pounds",
    "RACE": "race", "PASS": "pass", "FAST": "fast", "BE FAST": "be fast",
}
_SAY_RE = re.compile(r"(?<![\w.])(" + "|".join(re.escape(k) for k in sorted(SAY, key=len, reverse=True)) + r")(?![\w-])")


# "88/52" is said "88 over 52"; "101.4 F" is said "101.4 degrees Fahrenheit"
_BP_RE = re.compile(r"(?<![\d/.])(\d{2,3})/(\d{2,3})(?![\d/%])")
_TEMP_RE = re.compile(r"(?<![\d/])(\d{2,3}(?:\.\d)?) ?°? ?([FC])\b(?!\. ?diff)")


def _bp(m) -> str:
    return f"{m.group(1)} over {m.group(2)}"


def _temp(m) -> str:
    return f"{m.group(1)} degrees {'Fahrenheit' if m.group(2) == 'F' else 'Celsius'}"


def _spoken(text: str) -> list[tuple[str, str]]:
    """(as written, as spoken) for every website and nursing word in the text, in order."""
    found = [(m.start(), m.group(0), say_domain(m.group(1))) for m in DOMAIN_RE.finditer(text or "")]
    found += [(m.start(), m.group(1), SAY[m.group(1)]) for m in _SAY_RE.finditer(text or "")]
    found += [(m.start(), m.group(0), _bp(m)) for m in _BP_RE.finditer(text or "")]
    found += [(m.start(), m.group(0), _temp(m)) for m in _TEMP_RE.finditer(text or "")]
    return [(w, s) for _, w, s in sorted(found)]


def speakable(text: str) -> str:
    """Text as the voice should read it: websites with the word 'dot', nursing words the way nurses say them."""
    text = DOMAIN_RE.sub(lambda m: say_domain(m.group(1)), text or "")
    text = _TEMP_RE.sub(_temp, _BP_RE.sub(_bp, text))
    return _SAY_RE.sub(lambda m: SAY[m.group(1)], text)


def caption_words(words: list, text: str) -> list:
    """Word timings come back as spoken ('booking', 'gecko', 'dot', 'com' / 'add', 'pie'); captions must show the
    real 'bookinggecko.com' / 'ADPIE' - merge those spoken words back into the written word, keeping the timing."""
    norm = lambda w: re.sub(r"[^\w]", "", str(w).lower())
    start = 0
    for shown, said in _spoken(text):
        phrase = [norm(w) for w in said.split()]
        k = len(phrase)
        for i in range(start, len(words) - k + 1):
            if [norm(w[0]) for w in words[i:i + k]] == phrase:
                words = words[:i] + [(shown, words[i][1], words[i + k - 1][2])] + words[i + k:]
                start = i + 1
                break
    return words


def speak(text: str, voice: str, speed: float = 1.0, style: str = "say"):
    text = re.sub(r"\s+", " ", text).strip()
    if style == "whisper":
        speed *= 0.92
    elif style == "shout":
        speed *= 1.06
    if not available():
        ws = text.split()
        step = 60 / 150 / speed
        n = int(SR * (len(ws) * step + 0.2))
        return np.zeros(n, np.float32), [(w, i * step, (i + 1) * step) for i, w in enumerate(ws)]
    pipe = _pipe("b" if voice.startswith("b") else "a")
    chunks, words, off = [], [], 0.0
    original, text = text, speakable(text)              # OWNER RULES: websites "dot com", nursing words as nurses say them
    for r in pipe(text, voice=voice, speed=speed, split_pattern=r"\n+"):
        if r.audio is None:
            continue
        a = r.audio.numpy() if hasattr(r.audio, "numpy") else np.asarray(r.audio)
        for t in (r.tokens or []):
            if t.start_ts is None or not re.search(r"\w", t.text or ""):
                continue
            words.append((t.text, off + t.start_ts, off + (t.end_ts or t.start_ts + 0.25)))
        chunks.append(a)
        off += len(a) / SR
    audio = np.concatenate(chunks).astype(np.float32) if chunks else np.zeros(SR // 2, np.float32)
    if not words:
        ws = text.split()
        step = (len(audio) / SR) / max(1, len(ws))
        words = [(w, i * step, (i + 1) * step) for i, w in enumerate(ws)]
    if style == "whisper":
        audio *= 0.55
    elif style == "shout":
        audio = np.tanh(audio * 1.6) * 0.9
    elif style == "thought":
        audio *= 0.8
    return audio, caption_words(words, original)


def mouth_track(audio: np.ndarray, fps: int) -> np.ndarray:
    """Mouth opening 0..3 per video frame, from loudness (lip-sync)."""
    hop = SR // fps
    n = max(1, len(audio) // hop)
    rms = np.sqrt(np.mean(audio[: n * hop].reshape(n, hop) ** 2, axis=1)) if len(audio) >= hop else np.zeros(1)
    if rms.max() <= 1e-6:            # silent preview: fake talking
        return np.array([(i // 3) % 3 + (1 if i % 7 else 0) for i in range(n)]) % 4
    r = rms / (np.percentile(rms, 95) + 1e-6)
    return np.digitize(r, [0.12, 0.35, 0.7])
