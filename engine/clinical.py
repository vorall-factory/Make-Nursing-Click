"""Clinical pictures for Make Nursing Click - drawn in code, shown full-screen while a line talks about them.

OWNER RULES
- Show, don't tell: when a line mentions insulin, an IV push, a glucose check, a blood pressure, oxygen, bleeding,
  a wound, labs, a newborn, triage, isolation, a pressure injury... the screen shows it.
- Real hospital environment: the show's own sets (patient room, ER bay, nursing home...), never a blank backdrop.
- Whole people with all limbs, never a hand or an arm floating alone; no impossible poses.
- A patient in bed sits back against the raised head of the bed, seen from the foot of the bed, in a hospital gown
  and non-skid socks; older adults (nursing home, rehab) have gray or white hair and often glasses.
- The nurse holds the device toward the patient; the patient looks at the nurse and looks as sick as the numbers say.
- A close-up circle shows the device and the numbers the line says ("BP is 84/50" -> 84/50 on the monitor).
- Clean textbook style, never graphic.

Layout of this file: number readers -> chart pictures (boards) -> the library (what each picture shows, the words
that call for it, its sound, its scene) -> patients -> bed -> held items -> close-ups -> compose() -> register().
"""
from __future__ import annotations

import math
import random
import re
from functools import lru_cache

import cairocffi as cairo
import cv2
import numpy as np

from . import moments, puppet, res
from .moments import _ecg, _text, _wall_clock
from .puppet import ellipse, hx, lin, paint, poly, smooth, stroke

W, H = 1920, 1080
INK = hx("#2a1a16")
TEAL, MINT, CORAL, DEEP = hx("#14A3A3"), hx("#7FE0C9"), hx("#FF6B5B"), hx("#0B3C49")
BLOOD = hx("#b3202b")
PATIENT_SKINS = ["#8d5524", "#c68642", "#e0ac69", "#f1c27d", "#5c3a1e", "#a0662f", "#6b4128", "#d9a679"]
GOWN = ["#a9c8e4", "#b7d6c6", "#a7c3dc", "#c2cfe0"]      # real gown blues/greens
K = res.WORLD                    # owner rule: clinical scenes are drawn at full size (positions stay in design units)
BED_X, BED_TOP, BED_NEAR = 1060, 560, 900               # bed centre, far edge of the mattress, near edge (footboard)


# ================================================================== numbers said in the line
_ONES = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
                                    "sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * n for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_NUMBER = "|".join([*_ONES, *_TENS, "hundred", "thousand"])
_NUMBER_RE = re.compile(rf"\b(?:{_NUMBER})\b(?:(?:[\s-]+|\s+and\s+)(?:{_NUMBER})\b)*", re.I)


def digits(text: str) -> str:
    """Numbers said as words become figures, so the screen shows what is said: "ninety-two over fifty-four" -> "92 over 54"."""
    def value(m):
        total = cur = 0
        for w in re.findall(r"[a-z]+", m.group(0).lower()):
            if w == "hundred":
                cur = max(1, cur) * 100
            elif w == "thousand":
                total, cur = total + max(1, cur) * 1000, 0
            elif w != "and":
                cur += _ONES.get(w, _TENS.get(w, 0))
        return str(total + cur)
    text = _NUMBER_RE.sub(value, text or "")
    return re.sub(r"(\d+) point (\d+)", r"\1.\2", text)


def _num(text: str, rx: str, default: str) -> str:
    """The number the line says for this device, or the default. OWNER RULE - accuracy: devices never show a made-up
    number, so for vital signs the default is NO ("---")."""
    m = re.search(rx, digits(text), re.I)
    return m.group(1) if m else default


NO = "---"


def vitals(lines: list[str]) -> tuple[str, str, str]:
    """(heart rate, oxygen, blood pressure) as last said in these lines, for the bedside monitor."""
    out = []
    for read in (_hr, _spo2, _bp):
        out.append(next((v for v in map(read, reversed(lines)) if v != NO), NO))
    return tuple(out)


def _n(v: str, normal: int) -> int:
    """A device value as a number (a normal one when nothing was said): for colors and the patient's face."""
    return int(v) if v.isdigit() else normal



def _bp(text): return re.sub(r"\s*(?:/|over)\s*", "/", _num(text, r"\b(\d{2,3}\s*(?:/|over)\s*\d{2,3})\b", NO))   # "92 over 54" too
def _glucose(text): return _num(text, r"(?:sugar|glucose|bg|fingerstick|accu-?chek)[^0-9]{0,20}(\d{2,3})", NO)
def _spo2(text): return _num(text, r"(?:sat|spo2|oxygen|o2)[^0-9]{0,20}(\d{2,3})\s*%?", NO)
def _hr(text): return _num(text, r"(?:heart rate|hr|pulse)[^0-9]{0,15}(\d{2,3})", NO)


