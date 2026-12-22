"""The lesson writer for Make Nursing Click.

One episode (15-20 minutes) is a study session that feels like a show:
  1. INTRO  - Nurse Marsha stands in her teaching room, names today's topic, says briefly how it shows up in real
              nursing life, and how a nurse THINKS about it ("think like a nurse").
  2. CASES  - 3-4 patient cases on a fictional hospital unit. A nurse calls a coworker into the room, says what the
              patient has and asks what to do ("Should I push this medication?", "What do I assess first?").
              The coworker answers - sometimes right, sometimes wrong (and gets corrected). A case can run over
              several steps ("Later that night, when the night nurse arrives...").
              After each case the narrator explains the nurse's action and how the same situation is asked in
              nursing school and on the NCLEX, then 2 exam-style questions with a countdown and the rationale.
  3. RECAP  - Marsha sums up how a nurse should think about today's topic.

Accuracy (owner rule): every case goes through a separate clinical review (review_case) before it is used. A case the
reviewer can't clear after one fix is dropped. Facts stay textbook-standard; no unusual doses.
Everything is fictional and made with AI tools for study purposes; the description says so.
"""
from __future__ import annotations

import json
import random
import re

from . import sets as sets_mod
from . import moments, puppet
from .gemini import ask
from .plain import RULE as PLAIN_RULE

WPM = 150
NARRATOR = "narrator"
MARSHA = "marsha"

# The classes nursing students take - one YouTube playlist each. Seeds keep topics classic and exam-relevant.
CLASSES = {
    "fundamentals": ("Fundamentals of Nursing", ["skin integrity: pressure injury stages 1-4, Braden scale and turning every 2 hours", "C. diff: contact precautions, soap and water not alcohol gel", "isolation precautions: airborne vs droplet vs contact vs protective", "fall risk: a resident found on the floor, what to do first", "fall prevention in older adults", "restraint alternatives", "infection control and hand hygiene", "vital signs", "fall prevention",
                     "pressure injury prevention", "safe patient handling", "nursing process (ADPIE)", "documentation",
                     "isolation precautions", "pain assessment", "oxygen therapy basics", "patient rights and consent"]),
    "assessment": ("Health Assessment", ["lung sounds", "heart sounds", "neuro checks and level of consciousness",
                   "skin and wound assessment", "abdominal assessment", "head-to-toe assessment", "pain scales",
                   "edema and circulation checks", "focused vs comprehensive assessment"]),
    "patho": ("Pathophysiology", ["heart failure", "diabetes type 1 vs type 2", "COPD vs asthma", "sepsis and shock",
              "stroke", "fluid and electrolyte imbalances", "acid-base balance", "kidney injury", "inflammation and healing"]),
    "pharm": ("Pharmacology", ["polypharmacy and the Beers criteria in older adults", "insulin types and timing", "anticoagulants and bleeding precautions", "digoxin safety",
              "opioids and respiratory depression", "antihypertensives", "diuretics and potassium", "antibiotics and allergies",
              "the rights of medication administration", "high-alert medications"]),
    "medsurg": ("Medical-Surgical Nursing", ["delirium vs dementia", "UTI that shows up as confusion in an older adult", "dysphagia and aspiration precautions", "ER triage: who gets seen first", "triage red flags at the front door",
                "chest pain in the ER", "post-op care", "GI bleed", "diabetic emergencies",
                "respiratory distress", "blood transfusion reactions", "DVT and PE", "post-op complications", "pneumonia"]),
    "maternal": ("Maternal-Newborn Nursing", ["fetal heart rate monitoring", "postpartum hemorrhage", "preeclampsia",
                 "newborn assessment and APGAR", "breastfeeding support", "stages of labor", "Rh incompatibility"]),
    "peds": ("Pediatric Nursing", ["growth and development milestones", "dehydration in children", "pediatric asthma",
             "fever and febrile seizures", "pediatric medication safety", "respiratory infections in kids"]),
    "mental": ("Psychiatric / Mental Health Nursing", ["therapeutic communication", "suicide risk assessment and safety",
               "de-escalating agitation", "alcohol withdrawal", "depression care", "anxiety and panic", "psychosis"]),
    "community": ("Community & Public Health Nursing", ["long-term care and nursing home nursing", "end-of-life comfort care and hospice", "home health visit safety check", "home visit: spotting a declining patient",
                  "vaccination", "disease outbreaks and contact tracing",
                  "health education", "home health safety", "screening programs", "social determinants of health"]),
    "ebp": ("Evidence-Based Practice / Nursing Research", ["levels of evidence", "reading a research article",
            "PICO questions", "quality improvement", "turning evidence into practice"]),
    "leadership": ("Nursing Leadership & Management", ["delegation to aides and LPNs", "prioritizing multiple patients",
                   "SBAR handoff", "speaking up about an unsafe order", "conflict on the unit", "staffing and assignments"]),
}

