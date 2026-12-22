"""Clinical moments for Make Nursing Click - drawn in code, shown full-screen while a line talks about them.

OWNER RULE: show, don't tell. When a line mentions insulin, an IV push, a glucose check, a blood pressure, oxygen,
bleeding, a wound, lab results, a newborn, triage... the screen shows it. Every picture here is clean, textbook
style (never graphic), moves a little (drips fall, numbers settle, monitors trace, hands press) and follows the
show's look: warm ink outlines, cel shading, the brand teal.

Numbers on screens (a blood pressure, a glucose, an SpO2, a heart rate) come from the line itself when it says one
("BP is 84/50"), so the picture always matches what is said; otherwise a neutral value is shown.

Each entry: name -> (what it shows, words that call for it, sound). register() adds them to engine/moments.py.
"""
from __future__ import annotations

import math
import re

from .moments import _bed, _ecg, _iv_pole, _night_tint, _text, _wall, _wall_clock, _window
from .puppet import ellipse, hx, lin, paint, poly, sh, smooth, stroke

W, H = 1920, 1080
INK = hx("#2a1a16")
TEAL, MINT, CORAL, DEEP = hx("#14A3A3"), hx("#7FE0C9"), hx("#FF6B5B"), hx("#0B3C49")
GLOVE = hx("#8fb7ff")                  # nitrile glove blue
BLOOD = hx("#b3202b")


# ------------------------------------------------------------------ helpers
def _num(text: str, rx: str, default: str) -> str:
    m = re.search(rx, text or "", re.I)
    return m.group(1) if m else default


def _bp(text): return _num(text, r"\b(\d{2,3}\s*/\s*\d{2,3})\b", "118/76").replace(" ", "")
def _glucose(text): return _num(text, r"(?:sugar|glucose|bg|fingerstick|accu-?chek)[^0-9]{0,20}(\d{2,3})", "142")
def _spo2(text): return _num(text, r"(?:sat|spo2|oxygen|o2)[^0-9]{0,20}(\d{2,3})\s*%?", "97")
def _hr(text): return _num(text, r"(?:heart rate|hr|pulse)[^0-9]{0,15}(\d{2,3})", "88")


def _room(ctx, o, wall="#dbe9ef"):
    _wall(ctx, wall, "#cfc6b6", 760)
    ctx.rectangle(0, 740, W, 20); paint(ctx, hx("#a8b9be"))


def _forearm(ctx, x0, y0, x1, y1, skin, w=150):
    """A forearm lying across the frame, cel-shaded, with the hand at (x1, y1)."""
    s = hx(skin)
    ang = math.atan2(y1 - y0, x1 - x0)
    nx, ny = -math.sin(ang), math.cos(ang)
    pts = [(x0 + nx * w / 2, y0 + ny * w / 2), (x1 + nx * w * 0.38, y1 + ny * w * 0.38),
           (x1 - nx * w * 0.38, y1 - ny * w * 0.38), (x0 - nx * w / 2, y0 - ny * w / 2)]
    smooth(ctx, pts, t=0.25); paint(ctx, lin(x0, y0 - w, x0, y0 + w, [(0, sh(s, 1.08)), (1, sh(s, 0.85))]), INK, 4)
    smooth(ctx, [pts[0], pts[1], (x1 + nx * w * 0.1, y1 + ny * w * 0.1), (x0 + nx * w * 0.15, y0 + ny * w * 0.15)], t=0.25)
    paint(ctx, sh(s, 0.82)[:3] + (0.5,))
    ellipse(ctx, x1 + math.cos(ang) * 70, y1 + math.sin(ang) * 70, 90, 62, ang); paint(ctx, s, INK, 4)    # hand
    return ang


def _gloved_hand(ctx, x, y, ang=0.0, scale=1.0):
    ctx.save(); ctx.translate(x, y); ctx.rotate(ang); ctx.scale(scale, scale)
    smooth(ctx, [(-90, -40), (40, -50), (110, -20), (120, 20), (40, 50), (-90, 44)], t=0.6)
    paint(ctx, lin(0, -50, 0, 50, [(0, sh(GLOVE, 1.12)), (1, sh(GLOVE, 0.85))]), INK, 4)
    for k in range(3):
        ctx.new_path(); ctx.move_to(40 + k * 4, -36 + k * 26); ctx.line_to(104, -24 + k * 22); stroke(ctx, sh(GLOVE, 0.7), 2.5)
    ctx.restore()


def _screen(ctx, x, y, w, h, title, value, unit, col=MINT, sub=""):
    ctx.rectangle(x - 14, y - 14, w + 28, h + 28); paint(ctx, hx("#3a4550"), INK, 4)
    ctx.rectangle(x, y, w, h); paint(ctx, hx("#0c1a20"))
    _text(ctx, title, x + w / 2, y + h * 0.24, h * 0.13, hx("#9fb8c2"))
    _text(ctx, value, x + w / 2, y + h * 0.64, h * 0.36, col)
    _text(ctx, unit, x + w / 2, y + h * 0.86, h * 0.11, hx("#9fb8c2"), bold=False)
    if sub:
        _text(ctx, sub, x + w / 2, y + h + 70, 40, INK)


def _label_card(ctx, text, x=W / 2, y=980):
    ctx.select_font_face("DejaVu Sans")
    w = 40 + 26 * len(text)
    ctx.rectangle(x - w / 2, y - 46, w, 66); paint(ctx, DEEP[:3] + (0.88,))
    _text(ctx, text.upper(), x, y, 34, hx("#ffffff"))


# ------------------------------------------------------------------ medications
def _m_insulin_pen(ctx, t, o):
    """Subcutaneous insulin with a pen: pinched skin on the abdomen, needle at 90 degrees, the dial counting down."""
    ctx.rectangle(0, 0, W, H); paint(ctx, lin(0, 0, 0, H, [(0, hx("#e6f1f3")), (1, hx("#c6dde0"))]))
    s = hx(o["skin"])
    smooth(ctx, [(200, 1080), (260, 520), (520, 380), (1400, 380), (1660, 520), (1720, 1080)], t=0.5)   # abdomen
    paint(ctx, lin(0, 380, 0, 1080, [(0, sh(s, 1.08)), (1, sh(s, 0.86))]), INK, 5)
    ctx.rectangle(180, 300, 1560, 160); paint(ctx, hx("#dce9f6"), INK, 4)                                # gown edge
    ellipse(ctx, 960, 560, 16, 10); paint(ctx, sh(s, 0.6))                                               # navel
    for k in range(3):                                                                                   # rotation sites
        ellipse(ctx, 700 + k * 260, 780, 36, 22); paint(ctx, hx("#ffffff", 0.0), sh(s, 0.75), 2)
    _gloved_hand(ctx, 1210, 780, math.pi, 1.0)                                                           # pinching hand
    press = min(1.0, t / 1.2)
    ctx.save(); ctx.translate(1140, 760 - 260 + press * 60)
    ctx.rectangle(-46, -420, 92, 400); paint(ctx, lin(-46, 0, 46, 0, [(0, hx("#d9f1ff")), (1, hx("#7fb9de"))]), INK, 4)
    ctx.rectangle(-46, -420, 92, 90); paint(ctx, hx("#f08a24"), INK, 4)                                  # dose knob
    ctx.rectangle(-30, -250, 60, 70); paint(ctx, hx("#ffffff"), INK, 2)
    units = max(0, int(10 - t * 3))
    _text(ctx, str(units), 0, -200, 40, INK)
    _text(ctx, "INSULIN", 0, -120, 22, hx("#1d4f6e"))
    ctx.rectangle(-4, -20, 8, 60); paint(ctx, hx("#c9ced3"), INK, 1.5)                                   # needle
    ctx.restore()
    _label_card(ctx, "Subcutaneous injection · rotate sites")


def _m_insulin_vial(ctx, t, o):
    """Drawing up insulin: vial upside down, syringe marked in units, plunger pulling back."""
    ctx.rectangle(0, 0, W, H); paint(ctx, lin(0, 0, 0, H, [(0, hx("#eef4f5")), (1, hx("#cfe0e2"))]))
    ctx.rectangle(0, 860, W, 220); paint(ctx, hx("#d9d1c4"))
    ctx.save(); ctx.translate(760, 180)                                                                   # vial
    ctx.rectangle(-110, 0, 220, 300); paint(ctx, hx("#eaf6ff", 0.92), INK, 5)
    ctx.rectangle(-100, 120, 200, 170); paint(ctx, hx("#cdeaff", 0.75))
    ctx.rectangle(-110, 40, 220, 90); paint(ctx, hx("#ffffff"), INK, 3)
    _text(ctx, "INSULIN", 0, 95, 30, hx("#1d4f6e"))
    ctx.rectangle(-60, 300, 120, 50); paint(ctx, hx("#f08a24"), INK, 4)
    ctx.restore()
    pull = min(1.0, t / 2.5)
    ctx.save(); ctx.translate(760, 560)                                                                   # syringe
    ctx.rectangle(-36, 0, 72, 360); paint(ctx, hx("#f4fbff", 0.95), INK, 4)
    for k in range(11):
        ctx.new_path(); ctx.move_to(-36, 30 + k * 30); ctx.line_to(-36 + (24 if k % 5 == 0 else 12), 30 + k * 30)
        stroke(ctx, INK, 2)
    ctx.rectangle(-30, 4, 60, 40 + pull * 110); paint(ctx, hx("#cdeaff", 0.85))
    ctx.rectangle(-46, 40 + pull * 110, 92, 20); paint(ctx, hx("#3a3a40"))                               # plunger
    ctx.rectangle(-10, 60 + pull * 110, 20, 300); paint(ctx, hx("#e0e4e8"), INK, 3)
    ctx.rectangle(-4, -40, 8, 44); paint(ctx, hx("#c9ced3"))
    ctx.restore()
    _text(ctx, "units", 900, 700, 34, INK, bold=False)
    _label_card(ctx, "Check the order, the units and a second nurse if required")


def _m_iv_push(ctx, t, o):
    """IV push: syringe on the port of the IV line, thumb pressing slowly while the nurse watches the clock."""
    ctx.rectangle(0, 0, W, H); paint(ctx, lin(0, 0, 0, H, [(0, hx("#e4eef0")), (1, hx("#c2d8d6"))]))
    _forearm(ctx, -40, 820, 1100, 760, o["skin"], 170)
    ctx.save(); ctx.translate(900, 760); ctx.rotate(-0.05)
    ctx.rectangle(-90, -50, 180, 100); paint(ctx, hx("#ffffff", 0.95), INK, 3)                          # IV dressing
    ctx.restore()
    smooth(ctx, [(900, 760), (1000, 600), (1160, 460), (1380, 380), (1560, 120), (1600, -20)], close=False, t=0.4)
    stroke(ctx, hx("#bfe4ff"), 10)                                                                       # tubing
    ctx.arc(1160, 460, 24, 0, 6.3); paint(ctx, hx("#f6c84c"), INK, 3)                                    # port
    push = min(1.0, t / 6.0)
    ctx.save(); ctx.translate(1160, 460); ctx.rotate(-0.9)
    ctx.rectangle(20, -30, 330, 60); paint(ctx, hx("#f4fbff", 0.95), INK, 4)
    ctx.rectangle(24 + push * 200, -26, 322 - push * 200 - 4, 52); paint(ctx, hx("#d7ecff", 0.85))
    ctx.rectangle(350 - (1 - push) * 0, -44, 26, 88); paint(ctx, hx("#3a3a40"))
    ctx.rectangle(376, -10, 160 - push * 120, 20); paint(ctx, hx("#e0e4e8"), INK, 3)                    # plunger rod
    ctx.restore()
    _gloved_hand(ctx, 1520, 210, -0.9 + math.pi, 0.9)
    _wall_clock(ctx, 300, 260, 150, 10, int(t * 5) % 60, spin=t * 0.0)
    _text(ctx, "push slowly · watch the patient", 300, 480, 34, INK)
    _label_card(ctx, "IV push: right rate, then reassess")


def _m_iv_pump(ctx, t, o):
    """Infusion pump on the pole, rate in mL/hr on the screen, a bag above."""
    _room(ctx, o)
    tube = _iv_pole(ctx, 1260, 80, 1000, t)
    ctx.rectangle(560, 360, 560, 420); paint(ctx, lin(0, 360, 0, 780, [(0, hx("#f2f5f7")), (1, hx("#cfd6dc"))]), INK, 5)
    rate = _num(o.get("text", ""), r"(\d{1,4})\s*(?:ml|mL)\s*(?:/|an?|per)\s*h", "125")
    ctx.rectangle(600, 400, 480, 220); paint(ctx, hx("#0c1a20"))
    _text(ctx, "RATE", 840, 450, 34, hx("#9fb8c2"))
    _text(ctx, rate, 840, 560, 110, MINT)
    _text(ctx, "mL/hr", 1010, 590, 30, hx("#9fb8c2"))
    for k, c in enumerate(("#27ae60", "#f2c94c", "#e74c3c")):
        ctx.rectangle(620 + k * 160, 660, 120, 70); paint(ctx, hx(c), INK, 3)
    ctx.arc(1080, 380, 10, 0, 6.3); paint(ctx, hx("#27ae60") if int(t * 2) % 2 else hx("#0f3d22"))
    smooth(ctx, [tube, (1160, 300), (1100, 420), (1100, 600), (1000, 1080)], close=False, t=0.4); stroke(ctx, hx("#bfe4ff"), 8)
    _night_tint(ctx, o["time"])