# ================================================================== chart pictures (Marsha stands beside them)
def _label_card(ctx, text, x=W / 2, y=980):
    ctx.select_font_face("DejaVu Sans")
    w = 40 + 26 * len(text)
    ctx.rectangle(x - w / 2, y - 46, w, 66); paint(ctx, DEEP[:3] + (0.88,))
    _text(ctx, text.upper(), x, y, 34, hx("#ffffff"))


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


LABS = [("Sodium", "135-145 mEq/L", "sodium"), ("Potassium", "3.5-5.0 mEq/L", "potassium"), ("Glucose", "70-110 mg/dL", "glucose"),
        ("Creatinine", "0.6-1.2 mg/dL", "creatinine"), ("Hemoglobin", "12-17 g/dL", "hemoglobin"),
        ("Platelets", "150-400 K/uL", "platelet"), ("INR", "0.8-1.2", "inr")]


def _lab(key: str, text: str) -> str:
    m = re.search(key + r"[^0-9]{0,25}(\d+(?:\.\d+)?)", text)
    return m.group(1) if m else NO


def has_labs(text: str) -> bool:
    """The line gives at least one result the lab board can show (an empty board teaches nothing)."""
    return any(_lab(k, digits(text).lower()) != NO for _, _, k in LABS)


def _m_lab_results(ctx, t, o):
    """Lab results on the chart: a table with the abnormal value flagged."""
    ctx.rectangle(0, 0, W, H); paint(ctx, hx("#1b2630"))
    ctx.rectangle(200, 110, 1520, 860); paint(ctx, hx("#f6f8fa"), INK, 6)
    ctx.rectangle(200, 110, 1520, 90); paint(ctx, TEAL)
    _text(ctx, "LAB RESULTS", 960, 170, 46, hx("#ffffff"))
    text = digits(o.get("text")).lower()
    for i, (name, ref, key) in enumerate(LABS):
        val = _lab(key, text)                 # only results that are said; flagged when really out of range
        low, high = map(float, re.match(r"([\d.]+)-([\d.]+)", ref).groups())
        flag = val != NO and not low <= float(val) <= high
        y = 260 + i * 95
        if flag and int(t * 2) % 2 == 0:
            ctx.rectangle(220, y - 10, 1480, 86); paint(ctx, CORAL[:3] + (0.18,))
        _text(ctx, name, 420, y + 50, 40, INK, center=False)
        _text(ctx, val, 980, y + 50, 46, CORAL if flag else INK)
        _text(ctx, ref, 1420, y + 50, 34, hx("#6b7680"), bold=False)
        if flag:
            _text(ctx, "!", 1110, y + 50, 50, CORAL)
    _label_card(ctx, "Compare with the normal range")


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


