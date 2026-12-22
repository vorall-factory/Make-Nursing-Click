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
# ("bookinggecko.com" -> "booking gecko dot com"), while captions / bubbles / descriptions keep the
# real ".com". Applies to every website, on every channel, now and in the future.
_SPOKEN_NAMES = {"bookinggecko": "booking gecko", "voralltech": "vorall tech",
                 "disciplinefrequencyzone": "discipline frequency zone", "eclatnyc": "eclat N Y C",
                 "jimmygeffrard": "jimmy geffrard"}
_TLDS = "com|net|org|io|co|tv|app|ai|us|me|info|biz|dev|shop|store|online|site|nyc|ht"
DOMAIN_RE = re.compile(r"(?:https?://)?(?:www\.)?((?:[a-z0-9-]+\.)+(?:" + _TLDS + r"))\b(/[\w\-/?=&%#]*)?", re.I)


def say_domain(domain: str) -> str:
    return " dot ".join(_SPOKEN_NAMES.get(p.lower(), p.lower()) for p in domain.split("."))


def speakable(text: str) -> str:
    """Text as the voice should read it: every website spoken with the word 'dot'."""
    return DOMAIN_RE.sub(lambda m: say_domain(m.group(1)), text or "")


def caption_words(words: list, text: str) -> list:
    """Word timings come back as spoken ('booking', 'gecko', 'dot', 'com'); captions must show the real
    'bookinggecko.com' - merge those spoken words back into the website, keeping the timing."""
    norm = lambda w: re.sub(r"[^\w]", "", str(w).lower())
    for m in DOMAIN_RE.finditer(text or ""):
        phrase = [norm(w) for w in say_domain(m.group(1)).split()]
        shown = m.group(0)
        k = len(phrase)
        for i in range(len(words) - k + 1):
            if [norm(w[0]) for w in words[i:i + k]] == phrase:
                words = words[:i] + [(shown, words[i][1], words[i + k - 1][2])] + words[i + k:]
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
    original, text = text, speakable(text)              # OWNER RULE: websites are spoken "dot com"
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
