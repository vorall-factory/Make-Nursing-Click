"""Sound design made in code: background ambience per location + sound effects + stings.

All audio is mono float32 at SR. Ambience is kept low so dialogue always stays clear.
Real recordings: audio files the owner drops in Drive, "Make Nursing Click / sounds / <ambience>" (hospital, office
or quiet), are looped softly under the coded ambience. No files there = the coded sounds alone.
"""
from __future__ import annotations

import subprocess

import numpy as np
from scipy.signal import butter, lfilter

SR = 24000


def _rng(seed):
    return np.random.default_rng(seed)


def _bp(x, lo, hi, order=2):
    b, a = butter(order, [lo / (SR / 2), min(hi / (SR / 2), 0.99)], btype="band")
    return lfilter(b, a, x)


def _lp(x, hi, order=2):
    b, a = butter(order, min(hi / (SR / 2), 0.99), btype="low")
    return lfilter(b, a, x)


def _hp(x, lo, order=2):
    b, a = butter(order, lo / (SR / 2), btype="high")
    return lfilter(b, a, x)


def _env(n, a=0.005, r=0.1):
    e = np.ones(n)
    na, nr = int(a * SR), int(r * SR)
    if na:
        e[:na] = np.linspace(0, 1, na)
    if nr and nr < n:
        e[-nr:] *= np.linspace(1, 0, nr)
    return e


def tone(f, dur, amp=0.3, shape="sine", a=0.005, r=0.08):
    t = np.arange(int(dur * SR)) / SR
    if shape == "sine":
        w = np.sin(2 * np.pi * f * t)
    elif shape == "square":
        w = np.sign(np.sin(2 * np.pi * f * t)) * 0.5
    else:   # soft "piano/bell": decaying harmonics
        w = sum(np.sin(2 * np.pi * f * k * t) * np.exp(-t * (2 + k * 1.5)) / k for k in (1, 2, 3, 4))
    return (w * amp * _env(len(t), a, r)).astype(np.float32)


def noise(dur, seed=0):
    return _rng(seed).standard_normal(int(dur * SR))


def place(buf, clip, t, gain=1.0):
    i = int(t * SR)
    if i >= len(buf) or i < 0:
        return
    j = min(len(buf), i + len(clip))
    buf[i:j] += clip[: j - i] * gain


# ------------------------------------------------------------------ ambience beds
RECORDINGS: dict[str, list[np.ndarray]] = {}      # ambience -> the owner's recordings, ready to loop
REC_LEVEL = 0.018                                  # how loud a recording sits (RMS): always well under the voices


def add_recording(kind: str, path: str, max_seconds: int = 180) -> bool:
    """Decode an audio file (mp3, wav, m4a...) and keep it for that ambience. False if it can't be used."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-t", str(max_seconds), "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                       capture_output=True)
    a = np.frombuffer(r.stdout, np.float32)
    rms = float(np.sqrt(np.mean(a ** 2))) if len(a) else 0.0
    if r.returncode or len(a) < SR * 3 or rms < 1e-5:
        return False
    RECORDINGS.setdefault(kind, []).append(np.clip(a * (REC_LEVEL / rms), -0.25, 0.25))
    return True


def _recording(kind: str, n: int, seed: int) -> np.ndarray:
    """n samples of one of the ambience's recordings, looped with a one-second crossfade."""
    clips = RECORDINGS[kind]
    a = clips[seed % len(clips)]
    f = SR
    out, fade, t = np.zeros(n + len(a), np.float32), np.linspace(0, 1, f, dtype=np.float32), 0
    loop = a.copy()
    loop[:f] *= fade
    loop[-f:] *= fade[::-1]
    while t < n:
        out[t:t + len(loop)] += loop
        t += len(loop) - f
    return out[:n]