RULES = f"""SHOW RULES (owner rules, always follow):
- "Make Nursing Click" is an animated study channel for nursing students and new nurses. Goal: take the pain out of
  studying so every concept finally clicks. Calm, warm, smart, encouraging - never boring, never scary.
- The host is Nurse Marsha, an experienced, kind, confident nurse who teaches the way a great preceptor does.
- Cases happen on a FICTIONAL hospital unit with fictional patients and coworkers. Never real hospitals or real people.
- CLINICAL ACCURACY COMES FIRST: textbook-standard nursing facts only (current mainstream guidance used in US nursing
  education). No unusual doses: give a drug's dose only when it is the standard textbook dose, otherwise talk about
  the action ("hold the dose and call the provider"). When practice differs between hospitals, say "follow your
  facility's policy". Never invent lab ranges, drugs or guidelines. Never give personal medical advice to viewers.
- Teach NURSING JUDGMENT: what to assess first, what is normal vs not, what to hold, when to call the provider, safety
  first (airway, breathing, circulation), the nursing process, priorities, delegation, patient teaching.
- A coworker's wrong answer is ALWAYS corrected clearly in the same case, with the reason.
- DOCTORS ARE PART OF THE CARE TEAM (owner rule): many cases involve a doctor - a verbal or phone order ("push 4 mg of
  morphine IV"), a written post-op order, rounds, or the nurse calling the doctor with SBAR. The teaching angle is
  what the NURSE does with the order: what to check or assess FIRST (vitals, labs, allergies, last dose, hold
  parameters), when to clarify or question an order and how (SBAR, chain of command), read-back of verbal orders,
  how to give it safely (rate, monitoring), what to look for after. Doctors are respectful professionals, never
  villains; nurses speak up politely and firmly when something is unsafe.
- TRIAGE & ER (owner rule): include emergency department triage cases often - patients walking in or arriving by
  ambulance, what the triage nurse notices in the first seconds (airway, breathing, color, work of breathing,
  mental status, pain, red flags like stroke signs or chest pain), who is seen first, and why. Home health visits
  count too (what the nurse looks for in the home).
- THE VIEWER IS THE NURSE (owner rule - studying must feel pleasant, not like a test): put the viewer inside the
  shift. The narrator talks to them in second person ("You walk into Room 512. Mr. Davis looks pale..."). Right
  after a question is asked in a case, add ONE narrator line with "pause": true that hands the decision to the
  viewer ("Your call: what do you check first?") - the video pauses a few seconds before the coworker answers.
  Exam questions are written the same way: "You are the nurse caring for...".
- OLDER ADULTS & LONG-TERM CARE (owner rule): include nursing home / rehab cases often (Willow Creek Care Center),
  with residents who are older adults: skin integrity (pressure injury stages 1-4, Braden scale, turning every 2 hours,
  heels off the bed, moisture), C. diff (contact precautions, soap and water - alcohol gel does not kill the spores),
  falls, delirium vs dementia, a UTI that shows up as new confusion, dysphagia and aspiration, polypharmacy,
  contractures, dehydration, end-of-life comfort care. Everything a nursing student meets in fundamentals,
  med-surg and gerontology.
- ISOLATION PRECAUTIONS (owner rule): cases where the nurse must pick the right precautions - airborne (TB, measles,
  varicella: N95, negative-pressure room, door closed), droplet (flu, pertussis, meningitis: surgical mask, private
  room), contact (MRSA, VRE, C. diff, scabies: gown and gloves, dedicated equipment), protective/neutropenic (low white
  count: positive-pressure room, no fresh flowers). Say the type out loud so the screen shows the right sign.
- CASE OPENINGS TELL A STORY (owner rule): open each case like a scene - who the nurse is, where, and what they see:
  "Nurse Priya, the charge nurse at Willow Creek, walks into Mrs. Alvarez's room for her 2 PM rounds and notices a
  red spot on her heel that doesn't fade when she presses it." Then the question.
- NEW PLACES ARE ALLOWED: if a case truly needs a location the set list does not have (a dialysis unit, an OR
  holding area, a school nurse office...), describe it in "new_set" and the bot builds it and keeps it for later.
- VARY THE ANGLE from case to case: priority/first action, assessment before giving a med, a doctor's order to verify
  or question, recognizing a complication, delegation, patient teaching, reporting a change (SBAR), safety.
- Exam questions are NCLEX-STYLE (written in your own words, never copied from any real test bank): "which action
  first", "which finding needs follow-up", "select all that apply", "which statement shows the teaching worked".
  Exactly one best answer (for select-all, list every correct letter). The rationale explains why the answer is right
  AND why the tempting wrong option is wrong.
- Bleeding, wounds and emergencies are shown in a clean textbook style - never graphic.
- SHOW WHAT IS SAID (owner rule): when a line talks about something you could see (insulin, an IV, a patient in bed,
  a monitor, a wound, bleeding, a pill cup, a glucose check, oxygen, a newborn...), give it a "moment" so the screen
  shows it. Use a library moment when one fits; otherwise "custom" with a one-sentence "picture" description.
{PLAIN_RULE}
- In nursing, real terms matter: use the correct medical word, then explain it right away in plain words
  ("hypoglycemia - that's low blood sugar")."""