# ================================================================== the library
# name -> (what it shows, words in a line that call for it, sound)
CLINICAL = {
    'insulin_pen': ('insulin given with a pen into the abdomen (subcutaneous)', 'insulin pen|subcutaneous|subq|sub-q', 'pills'),
    'insulin_vial': ('drawing up insulin from a vial in units', 'insulin|units of (regular|lispro|glargine|nph)|draw(ing)? up', 'pills'),
    'iv_push': ('an IV push: syringe on the IV port, pushed slowly', '\\bpush(ed|ing)?\\b|iv push|ivp\\b|slow push', 'drip'),
    'iv_pump': ('an infusion pump showing the rate in mL/hr', 'pump|infusion|ml/hr|mL per hour|drip rate|titrat', 'monitor_beep'),
    'glucose_check': ('a fingerstick glucose check with the meter reading', 'fingerstick|glucose|blood sugar|accu-?chek|glucometer|hypoglyc|hyperglyc', 'monitor_beep'),
    'bp_cuff': ('a blood pressure cuff on the arm and the reading', 'blood pressure|\\bbp\\b|hypotens|hypertens|\\d{2,3}/\\d{2,3}', 'monitor_beep'),
    'pulse_ox': ('a pulse oximeter on a finger showing SpO2', 'pulse ox|spo2|sat(uration|s)?\\b|oxygen sat|\\bo2 sat', 'monitor_beep'),
    'oxygen': ('a patient on a nasal cannula with the oxygen flowmeter', 'nasal cannula|oxygen|liters|\\bo2\\b|non-?rebreather', 'drip'),
    'lung_sounds': ('listening to lung sounds with a stethoscope', 'lung sounds|crackles|wheez|breath sounds|auscultat|listen(ed)? to (his|her|the) lungs', 'heartbeat'),
    'pain_scale': ('the 0-10 pain scale', 'pain (scale|score|level)|out of 10|/10 pain|rates? (his|her|the) pain', ''),
    'lab_results': ('lab results with the abnormal value flagged', '\\blabs?\\b|potassium|sodium|creatinine|hemoglobin|platelet|\\binr\\b|lab result', 'typing'),
    'bleeding': ('a dressing soaking with blood and firm direct pressure', 'bleed(ing)?|hemorrhag|blood (is )?soak|saturat(ed|ing) (the )?dressing', 'heartbeat'),
    'wound_care': ('checking a surgical incision and dressing', 'incision|wound|dressing change|staples|drainage|dehiscence', ''),
    'handwashing': ('hand hygiene at the sink', 'wash(ing)? (your|her|his) hands|hand hygiene|hand ?wash|sanitiz', 'pour'),
    'ppe': ('putting on PPE for isolation', '\\bppe\\b|isolation|gown and gloves|n95|contact precautions|droplet', ''),
    'fall_risk': ('fall precautions at the bedside', 'fall risk|fall precaution|bed alarm|non-?skid|fell\\b|risk of falling', ''),
    'triage': ('the ER triage desk with acuity levels', 'triage|\\besi\\b|acuity|waiting room|front door|walk(s|ed)? in', 'overhead_page'),
    'ambulance_bay': ('a patient arriving by ambulance through the ER doors', 'ambulance|paramedic|ems\\b|brought in by|rolls? in', 'siren'),
    'newborn': ('a newborn swaddled in the bassinet', 'newborn|neonate|baby|infant|apgar', ''),
    'fetal_monitor': ('the fetal heart rate and contraction tracing', 'fetal heart|fhr|contraction|decel|tracing|toco', 'heartbeat'),
    'child_bed': ('a child in a pediatric bed with a teddy bear', '\\bchild\\b|toddler|\\bkid\\b|pediatric patient|\\bboy\\b|\\bgirl\\b|(?<![\\w-])(?:[1-9]|1[0-2]|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)-year-old', ''),
    'therapeutic_talk': ('a calm room with two chairs at an angle (therapeutic talk)', 'therapeutic|sit with|open-ended|active listening|de-?escalat', ''),
    'home_visit': ('a home health visit and the safety scan', 'home (health|visit)|in (his|her) home|living room|throw rug', ''),
    'sbar': ('an SBAR card: situation, background, assessment, recommendation', '\\bsbar\\b|call the (doctor|provider)|hand-?off|report to', 'phone_ring'),
    'assignment_board': ("the charge nurse's assignment board (delegation)", 'delegat|assignment|\\bcna\\b|\\buap\\b|\\blpn\\b|staffing', ''),
    'evidence': ('the evidence pyramid', 'evidence|research|randomized|systematic review|\\bpico\\b|study\\b', ''),
    'vaccine': ('an intramuscular vaccine in the deltoid', 'vaccin|immuniz|flu shot|deltoid|\\bim\\b injection', ''),
    'isolation': ("an isolation sign at the patient's door: airborne, droplet, contact or protective", 'airborne|droplet|isolation|negative pressure|\\bn95\\b|tuberculosis|\\btb\\b|measles|varicella|chickenpox|pertussis|influenza|meningitis|mrsa|vre|neutropenic|protective precautions', 'door'),
    'pressure_injury': ('pressure injury stages 1-4 on the skin layers', 'pressure (injury|ulcer|sore)|bed ?sore|stage (1|2|3|4|one|two|three|four|i{1,3}|iv)\\b|non-?blanchable|unstageable|deep tissue', ''),
    'turning': ('turning and repositioning every 2 hours, heels off the bed', 'turn(ing|ed)? (her|him|the resident|the patient)|reposition|every 2 hours|q2h|offload|heels', ''),
    'braden': ('the Braden scale score', 'braden', ''),
    'cdiff': ('C. diff contact precautions: soap and water, gown and gloves, bleach wipes', 'c\\.? ?diff|clostridi|spores|soap and water', ''),
    'fall_found': ('a resident found sitting on the floor beside the bed', 'on the floor|found (her|him) (down|on)|fell|fall(en)?\\b|slipped', 'gasp'),
    'walker': ('an older adult walking with a walker, nurse beside them', 'walker|ambulat|gait belt|steady (her|him)|walking (her|him)', 'footsteps'),
}