# ------------------------------------------------------------------ assessment
def _m_glucose_check(ctx, t, o):
    """Fingerstick: fingertip with a small drop on the strip, the meter showing the number."""
    ctx.rectangle(0, 0, W, H); paint(ctx, lin(0, 0, 0, H, [(0, hx("#eef4f5")), (1, hx("#d2e3e4"))]))
    s = hx(o["skin"])
    smooth(ctx, [(0, 560), (560, 540), (820, 580), (840, 660), (560, 700), (0, 760)], t=0.4)            # finger
    paint(ctx, lin(0, 540, 0, 760, [(0, sh(s, 1.08)), (1, sh(s, 0.84))]), INK, 5)
    ellipse(ctx, 780, 600, 40, 26, 0.1); paint(ctx, sh(s, 1.18)[:3] + (0.7,))                            # nail sheen
    ellipse(ctx, 850, 640, 13, 15); paint(ctx, BLOOD, INK, 2)                                            # small drop
    ctx.save(); ctx.translate(1180, 560); ctx.rotate(-0.08)
    ctx.rectangle(-300, -70, 300, 30); paint(ctx, hx("#ffffff"), INK, 3)                                 # test strip
    ctx.rectangle(-60, -260, 380, 560); paint(ctx, lin(0, -260, 0, 300, [(0, hx("#4b5a66")), (1, hx("#2c3640"))]), INK, 6)
    ctx.rectangle(-20, -210, 300, 230); paint(ctx, hx("#d7f3e8"))
    shown = _glucose(o.get("text", "")) if t > 1.2 else ("." * (1 + int(t * 3) % 3))
    _text(ctx, shown, 130, -60, 120, DEEP)
    _text(ctx, "mg/dL", 130, -10, 32, DEEP, bold=False)
    for k in range(2):
        ctx.arc(60 + k * 140, 150, 40, 0, 6.3); paint(ctx, hx("#7f8f9a"), INK, 3)
    ctx.restore()
    _label_card(ctx, "Point-of-care glucose")


def _m_bp_cuff(ctx, t, o):
    """Blood pressure cuff on the upper arm, the monitor reading out the pressure."""
    ctx.rectangle(0, 0, W, H); paint(ctx, lin(0, 0, 0, H, [(0, hx("#e6f0f3")), (1, hx("#c9dcde"))]))
    _forearm(ctx, -60, 640, 980, 760, o["skin"], 220)
    infl = 0.5 + 0.5 * math.sin(min(t, 3) * 1.2)
    ctx.save(); ctx.translate(380, 660); ctx.rotate(0.11)
    ctx.rectangle(-210, -150 - infl * 10, 420, 300 + infl * 20); paint(ctx, lin(0, -150, 0, 150, [(0, hx("#3a5a8a")), (1, hx("#25406a"))]), INK, 5)
    ctx.rectangle(-210, -40, 420, 26); paint(ctx, hx("#1d3354"))
    ctx.restore()
    smooth(ctx, [(380, 520), (500, 300), (900, 260), (1180, 330)], close=False, t=0.4); stroke(ctx, hx("#2a2a30"), 12)
    _screen(ctx, 1180, 220, 560, 380, "NIBP", _bp(o.get("text", "")) if t > 1.5 else "---", "mmHg",
            sub=f"HR {_hr(o.get('text', ''))}")
    _label_card(ctx, "Blood pressure")


def _m_pulse_ox(ctx, t, o):
    """Pulse oximeter clipped on a finger, SpO2 and a pulse wave."""
    ctx.rectangle(0, 0, W, H); paint(ctx, lin(0, 0, 0, H, [(0, hx("#eaf2f4")), (1, hx("#cddfe1"))]))
    s = hx(o["skin"])
    smooth(ctx, [(0, 600), (700, 560), (980, 600), (1000, 700), (700, 740), (0, 800)], t=0.4)
    paint(ctx, lin(0, 560, 0, 800, [(0, sh(s, 1.06)), (1, sh(s, 0.84))]), INK, 5)
    ctx.rectangle(720, 510, 280, 280); paint(ctx, lin(0, 510, 0, 790, [(0, hx("#f2f4f6")), (1, hx("#c9d0d6"))]), INK, 5)
    ctx.rectangle(740, 530, 240, 110); paint(ctx, hx("#0c1a20"))
    val = _spo2(o.get("text", ""))
    col = MINT if int(val) >= 94 else (hx("#f2c94c") if int(val) >= 90 else CORAL)
    _text(ctx, f"{val}%", 860, 610, 70, col)
    _ecg(ctx, 1080, 380, 700, 240, t, MINT)
    _text(ctx, "SpO2", 1430, 340, 44, INK)
    _label_card(ctx, "Oxygen saturation")


def _m_oxygen(ctx, t, o):
    """Patient with a nasal cannula; oxygen flowmeter on the wall bubbling."""
    _room(ctx, o)
    s = hx(o["skin"])
    ellipse(ctx, 760, 520, 230, 270); paint(ctx, lin(560, 0, 960, 0, [(0, sh(s, 1.06)), (1, sh(s, 0.86))]), INK, 5)   # head profile
    smooth(ctx, [(560, 420), (600, 250), (760, 220), (920, 300), (900, 360), (740, 300), (620, 380)], t=0.6); paint(ctx, hx("#2b1a12"))
    smooth(ctx, [(980, 520), (1030, 560), (990, 600)], close=False, t=0.6); stroke(ctx, INK, 4)                       # nose
    for ex, ey in ((880, 480),):
        ctx.new_path(); ctx.arc(ex, ey, 18, 0.2, math.pi - 0.2); stroke(ctx, INK, 4)
    ctx.new_path(); ctx.move_to(990, 596); ctx.curve_to(900, 640, 700, 640, 580, 560); stroke(ctx, hx("#e8f4ff"), 10)  # cannula
    ctx.new_path(); ctx.move_to(580, 560); ctx.curve_to(480, 700, 600, 900, 1500, 600); stroke(ctx, hx("#e8f4ff"), 10)
    ctx.rectangle(1460, 260, 120, 360); paint(ctx, hx("#e9eef2"), INK, 5)                                            # flowmeter
    ctx.rectangle(1490, 300, 60, 200); paint(ctx, hx("#d7f0ff", 0.8), INK, 3)
    lpm = _num(o.get("text", ""), r"(\d{1,2})\s*(?:l|liters?)\b", "2")
    ball = 480 - min(10, int(lpm)) * 16
    ctx.arc(1520, ball, 16, 0, 6.3); paint(ctx, hx("#27ae60"), INK, 2)
    for k in range(3):
        ellipse(ctx, 1500 + k * 20, 560 - ((t * 60 + k * 30) % 50), 6, 6); paint(ctx, hx("#bfe8ff"))
    _text(ctx, f"{lpm} L/min", 1520, 700, 44, INK)
    _night_tint(ctx, o["time"])
    _label_card(ctx, "Nasal cannula oxygen")


def _m_lung_sounds(ctx, t, o):
    """Stethoscope on the back, listening top to bottom, side to side; sound rings from the chest piece."""
    ctx.rectangle(0, 0, W, H); paint(ctx, lin(0, 0, 0, H, [(0, hx("#e9f1f3")), (1, hx("#cadcde"))]))
    s = hx(o["skin"])
    smooth(ctx, [(460, 1080), (480, 360), (700, 220), (1220, 220), (1440, 360), (1460, 1080)], t=0.5)
    paint(ctx, lin(460, 0, 1460, 0, [(0, sh(s, 1.06)), (1, sh(s, 0.84))]), INK, 5)
    ctx.new_path(); ctx.move_to(960, 260); ctx.line_to(960, 1080); stroke(ctx, sh(s, 0.75), 4)                      # spine
    spots = [(820, 420), (1100, 420), (800, 620), (1120, 620), (820, 820), (1100, 820)]
    for x, y in spots:
        ellipse(ctx, x, y, 22, 22); paint(ctx, hx("#ffffff", 0.0), hx("#ffffff", 0.7), 3)
    k = int(t / 1.1) % len(spots)
    x, y = spots[k]
    for r in range(3):
        rr = 40 + ((t * 70 + r * 40) % 120)
        ctx.new_path(); ctx.arc(x, y, rr, 0, 6.3); stroke(ctx, TEAL[:3] + (max(0.0, 1 - rr / 160),), 4)
    ctx.new_path(); ctx.move_to(x, y); ctx.curve_to(x + 200, y - 300, 1500, 200, 1700, -20); stroke(ctx, hx("#1d2733"), 12)
    ctx.arc(x, y, 38, 0, 6.3); paint(ctx, hx("#d3dae0"), hx("#4a5560"), 6)
    ctx.arc(x, y, 18, 0, 6.3); paint(ctx, hx("#9aa4ad"))
    _label_card(ctx, "Listen: compare side to side")


def _m_pain_scale(ctx, t, o):
    """0-10 pain scale with faces; the marker slides to the number the patient says."""
    ctx.rectangle(0, 0, W, H); paint(ctx, hx("#f5f7f8"))
    n = int(_num(o.get("text", ""), r"(\d{1,2})\s*(?:out of|/)\s*10", "7"))
    cols = ["#27ae60", "#6fbf4a", "#b5c43a", "#f2c94c", "#f39c12", "#e67e22", "#e74c3c", "#c0392b", "#a93226", "#922b21", "#7b241c"]
    for i in range(11):
        x = 140 + i * 150
        ctx.rectangle(x, 640, 150, 70); paint(ctx, hx(cols[i]), INK, 2)
        _text(ctx, str(i), x + 75, 690, 40, hx("#ffffff"))
    for i, face in enumerate((0, 2, 4, 6, 8, 10)):
        x = 215 + face * 150
        ctx.arc(x, 470, 80, 0, 6.3); paint(ctx, hx("#ffe08a"), INK, 4)
        for ex in (-28, 28):
            ellipse(ctx, x + ex, 448, 9, 11); paint(ctx, INK)
        curve = 30 - i * 12
        ctx.new_path(); ctx.move_to(x - 34, 500); ctx.curve_to(x - 12, 500 + curve, x + 12, 500 + curve, x + 34, 500); stroke(ctx, INK, 5)
    pos = 215 + min(1.0, t / 1.5) * n * 150
    poly(ctx, [(pos - 30, 600), (pos + 30, 600), (pos, 640)]); paint(ctx, DEEP)
    _text(ctx, f"Pain {n}/10", 960, 880, 64, DEEP)


def _m_lab_results(ctx, t, o):
    """Lab results on the chart: a table with the abnormal value flagged."""
    ctx.rectangle(0, 0, W, H); paint(ctx, hx("#1b2630"))
    ctx.rectangle(200, 110, 1520, 860); paint(ctx, hx("#f6f8fa"), INK, 6)
    ctx.rectangle(200, 110, 1520, 90); paint(ctx, TEAL)
    _text(ctx, "LAB RESULTS", 960, 170, 46, hx("#ffffff"))
    text = (o.get("text") or "").lower()
    rows = [("Sodium", "138", "135-145 mEq/L", "sodium"), ("Potassium", "4.1", "3.5-5.0 mEq/L", "potassium"),
            ("Glucose", "102", "70-110 mg/dL", "glucose"), ("Creatinine", "0.9", "0.6-1.2 mg/dL", "creatinine"),
            ("Hemoglobin", "13.2", "12-17 g/dL", "hemoglobin"), ("Platelets", "250", "150-400 K/uL", "platelet"),
            ("INR", "1.0", "0.8-1.2", "inr")]
    for i, (name, val, ref, key) in enumerate(rows):
        m = re.search(key + r"[^0-9]{0,25}(\d+(?:\.\d+)?)", text)
        flag = bool(m)
        if m:
            val = m.group(1)
        y = 260 + i * 95
        if flag and int(t * 2) % 2 == 0:
            ctx.rectangle(220, y - 10, 1480, 86); paint(ctx, CORAL[:3] + (0.18,))
        _text(ctx, name, 420, y + 50, 40, INK, center=False)
        _text(ctx, val, 980, y + 50, 46, CORAL if flag else INK)
        _text(ctx, ref, 1420, y + 50, 34, hx("#6b7680"), bold=False)
        if flag:
            _text(ctx, "!", 1110, y + 50, 50, CORAL)
    _label_card(ctx, "Compare with the normal range")