def ambience(kind: str, dur: float, seed: int = 0) -> np.ndarray:
    n = int(dur * SR)
    rng = _rng(seed)
    out = np.zeros(n, np.float32)
    room = _lp(noise(dur, seed), 300) * 0.02          # room tone
    out += room.astype(np.float32)
    if kind in ("hospital", "office"):
        out += (np.sin(2 * np.pi * 60 * np.arange(n) / SR) * 0.004).astype(np.float32)    # lights hum
        out += (_bp(noise(dur, seed + 1), 200, 900) * 0.010).astype(np.float32)           # ventilation
        if kind == "hospital":
            # OWNER RULE: every hospital scene has the bedside monitor - a steady heartbeat beep (~72/min),
            # plus a second monitor down the hall and the odd IV-pump chirp
            hr = rng.uniform(0.78, 0.9)
            t = rng.uniform(0, 0.8)
            while t < dur:
                place(out, tone(988, 0.075, 0.06), t)
                t += hr
            t = rng.uniform(0, 1.5)
            while t < dur:
                place(out, tone(880, 0.06, 0.018), t)
                t += 1.13
            t = rng.uniform(8, 20)
            while t < dur:
                place(out, tone(1320, 0.05, 0.03), t); place(out, tone(1320, 0.05, 0.03), t + 0.12)
                t += rng.uniform(25, 50)
            t = rng.uniform(4, 10)
            while t < dur:                                    # far-off page chime + murmur
                place(out, tone(784, 0.35, 0.03, "bell"), t); place(out, tone(622, 0.5, 0.03, "bell"), t + 0.35)
                place(out, murmur(2.5, seed + int(t)) * 0.5, t + 0.9)
                t += rng.uniform(18, 35)
            t = rng.uniform(2, 6)
            while t < dur:                                    # passing footsteps / cart
                place(out, steps(rng.uniform(1.5, 3), seed + int(t)) * 0.35, t)
                t += rng.uniform(7, 16)
        else:
            t = rng.uniform(1, 3)
            while t < dur:
                for k in range(rng.integers(4, 12)):
                    place(out, click(0.6), t + k * rng.uniform(0.08, 0.2))
                t += rng.uniform(4, 9)
    elif kind in ("restaurant", "bar"):
        out += murmur(dur, seed) * (0.9 if kind == "restaurant" else 1.2)
        t = rng.uniform(1, 3)
        while t < dur:
            place(out, clink(seed + int(t * 10)) * 0.25, t)
            t += rng.uniform(2, 6)
        if kind == "bar":
            beat = _lp(noise(0.12, seed), 120) * np.exp(-np.arange(int(0.12 * SR)) / SR * 30) * 0.4
            t = 0.0
            while t < dur:
                place(out, beat.astype(np.float32), t); t += 0.5
    elif kind == "apartment":
        t = 0.0
        while t < dur:                                        # clock tick
            place(out, click(0.15), t); t += 1.0
        out += (_lp(noise(dur, seed + 2), 500) * 0.008).astype(np.float32)
    elif kind in ("street", "car"):
        traffic = _lp(noise(dur, seed + 3), 400 if kind == "street" else 180)
        lfo = 0.6 + 0.4 * np.sin(2 * np.pi * np.arange(n) / SR / 7.0)
        out += (traffic * lfo * (0.05 if kind == "street" else 0.07)).astype(np.float32)
        if kind == "street":
            t = rng.uniform(6, 14)
            while t < dur:
                place(out, sfx("car_horn") * 0.25, t); t += rng.uniform(20, 40)
    elif kind == "beach":
        w = noise(dur, seed + 4)
        waves = _bp(w, 150, 2500) * (0.5 + 0.5 * np.sin(2 * np.pi * np.arange(n) / SR / 6.5)) ** 2
        out += (waves * 0.06).astype(np.float32)
        out += birds(dur, seed) * 0.15
    elif kind == "park":
        out += (_bp(noise(dur, seed + 5), 300, 2000) * 0.01).astype(np.float32)
        out += birds(dur, seed)
    if RECORDINGS.get(kind):
        out += _recording(kind, n, seed)
    return out


def murmur(dur, seed=0):
    """Crowd chatter: band-limited noise with syllable-rate modulation."""
    n = int(dur * SR)
    x = np.zeros(n)
    rng = _rng(seed)
    for k in range(6):
        v = _bp(rng.standard_normal(n), 250 + k * 60, 1400 + k * 120)
        mod = _lp(rng.standard_normal(n), 5) * 6
        x += v * np.clip(0.5 + mod, 0, 1.4)
    return (x / 6 * 0.05).astype(np.float32)


def steps(dur, seed=0, heels=False):
    out = np.zeros(int(dur * SR), np.float32)
    t, k = 0.0, 0
    while t < dur - 0.2:
        n = int(0.06 * SR)
        s = noise(0.06, seed + k)
        s = (_bp(s, 1500, 6000) if heels else _lp(s, 900)) * np.exp(-np.arange(n) / SR * (70 if heels else 45))
        place(out, (s * (0.5 if heels else 0.35)).astype(np.float32), t)
        t += 0.42 if heels else 0.5
        k += 1
    return out


def click(amp=0.5):
    n = int(0.015 * SR)
    return (_hp(noise(0.015, 7), 2000) * np.exp(-np.arange(n) / SR * 400) * 0.08 * amp).astype(np.float32)