# name -> (set, patient: bed|stand|child|floor|walker|none, nurse pose, close-up or None, label)
SCENES = {
    'insulin_pen': ('patient_room', 'bed', 'stand', 'pen', 'Subcutaneous insulin · rotate sites'),
    'insulin_vial': ('med_room', 'none', 'clipboard', 'vial', 'Check the order and the units'),
    'iv_push': ('patient_room', 'bed', 'stand', 'push', 'IV push: right rate, then reassess'),
    'iv_pump': ('patient_room', 'bed', 'point', 'pump', 'Infusion rate'),
    'glucose_check': ('patient_room', 'bed', 'stand', 'glucose', 'Point-of-care glucose'),
    'bp_cuff': ('patient_room', 'bed', 'clipboard', 'bp', 'Blood pressure'),
    'pulse_ox': ('patient_room', 'bed', 'clipboard', 'spo2', 'Oxygen saturation'),
    'oxygen': ('patient_room', 'bed', 'point', 'flow', 'Nasal cannula oxygen'),
    'lung_sounds': ('patient_room', 'stand', 'stand', 'steth', 'Listen: compare side to side'),
    'bleeding': ('er_bay', 'bed', 'hands_up', 'gauze', 'Firm direct pressure · call for help'),
    'wound_care': ('patient_room', 'bed', 'clipboard', 'incision', 'Look: redness, drainage, edges together'),
    'handwashing': ('patient_room', 'none', 'stand', 'soap', 'Hand hygiene · at least 20 seconds'),
    'ppe': ('hallway', 'none', 'stand', 'ppe', 'Put on: gown, mask, eyes, gloves'),
    'fall_risk': ('patient_room', 'bed', 'point', 'fall', 'Bed low · alarm on · call light in reach'),
    'triage': ('er_bay', 'stand', 'clipboard', 'acuity', 'Triage: sickest first'),
    'ambulance_bay': ('er_bay', 'bed', 'clipboard', 'ems', 'EMS report: what, when, vitals'),
    'newborn': ('labor_room', 'none', 'stand', 'baby', 'Newborn check'),
    'child_bed': ('peds_room', 'child', 'stand', None, 'Talk to the child, include the parent'),
    'therapeutic_talk': ('behavioral_unit', 'stand', 'stand', None, 'Sit at an angle · listen · open questions'),
    'home_visit': ('community_clinic', 'stand', 'clipboard', 'home', 'Home safety scan'),
    'sbar': ('nurses_station', 'none', 'phone', 'sbar', 'SBAR: situation, background, assessment, recommendation'),
    'vaccine': ('community_clinic', 'stand', 'stand', 'vaccine', 'IM injection · deltoid'),
    'pressure_injury': ('nursing_home_room', 'bed', 'clipboard', 'stages', 'Pressure injury: check heels, sacrum, hips'),
    'turning': ('nursing_home_room', 'bed', 'point', 'turn', 'Turn every 2 hours · float the heels'),
    'braden': ('nursing_home_room', 'bed', 'clipboard', 'braden', 'Braden scale: 18 or less = at risk'),
    'cdiff': ('nursing_home_hall', 'none', 'stand', 'cdiff', 'C. diff: soap and water, not alcohol gel'),
    'fall_found': ('nursing_home_room', 'floor', 'stand', 'fallsteps', 'Found on the floor: stay, call, assess first'),
    'walker': ('nursing_home_hall', 'walker', 'stand', None, 'Walker and gait belt · nurse on the weak side'),
    'isolation': ('hallway', 'none', 'stand', 'iso', 'Isolation: the sign tells you the PPE'),
}

BOARDS = {"pain_scale", "lab_results", "fetal_monitor", "assignment_board", "evidence"}   # full-screen charts + Marsha
DRAW = {name: globals()["_m_" + name] for name in BOARDS}
ELDER_SETS = {"nursing_home_room", "nursing_home_hall", "rehab_room"}
HELD = {"glucose_check": "meter", "insulin_pen": "pen", "insulin_vial": "syringe", "iv_push": "syringe",
        "vaccine": "syringe", "bleeding": "gauze", "wound_care": "gauze", "lung_sounds": "steth", "pulse_ox": "probe"}
assert set(CLINICAL) == set(SCENES) | BOARDS, "every clinical picture needs a scene or a board"


# ================================================================== image helpers
def _dw(img) -> float:
    """An image's width in design units."""
    return img.shape[1] / K


def _dh(img) -> float:
    return img.shape[0] / K


def _person(spec, pose, expr, mouth, blink, look, height, flip=False):
    """puppet.render drawn at full size; anchors come back in design units like every position here."""
    img, an = puppet.render(spec, pose, expr, mouth, blink, look, height * K, flip=flip)
    return img, {key: (v[0] / K, v[1] / K) for key, v in an.items()}