# ------------------------------------------------------------------ bleeding, wounds, safety
def _m_bleeding(ctx, t, o):
    """Clean textbook bleeding: a dressing soaking through, a gloved hand applying firm direct pressure."""
    ctx.rectangle(0, 0, W, H); paint(ctx, lin(0, 0, 0, H, [(0, hx("#e7eff1")), (1, hx("#c8dadc"))]))
    _forearm(ctx, -60, 640, 1200, 600, o["skin"], 230)
    ctx.save(); ctx.translate(640, 630); ctx.rotate(-0.03)
    ctx.rectangle(-190, -110, 380, 220); paint(ctx, hx("#ffffff"), INK, 4)                              # gauze
    for k in range(5):
        ctx.new_path(); ctx.move_to(-190, -110 + k * 55); ctx.line_to(190, -110 + k * 55); stroke(ctx, hx("#e3e8ec"), 2)
    spread = min(1.0, 0.35 + t * 0.12)
    smooth(ctx, [(-70 * spread, -40 * spread), (40 * spread, -70 * spread), (110 * spread, 0), (60 * spread, 60 * spread),
                 (-60 * spread, 70 * spread), (-110 * spread, 10 * spread)], t=0.9)
    paint(ctx, BLOOD[:3] + (0.75,))
    ctx.restore()
    press = 0.5 + 0.5 * math.sin(t * 3)
    _gloved_hand(ctx, 680, 520 + press * 6, 0.1, 1.5)
    _gloved_hand(ctx, 620, 470 + press * 6, 0.05, 1.4)
    for k in range(3):                                                                                   # pressure arrows
        x = 520 + k * 120
        poly(ctx, [(x - 14, 260), (x + 14, 260), (x + 14, 330), (x + 30, 330), (x, 370), (x - 30, 330), (x - 14, 330)])
        paint(ctx, CORAL, INK, 2)
    _label_card(ctx, "Firm direct pressure · call for help")


def _m_wound_care(ctx, t, o):
    """Wound check: a clean incision with staples, measuring guide, gloved hand with fresh gauze."""
    ctx.rectangle(0, 0, W, H); paint(ctx, lin(0, 0, 0, H, [(0, hx("#eaf1f3")), (1, hx("#cddfe1"))]))
    s = hx(o["skin"])
    smooth(ctx, [(160, 1080), (220, 260), (1700, 260), (1760, 1080)], t=0.3); paint(ctx, lin(0, 260, 0, 1080, [(0, sh(s, 1.06)), (1, sh(s, 0.85))]), INK, 5)
    ctx.new_path(); ctx.move_to(560, 600); ctx.curve_to(800, 560, 1100, 560, 1360, 600); stroke(ctx, hx("#c98a8a"), 10)
    ctx.new_path(); ctx.move_to(560, 600); ctx.curve_to(800, 560, 1100, 560, 1360, 600); stroke(ctx, sh(s, 0.6), 3)
    for k in range(9):                                                                                   # staples
        x = 600 + k * 90
        ctx.rectangle(x - 6, 560 + abs(k - 4) * 3, 12, 50); paint(ctx, hx("#c9ced3"), INK, 2)
    ctx.rectangle(560, 680, 800, 40); paint(ctx, hx("#fffbe6"), INK, 3)                                  # paper ruler
    for k in range(17):
        ctx.new_path(); ctx.move_to(560 + k * 50, 680); ctx.line_to(560 + k * 50, 700 if k % 2 else 715); stroke(ctx, INK, 2)
    _text(ctx, "cm", 1400, 712, 30, INK, bold=False)
    _gloved_hand(ctx, 1520, 420 - math.sin(t) * 10, 2.6, 1.2)
    ctx.rectangle(1400, 300, 160, 120); paint(ctx, hx("#ffffff"), INK, 3)
    _label_card(ctx, "Look: redness, drainage, edges together")


def _m_handwashing(ctx, t, o):
    """Hand hygiene at the sink: running water, soap bubbles, hands rubbing for 20 seconds."""
    ctx.rectangle(0, 0, W, H); paint(ctx, hx("#e1eef2"))
    ctx.rectangle(0, 760, W, 320); paint(ctx, hx("#f2f5f7"), INK, 4)
    ctx.rectangle(820, 120, 60, 220); paint(ctx, hx("#c9ced3"), INK, 4)                                  # faucet
    ctx.rectangle(820, 120, 260, 50); paint(ctx, hx("#c9ced3"), INK, 4)
    for k in range(6):
        y = 340 + ((t * 400 + k * 60) % 360)
        ctx.new_path(); ctx.move_to(850 + math.sin(k) * 8, y); ctx.line_to(850 + math.sin(k) * 8, y + 40); stroke(ctx, hx("#9fd4ff", 0.8), 6)
    rub = math.sin(t * 7) * 30
    s = hx(o["skin"])
    for side, dx in ((-1, rub), (1, -rub)):
        cx = 900 + side * 120 + dx
        smooth(ctx, [(cx - 150 * side, 820), (cx - 40 * side, 560), (cx + 60 * side, 520), (cx + 90 * side, 640), (cx + 20 * side, 820)], t=0.6)
        paint(ctx, lin(cx - 150, 0, cx + 150, 0, [(0, sh(s, 1.06)), (1, sh(s, 0.86))]), INK, 4)
    for k in range(14):
        a = k * 2.4 + t
        ellipse(ctx, 900 + math.cos(a) * 130, 620 + math.sin(a * 1.3) * 90, 14 + (k % 3) * 6, 14 + (k % 3) * 6)
        paint(ctx, hx("#ffffff", 0.85), hx("#bcd9ea"), 2)
    secs = min(20, int(t * 4))
    _text(ctx, f"{secs}s", 1500, 300, 120, DEEP)
    _label_card(ctx, "Hand hygiene · at least 20 seconds")


def _m_ppe(ctx, t, o):
    """Isolation cart and PPE laid out in donning order: gown, mask, goggles/face shield, gloves."""
    ctx.rectangle(0, 0, W, H); paint(ctx, hx("#e5eef1"))
    ctx.rectangle(0, 820, W, 260); paint(ctx, hx("#d3cbbd"))
    ctx.rectangle(600, 140, 720, 120); paint(ctx, hx("#f2c94c"), INK, 4)
    _text(ctx, "ISOLATION PRECAUTIONS", 960, 220, 46, INK)
    items = [("1 GOWN", "#f2e6a8"), ("2 MASK", "#bfe4ff"), ("3 EYES", "#e6f2f8"), ("4 GLOVES", "#8fb7ff")]
    for i, (label, col) in enumerate(items):
        x = 300 + i * 400
        show = t > i * 0.6
        if not show:
            continue
        if i == 0:
            smooth(ctx, [(x - 120, 760), (x - 100, 380), (x, 340), (x + 100, 380), (x + 120, 760)], t=0.4); paint(ctx, hx(col), INK, 4)
        elif i == 1:
            smooth(ctx, [(x - 120, 520), (x + 120, 520), (x + 100, 640), (x - 100, 640)], t=0.6); paint(ctx, hx(col), INK, 4)
            for k in range(3):
                ctx.new_path(); ctx.move_to(x - 100, 545 + k * 30); ctx.line_to(x + 100, 545 + k * 30); stroke(ctx, sh(hx(col), 0.8), 2)
        elif i == 2:
            for s in (-1, 1):
                ellipse(ctx, x + s * 70, 560, 70, 50); paint(ctx, hx(col, 0.7), INK, 4)
        else:
            _gloved_hand(ctx, x - 40, 560, -0.3, 1.0); _gloved_hand(ctx, x + 40, 620, 0.3, 1.0)
        _text(ctx, label, x, 820, 40, DEEP)
    _label_card(ctx, "Put on: gown, mask, eyes, gloves")


def _m_fall_risk(ctx, t, o):
    """Fall precautions: bed in low position, rails, yellow non-skid socks, call light in reach, bed alarm on."""
    _room(ctx, o)
    _bed(ctx, 420, 620, 820, o["skin"], blanket="#f2d56a", t=t, eyes_closed=False)
    ctx.rectangle(1300, 400, 260, 160); paint(ctx, hx("#f2c94c"), INK, 4)
    _text(ctx, "FALL RISK", 1430, 500, 44, INK)
    ellipse(ctx, 1150, 600, 40, 26); paint(ctx, hx("#f2c94c"), INK, 3)                                   # yellow sock
    ctx.arc(560, 560, 26, 0, 6.3); paint(ctx, CORAL if int(t * 2) % 2 else sh(CORAL, 0.6), INK, 3)        # call light
    _text(ctx, "call light", 560, 520, 28, INK, bold=False)
    _text(ctx, "bed low · alarm on", 960, 1000, 40, DEEP)


# ------------------------------------------------------------------ triage / ER
def _m_triage(ctx, t, o):
    """ER triage desk: the patient arriving, the nurse's quick look (ABC), an acuity level 1-5."""
    ctx.rectangle(0, 0, W, H); paint(ctx, hx("#dfe8ee"))
    ctx.rectangle(0, 760, W, 320); paint(ctx, hx("#c9c3b6"))
    ctx.rectangle(160, 160, 640, 100); paint(ctx, CORAL, INK, 4)
    _text(ctx, "EMERGENCY · TRIAGE", 480, 230, 44, hx("#ffffff"))
    level = _num(o.get("text", ""), r"(?:esi|level|acuity)\s*(\d)", "2")
    cols = {"1": "#c0392b", "2": "#e67e22", "3": "#f2c94c", "4": "#27ae60", "5": "#2b6cb0"}
    for i in range(5):
        x = 1060 + i * 150
        on = str(i + 1) == level
        ctx.rectangle(x, 200, 130, 130); paint(ctx, hx(cols[str(i + 1)], 1.0 if on else 0.3), INK, 4 if on else 2)
        _text(ctx, str(i + 1), x + 65, 290, 70, hx("#ffffff"))
    _text(ctx, "ACUITY", 1430, 380, 34, INK)
    checks = ["Airway", "Breathing", "Circulation", "Mental status"]
    for i, c in enumerate(checks):
        y = 480 + i * 80
        done = t > 0.6 + i * 0.6
        ctx.rectangle(1080, y - 40, 50, 50); paint(ctx, hx("#ffffff"), INK, 3)
        if done:
            ctx.new_path(); ctx.move_to(1088, y - 16); ctx.line_to(1102, y); ctx.line_to(1126, y - 34); stroke(ctx, hx("#27ae60"), 7)
        _text(ctx, c, 1160, y, 40, INK, center=False)
    ctx.rectangle(160, 520, 700, 240); paint(ctx, hx("#eef2f6"), INK, 4)                                 # triage desk
    ctx.rectangle(220, 400, 240, 130); paint(ctx, hx("#1b2630"), INK, 4)
    _ecg(ctx, 230, 410, 220, 110, t, MINT)
    _label_card(ctx, "Triage: sickest first")


def _m_ambulance_bay(ctx, t, o):
    """Patient arriving on a stretcher through the ER doors, paramedics' report."""
    ctx.rectangle(0, 0, W, H); paint(ctx, hx("#d8e2e8"))
    ctx.rectangle(0, 780, W, 300); paint(ctx, hx("#bfb8aa"))
    ctx.rectangle(620, 120, 680, 120); paint(ctx, CORAL, INK, 4)
    _text(ctx, "EMERGENCY", 960, 205, 64, hx("#ffffff"))
    for s in (-1, 1):
        x = 960 + s * (170 + min(160, t * 120))
        ctx.rectangle(x - 160, 260, 320, 520); paint(ctx, hx("#bfe0ee", 0.8), INK, 5)
    x = 300 + min(1.0, t / 3.0) * 600
    ctx.rectangle(x, 640, 520, 40); paint(ctx, hx("#d9dee3"), INK, 4)
    ctx.rectangle(x + 20, 590, 480, 60); paint(ctx, hx("#ffffff"), INK, 3)
    ellipse(ctx, x + 70, 585, 40, 36); paint(ctx, hx(o["skin"]), INK, 3)
    for wx in (x + 60, x + 460):
        ctx.arc(wx, 730, 26, 0, 6.3); paint(ctx, hx("#2c2c2c"))
    if int(t * 3) % 2 == 0:
        ctx.rectangle(0, 0, W, 60); paint(ctx, hx("#e74c3c", 0.3))


# ------------------------------------------------------------------ maternal / peds / mental health / community
def _m_newborn(ctx, t, o):
    """Newborn swaddled in the bassinet with a little hat, breathing; ID band."""
    _room(ctx, o, "#f3e8ea")
    ctx.rectangle(560, 640, 800, 60); paint(ctx, hx("#d9dee3"), INK, 4)
    smooth(ctx, [(600, 640), (620, 420), (1300, 420), (1320, 640)], t=0.3); paint(ctx, hx("#eaf6ff", 0.7), INK, 5)
    breath = math.sin(t * 3) * 6
    smooth(ctx, [(760, 600), (800, 470 - breath), (1180, 470 - breath), (1200, 600)], t=0.6)
    paint(ctx, lin(0, 470, 0, 600, [(0, hx("#ffd6e2")), (1, hx("#f4b6c8"))]), INK, 4)
    for k in range(3):
        ctx.new_path(); ctx.move_to(820 + k * 120, 480); ctx.line_to(800 + k * 120, 590); stroke(ctx, hx("#8fc3ea"), 6)
    ellipse(ctx, 720, 520, 70, 64); paint(ctx, hx(o["skin"]), INK, 4)
    smooth(ctx, [(650, 500), (680, 450), (760, 446), (790, 500), (720, 486)], t=0.6); paint(ctx, hx("#8fc3ea"), INK, 3)
    for ex in (700, 740):
        ctx.new_path(); ctx.arc(ex, 528, 8, 0.2, math.pi - 0.2); stroke(ctx, INK, 3)
    ctx.rectangle(560, 300, 300, 80); paint(ctx, hx("#ffffff"), INK, 3)
    _text(ctx, "BABY GIRL", 710, 355, 34, CORAL)
    _night_tint(ctx, o["time"])