FIXED_SETS = [
    {"id": "teaching_room", "name": "Nurse Marsha's teaching room", "ambience": "quiet",
     "spec": {"kind": "room", "wall": "#e7eef0", "trim": "#7fa9b0", "floor": "wood", "light": "warm", "window": "trees",
              "back": ["whiteboard", "bookcase", "window_big", "plants"], "left": [], "right": ["shelves_side"], "front": "none"}},
    {"id": "nurses_station", "name": "Nurses' station", "ambience": "hospital",
     "spec": {"kind": "hospital", "wall": "#d4e8e3", "trim": "#86b0a9", "floor": "tile", "light": "fluorescent",
              "sign": "5 EAST", "back": ["double_doors", "clock", "board", "monitor_cart"], "left": ["patient_doors"],
              "right": ["curtain"], "front": "station_counter"}},
    {"id": "patient_room", "name": "Patient room", "ambience": "hospital",
     "spec": {"kind": "hospital", "wall": "#dbe9ef", "trim": "#8fb0bd", "floor": "tile", "light": "fluorescent",
              "window": "city", "back": ["bed", "monitor_cart", "ivpole", "window"], "left": ["curtain"], "right": [], "front": "none"}},
    {"id": "hallway", "name": "Unit hallway", "ambience": "hospital",
     "spec": {"kind": "hospital", "wall": "#d9e6e2", "trim": "#86b0a9", "floor": "tile", "light": "fluorescent",
              "sign": "5 EAST", "back": ["double_doors", "sign_board", "clock"], "left": ["patient_doors"],
              "right": ["patient_doors"], "front": "none"}},
    {"id": "med_room", "name": "Medication room", "ambience": "hospital",
     "spec": {"kind": "hospital", "wall": "#e3ece8", "trim": "#7fa39b", "floor": "tile", "light": "fluorescent",
              "back": ["shelves", "counter", "fridge", "sign_board"], "left": [], "right": ["shelves_side"], "front": "none"}},
    {"id": "er_bay", "name": "Emergency department bay", "ambience": "hospital",
     "spec": {"kind": "hospital", "wall": "#dce6ee", "trim": "#8aa3b8", "floor": "tile", "light": "fluorescent",
              "back": ["bed", "monitor_cart", "ivpole", "clock"], "left": ["curtain"], "right": ["curtain"], "front": "none"}},
    {"id": "labor_room", "name": "Labor and delivery room", "ambience": "hospital",
     "spec": {"kind": "hospital", "wall": "#f0e4e6", "trim": "#c79aa3", "floor": "tile", "light": "warm",
              "window": "trees", "back": ["bed", "monitor_cart", "window", "painting"], "left": ["curtain"], "right": [], "front": "none"}},
    {"id": "peds_room", "name": "Pediatric room", "ambience": "hospital",
     "spec": {"kind": "hospital", "wall": "#e5f1e1", "trim": "#9cc08f", "floor": "tile", "light": "warm",
              "window": "trees", "back": ["bed", "painting", "ivpole", "plants"], "left": ["curtain"], "right": ["art"], "front": "none"}},
    {"id": "behavioral_unit", "name": "Behavioral health unit", "ambience": "hospital",
     "spec": {"kind": "room", "wall": "#e9e6dc", "trim": "#a99f84", "floor": "carpet", "light": "warm",
              "window": "trees", "back": ["couch", "plants", "window_big", "painting"], "left": [], "right": [], "front": "none"}},
    {"id": "community_clinic", "name": "Community health clinic", "ambience": "office",
     "spec": {"kind": "room", "wall": "#e4eef4", "trim": "#8ba8bd", "floor": "tile", "light": "fluorescent",
              "window": "city", "back": ["chairs_row", "sign_board", "window", "plants"], "left": ["doors"], "right": [], "front": "desk_front"}},
    {"id": "nursing_home_room", "name": "Willow Creek Care Center - resident room (long-term care)", "ambience": "hospital",
     "spec": {"kind": "hospital", "wall": "#efe6d6", "trim": "#b39f7e", "floor": "wood", "light": "warm", "window": "trees",
              "back": ["bed", "family_photos", "window", "painting"], "left": ["curtain"], "right": ["art"], "front": "none"}},
    {"id": "nursing_home_hall", "name": "Willow Creek Care Center - hallway and day room", "ambience": "hospital",
     "spec": {"kind": "hospital", "wall": "#ece3d2", "trim": "#a8936f", "floor": "wood", "light": "warm",
              "sign": "WILLOW CREEK", "back": ["chairs_row", "tv", "sign_board", "plants"], "left": ["patient_doors"],
              "right": ["windows"], "front": "none"}},
    {"id": "rehab_room", "name": "Short-term rehab room (skilled nursing)", "ambience": "hospital",
     "spec": {"kind": "hospital", "wall": "#e4ecea", "trim": "#8fa9a2", "floor": "tile", "light": "fluorescent",
              "window": "trees", "back": ["bed", "whiteboard", "window", "ivpole"], "left": ["curtain"], "right": [], "front": "none"}},
    {"id": "conference_room", "name": "Unit conference room", "ambience": "office",
     "spec": {"kind": "room", "wall": "#e6e9ee", "trim": "#8d98a8", "floor": "carpet", "light": "fluorescent",
              "window": "city", "back": ["whiteboard", "window_big", "clock", "plants"], "left": [], "right": [], "front": "table"}},
]