def _alpha_paste(dst, src, x, y):
    """Paste RGBA src onto the full-size frame; x, y in design units."""
    if isinstance(src, Layer):                        # a trimmed layer carries its own offset
        src, x, y = src.img, x + src.x / K, y + src.y / K
    x, y = int(round(x * K)), int(round(y * K))
    h, w = src.shape[:2]
    x0, y0, x1, y1 = max(0, x), max(0, y), min(dst.shape[1], x + w), min(dst.shape[0], y + h)
    if x1 <= x0 or y1 <= y0:
        return
    s = src[y0 - y:y1 - y, x0 - x:x1 - x]
    a = s[..., 3:4].astype(np.uint16)                 # whole-number blend: fast at full size
    d = dst[y0:y1, x0:x1]
    d[:] = ((s[..., :3].astype(np.uint16) * a + d.astype(np.uint16) * (255 - a) + 127) // 255).astype(np.uint8)


class Layer:
    """A see-through layer cut down to the part that has something on it (pixel offset x, y)."""
    __slots__ = ("img", "x", "y")

    def __init__(self, rgba):
        ys, xs = np.nonzero(rgba[..., 3])
        if len(xs) == 0:
            self.img, self.x, self.y = rgba[:1, :1], 0, 0
            return
        self.x, self.y = int(xs.min()), int(ys.min())
        self.img = rgba[self.y:int(ys.max()) + 1, self.x:int(xs.max()) + 1].copy()


def _alpha_rgba(dst, src, x, y):
    """Alpha-over for RGBA onto RGBA."""
    h, w = src.shape[:2]
    x0, y0, x1, y1 = max(0, x), max(0, y), min(dst.shape[1], x + w), min(dst.shape[0], y + h)
    if x1 <= x0 or y1 <= y0:
        return
    s = src[y0 - y:y1 - y, x0 - x:x1 - x].astype(np.float32)
    d = dst[y0:y1, x0:x1].astype(np.float32)
    sa, da = s[..., 3:4] / 255.0, d[..., 3:4] / 255.0
    oa = sa + da * (1 - sa)
    rgb = (s[..., :3] * sa + d[..., :3] * da * (1 - sa)) / np.maximum(oa, 1e-6)
    dst[y0:y1, x0:x1] = np.concatenate([rgb, oa * 255], axis=2).clip(0, 255).astype(np.uint8)


def _surface(w, h):
    """A transparent canvas w x h design units, drawn at full size."""
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, math.ceil(w * K), math.ceil(h * K))
    ctx = cairo.Context(surf)
    ctx.scale(K, K)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND); ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    return surf, ctx