def _m_fetal_monitor(ctx, t, o):
    """Fetal heart rate and contraction tracing scrolling on the strip."""
    ctx.rectangle(0, 0, W, H); paint(ctx, hx("#1a1f24"))
    ctx.rectangle(120, 120, 1680, 840); paint(ctx, hx("#fffdf6"), INK, 6)
    for k in range(13):
        ctx.new_path(); ctx.move_to(120 + k * 140, 120); ctx.line_to(120 + k * 140, 960); stroke(ctx, hx("#f2c1c1", 0.6), 2)
    for k in range(9):
        ctx.new_path(); ctx.move_to(120, 140 + k * 90); ctx.line_to(1800, 140 + k * 90); stroke(ctx, hx("#f2c1c1", 0.6), 2)
    fhr = int(_num(o.get("text", ""), r"(?:fetal heart|fhr|baby'?s heart)[^0-9]{0,20}(\d{2,3})", "140"))
    late = "late decel" in (o.get("text") or "").lower()
    ctx.new_path()
    for i in range(400):
        x = 120 + i * 4.2
        ph = (i + t * 40) / 60
        con = max(0.0, math.sin(ph * 0.9))
        y_f = 140 + (180 - fhr) * 6 + math.sin(i * 0.7) * 6 + (con ** 3) * (90 if late else -10)
        ctx.line_to(x, y_f)
    stroke(ctx, hx("#1d4f9e"), 4)
    ctx.new_path()
    for i in range(400):
        x = 120 + i * 4.2
        ph = (i + t * 40) / 60
        ctx.line_to(x, 900 - max(0.0, math.sin(ph * 0.9)) ** 2 * 260)
    stroke(ctx, hx("#7a3e9e"), 4)
    _text(ctx, f"FHR {fhr}", 300, 200, 44, hx("#1d4f9e"))
    _text(ctx, "Contractions", 360, 620, 36, hx("#7a3e9e"))


def _m_child_bed(ctx, t, o):
    """Child in a pediatric bed with a teddy bear and a parent's hand."""
    _room(ctx, o, "#e6f2e3")
    _bed(ctx, 520, 620, 700, o["skin"], blanket="#f6c26b", t=t, eyes_closed=False)
    ellipse(ctx, 1080, 600, 60, 70); paint(ctx, hx("#b07a4a"), INK, 4)                                 # teddy
    for s in (-1, 1):
        ctx.arc(1080 + s * 40, 540, 22, 0, 6.3); paint(ctx, hx("#b07a4a"), INK, 3)
    ellipse(ctx, 1080, 610, 24, 18); paint(ctx, hx("#e0b58a"))
    _iv_pole(ctx, 1420, 260, 960, t)
    _night_tint(ctx, o["time"])


def _m_therapeutic_talk(ctx, t, o):
    """Behavioral health: two chairs at an angle, open body language, calm room - therapeutic communication."""
    ctx.rectangle(0, 0, W, H); paint(ctx, hx("#ece7dc"))
    ctx.rectangle(0, 800, W, 280); paint(ctx, hx("#bba98c"))
    _window(ctx, 1200, 160, 520, 380, o["time"])
    for x, flip in ((640, 1), (1180, -1)):
        ctx.rectangle(x - 130, 560, 260, 60); paint(ctx, hx("#7d9aa6"), INK, 4)
        ctx.rectangle(x - 130 * flip - (20 if flip < 0 else 0), 380, 40, 240); paint(ctx, hx("#7d9aa6"), INK, 4)
        for lx in (x - 110, x + 90):
            ctx.rectangle(lx, 620, 20, 180); paint(ctx, hx("#5b6b72"))
    for k in range(3):
        r = 40 + ((t * 30 + k * 40) % 120)
        ctx.new_path(); ctx.arc(910, 520, r, 0, 6.3); stroke(ctx, TEAL[:3] + (max(0.0, 0.6 - r / 240),), 4)
    _label_card(ctx, "Sit at an angle · listen · open questions")


def _m_home_visit(ctx, t, o):
    """Home health visit: a living room - throw rug, cords, pill organizer, stairs - the nurse's safety scan."""
    ctx.rectangle(0, 0, W, H); paint(ctx, hx("#efe2cc"))
    ctx.rectangle(0, 760, W, 320); paint(ctx, hx("#b98f62"))
    _window(ctx, 220, 150, 420, 320, o["time"])
    ctx.rectangle(820, 470, 520, 230); paint(ctx, hx("#8a6f9a"), INK, 5)                                # couch
    ellipse(ctx, 700, 880, 260, 60); paint(ctx, hx("#c0392b", 0.8), INK, 4)                             # throw rug
    smooth(ctx, [(1400, 880), (1500, 860), (1600, 900), (1700, 870)], close=False, t=0.5); stroke(ctx, hx("#222"), 6)
    ctx.rectangle(1450, 640, 320, 80); paint(ctx, hx("#ffffff"), INK, 3)                                # pill organizer
    for k in range(7):
        ctx.rectangle(1460 + k * 44, 650, 38, 60); paint(ctx, hx(["#f2c94c", "#6ab0e8", "#e86a6a"][k % 3], 0.8), INK, 2)
    hazards = [(700, 880), (1550, 885), (1610, 680)]
    k = int(t / 1.2) % len(hazards)
    x, y = hazards[k]
    ctx.new_path(); ctx.arc(x, y, 90 + math.sin(t * 4) * 6, 0, 6.3); stroke(ctx, CORAL, 7)
    _label_card(ctx, "Home safety scan")


def _m_sbar(ctx, t, o):
    """SBAR card: Situation, Background, Assessment, Recommendation - each lights up in turn."""
    ctx.rectangle(0, 0, W, H); paint(ctx, DEEP)
    rows = [("S", "Situation", "what's happening now"), ("B", "Background", "history that matters"),
            ("A", "Assessment", "what you found"), ("R", "Recommendation", "what you need")]
    for i, (k, name, sub) in enumerate(rows):
        y = 150 + i * 210
        on = int(t / 1.2) % 4 == i
        ctx.rectangle(300, y, 1320, 170); paint(ctx, hx("#ffffff", 0.95 if on else 0.18), MINT if on else hx("#ffffff", 0.3), 4)
        ctx.arc(400, y + 85, 60, 0, 6.3); paint(ctx, CORAL if on else hx("#ffffff", 0.3))
        _text(ctx, k, 400, y + 110, 70, hx("#ffffff"))
        _text(ctx, name, 520, y + 85, 54, DEEP if on else hx("#ffffff"), center=False)
        _text(ctx, sub, 520, y + 140, 34, sh(DEEP, 1.4) if on else hx("#cfe8e4"), bold=False, center=False)


def _m_assignment_board(ctx, t, o):
    """Charge nurse's assignment board: nurses, aides, rooms - delegation and staffing."""
    ctx.rectangle(0, 0, W, H); paint(ctx, hx("#dfe8e6"))
    ctx.rectangle(220, 120, 1480, 840); paint(ctx, hx("#ffffff"), INK, 6)
    _text(ctx, "TODAY'S ASSIGNMENTS", 960, 200, 54, DEEP)
    cols = [("RN", ["501 · 502 · 503", "504 · 505"], TEAL), ("LPN", ["506 · 507"], hx("#7d5ba6")),
            ("CNA", ["vitals 501-507", "ambulate 503"], CORAL)]
    for i, (role, items, col) in enumerate(cols):
        x = 300 + i * 470
        ctx.rectangle(x, 260, 420, 80); paint(ctx, col)
        _text(ctx, role, x + 210, 318, 46, hx("#ffffff"))
        for j, it in enumerate(items):
            ctx.rectangle(x, 380 + j * 120, 420, 96); paint(ctx, hx("#f3f6f8"), INK, 2)
            _text(ctx, it, x + 210, 440 + j * 120, 34, INK)
    _label_card(ctx, "Delegate the task, keep the judgment")


def _m_evidence(ctx, t, o):
    """Evidence pyramid with the level the line talks about highlighted."""
    ctx.rectangle(0, 0, W, H); paint(ctx, hx("#f4f7f8"))
    levels = ["Systematic reviews", "Randomized trials", "Cohort studies", "Case-control", "Case reports", "Expert opinion"]
    text = (o.get("text") or "").lower()
    pick = next((i for i, l in enumerate(levels) if l.split()[0].lower() in text), int(t / 1.5) % len(levels))
    for i, l in enumerate(levels):
        top = 140 + i * 130
        half_top, half_bot = 120 + i * 120, 240 + i * 120
        poly(ctx, [(960 - half_top, top), (960 + half_top, top), (960 + half_bot, top + 120), (960 - half_bot, top + 120)])
        paint(ctx, TEAL if i == pick else hx("#cfe8e4"), INK, 3)
        _text(ctx, l, 960, top + 78, 38, hx("#ffffff") if i == pick else DEEP)


def _m_vaccine(ctx, t, o):
    """Intramuscular vaccine in the deltoid: vial, syringe at 90 degrees, bandage after."""
    ctx.rectangle(0, 0, W, H); paint(ctx, lin(0, 0, 0, H, [(0, hx("#e9f2f4")), (1, hx("#cadcde"))]))
    s = hx(o["skin"])
    smooth(ctx, [(600, 1080), (560, 420), (760, 260), (1100, 300), (1200, 560), (1180, 1080)], t=0.5)
    paint(ctx, lin(560, 0, 1200, 0, [(0, sh(s, 1.06)), (1, sh(s, 0.84))]), INK, 5)
    if t < 2.5:
        ctx.save(); ctx.translate(900, 470); ctx.rotate(0)
        ctx.rectangle(30, -24, 380, 48); paint(ctx, hx("#f4fbff", 0.95), INK, 4)
        ctx.rectangle(410, -36, 26, 72); paint(ctx, hx("#3a3a40"))
        ctx.rectangle(-30, -4, 60, 8); paint(ctx, hx("#c9ced3"))
        ctx.restore()
    else:
        ctx.arc(900, 470, 34, 0, 6.3); paint(ctx, hx("#f1d3a8"), INK, 3)
    ctx.rectangle(1380, 300, 160, 260); paint(ctx, hx("#eaf6ff", 0.9), INK, 4)
    ctx.rectangle(1400, 240, 120, 60); paint(ctx, hx("#f08a24"), INK, 3)
    _text(ctx, "VACCINE", 1460, 460, 28, hx("#1d4f6e"))
    _label_card(ctx, "IM injection · deltoid")