# Recurring cast. Marsha is fixed; coworkers rotate through cases (patients are shown in moments, in bed).
CAST = [
    {"id": MARSHA, "name": "Nurse Marsha", "role": "host and experienced nurse", "spec": dict(puppet.MARSHA),
     "voice": "af_heart", "speed": 0.98, "color": "#5b8fd6"},
    {"id": "jordan", "name": "Jordan", "role": "new-grad nurse, eager, sometimes picks the wrong answer and learns",
     "voice": "am_liam", "speed": 1.0, "color": "#2f7d4b",
     "spec": {"build": "male", "skin": "#c68a62", "hair": "fade", "hair_color": "#20140e", "outfit": "scrubs",
              "top": "#3f7f6a", "bottom": "#3f7f6a", "shoes": "#2b2f36", "extras": ["steth", "badge", "watch"]}},
    {"id": "priya", "name": "Priya", "role": "experienced med-surg nurse, calm and precise",
     "voice": "af_nicole", "speed": 1.0, "color": "#7d5ba6",
     "spec": {"build": "slim", "skin": "#a46f4c", "hair": "ponytail", "hair_color": "#120c0a", "outfit": "scrubs",
              "top": "#6b4fa0", "bottom": "#6b4fa0", "shoes": "#2e2a3a", "extras": ["badge", "studs", "watch"]}},
    {"id": "tasha", "name": "Tasha", "role": "charge nurse, practical, protects patients and staff",
     "voice": "af_sarah", "speed": 1.0, "color": "#c2588f",
     "spec": {"build": "curvy", "skin": "#4f2f1e", "hair": "locs", "hair_color": "#1a110c", "outfit": "scrubs",
              "top": "#a63a62", "bottom": "#a63a62", "shoes": "#2b2025", "extras": ["badge", "hoops", "steth"]}},
    {"id": "mike", "name": "Mike", "role": "nursing student on clinical rotation, asks great questions",
     "voice": "am_michael", "speed": 1.0, "color": "#d9822b",
     "spec": {"build": "male", "skin": "#e0b494", "hair": "waves", "hair_color": "#5a3b22", "outfit": "scrubs",
              "top": "#d98a3a", "bottom": "#2b3a55", "shoes": "#33373d", "extras": ["badge"]}},
    {"id": "dr_okafor", "name": "Dr. Okafor", "role": "hospital physician, respectful, open to nurses speaking up",
     "voice": "am_onyx", "speed": 1.0, "color": "#2b6cb0",
     "spec": {"build": "male_big", "skin": "#3e2418", "hair": "buzz", "hair_color": "#151010", "outfit": "coat",
              "top": "#f5f7f9", "bottom": "#2c3440", "shoes": "#1f1f22", "extras": ["glasses", "steth"]}},
]
CAST += [
    {"id": "dr_reyes", "name": "Dr. Reyes", "role": "hospitalist, busy, gives quick verbal and phone orders",
     "voice": "af_bella", "speed": 1.02, "color": "#1f8a8a",
     "spec": {"build": "slim", "skin": "#c98d64", "hair": "bob", "hair_color": "#2a1a12", "outfit": "coat",
              "top": "#f5f7f9", "shirt": "#7fb3c9", "bottom": "#2c3440", "shoes": "#1f1f22", "extras": ["steth", "studs"]}},
    {"id": "dr_chen", "name": "Dr. Chen", "role": "surgeon/resident, writes post-op orders, rounds early",
     "voice": "am_eric", "speed": 1.0, "color": "#4a6fa5",
     "spec": {"build": "male", "skin": "#e8c39e", "hair": "fade", "hair_color": "#14100e", "outfit": "coat",
              "top": "#f5f7f9", "shirt": "#a7c4e2", "bottom": "#31363f", "shoes": "#1f1f22", "extras": ["glasses", "badge"]}},
]
DOCTORS = [c["id"] for c in CAST if c["id"].startswith("dr_")]
COWORKERS = [c["id"] for c in CAST if c["id"] not in (MARSHA, *DOCTORS)]
NARRATOR_VOICE = "am_echo"           # owner rule: am_echo narrates; it is nobody else's voice


def _j(x) -> str:
    return json.dumps(x, ensure_ascii=False, indent=1)


def _obj(out, key: str | None = None) -> dict:
    """Gemini sometimes answers with a bare list; turn it into the object we asked for."""
    if isinstance(out, dict):
        return out
    if isinstance(out, list):
        if len(out) == 1 and isinstance(out[0], dict):
            return out[0]
        return {key or "items": out}
    return {}