def _to_rgba(surf, w=None, h=None):
    surf.flush()
    w, h = surf.get_width(), surf.get_height()
    a = np.ndarray((h, w, 4), np.uint8, surf.get_data(), strides=(surf.get_stride(), 4, 1))
    al = a[..., 3:4].astype(np.uint32)
    rgb = (a[..., [2, 1, 0]].astype(np.uint32) * 255 + al // 2) // np.maximum(al, 1)   # un-premultiply, whole numbers
    return np.concatenate([np.minimum(rgb, 255).astype(np.uint8), a[..., 3:4]], axis=2)


# ================================================================== patients
def patient_spec(seed: int, child: bool = False, elder: bool = False, male: bool | None = None) -> dict:
    """A fictional patient in a hospital gown and non-skid socks; older adults get gray or white hair, often glasses."""
    r = random.Random(seed)
    coin = r.random() < 0.5
    male = coin if male is None else male
    hair = r.choice(["fade", "buzz", "waves", "curly"] if male else ["bun", "curly", "afro", "long", "ponytail", "bob"])
    if elder:
        hair = r.choice(["buzz", "waves", "bald"] if male else ["bun", "curly", "bob"])
    return {"name": "Patient", "build": "slim" if child else ("male" if male else r.choice(["curvy", "slim"])),
            "skin": r.choice(PATIENT_SKINS), "hair": hair,
            "hair_color": r.choice(["#d9d9d9", "#bfbfbf", "#efefef", "#a6a6a6"]) if elder else r.choice(["#1d120c", "#3b2416", "#6b4a2b", "#2a1a12"]),
            "outfit": "gown", "top": r.choice(GOWN), "bottom": r.choice(["#7d93a8", "#8a9a8c", "#9087a6", "#6f8597"]),
            "shoes": "#f2d35a", "shoe_kind": "socks", "extras": ["glasses"] if elder and r.random() < 0.6 else [], "child": child}


def _puppet_sh(spec):
    """Shoulder half-width of a character's build (puppet.py's build table)."""
    for v in vars(puppet).values():
        if isinstance(v, dict) and spec.get("build", "slim") in v and isinstance(v[spec.get("build", "slim")], dict) and "sh" in v[spec.get("build", "slim")]:
            return v[spec.get("build", "slim")]["sh"] - 6
    return 98


def _sick_look(name: str, text: str) -> tuple[str, bool]:
    """The patient's face matches the numbers in the line: (expression, sweating)."""
    g, sys_bp, sat = _n(_glucose(text), 100), _n(_bp(text).split("/")[0], 120), _n(_spo2(text), 98)
    if g < 70:
        return "worried", True                     # low sugar: shaky, sweaty
    if sat < 92 or sys_bp < 90 or name in ("bleeding",):
        return "worried", sys_bp < 90 or name == "bleeding"
    if re.search(r"pain|hurts|chest pain", text, re.I):
        return "sad", False
    return "neutral", False


CHILD_SIZE = 0.7                  # a child next to an adult


def bed_height(spec) -> int:
    """How tall a patient in bed is drawn: a child is clearly smaller than the adults."""
    return int(840 * CHILD_SIZE) if spec.get("child") else 840


def _patient_in_bed(spec, t, expr="neutral", height=840, mouth=0, look=None):
    """See _bed_body; t sets the blink and where an idle patient looks."""
    if look is None:                                      # owner rule: patients look at the nurse or around, not at us
        look = -0.5 if int(t / 3.0) % 3 else -1.0
    out, hip, hands = _bed_body(puppet._key(spec), expr, int(mouth), (t % 4.1) < 0.15, round(max(-1.0, min(1.0, look)) * 2) / 2, height)
    return out, hip, list(hands)


@lru_cache(maxsize=256)
def _bed_body(key, expr, mouth, blink, look, height):
    """The whole patient seen from the foot of the bed (owner-approved look): back against the raised head, gown on,
    legs coming toward the viewer (foreshortened, widening toward the feet in non-skid socks). Nothing sideways.
    Returns (RGBA at full size, hip y and hand points in design units)."""
    spec = {k: (list(v) if isinstance(v, tuple) else v) for k, v in key}
    img, _ = puppet.render(spec, "stand", expr, mouth, blink, look, height * K)
    k = height * K / 1000.0                              # pixels per puppet unit (the sprite is built in pixels)
    cut = int((puppet.OY + 600) * k)                     # the lap: hands rest on it
    upper, lower = img[:cut], img[cut:int((puppet.OY + 1012) * k)]
    lh, lw = lower.shape[:2]
    new_h = max(2, int(lh * 0.42))
    grow = 1.38                                           # the feet are closest to the camera: drawn widest
    out_w = int(lw * grow)
    src = np.float32([[0, 0], [lw, 0], [lw, lh], [0, lh]])
    dst = np.float32([[(out_w - lw) / 2, 0], [(out_w + lw) / 2, 0], [out_w, new_h], [0, new_h]])
    legs = cv2.warpPerspective(lower, cv2.getPerspectiveTransform(src, dst), (out_w, new_h), flags=cv2.INTER_LINEAR)
    dx = (out_w - upper.shape[1]) // 2
    over = int(18 * k)
    out = np.zeros((upper.shape[0] + new_h - over, out_w, 4), np.uint8)
    _alpha_rgba(out, legs, 0, upper.shape[0] - over)
    _alpha_rgba(out, upper, dx, 0)
    sh_x = _puppet_sh(spec)
    hands = [(dx + (puppet.OX + sx * (sh_x + 20)) * k, (puppet.OY + 560) * k) for sx in (-1, 1)]
    out.setflags(write=False)
    return out, (cut - over) / K, tuple((hx_ / K, hy_ / K) for hx_, hy_ in hands)


def _sweat(frame, x, y, t):
    surf, ctx = _surface(140, 140)
    for i, (ox, oy) in enumerate(((30, 40), (100, 30), (60, 90))):
        yy = oy + ((t * 30 + i * 20) % 30)
        smooth(ctx, [(ox, yy - 12), (ox + 7, yy + 4), (ox, yy + 10), (ox - 7, yy + 4)], t=0.8); paint(ctx, hx("#9fd8ff", 0.9), hx("#4a90c2"), 2)
    _alpha_paste(frame, _to_rgba(surf, 140, 140), x - 70, y - 70)


# ================================================================== the bed, seen from its foot
@lru_cache(maxsize=16)
def _bed_back(x: int = BED_X):
    surf, ctx = _surface(W, H)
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
    return Layer(_to_rgba(surf))


@lru_cache(maxsize=16)
def _bed_front(x: int = BED_X):
    surf, ctx = _surface(W, H)
    ctx.rectangle(x - 360, BED_NEAR, 720, 46); paint(ctx, hx("#dfe5ea"), INK, 4)                                                             # mattress edge
    ctx.rectangle(x - 380, BED_NEAR + 40, 760, 34); paint(ctx, lin(0, BED_NEAR + 40, 0, BED_NEAR + 74, [(0, hx("#c9d0d6")), (1, hx("#9aa3ab"))]), INK, 4)  # low footboard
    for lx in (x - 340, x + 320):
        ctx.rectangle(lx, BED_NEAR + 74, 22, 70); paint(ctx, hx("#9aa3ab"), INK, 3)
        ctx.arc(lx + 11, BED_NEAR + 150, 18, 0, 6.3); paint(ctx, hx("#2e2e32"), INK, 3)
    return Layer(_to_rgba(surf))


# ================================================================== what the nurse holds, and the close-up circle
def _held_item(kind, text):
    surf, ctx = _surface(160, 160)
    c = 80
    if kind == "meter":
        ctx.rectangle(c - 30, c - 46, 60, 92); paint(ctx, hx("#3a4650"), INK, 3)
        ctx.rectangle(c - 22, c - 38, 44, 34); paint(ctx, hx("#d7f3e8"))
        _text(ctx, _glucose(text), c, c - 13, 20, CORAL if _n(_glucose(text), 100) < 70 else DEEP)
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
        col = CORAL if _n(v, 100) < 70 or _n(v, 100) > 250 else DEEP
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
        col = MINT if _n(v, 98) >= 94 else (hx("#f2c94c") if _n(v, 98) >= 90 else CORAL)
        _dev_screen(ctx, c, c - 20, 320, 220, "SpO2", f"{v}%" if v != NO else v, "pulse ox", col)
        _ecg(ctx, c - 160, c + 110, 320, 80, t, TEAL)
    elif kind == "pump":
        rate = _num(text, r"(\d{1,4})\s*(?:ml|milliliters?)\s*(?:/|an?|per)\s*h", "")
        _dev_screen(ctx, c, c - 30, 330, 220, "RATE", rate or "---", "mL/hr" if rate else "as ordered")   # never a made-up rate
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
        st = _num(text, r"stage\s*(1|2|3|4|one|two|three|four)", "")
        if not st:                                      # no stage said: read the textbook signs in the line
            low = text.lower()
            st = ("4" if re.search(r"bone|tendon|muscle", low) else "3" if re.search(r"fat|tunnel|deep crater", low)
                  else "2" if re.search(r"blister|shallow|open|partial", low)
                  else "1" if re.search(r"non-?blanch|doesn.?t fade|does not fade|red spot|redness", low) else "2")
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


@lru_cache(maxsize=64)
def _label_layer(text):
    surf, ctx = _surface(W, 120)
    _label_card(ctx, text, W / 2, 80)
    return Layer(_to_rgba(surf))


def _label(frame, text):
    _alpha_paste(frame, _label_layer(text), 0, H - 150)


def _region(x0, y0, x1, y1):
    """A see-through canvas covering only the design box (x0, y0)-(x1, y1); draw in screen positions."""
    x0, y0 = math.floor(x0), math.floor(y0)
    surf, ctx = _surface(max(1, math.ceil(x1) - x0), max(1, math.ceil(y1) - y0))
    ctx.translate(-x0, -y0)
    return surf, ctx, x0, y0


# ================================================================== putting the picture together
def render_board(name, t, opts):
    """The chart drawn full size, then shrunk to 86% on the left so Marsha has room on the right."""
    k = 0.86
    fw, fh = res.WORLD_W, res.WORLD_H
    surf = cairo.ImageSurface(cairo.FORMAT_RGB24, fw, fh)
    ctx = cairo.Context(surf)
    ctx.scale(K, K)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND); ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    o = {"time": "day", "skin": "#8d5524", "text": ""}
    o.update(opts)
    DRAW[name](ctx, t, o)
    surf.flush()
    a = np.ndarray((fh, fw, 4), np.uint8, surf.get_data(), strides=(surf.get_stride(), 4, 1))
    full = np.ascontiguousarray(a[..., [2, 1, 0]])
    small = cv2.resize(full, (int(fw * k), int(fh * k)), interpolation=cv2.INTER_AREA)
    out = np.empty_like(full)
    out[:] = full[4, 4]
    y0, x0 = (fh - small.shape[0]) // 2, res.px(30, K)
    out[y0:y0 + small.shape[0], x0:x0 + small.shape[1]] = small
    return out