CLINICAL = {
    "insulin_pen":     ("insulin given with a pen into the abdomen (subcutaneous)", r"insulin pen|subcutaneous|subq|sub-q", "pills"),
    "insulin_vial":    ("drawing up insulin from a vial in units", r"insulin|units of (regular|lispro|glargine|nph)|draw(ing)? up", "pills"),
    "iv_push":         ("an IV push: syringe on the IV port, pushed slowly", r"\bpush(ed|ing)?\b|iv push|ivp\b|slow push", "drip"),
    "iv_pump":         ("an infusion pump showing the rate in mL/hr", r"pump|infusion|ml/hr|mL per hour|drip rate|titrat", "monitor_beep"),
    "glucose_check":   ("a fingerstick glucose check with the meter reading", r"fingerstick|glucose|blood sugar|accu-?chek|glucometer|hypoglyc|hyperglyc", "monitor_beep"),
    "bp_cuff":         ("a blood pressure cuff on the arm and the reading", r"blood pressure|\bbp\b|hypotens|hypertens|\d{2,3}/\d{2,3}", "monitor_beep"),
    "pulse_ox":        ("a pulse oximeter on a finger showing SpO2", r"pulse ox|spo2|sat(uration|s)?\b|oxygen sat|\bo2 sat", "monitor_beep"),
    "oxygen":          ("a patient on a nasal cannula with the oxygen flowmeter", r"nasal cannula|oxygen|liters|\bo2\b|non-?rebreather", "drip"),
    "lung_sounds":     ("listening to lung sounds with a stethoscope", r"lung sounds|crackles|wheez|breath sounds|auscultat|listen(ed)? to (his|her|the) lungs", "heartbeat"),
    "pain_scale":      ("the 0-10 pain scale", r"pain (scale|score|level)|out of 10|/10 pain|rates? (his|her|the) pain", ""),
    "lab_results":     ("lab results with the abnormal value flagged", r"\blabs?\b|potassium|sodium|creatinine|hemoglobin|platelet|\binr\b|lab result", "typing"),
    "bleeding":        ("a dressing soaking with blood and firm direct pressure", r"bleed(ing)?|hemorrhag|blood (is )?soak|saturat(ed|ing) (the )?dressing", "heartbeat"),
    "wound_care":      ("checking a surgical incision and dressing", r"incision|wound|dressing change|staples|drainage|dehiscence", ""),
    "handwashing":     ("hand hygiene at the sink", r"wash(ing)? (your|her|his) hands|hand hygiene|hand ?wash|sanitiz", "pour"),
    "ppe":             ("putting on PPE for isolation", r"\bppe\b|isolation|gown and gloves|n95|contact precautions|droplet", ""),
    "fall_risk":       ("fall precautions at the bedside", r"fall risk|fall precaution|bed alarm|non-?skid|fell\b|risk of falling", ""),
    "triage":          ("the ER triage desk with acuity levels", r"triage|\besi\b|acuity|waiting room|front door|walk(s|ed)? in", "overhead_page"),
    "ambulance_bay":   ("a patient arriving by ambulance through the ER doors", r"ambulance|paramedic|ems\b|brought in by|rolls? in", "siren"),
    "newborn":         ("a newborn swaddled in the bassinet", r"newborn|neonate|baby|infant|apgar", ""),
    "fetal_monitor":   ("the fetal heart rate and contraction tracing", r"fetal heart|fhr|contraction|decel|tracing|toco", "heartbeat"),
    "child_bed":       ("a child in a pediatric bed with a teddy bear", r"\bchild\b|toddler|\bkid\b|pediatric patient|\bboy\b|\bgirl\b|year-old", ""),
    "therapeutic_talk": ("a calm room with two chairs at an angle (therapeutic talk)", r"therapeutic|sit with|open-ended|active listening|de-?escalat", ""),
    "home_visit":      ("a home health visit and the safety scan", r"home (health|visit)|in (his|her) home|living room|throw rug", ""),
    "sbar":            ("an SBAR card: situation, background, assessment, recommendation", r"\bsbar\b|call the (doctor|provider)|hand-?off|report to", "phone_ring"),
    "assignment_board": ("the charge nurse's assignment board (delegation)", r"delegat|assignment|\bcna\b|\buap\b|\blpn\b|staffing", ""),
    "evidence":        ("the evidence pyramid", r"evidence|research|randomized|systematic review|\bpico\b|study\b", ""),
    "vaccine":         ("an intramuscular vaccine in the deltoid", r"vaccin|immuniz|flu shot|deltoid|\bim\b injection", ""),
}
CLINICAL.update({
    "isolation":       ("an isolation sign at the patient's door: airborne, droplet, contact or protective",
                        r"airborne|droplet|isolation|negative pressure|\bn95\b|tuberculosis|\btb\b|measles|varicella|chickenpox|pertussis|influenza|meningitis|mrsa|vre|neutropenic|protective precautions", "door"),
    "pressure_injury": ("pressure injury stages 1-4 on the skin layers", r"pressure (injury|ulcer|sore)|bed ?sore|stage (1|2|3|4|one|two|three|four|i{1,3}|iv)\b|non-?blanchable|unstageable|deep tissue", ""),
    "turning":         ("turning and repositioning every 2 hours, heels off the bed", r"turn(ing|ed)? (her|him|the resident|the patient)|reposition|every 2 hours|q2h|offload|heels", ""),
    "braden":          ("the Braden scale score", r"braden", ""),
    "cdiff":           ("C. diff contact precautions: soap and water, gown and gloves, bleach wipes", r"c\.? ?diff|clostridi|spores|soap and water", ""),
    "fall_found":      ("a resident found sitting on the floor beside the bed", r"on the floor|found (her|him) (down|on)|fell|fall(en)?\b|slipped", "gasp"),
    "walker":          ("an older adult walking with a walker, nurse beside them", r"walker|ambulat|gait belt|steady (her|him)|walking (her|him)", "footsteps"),
})
DRAW = {name: globals().get("_m_" + name, _m_handwashing) for name in CLINICAL}
# patients drawn with a patient skin tone (not the nurse's)
PATIENT_SKIN = set(CLINICAL) - {"braden", "cdiff", "handwashing", "ppe", "sbar", "assignment_board", "evidence", "pain_scale", "lab_results",
                                "iv_pump", "fetal_monitor", "triage", "home_visit", "therapeutic_talk"}


def register(moments_module) -> None:
    """Add the clinical moments to the moment library (engine/moments.py) so writer, picker and renderer use them."""
    moments_module.MOMENTS.update(CLINICAL)
    moments_module.DRAW.update(DRAW)
    for name in CLINICAL:
        if name not in moments_module.NAMES:
            moments_module.NAMES.append(name)


from . import moments as _moments  # noqa: E402
register(_moments)


# ================================================================== FULL SCENES (owner rule)
# OWNER RULE: real hospital environment, whole people with all limbs - never a hand or an arm floating alone.
# Each clinical picture = the show's real hospital set + the patient (lying in bed or standing, head to toe) + the
# nurse at the bedside, full body, + a close-up circle with the device and the numbers the line says.
import cairocffi as _cairo  # noqa: E402
import numpy as _np  # noqa: E402
import random as _random  # noqa: E402
from . import puppet as _puppet  # noqa: E402

PATIENT_SKINS = ["#8d5524", "#c68642", "#e0ac69", "#f1c27d", "#5c3a1e", "#a0662f", "#6b4128", "#d9a679"]
GOWN = ["#a9c8e4", "#b7d6c6", "#a7c3dc", "#c2cfe0"]      # real gown blues/greens

# moment -> (set, patient: bed|stand|child|none, nurse pose, close-up drawer or None, label)
SCENES = {
    "insulin_pen":     ("patient_room", "bed", "stand", "pen", "Subcutaneous insulin · rotate sites"),
    "insulin_vial":    ("med_room", "none", "clipboard", "vial", "Check the order and the units"),
    "iv_push":         ("patient_room", "bed", "stand", "push", "IV push: right rate, then reassess"),
    "iv_pump":         ("patient_room", "bed", "point", "pump", "Infusion rate"),
    "glucose_check":   ("patient_room", "bed", "stand", "glucose", "Point-of-care glucose"),
    "bp_cuff":         ("patient_room", "bed", "clipboard", "bp", "Blood pressure"),
    "pulse_ox":        ("patient_room", "bed", "clipboard", "spo2", "Oxygen saturation"),
    "oxygen":          ("patient_room", "bed", "point", "flow", "Nasal cannula oxygen"),
    "lung_sounds":     ("patient_room", "stand", "stand", "steth", "Listen: compare side to side"),
    "bleeding":        ("er_bay", "bed", "hands_up", "gauze", "Firm direct pressure · call for help"),
    "wound_care":      ("patient_room", "bed", "clipboard", "incision", "Look: redness, drainage, edges together"),
    "handwashing":     ("patient_room", "none", "stand", "soap", "Hand hygiene · at least 20 seconds"),
    "ppe":             ("hallway", "none", "stand", "ppe", "Put on: gown, mask, eyes, gloves"),
    "fall_risk":       ("patient_room", "bed", "point", "fall", "Bed low · alarm on · call light in reach"),
    "triage":          ("er_bay", "stand", "clipboard", "acuity", "Triage: sickest first"),
    "ambulance_bay":   ("er_bay", "bed", "clipboard", "ems", "EMS report: what, when, vitals"),
    "newborn":         ("labor_room", "none", "stand", "baby", "Newborn check"),
    "child_bed":       ("peds_room", "child", "stand", None, "Talk to the child, include the parent"),
    "therapeutic_talk": ("behavioral_unit", "stand", "stand", None, "Sit at an angle · listen · open questions"),
    "home_visit":      ("community_clinic", "stand", "clipboard", "home", "Home safety scan"),
    "sbar":            ("nurses_station", "none", "phone", "sbar", "SBAR: situation, background, assessment, recommendation"),
    "vaccine":         ("community_clinic", "stand", "stand", "vaccine", "IM injection · deltoid"),
    "pressure_injury": ("nursing_home_room", "bed", "clipboard", "stages", "Pressure injury: check heels, sacrum, hips"),
    "turning":         ("nursing_home_room", "bed", "point", "turn", "Turn every 2 hours · float the heels"),
    "braden":          ("nursing_home_room", "bed", "clipboard", "braden", "Braden scale: 18 or less = at risk"),
    "cdiff":           ("nursing_home_hall", "none", "stand", "cdiff", "C. diff: soap and water, not alcohol gel"),
    "fall_found":      ("nursing_home_room", "floor", "stand", "fallsteps", "Found on the floor: stay, call, assess first"),
    "walker":          ("nursing_home_hall", "walker", "stand", None, "Walker and gait belt · nurse on the weak side"),
}
SCENES["isolation"] = ("hallway", "none", "stand", "iso", "Isolation: the sign tells you the PPE")
ELDER_SETS = {"nursing_home_room", "nursing_home_hall", "rehab_room"}
BOARDS = {"pain_scale", "lab_results", "fetal_monitor", "assignment_board", "evidence"}   # full-screen charts + Marsha


def _alpha_paste(dst, src, x, y):
    x, y = int(round(x)), int(round(y))
    h, w = src.shape[:2]
    x0, y0, x1, y1 = max(0, x), max(0, y), min(dst.shape[1], x + w), min(dst.shape[0], y + h)
    if x1 <= x0 or y1 <= y0:
        return
    s = src[y0 - y:y1 - y, x0 - x:x1 - x]
    a = s[..., 3:4].astype(_np.float32) / 255.0
    d = dst[y0:y1, x0:x1]
    d[:] = (s[..., :3] * a + d * (1 - a)).astype(_np.uint8)


def _surface(w, h):
    surf = _cairo.ImageSurface(_cairo.FORMAT_ARGB32, w, h)
    ctx = _cairo.Context(surf)
    ctx.set_line_join(_cairo.LINE_JOIN_ROUND); ctx.set_line_cap(_cairo.LINE_CAP_ROUND)
    return surf, ctx


def _to_rgba(surf, w, h):
    surf.flush()
    a = _np.ndarray((h, w, 4), _np.uint8, surf.get_data(), strides=(surf.get_stride(), 4, 1)).copy()
    rgb = a[..., [2, 1, 0]].astype(_np.float32)
    al = a[..., 3:4].astype(_np.float32)
    rgb = _np.where(al > 0, rgb * 255.0 / _np.maximum(al, 1), 0)      # un-premultiply
    return _np.concatenate([_np.clip(rgb, 0, 255).astype(_np.uint8), a[..., 3:4]], axis=2)


def patient_spec(seed: int, child: bool = False, elder: bool = False) -> dict:
    """A fictional patient in a hospital gown and non-skid socks; older adults get gray or white hair, often glasses."""
    r = _random.Random(seed)
    male = r.random() < 0.5
    hair = r.choice(["fade", "buzz", "waves", "curly"] if male else ["bun", "curly", "afro", "long", "ponytail", "bob"])
    if elder:
        hair = r.choice(["buzz", "waves", "bald"] if male else ["bun", "curly", "bob"])
    return {"name": "Patient", "build": "slim" if child else ("male" if male else r.choice(["curvy", "slim"])),
            "skin": r.choice(PATIENT_SKINS), "hair": hair,
            "hair_color": r.choice(["#d9d9d9", "#bfbfbf", "#efefef", "#a6a6a6"]) if elder else r.choice(["#1d120c", "#3b2416", "#6b4a2b", "#2a1a12"]),
            "outfit": "gown", "top": r.choice(GOWN), "bottom": r.choice(["#7d93a8", "#8a9a8c", "#9087a6", "#6f8597"]),
            "shoes": "#f2d35a", "shoe_kind": "socks", "extras": ["glasses"] if elder and r.random() < 0.6 else []}


# ------------------------------------------------------------------ the bed, seen from its foot (owner rule: no impossible pose)
# The head of the bed is against the back wall and raised; the patient sits with their back against it, facing the
# viewer, legs stretched toward us along the mattress, feet (non-skid socks) near the footboard. Nothing is turned
# sideways or cut: the legs are only foreshortened, the way a camera at the foot of the bed sees them.
BED_X, BED_TOP, BED_NEAR = 1060, 560, 900          # centre, far edge of the mattress, near edge (footboard)


def _bed_back():
    surf, ctx = _surface(W, H)
    x = BED_X
    ctx.rectangle(x - 300, BED_TOP - 330, 600, 360); paint(ctx, lin(0, BED_TOP - 330, 0, BED_TOP, [(0, hx("#e4e9ee")), (1, hx("#bfc8d0"))]), INK, 5)   # headboard
    smooth(ctx, [(x - 250, BED_TOP + 20), (x - 240, BED_TOP - 260), (x + 240, BED_TOP - 260), (x + 250, BED_TOP + 20)], t=0.25)                       # raised backrest
    paint(ctx, lin(0, BED_TOP - 260, 0, BED_TOP, [(0, hx("#ffffff")), (1, hx("#dde5eb"))]), INK, 4)
    smooth(ctx, [(x - 150, BED_TOP - 40), (x - 140, BED_TOP - 150), (x + 140, BED_TOP - 150), (x + 150, BED_TOP - 40)], t=0.5)          # pillow behind the back
    paint(ctx, lin(0, BED_TOP - 150, 0, BED_TOP - 40, [(0, hx("#ffffff")), (1, hx("#e6ecf0"))]), INK, 3)
    poly(ctx, [(x - 270, BED_TOP), (x + 270, BED_TOP), (x + 360, BED_NEAR), (x - 360, BED_NEAR)])                                            # mattress top
    paint(ctx, lin(0, BED_TOP, 0, BED_NEAR, [(0, hx("#f4f7f9")), (1, hx("#ffffff"))]), INK, 4)
    for sd in (-1, 1):                                                                                                                       # side rails, lowered
        poly(ctx, [(x + sd * 285, BED_TOP + 60), (x + sd * 300, BED_TOP + 40), (x + sd * 350, BED_NEAR - 80), (x + sd * 335, BED_NEAR - 60)])
        paint(ctx, hx("#c9d0d6"), INK, 3)
    return _to_rgba(surf, W, H)