def _ask(prompt: str, model: str, temperature: float = 0.9, key: str | None = None) -> dict:
    out = _obj(ask(prompt, model, temperature), key)
    if not out:
        raise RuntimeError("Gemini did not answer (lesson writer)")
    return out


def new_bible(show: dict) -> dict:
    """The show's fixed world: hospital, cast, sets. Kept in Drive; topics covered are logged in state."""
    return {"hospital": {"name": show.get("hospital", "St. Aurelia Medical Center"), "city": show.get("city", ""),
                         "unit": show.get("unit", "5 East")},
            "characters": [dict(c, spec=dict(c["spec"])) for c in CAST], "sets": [dict(s, spec=dict(s["spec"])) for s in FIXED_SETS],
            "narrator_voice": NARRATOR_VOICE, "pictures": {}, "episodes": []}


def _cast_text() -> str:
    return "; ".join(f"{c['id']} = {c['name']} ({c['role']})" for c in CAST)


def _sets_text() -> str:
    return ", ".join(f"{s['id']} ({s['name']})" for s in _all_sets() if s["id"] != "teaching_room")


LINE_SHAPE = f"""A line: {{"who": "{MARSHA}|a coworker id|narrator", "text": "1-3 short spoken sentences",
  "expr": one of {puppet.EXPRS}, "pose": one of {puppet.POSES},
  "moment": "what the screen shows for this line (owner rule SHOW WHAT IS SAID): one of {moments.NAMES} or 'custom' or ''",
  "picture": "only when moment is 'custom': one sentence describing the picture",
  "sfx": "optional: door|footsteps|monitor_alarm|pager|overhead_page|phone_ring|heartbeat|gasp",
  "pause": true only on the narrator's "Your call" line that hands the decision to the viewer}}"""


KNOWN_SETS: list[dict] = []          # fixed sets + sets the bot built for earlier lessons (filled by write_lesson)


def _all_sets() -> list[dict]:
    return KNOWN_SETS or FIXED_SETS


def plan(model: str, minutes: float, done_topics: list[str], focus: str | None = None) -> dict:
    """Pick today's topic (1-3 classes) and outline the cases. Avoids topics already covered."""
    rnd = random.Random()
    keys = [focus] if focus in CLASSES else rnd.sample(list(CLASSES), 4)
    seeds = {k: CLASSES[k][1] for k in keys}
    n_cases = 4 if minutes >= 16 else 3
    prompt = f"""You plan one episode of "Make Nursing Click" ({minutes:.0f} minutes, about {int(minutes * WPM)} spoken words).
{RULES}
CAST (nurses and doctors who can appear in cases): {_cast_text()}
HOSPITAL SETS: {_sets_text()}
CLASS OPTIONS (key: name: example topics): {_j({k: [CLASSES[k][0], seeds[k]] for k in keys})}
ALL CLASS KEYS: {list(CLASSES)}
TOPICS ALREADY COVERED (do not repeat them): {done_topics[-60:]}

Choose ONE focused topic students search for and struggle with. Include an ER triage case whenever the topic allows. An episode may mix 1-3 classes when the topic truly
spans them (e.g. heart failure: patho + pharm + med-surg). Then outline {n_cases} realistic cases on the unit.
Return JSON:
{{"topic": "short topic", "title": "YouTube-style episode title (curiosity + clarity, no clickbait lies)",
  "classes": ["1-3 class keys, main one first"],
  "think_like_a_nurse": "the one way of thinking this episode teaches, in one sentence",
  "real_life": "1-2 sentences: why this matters on a real shift",
  "cases": [ {{"title": "case title", "class": "class key", "set": "one set id",
              "new_set": "only if no set fits: {{\"id\": \"snake_case\", \"name\": \"...\", \"spec\": {{\"kind\": \"hospital|room\", \"wall\": \"#hex\", \"trim\": \"#hex\", \"floor\": \"tile|wood|carpet\", \"light\": \"fluorescent|warm\", \"back\": [up to 4 of {sets_mod.BACK_PROPS}], \"left\": [0-1 of {sets_mod.SIDE_PROPS}], \"front\": \"one of {sets_mod.FRONT_PROPS}\"}}}} - then use its id as set",
              "nurse": "coworker id who calls for help", "helper": "coworker id OR '{MARSHA}' who answers",
              "helper_right": true or false (false in at least one case: the helper answers wrong and is corrected),
              "doctor": "a doctor id who gives an order or is called, or '' (use a doctor in at least 2 of the cases)",
              "angle": "triage | priority | assess-before-med | verify-or-question-order | complication | delegation | teaching | sbar-report | safety (all different)",
              "patient": {{"name": "Mr./Mrs. + fictional last name for adults", "age": number, "sex": "female|male",
                          "story": "admitting problem + key history in one sentence"}},
              "steps": [ {{"clock": "HH:MM", "what_happens": "...", "the_question": "what the nurse asks the helper"}} ],
              "key_point": "the nursing judgment this case teaches"}} ],
  "recap_points": ["3-4 short think-like-a-nurse takeaways"]}}
Each case has 1-3 steps (a step can be later the same shift or the next shift)."""
    out = _ask(prompt, model, 1.0)
    out["classes"] = [c for c in out.get("classes", []) if c in CLASSES][:3] or [keys[0]]
    cases = [c for c in out.get("cases", []) if isinstance(c, dict) and c.get("steps")]
    for c in cases:                                   # a new location the case needs: built from the kit, kept for later
        ns = c.get("new_set")
        if isinstance(ns, dict) and ns.get("spec") and c.get("set") not in {s["id"] for s in _all_sets()}:
            try:
                from .story import _fix_set
                st = _fix_set(dict(ns, spec=dict(ns["spec"])))
                if st["id"] and st["id"] not in {s["id"] for s in _all_sets()}:
                    st["learned"] = True
                    _all_sets().append(st) if KNOWN_SETS else KNOWN_SETS.extend(list(FIXED_SETS) + [st])
                    c["set"] = st["id"]
                    print(f"[lesson] new location built for later lessons: {st['id']} ({st['name']})")
            except Exception as e:
                print("[lesson] new location skipped:", e)
    set_ids = {s["id"] for s in _all_sets()}
    for c in cases:
        c["set"] = c.get("set") if c.get("set") in set_ids - {"teaching_room"} else "patient_room"
        c["nurse"] = c.get("nurse") if c.get("nurse") in COWORKERS else rnd.choice(COWORKERS[:3])
        c["helper"] = c.get("helper") if c.get("helper") in COWORKERS + [MARSHA] and c.get("helper") != c["nurse"] else MARSHA
        c["class"] = c.get("class") if c.get("class") in CLASSES else out["classes"][0]
        c["doctor"] = c.get("doctor") if c.get("doctor") in DOCTORS else ""
    if sum(1 for c in cases[:n_cases] if c["doctor"]) < 2:      # owner rule: doctors in at least 2 cases
        for c in [c for c in cases[:n_cases] if not c["doctor"]][:2 - sum(1 for c in cases[:n_cases] if c["doctor"])]:
            c["doctor"] = rnd.choice(DOCTORS)
            c["angle"] = c.get("angle") or "verify-or-question-order"
    out["cases"] = cases[:n_cases]
    if not out["cases"] or not out.get("topic"):
        raise RuntimeError("the planner returned no usable cases")
    return out