def compose(name: str, t: float, opts: dict, bg: np.ndarray, nurse: dict) -> np.ndarray:
    """A clinical scene: the real set, the whole patient and the whole nurse, and the close-up circle."""
    text = digits(opts.get("text") or opts.get("said"))
    seed = int(opts.get("seed", 0))
    f = bg.copy()
    if name in BOARDS:                                   # chart on screen + Marsha beside it, full body
        f = render_board(name, t, opts)
        img, an = _person(nurse, "point", "neutral", 0, (t % 3.7) < 0.12, -0.6, 760, flip=True)
        _alpha_paste(f, img, 1700 - an["feet"][0], 1090 - an["feet"][1])
        return f
    set_id, pmode, pose, kind, label = SCENES[name]
    expr, sweaty = _sick_look(name, text)
    hand_pt = None
    if pmode == "bed":
        _alpha_paste(f, _bed_back(), 0, 0)
        body, hip_y, hands = _patient_in_bed(opts.get("patient") or patient_spec(seed, elder=opts.get("elder") or set_id in ELDER_SETS), t, expr,
                                               bed_height(opts.get("patient") or {}))
        ox = BED_X - _dw(body) / 2
        oy = BED_TOP + 70 - hip_y                          # hips on the mattress, back against the raised head
        _alpha_paste(f, body, ox, oy)
        _alpha_paste(f, _bed_front(), 0, 0)
        if sweaty:                                         # beads on the forehead and temple
            _sweat(f, BED_X + 62, oy + int(0.075 * 840), t)
        hand_pt = (ox + hands[0][0], oy + hands[0][1])
        target = hand_pt if name in ("glucose_check", "pulse_ox", "iv_push", "iv_pump", "bp_cuff") else (BED_X, oy + _dh(body) * 0.32)
        nx = 470
    elif pmode == "floor":                               # resident sitting on the floor beside the bed, legs toward us
        _alpha_paste(f, _bed_back(), 0, 0)
        _alpha_paste(f, _bed_front(), 0, 0)
        body, hip_y, hands = _patient_in_bed(opts.get("patient") or patient_spec(seed, elder=True), t, "worried", 980)
        ox, oy = 700 - _dw(body) / 2, 1075 - _dh(body)
        _alpha_paste(f, body, ox, oy)
        target = (640, oy + _dh(body) * 0.3)
        nx = 1500
    elif pmode == "walker":                              # older adult with a walker, nurse beside on the weak side
        img, an = _person(opts.get("patient") or patient_spec(seed, elder=True), "stand", expr, 0, (t % 4.3) < 0.14, 1.0, 780)
        px = 760 + int(min(1.0, t / 6.0) * 120)
        _alpha_paste(f, img, px - an["feet"][0], 1050 - an["feet"][1])
        surf, ctx, rx, ry = _region(px - 200, 610, px + 200, 1080)   # the walker frame in front of them
        for sd in (-1, 1):
            ctx.new_path(); ctx.move_to(px + sd * 150, 640); ctx.line_to(px + sd * 165, 1050); stroke(ctx, hx("#b8c0c8"), 12)
            ctx.new_path(); ctx.move_to(px + sd * 150, 640); ctx.line_to(px + sd * 150, 1050); stroke(ctx, INK, 2)
            ctx.arc(px + sd * 165, 1052, 16, 0, 6.3); paint(ctx, hx("#7d7d7d"), INK, 2)
        ctx.new_path(); ctx.move_to(px - 150, 640); ctx.line_to(px + 150, 640); stroke(ctx, hx("#b8c0c8"), 12)
        ctx.new_path(); ctx.move_to(px - 158, 820); ctx.line_to(px + 158, 820); stroke(ctx, hx("#b8c0c8"), 8)
        _alpha_paste(f, _to_rgba(surf), rx, ry)
        target = None
        nx = px + 330
    elif pmode in ("stand", "child"):
        img, an = _person(opts.get("patient") or patient_spec(seed, pmode == "child", opts.get("elder") or set_id in ELDER_SETS), "stand", expr, 0, (t % 4.3) < 0.14, 1.0,
                                 560 if pmode == "child" or (opts.get("patient") or {}).get("child") else 800)
        px = 700
        _alpha_paste(f, img, px - an["feet"][0], 1050 - an["feet"][1])
        target = (px, 1050 - an["feet"][1] + _dh(img) * 0.35)
        nx = 1250
    else:
        target, nx = None, 960
    flip = pmode in ("stand", "child", "floor", "walker")   # bed: nurse on the left facing right; otherwise on the right
    held = HELD.get(name)
    if held and pmode != "none":
        pose = "point"                           # owner rule SHOW IT: the nurse holds the device out toward the patient
    img, an = _person(nurse, pose, "neutral", 0, (t % 3.3) < 0.12, (-0.5 if flip else 0.5) if pmode != "none" else 0.0, 820, flip=flip)
    nxo, nyo = nx - an["feet"][0], 1060 - an["feet"][1]
    _alpha_paste(f, img, nxo, nyo)
    if held and pose == "point":
        k = 820 / 1000.0
        sh_x = _puppet_sh(nurse)
        hx_, hy_ = (puppet.OX + sh_x + 244) * k, (puppet.OY + 196) * k
        if flip:
            hx_ = _dw(img) - hx_
        item = _held_item(held, text)
        _alpha_paste(f, item, nxo + hx_ - 80, nyo + hy_ - 80)
    if kind:
        cu = _closeup(kind, t, text)
        cx, cy = {"bed": (1380, 40), "none": (1340, 90), "floor": (60, 40)}.get(pmode, (60, 60))
        if target:
            a, b = (cx + 250, cy + 250), target
            surf, ctx, rx, ry = _region(min(a[0], b[0]) - 24, min(a[1], b[1]) - 24, max(a[0], b[0]) + 24, max(a[1], b[1]) + 24)
            ctx.new_path(); ctx.move_to(*a); ctx.line_to(*b); stroke(ctx, hx("#ffffff", 0.9), 6)
            ctx.arc(b[0], b[1], 14, 0, 6.3); paint(ctx, hx("#ffffff", 0.9), TEAL, 4)
            _alpha_paste(f, _to_rgba(surf), rx, ry)
        _alpha_paste(f, cu, cx, cy)
    _label(f, label)
    return f


def register(moments_module) -> None:
    """Add the clinical moments to the moment library (engine/moments.py) so writer, picker and renderer use them."""
    moments_module.MOMENTS.update(CLINICAL)
    moments_module.DRAW.update(DRAW)
    for name in CLINICAL:
        if name not in moments_module.NAMES:
            moments_module.NAMES.append(name)


register(moments)


def patient_in_scene(frame, spec, x: int, t: float, expr: str, mouth: int, look: float) -> None:
    """A patient who is part of a scene, sitting up in their bed at x (bed, patient, footboard), talking if mouth > 0."""
    _alpha_paste(frame, _bed_back(x), 0, 0)
    body, hip_y, _ = _patient_in_bed(spec, t, expr, bed_height(spec), mouth, look)
    _alpha_paste(frame, body, x - _dw(body) / 2, BED_TOP + 70 - hip_y)
    _alpha_paste(frame, _bed_front(x), 0, 0)