def _bed_front():
    surf, ctx = _surface(W, H)
    x = BED_X
    ctx.rectangle(x - 360, BED_NEAR, 720, 46); paint(ctx, hx("#dfe5ea"), INK, 4)                                                             # mattress edge
    ctx.rectangle(x - 380, BED_NEAR + 40, 760, 34); paint(ctx, lin(0, BED_NEAR + 40, 0, BED_NEAR + 74, [(0, hx("#c9d0d6")), (1, hx("#9aa3ab"))]), INK, 4)  # low footboard
    for lx in (x - 340, x + 320):
        ctx.rectangle(lx, BED_NEAR + 74, 22, 70); paint(ctx, hx("#9aa3ab"), INK, 3)
        ctx.arc(lx + 11, BED_NEAR + 150, 18, 0, 6.3); paint(ctx, hx("#2e2e32"), INK, 3)
    return _to_rgba(surf, W, H)


def _sick_look(name: str, text: str) -> tuple[str, bool]:
    """The patient's face matches the numbers in the line: (expression, sweating)."""
    try:
        g = int(_glucose(text)) if re.search(r"sugar|glucose|fingerstick", text, re.I) else 100
        sys_bp = int(_bp(text).split("/")[0]) if re.search(r"\d{2,3}\s*/\s*\d{2,3}", text) else 120
        sat = int(_spo2(text)) if re.search(r"sat|spo2|oxygen", text, re.I) else 98
    except ValueError:
        g, sys_bp, sat = 100, 120, 98
    if g < 70:
        return "worried", True                     # low sugar: shaky, sweaty
    if sat < 92 or sys_bp < 90 or name in ("bleeding",):
        return "worried", sys_bp < 90 or name == "bleeding"
    if re.search(r"pain|hurts|chest pain", text, re.I):
        return "sad", False
    return "neutral", False


def _patient_in_bed(spec, t, expr="neutral", height=840):
    """The whole patient seen from the foot of the bed (owner-approved look): back against the raised head, gown on,
    legs coming toward the viewer (foreshortened, widening toward the feet in non-skid socks). Nothing sideways.
    Returns (RGBA, hip y, hand points)."""
    look = -0.5 if int(t / 3.0) % 3 else -1.0            # owner rule: patients look at the nurse or around, not at us
    img, _ = _puppet.render(spec, "stand", expr, 0, (t % 4.1) < 0.15, look, height)
    import cv2
    k = height / 1000.0
    cut = int((_puppet.OY + 600) * k)                     # the lap: hands rest on it
    upper, lower = img[:cut], img[cut:int((_puppet.OY + 1012) * k)]
    lh, lw = lower.shape[:2]
    new_h = max(2, int(lh * 0.42))
    grow = 1.38                                           # the feet are closest to the camera: drawn widest
    out_w = int(lw * grow)
    src = _np.float32([[0, 0], [lw, 0], [lw, lh], [0, lh]])
    dst = _np.float32([[(out_w - lw) / 2, 0], [(out_w + lw) / 2, 0], [out_w, new_h], [0, new_h]])
    legs = cv2.warpPerspective(lower, cv2.getPerspectiveTransform(src, dst), (out_w, new_h), flags=cv2.INTER_LINEAR)
    dx = (out_w - upper.shape[1]) // 2
    over = int(18 * k)
    out = _np.zeros((upper.shape[0] + new_h - over, out_w, 4), _np.uint8)
    _alpha_rgba(out, legs, 0, upper.shape[0] - over)
    _alpha_rgba(out, upper, dx, 0)
    sh_x = _puppet_sh(spec)
    hands = [(dx + (_puppet.OX + sx * (sh_x + 20)) * k, (_puppet.OY + 560) * k) for sx in (-1, 1)]
    return out, cut - over, hands


def _blanket(frame, x_mid, waist_y, near_y, spec, t, color):
    """Blanket from the waist to the end of the bed, in perspective, with the legs' shape under it and the socks."""
    surf, ctx = _surface(W, H)
    breath = math.sin(t * 2.0) * 2
    top_w, near_w = 190, 330
    pts = [(x_mid - top_w, waist_y - 10 - breath), (x_mid + top_w, waist_y - 10 - breath),
           (x_mid + near_w, near_y - 30), (x_mid + near_w - 20, near_y + 20), (x_mid - near_w + 20, near_y + 20), (x_mid - near_w, near_y - 30)]
    smooth(ctx, pts, t=0.25)
    c = hx(color)
    paint(ctx, lin(0, waist_y, 0, near_y, [(0, sh(c, 0.9)), (0.5, c), (1, sh(c, 1.08))]), INK, 4)
    for sd in (-1, 1):                                    # each leg under the blanket: thigh -> knee -> shin, widening toward us
        kx, ky = x_mid + sd * 95, waist_y + (near_y - waist_y) * 0.42
        ctx.new_path(); ctx.move_to(x_mid + sd * 70, waist_y + 20); ctx.curve_to(kx, ky - 40, kx + sd * 10, ky, kx + sd * 6, ky + 20)
        ctx.curve_to(kx + sd * 20, ky + 90, x_mid + sd * 150, near_y - 80, x_mid + sd * 150, near_y - 10)
        stroke(ctx, sh(c, 0.72), 4)
        ellipse(ctx, kx + sd * 4, ky + 6, 46, 26); paint(ctx, sh(c, 1.12)[:3] + (0.55,))          # knee highlight
    ctx.new_path(); ctx.move_to(x_mid, waist_y + 30); ctx.curve_to(x_mid + 6, waist_y + 140, x_mid - 6, near_y - 140, x_mid, near_y - 20)
    stroke(ctx, sh(c, 0.75)[:3] + (0.7,), 3)              # the fold between the legs
    ctx.new_path(); ctx.move_to(x_mid - top_w + 10, waist_y + 12 - breath); ctx.line_to(x_mid + top_w - 10, waist_y + 12 - breath)
    stroke(ctx, hx("#ffffff", 0.7), 6)                    # the folded-down sheet edge
    sock = hx(spec.get("shoes", "#f2d35a"))
    for sd in (-1, 1):                                    # feet in non-skid socks at the end of the bed (closest = biggest)
        fx = x_mid + sd * 150
        smooth(ctx, [(fx - 46, near_y + 4), (fx - 40, near_y - 64), (fx, near_y - 88), (fx + 40, near_y - 64), (fx + 46, near_y + 4), (fx, near_y + 18)], t=0.7)
        paint(ctx, lin(0, near_y - 88, 0, near_y + 18, [(0, sh(sock, 1.1)), (1, sh(sock, 0.85))]), INK, 4)
        for gx in range(-24, 30, 16):
            for gy in (-40, -18):
                ctx.arc(fx + gx, near_y + gy, 4, 0, 6.3); paint(ctx, sh(sock, 0.62))
    _alpha_paste(frame, _to_rgba(surf, W, H), 0, 0)


def spec_b(spec):
    return {"sh": _puppet_sh(spec)}


def _puppet_sh(spec):
    """Shoulder half-width of a character's build (puppet.py's build table)."""
    for v in vars(_puppet).values():
        if isinstance(v, dict) and spec.get("build", "slim") in v and isinstance(v[spec.get("build", "slim")], dict) and "sh" in v[spec.get("build", "slim")]:
            return v[spec.get("build", "slim")]["sh"] - 6
    return 98


def _sweat(frame, x, y, t):
    surf, ctx = _surface(140, 140)
    for i, (ox, oy) in enumerate(((30, 40), (100, 30), (60, 90))):
        yy = oy + ((t * 30 + i * 20) % 30)
        smooth(ctx, [(ox, yy - 12), (ox + 7, yy + 4), (ox, yy + 10), (ox - 7, yy + 4)], t=0.8); paint(ctx, hx("#9fd8ff", 0.9), hx("#4a90c2"), 2)
    _alpha_paste(frame, _to_rgba(surf, 140, 140), x - 70, y - 70)


def _alpha_rgba(dst, src, x, y):
    """Alpha-over for RGBA onto RGBA."""
    h, w = src.shape[:2]
    x0, y0, x1, y1 = max(0, x), max(0, y), min(dst.shape[1], x + w), min(dst.shape[0], y + h)
    if x1 <= x0 or y1 <= y0:
        return
    s = src[y0 - y:y1 - y, x0 - x:x1 - x].astype(_np.float32)
    d = dst[y0:y1, x0:x1].astype(_np.float32)
    sa, da = s[..., 3:4] / 255.0, d[..., 3:4] / 255.0
    oa = sa + da * (1 - sa)
    rgb = (s[..., :3] * sa + d[..., :3] * da * (1 - sa)) / _np.maximum(oa, 1e-6)
    dst[y0:y1, x0:x1] = _np.concatenate([rgb, oa * 255], axis=2).clip(0, 255).astype(_np.uint8)


# ------------------------------------------------------------------ what the nurse holds (show it)
HELD = {"glucose_check": "meter", "insulin_pen": "pen", "insulin_vial": "syringe", "iv_push": "syringe",
        "vaccine": "syringe", "bleeding": "gauze", "wound_care": "gauze", "lung_sounds": "steth", "pulse_ox": "probe"}


def _held_item(kind, text):
    surf, ctx = _surface(160, 160)
    c = 80
    if kind == "meter":
        ctx.rectangle(c - 30, c - 46, 60, 92); paint(ctx, hx("#3a4650"), INK, 3)
        ctx.rectangle(c - 22, c - 38, 44, 34); paint(ctx, hx("#d7f3e8"))
        _text(ctx, _glucose(text), c, c - 13, 20, CORAL if int(_glucose(text)) < 70 else DEEP)
        ctx.rectangle(c - 5, c - 70, 10, 26); paint(ctx, hx("#ffffff"), INK, 2)
    elif kind in ("syringe", "pen"):
        ctx.save(); ctx.translate(c, c); ctx.rotate(-0.6)
        ctx.rectangle(-55, -11, 90, 22); paint(ctx, hx("#f4fbff") if kind == "syringe" else hx("#9fd0ef"), INK, 3)
        ctx.rectangle(35, -16, 12, 32); paint(ctx, hx("#3a3a40") if kind == "syringe" else hx("#f08a24"), INK, 2)
        ctx.rectangle(-75, -2, 20, 4); paint(ctx, hx("#c9ced3"))
        ctx.restore()
    elif kind == "gauze":
        ctx.rectangle(c - 40, c - 30, 80, 60); paint(ctx, hx("#ffffff"), INK, 3)
        for k in range(3):
            ctx.new_path(); ctx.move_to(c - 40, c - 15 + k * 15); ctx.line_to(c + 40, c - 15 + k * 15); stroke(ctx, hx("#e3e8ec"), 2)
    elif kind == "steth":
        ctx.arc(c, c, 18, 0, 6.3); paint(ctx, hx("#d3dae0"), hx("#4a5560"), 5)
    elif kind == "probe":
        ctx.rectangle(c - 18, c - 14, 36, 28); paint(ctx, hx("#eef1f4"), INK, 3)
        ctx.rectangle(c - 12, c - 8, 24, 10); paint(ctx, hx("#0c1a20"))
    return _to_rgba(surf, 160, 160)


# ------------------------------------------------------------------ close-ups (device and numbers only)
def _ring(ctx, r):
    ctx.new_path(); ctx.arc(r, r, r - 8, 0, 6.3); stroke(ctx, hx("#ffffff"), 14)
    ctx.new_path(); ctx.arc(r, r, r - 8, 0, 6.3); stroke(ctx, TEAL, 6)


def _dev_screen(ctx, cx, cy, w, h, title, value, unit, col=MINT):
    ctx.rectangle(cx - w / 2 - 16, cy - h / 2 - 16, w + 32, h + 32); paint(ctx, lin(0, cy - h, 0, cy + h, [(0, hx("#4b5a66")), (1, hx("#2c3640"))]), INK, 5)
    ctx.rectangle(cx - w / 2, cy - h / 2, w, h); paint(ctx, hx("#0c1a20"))
    _text(ctx, title, cx, cy - h * 0.26, h * 0.13, hx("#9fb8c2"))
    _text(ctx, value, cx, cy + h * 0.16, h * 0.36, col)
    _text(ctx, unit, cx, cy + h * 0.38, h * 0.11, hx("#9fb8c2"), bold=False)