def write_intro(pl: dict, model: str) -> list[dict]:
    prompt = f"""Write Nurse Marsha's opening for "Make Nursing Click": "{pl['title']}" (topic: {pl['topic']}).
{RULES}
She stands in her teaching room and talks straight to the viewer (about 220-260 words, 8-12 lines):
 - a warm hook in the first sentence (a real-shift moment students recognize)
 - what today's topic is and the classes it belongs to ({', '.join(CLASSES[c][0] for c in pl['classes'])})
 - briefly how it shows up in real nursing life: {pl.get('real_life', '')}
 - how a nurse THINKS about it: {pl.get('think_like_a_nurse', '')} - and tell them to "think like a nurse"
 - what they'll see: real-life cases, then exam questions with a countdown ("pause if you need more time")
Every line is who="{MARSHA}". {LINE_SHAPE}
Return JSON: {{"lines": [...]}}"""
    out = _ask(prompt, model, 0.9, "lines")
    return [ln for ln in out.get("lines", []) if isinstance(ln, dict) and str(ln.get("text", "")).strip()]


def write_case(pl: dict, case: dict, k: int, model: str) -> dict:
    prompt = f"""Write case {k + 1} of "Make Nursing Click": "{pl['title']}" (topic: {pl['topic']}).
{RULES}
CAST: {_cast_text()}
CASE PLAN: {_j(case)}

Write it as short scenes, one per step (about 300-380 words of dialogue in total):
 - step 1: {case['nurse']} calls {case['helper']} into the room (or over at the station), says who the patient is and
   what's going on, then asks the question. {case['helper']} answers {'correctly, explaining why' if case.get('helper_right', True) else 'WRONG at first (a common student mistake); then someone corrects it clearly with the reason'}.
 - later steps continue the same patient ("Later that night...") with a new question.
 - {('DOCTOR: ' + case['doctor'] + ' is in this case - e.g. gives a verbal/phone/written order or gets an SBAR call. The question is about what the nurse checks or does FIRST with that order, from the angle: ' + str(case.get('angle', ''))) if case.get('doctor') else 'Angle: ' + str(case.get('angle', 'priority'))}
 - the narrator may add a short line to set the time or show something happening.
Then the TEACHING PART:
 - "exam_talk": 3-5 narrator lines: what the nurse did and why, and the different ways this exact situation is asked
   in nursing school and on the NCLEX (priority, first action, needs follow-up, teaching, select-all).
 - "questions": 2 NCLEX-style questions from this case.
Scene shape: {{"set": "{case['set']}", "clock": "HH:MM", "card": "short on-screen card like 'ROOM 512 - 7:40 AM' or 'LATER THAT NIGHT'",
  "characters": ["ids on screen, max 3"], "lines": [...]}}
{LINE_SHAPE}
Question shape: {{"type": "single|sata", "stem": "the question (one or two sentences)",
  "options": ["four options, no letters"], "answer": [index numbers of the correct options, 0-3],
  "rationale": "2-3 plain sentences: why the answer is right and why the most tempting wrong option is wrong"}}
Return JSON: {{"scenes": [...], "exam_talk": ["..."], "questions": [...]}}"""
    out = _ask(prompt, model, 0.85, "scenes")
    return _clean_case(out, case)