def clink(seed=0):
    f = 2600 + _rng(seed).uniform(-300, 300)
    a = tone(f, 0.4, 0.2, "bell")
    a[: int(0.3 * SR)] += tone(f * 1.5, 0.3, 0.08, "bell")
    return a


def birds(dur, seed=0):
    out = np.zeros(int(dur * SR), np.float32)
    rng = _rng(seed)
    t = rng.uniform(0.5, 2)
    while t < dur:
        for k in range(rng.integers(2, 5)):
            d = 0.08
            tt = np.arange(int(d * SR)) / SR
            f = rng.uniform(2800, 4200) + 1500 * np.sin(2 * np.pi * 18 * tt)
            ch = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.hanning(len(tt)) * 0.03
            place(out, ch.astype(np.float32), t + k * 0.12)
        t += rng.uniform(1.5, 5)
    return out


# ------------------------------------------------------------------ effects
def sfx(name: str, seed: int = 0) -> np.ndarray:
    """Sound effect, peak-normalized to a consistent level."""
    x = _sfx(name, seed).astype(np.float32)
    m = float(np.abs(x).max()) if len(x) else 0
    return x / m * 0.32 if m > 1e-6 else x


def _sfx(name: str, seed: int = 0) -> np.ndarray:
    name = (name or "").lower()
    if name == "door":
        n = int(0.5 * SR)
        thud = _lp(noise(0.5, seed), 150) * np.exp(-np.arange(n) / SR * 12)
        return (thud * 0.6 + np.pad(click(2), (0, n - len(click()))) ).astype(np.float32)
    if name == "slam":
        n = int(0.7 * SR)
        return (_lp(noise(0.7, seed), 250) * np.exp(-np.arange(n) / SR * 8) * 1.1).astype(np.float32)
    if name == "phone_ring":
        seg = np.concatenate([tone(480, 0.04, 0.12) + tone(620, 0.04, 0.12) for _ in range(20)])
        ring = np.concatenate([seg, np.zeros(int(0.2 * SR), np.float32), seg])
        return ring.astype(np.float32)
    if name == "text_ping":
        return np.concatenate([tone(1318, 0.09, 0.2, "bell"), tone(1760, 0.25, 0.2, "bell")])
    if name in ("footsteps", "heels"):
        return steps(2.2, seed, heels=(name == "heels"))
    if name == "monitor_alarm":
        out = np.zeros(int(2.4 * SR), np.float32)
        for k in range(6):
            place(out, tone(960, 0.18, 0.18, "square"), k * 0.4)
        return out
    if name == "pager":
        out = np.zeros(int(1.0 * SR), np.float32)
        for k in range(3):
            place(out, tone(2100, 0.08, 0.15, "square"), k * 0.15)
        return out
    if name == "overhead_page":
        return np.concatenate([tone(784, 0.4, 0.15, "bell"), tone(622, 0.7, 0.15, "bell")])
    if name == "slap":
        n = int(0.2 * SR)
        return (_hp(noise(0.2, seed), 800) * np.exp(-np.arange(n) / SR * 40) * 0.6).astype(np.float32)
    if name in ("gasp", "crowd_gasp"):
        n = int(0.6 * SR)
        g = _bp(noise(0.6, seed), 500, 3000) * np.sin(np.linspace(0, np.pi, n)) * 0.12
        if name == "crowd_gasp":
            g = g * 2 + murmur(0.6, seed) * 3
        return g.astype(np.float32)
    if name == "dramatic_sting":
        d = 2.6
        t = np.arange(int(d * SR)) / SR
        chord = sum(np.sin(2 * np.pi * f * t) + 0.4 * np.sin(4 * np.pi * f * t) for f in (73.4, 110.0, 146.8, 174.6))
        env = np.minimum(1, t * 20) * np.exp(-t * 1.1)
        hit = _lp(noise(d, seed), 120) * np.exp(-t * 6) * 2
        return ((chord * 0.06 + hit * 0.3) * env).astype(np.float32)
    if name == "whoosh":
        d = 0.7
        n = int(d * SR)
        w = _bp(noise(d, seed), 300, 4000) * np.sin(np.linspace(0, np.pi, n)) ** 2 * 0.12
        return w.astype(np.float32)
    if name == "car_horn":
        return (tone(400, 0.45, 0.12, "square") + tone(500, 0.45, 0.10, "square")).astype(np.float32)
    if name == "rain":
        return (_hp(noise(6, seed), 1200) * 0.03).astype(np.float32)
    if name == "kiss":
        n = int(0.12 * SR)
        return (_bp(noise(0.12, seed), 600, 3000) * np.exp(-np.arange(n) / SR * 50) * 0.25).astype(np.float32)
    if name == "glass_clink":
        return clink(seed)
    if name == "cash_register":
        return np.concatenate([click(3), tone(2093, 0.5, 0.2, "bell")])
    if name == "heartbeat":
        out = np.zeros(int(3.2 * SR), np.float32)
        b = (_lp(noise(0.12, seed), 90) * np.exp(-np.arange(int(0.12 * SR)) / SR * 30) * 0.8).astype(np.float32)
        for k in range(4):
            place(out, b, k * 0.8); place(out, b * 0.7, k * 0.8 + 0.22)
        return out
    # ---- sounds for the story moments (engine/moments.py): the picture and the sound follow the narration
    if name == "monitor_beep":
        out = np.zeros(int(3.0 * SR), np.float32)
        for k in range(4):
            place(out, tone(1046, 0.09, 0.12, "sine"), k * 0.8)
        return out
    if name == "drip":
        out = np.zeros(int(3.0 * SR), np.float32)
        for k in range(4):
            place(out, (tone(1400, 0.05, 0.10, "sine") * np.linspace(1, 0.2, int(0.05 * SR))).astype(np.float32), 0.2 + k * 0.75)
        return out
    if name == "code_alarm":
        out = np.zeros(int(3.0 * SR), np.float32)
        for k in range(5):
            place(out, tone(880 if k % 2 == 0 else 660, 0.28, 0.16, "square"), k * 0.55)
        return out + murmur(3.0, seed) * 2
    if name == "wheels":
        d = 2.6
        return (_bp(noise(d, seed), 120, 900) * 0.05 + steps(d, seed) * 0.8).astype(np.float32)
    if name == "siren":
        d = 3.2
        t = np.arange(int(d * SR)) / SR
        f = 750 + 250 * np.sin(2 * np.pi * 0.6 * t)
        return (np.sin(2 * np.pi * np.cumsum(f) / SR) * 0.12 * np.minimum(1, t * 2)).astype(np.float32)
    if name == "engine":
        d = 3.0
        t = np.arange(int(d * SR)) / SR
        hum = np.sin(2 * np.pi * 42 * t) * 0.15 + np.sin(2 * np.pi * 84 * t) * 0.06
        return (hum * np.minimum(1, t * 2) + _lp(noise(d, seed), 300) * 0.05).astype(np.float32)
    if name == "train":
        d = 3.0
        out = (_lp(noise(d, seed), 500) * 0.12).astype(np.float32)
        for k in range(8):
            place(out, (_lp(noise(0.08, seed + k), 200) * 0.6).astype(np.float32), k * 0.36)
        return out
    if name == "tick":
        out = np.zeros(int(3.0 * SR), np.float32)
        for k in range(12):
            place(out, click(6), k * 0.25)
        return out
    if name == "typing":
        out = np.zeros(int(2.6 * SR), np.float32)
        rng = _rng(seed)
        t = 0.0
        while t < 2.4:
            place(out, click(4 + rng.random() * 3), t)
            t += 0.07 + rng.random() * 0.12
        return out
    if name == "pills":
        out = np.zeros(int(1.2 * SR), np.float32)
        for k in range(6):
            place(out, click(5), 0.1 + k * 0.09)
        return out
    if name == "pour":
        d = 1.8
        return (_bp(noise(d, seed), 600, 2500) * 0.05 * np.sin(np.linspace(0, np.pi, int(d * SR)))).astype(np.float32)
    if name == "elevator_ding":
        return np.concatenate([tone(1175, 0.5, 0.18, "bell"), tone(988, 0.8, 0.15, "bell")])
    if name == "murmur":
        return murmur(3.0, seed) * 3
    if name == "street":
        return (murmur(3.0, seed) + _lp(noise(3.0, seed), 400) * 0.03).astype(np.float32)
    return np.zeros(1, np.float32)


def theme(dur: float = 6.0) -> np.ndarray:
    """Short show theme / bumper: soft piano chords + a heartbeat-monitor motif."""
    out = np.zeros(int(dur * SR), np.float32)
    chords = [(220.0, 261.6, 329.6), (174.6, 220.0, 261.6), (196.0, 246.9, 293.7), (164.8, 207.7, 246.9)]
    for i, ch in enumerate(chords):
        for f in ch:
            place(out, tone(f, 1.8, 0.07, "bell"), i * 1.4)
        place(out, tone(f * 2, 0.6, 0.05, "bell"), i * 1.4 + 0.7)
    for k in range(4):
        place(out, tone(988, 0.08, 0.05), 0.3 + k * 1.4)
    return out