def _closeup(kind, t, text, r=250):
    s = 2 * r
    surf, ctx = _surface(s, s)
    ctx.save(); ctx.arc(r, r, r - 10, 0, 6.3); ctx.clip()
    ctx.rectangle(0, 0, s, s); paint(ctx, lin(0, 0, 0, s, [(0, hx("#f4f8f9")), (1, hx("#dbe7ea"))]))
    c = r
    if kind == "glucose":
        v = _glucose(text)
        col = CORAL if int(v) < 70 or int(v) > 250 else DEEP
        ctx.rectangle(c - 120, c - 170, 240, 340); paint(ctx, lin(0, 0, 0, s, [(0, hx("#4b5a66")), (1, hx("#2c3640"))]), INK, 5)
        ctx.rectangle(c - 95, c - 140, 190, 150); paint(ctx, hx("#d7f3e8"))
        _text(ctx, v if t > 1.0 else "...", c, c - 50, 80, col); _text(ctx, "mg/dL", c, c - 4, 26, DEEP, bold=False)
        ctx.rectangle(c - 20, c + 170, 40, 70); paint(ctx, hx("#ffffff"), INK, 3)
        for k in (-1, 1):
            ctx.arc(c + k * 50, c + 90, 26, 0, 6.3); paint(ctx, hx("#7f8f9a"), INK, 3)
    elif kind == "bp":
        _dev_screen(ctx, c, c - 20, 330, 220, "NIBP", _bp(text) if t > 1.2 else "---", "mmHg")
        _text(ctx, f"HR {_hr(text)}", c, c + 150, 40, DEEP)
    elif kind == "spo2":
        v = _spo2(text)
        col = MINT if int(v) >= 94 else (hx("#f2c94c") if int(v) >= 90 else CORAL)
        _dev_screen(ctx, c, c - 20, 320, 220, "SpO2", f"{v}%", "pulse ox", col)
        _ecg(ctx, c - 160, c + 110, 320, 80, t, TEAL)
    elif kind == "pump":
        rate = _num(text, r"(\d{1,4})\s*(?:ml|mL)\s*(?:/|an?|per)\s*h", "125")
        _dev_screen(ctx, c, c - 30, 330, 220, "RATE", rate, "mL/hr")
        for k, col in enumerate(("#27ae60", "#f2c94c", "#e74c3c")):
            ctx.rectangle(c - 150 + k * 110, c + 120, 80, 50); paint(ctx, hx(col), INK, 3)
    elif kind == "pen":
        units = max(0, int(10 - t * 3))
        ctx.save(); ctx.translate(c, c); ctx.rotate(-0.5)
        ctx.rectangle(-200, -40, 360, 80); paint(ctx, lin(0, -40, 0, 40, [(0, hx("#d9f1ff")), (1, hx("#7fb9de"))]), INK, 4)
        ctx.rectangle(160, -46, 70, 92); paint(ctx, hx("#f08a24"), INK, 4)
        ctx.rectangle(60, -30, 80, 60); paint(ctx, hx("#ffffff"), INK, 2)
        _text(ctx, str(units), 100, 18, 44, INK)
        ctx.rectangle(-236, -5, 36, 10); paint(ctx, hx("#c9ced3"))
        ctx.restore()
        _text(ctx, "units", c, c + 170, 34, DEEP, bold=False)
    elif kind in ("vial", "push", "vaccine"):
        pull = min(1.0, t / 2.5)
        if kind != "push":
            ctx.rectangle(c - 170, c - 190, 140, 190); paint(ctx, hx("#eaf6ff", 0.9), INK, 4)
            ctx.rectangle(c - 150, c - 230, 100, 44); paint(ctx, hx("#f08a24"), INK, 3)
            _text(ctx, "VACCINE" if kind == "vaccine" else "INSULIN", c - 100, c - 90, 24, hx("#1d4f6e"))
        ctx.save(); ctx.translate(c + 40, c - 160)
        ctx.rectangle(-28, 0, 56, 300); paint(ctx, hx("#f4fbff", 0.95), INK, 4)
        for k in range(10):
            ctx.new_path(); ctx.move_to(-28, 20 + k * 28); ctx.line_to(-28 + (20 if k % 5 == 0 else 10), 20 + k * 28); stroke(ctx, INK, 2)
        fill = (1 - pull) if kind == "push" else pull
        ctx.rectangle(-24, 4, 48, 30 + fill * 200); paint(ctx, hx("#cdeaff", 0.85))
        ctx.rectangle(-38, 34 + fill * 200, 76, 16); paint(ctx, hx("#3a3a40"))
        ctx.rectangle(-8, 50 + fill * 200, 16, 240); paint(ctx, hx("#e0e4e8"), INK, 3)
        ctx.rectangle(-3, -40, 6, 42); paint(ctx, hx("#c9ced3"))
        ctx.restore()
        if kind == "push":
            _wall_clock(ctx, c - 120, c - 40, 80, 10, int(t * 5) % 60, spin=0.0)
            _text(ctx, "slow push", c - 120, c + 90, 30, DEEP)
    elif kind == "flow":
        lpm = _num(text, r"(\d{1,2})\s*(?:l|liters?)\b", "2")
        ctx.rectangle(c - 60, c - 190, 120, 340); paint(ctx, hx("#e9eef2"), INK, 5)
        ctx.rectangle(c - 30, c - 160, 60, 220); paint(ctx, hx("#d7f0ff", 0.8), INK, 3)
        ctx.arc(c, c + 50 - min(10, int(lpm)) * 20, 18, 0, 6.3); paint(ctx, hx("#27ae60"), INK, 2)
        for k in range(3):
            ellipse(ctx, c - 20 + k * 20, c + 120 - ((t * 60 + k * 30) % 50), 6, 6); paint(ctx, hx("#bfe8ff"))
        _text(ctx, f"{lpm} L/min", c, c + 210, 40, DEEP)
    elif kind == "steth":
        for rr in range(3):
            rad = 40 + ((t * 70 + rr * 40) % 140)
            ctx.new_path(); ctx.arc(c, c, rad, 0, 6.3); stroke(ctx, TEAL[:3] + (max(0.0, 1 - rad / 180),), 5)
        ctx.arc(c, c, 70, 0, 6.3); paint(ctx, hx("#d3dae0"), hx("#4a5560"), 8)
        ctx.arc(c, c, 34, 0, 6.3); paint(ctx, hx("#9aa4ad"))
        ctx.new_path(); ctx.move_to(c + 50, c - 50); ctx.curve_to(c + 140, c - 150, c + 200, c - 200, c + 300, c - 260); stroke(ctx, hx("#1d2733"), 16)
    elif kind == "gauze":
        ctx.rectangle(c - 160, c - 110, 320, 220); paint(ctx, hx("#ffffff"), INK, 4)
        sp = min(1.0, 0.35 + t * 0.12)
        ellipse(ctx, c, c, 110 * sp, 70 * sp, 0.2); paint(ctx, BLOOD[:3] + (0.75,))
        for k in range(3):
            x = c - 110 + k * 110
            poly(ctx, [(x - 14, c - 230), (x + 14, c - 230), (x + 14, c - 160), (x + 30, c - 160), (x, c - 120), (x - 30, c - 160), (x - 14, c - 160)])
            paint(ctx, CORAL, INK, 2)
    elif kind == "incision":
        ctx.rectangle(c - 200, c - 90, 400, 180); paint(ctx, hx("#ffffff"), INK, 4)
        ctx.new_path(); ctx.move_to(c - 150, c); ctx.curve_to(c - 50, c - 20, c + 50, c - 20, c + 150, c); stroke(ctx, hx("#c98a8a"), 9)
        for k in range(7):
            ctx.rectangle(c - 135 + k * 45 - 4, c - 30, 8, 44); paint(ctx, hx("#9aa3ab"), INK, 1.5)
        _text(ctx, "redness? drainage?", c, c + 140, 28, DEEP)
    elif kind == "soap":
        for k in range(16):
            a = k * 2.3 + t
            ellipse(ctx, c + math.cos(a) * 140, c + math.sin(a * 1.3) * 110, 18 + (k % 3) * 8, 18 + (k % 3) * 8)
            paint(ctx, hx("#ffffff", 0.9), hx("#9fcbe6"), 3)
        _text(ctx, f"{min(20, int(t * 4))}s", c, c + 30, 110, DEEP)
    elif kind == "ppe":
        for i, (lab, col) in enumerate((("GOWN", "#f2e6a8"), ("MASK", "#bfe4ff"), ("EYES", "#e6f2f8"), ("GLOVES", "#8fb7ff"))):
            y = c - 170 + i * 95
            on = t > i * 0.6
            ctx.arc(c - 150, y + 30, 28, 0, 6.3); paint(ctx, TEAL if on else hx("#c9d6da"))
            _text(ctx, str(i + 1), c - 150, y + 44, 34, hx("#ffffff"))
            ctx.rectangle(c - 100, y + 4, 260, 56); paint(ctx, hx(col), INK, 3)
            _text(ctx, lab, c + 30, y + 46, 34, DEEP)
    elif kind == "fall":
        for i, lab in enumerate(("BED LOW", "ALARM ON", "CALL LIGHT", "NON-SKID SOCKS")):
            y = c - 150 + i * 90
            ctx.rectangle(c - 190, y, 380, 66); paint(ctx, hx("#f2c94c") if t > i * 0.5 else hx("#eee7c8"), INK, 3)
            _text(ctx, lab, c, y + 46, 34, INK)
    elif kind == "acuity":
        level = _num(text, r"(?:esi|level|acuity)\s*(\d)", "2")
        cols = {"1": "#c0392b", "2": "#e67e22", "3": "#f2c94c", "4": "#27ae60", "5": "#2b6cb0"}
        for i in range(5):
            on = str(i + 1) == level
            ctx.rectangle(c - 170 + i * 70, c - 170, 60, 60); paint(ctx, hx(cols[str(i + 1)], 1.0 if on else 0.3), INK, 4 if on else 2)
            _text(ctx, str(i + 1), c - 140 + i * 70, c - 124, 36, hx("#ffffff"))
        for i, lab in enumerate(("Airway", "Breathing", "Circulation", "Mental status")):
            y = c - 40 + i * 62
            ctx.rectangle(c - 170, y - 30, 40, 40); paint(ctx, hx("#ffffff"), INK, 3)
            if t > 0.6 + i * 0.6:
                ctx.new_path(); ctx.move_to(c - 164, y - 12); ctx.line_to(c - 152, y); ctx.line_to(c - 132, y - 26); stroke(ctx, hx("#27ae60"), 6)
            _text(ctx, lab, c - 110, y, 34, INK, center=False)
    elif kind == "ems":
        for i, lab in enumerate(("What happened", "When it started", "Vitals en route", "What was given")):
            y = c - 150 + i * 85
            ctx.rectangle(c - 200, y, 400, 64); paint(ctx, hx("#ffffff"), TEAL if t > i * 0.6 else hx("#c9d6da"), 4)
            _text(ctx, lab, c, y + 44, 32, DEEP)
    elif kind == "baby":
        breath = math.sin(t * 3) * 5
        smooth(ctx, [(c - 160, c + 80), (c - 150, c - 60), (c + 180, c - 60), (c + 190, c + 80)], t=0.3); paint(ctx, hx("#eaf6ff", 0.8), INK, 4)
        smooth(ctx, [(c - 70, c + 50), (c - 40, c - 40 - breath), (c + 150, c - 40 - breath), (c + 160, c + 50)], t=0.6)
        paint(ctx, lin(0, c - 40, 0, c + 50, [(0, hx("#ffd6e2")), (1, hx("#f4b6c8"))]), INK, 4)
        ellipse(ctx, c - 100, c - 10, 60, 55); paint(ctx, hx("#c68642"), INK, 4)
        smooth(ctx, [(c - 160, c - 25), (c - 135, c - 70), (c - 65, c - 72), (c - 40, c - 25), (c - 100, c - 40)], t=0.6); paint(ctx, hx("#8fc3ea"), INK, 3)
        for ex in (c - 120, c - 85):
            ctx.new_path(); ctx.arc(ex, c - 2, 7, 0.2, math.pi - 0.2); stroke(ctx, INK, 3)
        _text(ctx, "color · breathing", c, c + 160, 30, DEEP)
    elif kind == "home":
        for i, lab in enumerate(("Throw rugs", "Cords on the floor", "Pills sorted right?", "Stairs and lighting")):
            y = c - 150 + i * 85
            ctx.rectangle(c - 200, y, 400, 64); paint(ctx, hx("#ffffff"), CORAL if int(t / 1.2) % 4 == i else hx("#c9d6da"), 4)
            _text(ctx, lab, c, y + 44, 32, DEEP)
    elif kind == "sbar":
        for i, (k, lab) in enumerate((("S", "Situation"), ("B", "Background"), ("A", "Assessment"), ("R", "Recommendation"))):
            y = c - 160 + i * 88
            on = int(t / 1.2) % 4 == i
            ctx.arc(c - 160, y + 32, 30, 0, 6.3); paint(ctx, CORAL if on else hx("#c9d6da"))
            _text(ctx, k, c - 160, y + 48, 36, hx("#ffffff"))
            _text(ctx, lab, c - 115, y + 44, 31, DEEP if on else hx("#6b7f86"), center=False)
    elif kind == "iso":                                 # the right sign for the type of precaution the line names
        low = text.lower()
        if re.search(r"airborne|tuberculosis|\btb\b|measles|varicella|chickenpox|negative pressure|n95|disseminated", low):
            title, col, items = "AIRBORNE", "#2b6cb0", ("N95 respirator", "Negative pressure", "Door closed", "Patient masks out")
        elif re.search(r"droplet|influenza|flu\b|pertussis|meningitis|mumps|rubella|covid", low):
            title, col, items = "DROPLET", "#27ae60", ("Surgical mask", "Private room", "Within 3-6 feet", "Patient masks out")
        elif re.search(r"neutropenic|protective|low white|wbc|chemo|transplant", low):
            title, col, items = "PROTECTIVE", "#7d5ba6", ("Positive pressure", "No fresh flowers", "Mask if sick", "Hand hygiene")
        else:
            title, col, items = "CONTACT", "#e67e22", ("Gown + gloves", "Own equipment", "C. diff: soap+water", "MRSA, VRE, scabies")
        ctx.rectangle(c - 210, c - 205, 420, 410); paint(ctx, hx("#ffffff"), hx(col), 8)
        ctx.rectangle(c - 210, c - 205, 420, 80); paint(ctx, hx(col))
        _text(ctx, title, c, c - 150, 44, hx("#ffffff"))
        for i, lab in enumerate(items):
            y = c - 80 + i * 68
            ctx.arc(c - 165, y, 16, 0, 6.3); paint(ctx, hx(col))
            _text(ctx, lab, c - 135, y + 11, 28, INK, center=False)
    elif kind == "stages":                              # textbook skin-layer diagram, the stage named in the line lit up
        st = _num(text, r"stage\s*(1|2|3|4|one|two|three|four)", "2")
        st = {"one": "1", "two": "2", "three": "3", "four": "4"}.get(st, st)
        for i in range(4):
            x0 = c - 220 + i * 112
            on = str(i + 1) == st
            for j, (col, hh) in enumerate((("#e8b99a", 40), ("#f2d6a8", 50), ("#e0c08f", 40), ("#c97b6b", 40))):   # epidermis, dermis, fat, muscle
                ctx.rectangle(x0, c - 90 + sum(h for _, h in (("", 40), ("", 50), ("", 40), ("", 40))[:j]), 100, hh); paint(ctx, hx(col, 1.0 if on else 0.45))
            depth = [14, 50, 120, 170][i]
            smooth(ctx, [(x0 + 20, c - 90), (x0 + 30, c - 90 + depth), (x0 + 70, c - 90 + depth), (x0 + 80, c - 90)], t=0.6)
            paint(ctx, hx("#b4535a", 0.85 if on else 0.35) if i else hx("#e2735f", 0.7 if on else 0.3))
            ctx.rectangle(x0, c - 90, 100, 170); stroke(ctx, TEAL if on else hx("#9aa8ae"), 5 if on else 2)
            _text(ctx, f"Stage {i + 1}", x0 + 50, c + 120, 24, DEEP if on else hx("#7d8b91"))
        _text(ctx, ["red, doesn't fade", "open, shallow", "into the fat", "muscle or bone"][int(st) - 1], c, c - 130, 30, DEEP)
    elif kind == "turn":
        _wall_clock(ctx, c, c - 30, 120, (int(t) % 12) or 2, 0, spin=0.0)
        for k in range(3):
            a0 = -1.2 + k * 2.1
            ctx.new_path(); ctx.arc(c, c - 30, 160, a0, a0 + 1.2); stroke(ctx, CORAL, 10)
        _text(ctx, "every 2 hours", c, c + 180, 38, DEEP)
    elif kind == "braden":
        score = _num(text, r"braden[^0-9]{0,20}(\d{1,2})", "14")
        for i, lab in enumerate(("Sensory", "Moisture", "Activity", "Mobility", "Nutrition", "Friction")):
            y = c - 160 + i * 50
            ctx.rectangle(c - 170, y, 260, 40); paint(ctx, hx("#ffffff"), hx("#c9d6da"), 2)
            _text(ctx, lab, c - 155, y + 29, 25, DEEP, center=False)
        col = CORAL if int(score) <= 18 else hx("#27ae60")
        ctx.arc(c + 160, c - 40, 62, 0, 6.3); paint(ctx, col)
        _text(ctx, score, c + 160, c - 20, 56, hx("#ffffff"))
        _text(ctx, "at risk" if int(score) <= 18 else "low risk", c + 160, c + 60, 28, col)
    elif kind == "cdiff":
        ctx.rectangle(c - 210, c - 200, 420, 400); paint(ctx, hx("#fff6d6"), hx("#e0a800"), 6)
        _text(ctx, "CONTACT PLUS", c, c - 140, 44, hx("#8a5a00"))
        for i, lab in enumerate(("Gown + gloves", "Soap + water", "Bleach wipes", "No alcohol gel")):
            y = c - 80 + i * 68
            ctx.arc(c - 160, y, 20, 0, 6.3); paint(ctx, CORAL if i == 3 else TEAL)
            _text(ctx, lab, c - 125, y + 12, 34, INK, center=False)
    elif kind == "fallsteps":
        for i, lab in enumerate(("Stay with them", "Call for help", "Check injury, vitals", "Don't lift alone")):
            y = c - 150 + i * 85
            ctx.rectangle(c - 200, y, 400, 64); paint(ctx, hx("#ffffff"), CORAL if int(t / 1.2) % 4 == i else hx("#c9d6da"), 4)
            _text(ctx, f"{i + 1}. {lab}", c, y + 44, 32, DEEP)
    ctx.restore()
    _ring(ctx, r)
    return _to_rgba(surf, s, s)