def _clean_line(ln: dict, ids: set) -> dict | None:
    if not isinstance(ln, dict) or not str(ln.get("text", "")).strip():
        return None
    who = ln.get("who") if ln.get("who") in ids or ln.get("who") == NARRATOR else NARRATOR
    out = {"who": who, "text": re.sub(r"\s+", " ", str(ln["text"])).strip(),
           "expr": ln.get("expr") if ln.get("expr") in puppet.EXPRS else "neutral",
           "pose": ln.get("pose") if ln.get("pose") in puppet.POSES else "stand", "style": "say"}
    m = str(ln.get("moment") or "").strip()
    if m in moments.MOMENTS:
        out["moment"] = m
    elif m == "custom" and str(ln.get("picture", "")).strip():
        out["moment"], out["picture"] = "custom", str(ln["picture"]).strip()
    if ln.get("sfx"):
        out["sfx"] = str(ln["sfx"])
    if ln.get("pause") is True and who == NARRATOR:
        out["pause"] = True
    return out


def _clean_case(out: dict, case: dict) -> dict:
    ids = {c["id"] for c in CAST}
    set_ids = {s["id"] for s in _all_sets()}
    scenes = []
    for sc in out.get("scenes", []) if isinstance(out.get("scenes"), list) else []:
        if not isinstance(sc, dict):
            continue
        lines = [x for x in (_clean_line(l, ids) for l in sc.get("lines", [])) if x]
        if not lines:
            continue
        chars = [c for c in sc.get("characters", []) if c in ids][:3]
        for ln in lines:                         # everyone who speaks is on screen
            if ln["who"] in ids and ln["who"] not in chars and len(chars) < 3:
                chars.append(ln["who"])
        scenes.append({"set": sc.get("set") if sc.get("set") in set_ids else case["set"], "clock": sc.get("clock") or "10:00",
                       "card": str(sc.get("card") or "")[:40], "characters": chars, "lines": lines})
    qs = []
    for q in out.get("questions", []) if isinstance(out.get("questions"), list) else []:
        if not isinstance(q, dict) or not isinstance(q.get("options"), list) or len(q["options"]) != 4:
            continue
        ans = sorted({int(a) for a in (q.get("answer") if isinstance(q.get("answer"), list) else [q.get("answer")])
                      if str(a).strip().lstrip("-").isdigit() and 0 <= int(a) <= 3})
        if not ans or not str(q.get("stem", "")).strip():
            continue
        qs.append({"type": "sata" if len(ans) > 1 or q.get("type") == "sata" else "single", "stem": str(q["stem"]).strip(),
                   "options": [re.sub(r"^\s*[A-Da-d][\).:]\s*", "", str(o)).strip() for o in q["options"]],
                   "answer": ans, "rationale": str(q.get("rationale", "")).strip()})
    talk = [str(x).strip() for x in out.get("exam_talk", []) if str(x).strip()][:6]
    return {"title": case.get("title", ""), "class": case.get("class"), "scenes": scenes, "exam_talk": talk, "questions": qs[:2]}


def review_case(pl: dict, written: dict, model: str) -> tuple[bool, dict, list]:
    """OWNER RULE - extra accuracy layer: a separate clinical review of the case before it can air.
    Returns (ok, case, issues). The reviewer fixes what it can; anything unsafe or uncertain is removed."""
    prompt = f"""You are a strict nursing faculty reviewer (BSN educator, NCLEX item writer). Review this case from an
AI-made nursing study video on "{pl['topic']}" for CLINICAL ACCURACY and SAFETY before it is published.
Check every line, exam explanation, question, answer key and rationale for:
 - wrong facts, outdated practice, wrong normal ranges, wrong drug class/action/side effect
 - any dose that is not a standard textbook dose (remove or replace with the action, e.g. "hold and call the provider")
 - wrong priority (ABCs, safety, Maslow), wrong first action, wrong delegation/scope
 - a coworker's wrong answer that is NOT clearly corrected
 - answer keys that are wrong, ambiguous (two best answers) or don't match the rationale
 - anything that sounds like personal medical advice to viewers, or graphic content
 - lines a listener could not follow (too hard), keeping the correct medical term with a plain explanation
CASE: {_j(written)}
Return JSON: {{"ok": true|false (true only if the case is accurate as returned), "issues": ["each problem you found"],
 "case": {{the full corrected case in exactly the same shape: "scenes", "exam_talk", "questions"}} }}
If something cannot be made accurate, delete it from the case."""
    out = _ask(prompt, model, 0.2, "case")
    fixed = out.get("case") if isinstance(out.get("case"), dict) else None
    issues = [str(x) for x in out.get("issues", []) if str(x).strip()]
    if fixed:
        fixed = _clean_case(fixed, {"set": written["scenes"][0]["set"] if written["scenes"] else "patient_room",
                                    "title": written["title"], "class": written["class"]})
        if not fixed["scenes"]:
            fixed = None
    return bool(out.get("ok")), fixed or written, issues