def _label(frame, text):
    surf, ctx = _surface(W, 120)
    _label_card(ctx, text, W / 2, 80)
    _alpha_paste(frame, _to_rgba(surf, W, 120), 0, H - 150)


def compose(name: str, t: float, opts: dict, bg: _np.ndarray, nurse: dict) -> _np.ndarray:
    """A clinical scene: the real set, the whole patient and the whole nurse, and the close-up circle."""
    text = opts.get("text") or opts.get("said") or ""
    seed = int(opts.get("seed", 0))
    f = bg.copy()
    if name in BOARDS:                                   # chart on screen + Marsha beside it, full body
        f = render_board(name, t, opts)
        img, an = _puppet.render(nurse, "point", "neutral", 0, (t % 3.7) < 0.12, -0.6, 760, flip=True)
        _alpha_paste(f, img, 1700 - an["feet"][0], 1090 - an["feet"][1])
        return f
    set_id, pmode, pose, kind, label = SCENES[name]
    expr, sweaty = _sick_look(name, text)
    hand_pt = None
    if pmode == "bed":
        _alpha_paste(f, _bed_back(), 0, 0)
        body, hip_y, hands = _patient_in_bed(patient_spec(seed, elder=opts.get("elder") or set_id in ELDER_SETS), t, expr)
        ox = BED_X - body.shape[1] // 2
        oy = BED_TOP + 70 - hip_y                          # hips on the mattress, back against the raised head
        _alpha_paste(f, body, ox, oy)
        _alpha_paste(f, _bed_front(), 0, 0)
        if sweaty:                                         # beads on the forehead and temple
            _sweat(f, BED_X + 62, oy + int(0.075 * 840), t)
        hand_pt = (ox + hands[0][0], oy + hands[0][1])
        target = hand_pt if name in ("glucose_check", "pulse_ox", "iv_push", "iv_pump", "bp_cuff") else (BED_X, oy + int(body.shape[0] * 0.32))
        nx = 470
    elif pmode == "floor":                               # resident sitting on the floor beside the bed, legs toward us
        _alpha_paste(f, _bed_back(), 0, 0)
        _alpha_paste(f, _bed_front(), 0, 0)
        body, hip_y, hands = _patient_in_bed(patient_spec(seed, elder=True), t, "worried", 980)
        ox, oy = 700 - body.shape[1] // 2, 1075 - body.shape[0]
        _alpha_paste(f, body, ox, oy)
        target = (640, oy + int(body.shape[0] * 0.3))
        nx = 1500
    elif pmode == "walker":                              # older adult with a walker, nurse beside on the weak side
        img, an = _puppet.render(patient_spec(seed, elder=True), "stand", expr, 0, (t % 4.3) < 0.14, 1.0, 780)
        px = 760 + int(min(1.0, t / 6.0) * 120)
        _alpha_paste(f, img, px - an["feet"][0], 1050 - an["feet"][1])
        surf, ctx = _surface(W, H)                       # the walker frame in front of them
        for sd in (-1, 1):
            ctx.new_path(); ctx.move_to(px + sd * 150, 640); ctx.line_to(px + sd * 165, 1050); stroke(ctx, hx("#b8c0c8"), 12)
            ctx.new_path(); ctx.move_to(px + sd * 150, 640); ctx.line_to(px + sd * 150, 1050); stroke(ctx, INK, 2)
            ctx.arc(px + sd * 165, 1052, 16, 0, 6.3); paint(ctx, hx("#7d7d7d"), INK, 2)
        ctx.new_path(); ctx.move_to(px - 150, 640); ctx.line_to(px + 150, 640); stroke(ctx, hx("#b8c0c8"), 12)
        ctx.new_path(); ctx.move_to(px - 158, 820); ctx.line_to(px + 158, 820); stroke(ctx, hx("#b8c0c8"), 8)
        _alpha_paste(f, _to_rgba(surf, W, H), 0, 0)
        target = None
        nx = px + 330
    elif pmode in ("stand", "child"):
        img, an = _puppet.render(patient_spec(seed, pmode == "child", opts.get("elder") or set_id in ELDER_SETS), "stand", expr, 0, (t % 4.3) < 0.14, 1.0,
                                 560 if pmode == "child" else 800)
        px = 700
        _alpha_paste(f, img, px - an["feet"][0], 1050 - an["feet"][1])
        target = (px, 1050 - an["feet"][1] + img.shape[0] * 0.35)
        nx = 1250
    else:
        target, nx = None, 960
    flip = pmode in ("stand", "child", "floor", "walker")   # bed: nurse on the left facing right; otherwise on the right
    held = HELD.get(name)
    if held and pmode != "none":
        pose = "point"                           # owner rule SHOW IT: the nurse holds the device out toward the patient
    img, an = _puppet.render(nurse, pose, "neutral", 0, (t % 3.3) < 0.12, (-0.5 if flip else 0.5) if pmode != "none" else 0.0, 820, flip=flip)
    nxo, nyo = nx - an["feet"][0], 1060 - an["feet"][1]
    _alpha_paste(f, img, nxo, nyo)
    if held and pose == "point":
        k = 820 / 1000.0
        sh_x = _puppet_sh(nurse)
        hx_, hy_ = (_puppet.OX + sh_x + 244) * k, (_puppet.OY + 196) * k
        if flip:
            hx_ = img.shape[1] - hx_
        item = _held_item(held, text)
        _alpha_paste(f, item, nxo + hx_ - 80, nyo + hy_ - 80)
    if kind:
        cu = _closeup(kind, t, text)
        cx, cy = {"bed": (1380, 40), "none": (1340, 90), "floor": (60, 40)}.get(pmode, (60, 60))
        if target:
            surf, ctx = _surface(W, H)
            ctx.new_path(); ctx.move_to(cx + 250, cy + 250); ctx.line_to(*target); stroke(ctx, hx("#ffffff", 0.9), 6)
            ctx.arc(target[0], target[1], 14, 0, 6.3); paint(ctx, hx("#ffffff", 0.9), TEAL, 4)
            _alpha_paste(f, _to_rgba(surf, W, H), 0, 0)
        _alpha_paste(f, cu, cx, cy)
    _label(f, label)
    return f


def render_board(name, t, opts):
    """The chart drawn full size, then shrunk to 86% on the left so Marsha has room on the right."""
    surf = _cairo.ImageSurface(_cairo.FORMAT_RGB24, W, H)
    ctx = _cairo.Context(surf)
    ctx.set_line_join(_cairo.LINE_JOIN_ROUND); ctx.set_line_cap(_cairo.LINE_CAP_ROUND)
    o = {"time": "day", "skin": "#8d5524", "text": ""}
    o.update(opts)
    DRAW[name](ctx, t, o)
    surf.flush()
    a = _np.ndarray((H, W, 4), _np.uint8, surf.get_data(), strides=(surf.get_stride(), 4, 1))
    full = _np.ascontiguousarray(a[..., [2, 1, 0]])
    import cv2
    k = 0.86
    small = cv2.resize(full, (int(W * k), int(H * k)), interpolation=cv2.INTER_AREA)
    out = _np.empty_like(full)
    out[:] = full[4, 4]
    out[(H - small.shape[0]) // 2:(H - small.shape[0]) // 2 + small.shape[0], 30:30 + small.shape[1]] = small
    return out