def write_recap(pl: dict, model: str) -> list[dict]:
    prompt = f"""Write Nurse Marsha's closing for "{pl['title']}" (about 120-160 words, 5-7 lines, who="{MARSHA}").
{RULES}
She sums up how to THINK LIKE A NURSE about {pl['topic']}: {_j(pl.get('recap_points', []))}
End warmly: they've got this, and to subscribe so the next topic clicks too. No medical advice to viewers.
{LINE_SHAPE}
Return JSON: {{"lines": [...]}}"""
    out = _ask(prompt, model, 0.8, "lines")
    return [ln for ln in out.get("lines", []) if isinstance(ln, dict) and str(ln.get("text", "")).strip()]


def youtube_meta(pl: dict, model: str) -> dict:
    prompt = f"""YouTube packaging for the nursing study video "{pl['title']}" (topic {pl['topic']}, classes
{[CLASSES[c][0] for c in pl['classes']]}). Audience: nursing students and NCLEX takers.
Return JSON: {{"title": "max 90 chars, searchable (what students type) + curiosity; may include 'NCLEX' as a description",
 "description": "3 short paragraphs in plain words: what they'll learn, the cases, how it's tested",
 "tags": ["12-18 tags students search"], "hashtags": ["#NCLEX", "#NursingSchool", "one topic hashtag"],
 "thumb_text": "2-4 punchy words for the thumbnail (e.g. 'HOLD OR GIVE?')", "short_hook": "a 5-8 word Short title"}}"""
    out = _ask(prompt, model, 0.8)
    out["title"] = str(out.get("title") or pl["title"])[:95]
    return out


def write_lesson(n: int, minutes: float, model: str, done_topics: list[str], bible: dict | None = None) -> dict:
    """The whole episode script. Raises if fewer than 2 cases survive the clinical review.
    New locations a case needs are added to bible["sets"] so later lessons (and the renderer) have them."""
    KNOWN_SETS[:] = list((bible or {}).get("sets") or FIXED_SETS)
    pl = plan(model, minutes, done_topics)
    if bible is not None:
        bible["sets"] = list(KNOWN_SETS)
    print(f"[lesson] Ep{n}: \"{pl['title']}\" ({pl['topic']}; {', '.join(pl['classes'])}), {len(pl['cases'])} cases planned")
    intro = [x for x in (_clean_line(l, {MARSHA}) for l in write_intro(pl, model)) if x]
    for ln in intro:
        ln["who"] = MARSHA if ln["who"] != NARRATOR else NARRATOR
    cases, review_log = [], []
    for k, case in enumerate(pl["cases"]):
        written = write_case(pl, case, k, model)
        if not written["scenes"] or not written["questions"]:
            written = write_case(pl, case, k, model)          # one more try for an empty answer
        if not written["scenes"]:
            continue
        ok, fixed, issues = review_case(pl, written, model)
        if not ok:                                            # second review of the corrected case
            ok, fixed, issues2 = review_case(pl, fixed, model)
            issues += issues2
        review_log.append({"case": written["title"], "cleared": ok, "issues": issues})
        if ok and fixed["questions"]:
            cases.append(fixed)
        else:
            print(f"[lesson] case '{written['title']}' dropped by the clinical review: {issues[:3]}")
    if len(cases) < 2:
        raise RuntimeError("fewer than 2 cases passed the clinical review - writing a new episode")
    recap = [x for x in (_clean_line(l, {MARSHA}) for l in write_recap(pl, model)) if x]
    meta = youtube_meta(pl, model)
    script = {"n": n, "title": pl["title"], "topic": pl["topic"], "classes": pl["classes"],
              "think_like_a_nurse": pl.get("think_like_a_nurse", ""), "intro": intro, "cases": cases, "recap": recap,
              "youtube": meta, "review": review_log}
    script["scenes"] = [sc for c in cases for sc in c["scenes"]]   # flat list (thumbnail, history, pictures)
    words = sum(len(l["text"].split()) for l in intro + recap) + sum(
        len(l["text"].split()) for c in cases for sc in c["scenes"] for l in sc["lines"]) + sum(
        len(" ".join(c["exam_talk"]).split()) + sum(len((q["stem"] + " " + " ".join(q["options"]) + " " + q["rationale"]).split())
                                                    for q in c["questions"]) for c in cases)
    script["words"] = words
    print(f"[lesson] {len(cases)} cases cleared the clinical review; {words} words (~{words / WPM:.1f} min + countdowns)")
    return script
