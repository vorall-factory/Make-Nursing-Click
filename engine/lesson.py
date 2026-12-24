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

from . import curriculum
from . import sets as sets_mod
from . import gemini, moments, puppet
from .gemini import ask
from .plain import RULE as PLAIN_RULE

WPM = 150
NARRATOR = "narrator"
MARSHA = "marsha"

# The classes nursing students take - one YouTube playlist each. Seeds keep topics classic and exam-relevant.
CLASSES = curriculum.PROGRAM          # the whole nursing program: course key -> (name, every topic it teaches)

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
- SCOPE (owner rule): Mike is a nursing STUDENT. He never takes, reads back or carries out a doctor's order by himself and
  never phones a doctor; a licensed nurse (Jordan, Priya, Tasha or Marsha) does that, and stands with him for any med.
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
- ANIME FIRST, WITH STORIES (owner rule): this is an animated hospital story worth watching, set on a real unit; the story always serves the
  nursing lesson (no romance, gossip or family secrets). Show
  real ongoing situations - rounds, call lights, a patient who is scared or stubborn or funny, a family member at the
  bedside, the doctor stopping by, a busy charge nurse - and real DIALOGUE WITH THE PATIENT (the patient talks: their
  symptoms in their own words, their worries, their questions). Nursing decisions come up naturally in the middle of
  the action. Characters have personalities and the stories can continue from one episode to the next.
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
{curriculum.NCLEX_RULE}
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

# Recurring cast. Marsha is fixed (voice af_sky - owner choice); coworkers and doctors rotate through cases.
# Each case also gets its own talking patient (patient_character), drawn sitting up in bed in bed rooms.
CAST = [
    {"id": MARSHA, "name": "Nurse Marsha", "role": "host and experienced nurse", "spec": dict(puppet.MARSHA),
     "voice": "af_sky", "speed": 0.98, "color": "#5b8fd6"},
    {"id": "jordan", "name": "Jordan", "role": "new-grad nurse, eager, sometimes picks the wrong answer and learns",
     "voice": "am_liam", "speed": 1.0, "color": "#2f7d4b",
     "spec": {"build": "male", "skin": "#c68a62", "hair": "fade", "hair_color": "#20140e", "outfit": "scrubs",
              "top": "#3f7f6a", "bottom": "#3f7f6a", "shoes": "#2b2f36", "extras": ["steth", "badge", "watch"]}},
    {"id": "priya", "name": "Priya", "role": "experienced med-surg nurse, calm and precise",
     "voice": "af_heart", "speed": 1.0, "color": "#7d5ba6",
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


def _list(v) -> list:
    """What Gemini sent where a list belongs: a list stays, one item becomes a list, anything else is empty."""
    return v if isinstance(v, list) else ([v] if isinstance(v, (str, dict)) and v else [])


def _one(v, allowed, default=""):
    """A value only if it is one of the allowed words (a list or number sent by mistake never crashes the run)."""
    return v if isinstance(v, str) and v in allowed else default


def _str(v, default: str = "") -> str:
    return re.sub(r"\s+", " ", v).strip() or default if isinstance(v, str) else default


def _obj(out, key: str | None = None) -> dict:
    """Gemini sometimes answers with a bare list; turn it into the object we asked for."""
    if isinstance(out, dict):
        return out
    if isinstance(out, list):
        if len(out) == 1 and isinstance(out[0], dict):
            return out[0]
        return {key or "items": out}
    return {}


def _ask(prompt: str, model: str, temperature: float = 0.9, key: str | None = None, strong: bool = False) -> dict:
    """strong=True: the best model first (clinical reviews). Everything else starts with the lite model."""
    out = _obj(ask(prompt, model, temperature, light=not strong), key)
    if not out:
        raise RuntimeError("Gemini did not answer (lesson writer)")
    return out


def new_bible(show: dict) -> dict:
    """The show's fixed world: hospital, cast, sets. Kept in Drive; topics covered are logged in state."""
    return {"hospital": {"name": show.get("hospital", "St. Aurelia Medical Center"), "city": show.get("city", ""),
                         "unit": show.get("unit", "5 East")},
            "characters": [dict(c, spec=dict(c["spec"])) for c in CAST], "sets": [dict(s, spec=dict(s["spec"])) for s in FIXED_SETS],
            "narrator_voice": NARRATOR_VOICE, "pictures": {}, "episodes": []}


def _cast_text(extra: list | None = None) -> str:
    return "; ".join(f"{c['id']} = {c['name']} ({c['role']})" for c in CAST + list(extra or []))


BANNED_VOICES = {"af_nicole"}      # owner rule (Dec 22 2026): never used again, by anyone
STAND_IN_VOICE = "af_heart"        # what plays instead if a banned voice ever turns up (an old saved file, a guest)
PATIENT_VOICES = {"female": ["af_kore", "af_nova", "af_river", "bf_emma", "af_jessica"],
                  "male": ["am_adam", "am_fenrir", "am_puck", "bm_lewis", "bm_daniel"]}


# OWNER RULE - the same patient is always the same person: every patient the show has met is kept in the bible
# ("patients") with their voice, look, age and sex, and used again whenever that name comes back.
PATIENTS: dict[str, dict] = {}


def _patient_key(name: str, sex: str) -> str:
    return re.sub(r"[^a-z]", "", name.lower().split()[-1] if name.split() else "") + "-" + sex[0]


def patient_character(case: dict, k: int, used: set | None = None) -> dict:
    """The case's patient as a speaking character. A returning patient keeps their voice, look and age; a new one gets
    a voice by sex (not one already used in this lesson) and a gown and socks, with an older look when 65+."""
    from .clinical import patient_spec
    p = case.get("patient") if isinstance(case.get("patient"), dict) else {}
    sex = "male" if str(p.get("sex", "")).lower().startswith("m") else "female"
    m = re.search(r"\d{1,3}", str(p.get("age") or ""))
    age = int(m.group()) if m and int(m.group()) <= 110 else 50
    name = _str(p.get("name"))[:28]
    if not re.search(r"[A-Za-z]{2}", name):
        name = "Mr. Davis" if sex == "male" else "Mrs. Alvarez"
    key = _patient_key(name, sex)
    known = PATIENTS.get(key)
    if not known or (known["age"] < 13) != (age < 13):         # a child and an adult with one last name are two people
        seed = sum(map(ord, name))
        voices = PATIENT_VOICES[sex]
        order = voices[seed % len(voices):] + voices[:seed % len(voices)]
        known = {"name": name, "age": age, "sex": sex, "voice": next((v for v in order if v not in (used or set())), order[0]),
                 "spec": patient_spec(seed, child=age < 13, elder=age >= 65, male=sex == "male")}
        PATIENTS[key] = known
    age = known["age"]
    if isinstance(case.get("patient"), dict):
        case["patient"]["age"] = age                            # the script says the same age as last time
    if p.get("story"):
        known["story"] = str(p["story"])[:160]
    return {"id": f"patient{k + 1}", "name": name, "role": f"patient, {age}, {p.get('story', '')}"[:120],
            "voice": known["voice"], "speed": 0.95 if age >= 65 else 1.0, "color": "#7d8a99",
            "spec": dict(known["spec"]), "guest": True}


def sync_patients(script: dict, bible: dict) -> None:
    """Before every render: a saved draft's patients get the voice and look the show knows them by."""
    PATIENTS.clear()
    PATIENTS.update(bible.setdefault("patients", {}))
    used: set = set()
    for k, c in enumerate(script.get("cases", [])):
        g = c.get("patient_char")
        if not isinstance(g, dict):
            continue
        m = re.search(r"patient, (\d+)(?:, (.+))?", g.get("role", ""))
        sex = "male" if g.get("voice", "")[1:2] == "m" else "female"
        fresh = patient_character({"patient": {"name": g["name"], "age": m.group(1) if m else 50, "sex": sex,
                                               "story": (m.group(2) or "") if m else ""}}, k, used)
        g.update(voice=fresh["voice"], spec=fresh["spec"], speed=fresh["speed"])
        used.add(g["voice"])
    script["guests"] = [c["patient_char"] for c in script.get("cases", []) if c.get("patient_char")]
    bible["patients"] = dict(PATIENTS)


def _known_patients() -> str:
    return "; ".join(f"{p['name']} ({p['age']}, {p['sex']}: {p.get('story', '')})" for p in list(PATIENTS.values())[-15:]) or "none yet"


def _sets_text() -> str:
    return ", ".join(f"{s['id']} ({s['name']})" for s in _all_sets() if s["id"] != "teaching_room")


SFX = ("door", "footsteps", "monitor_alarm", "pager", "overhead_page", "phone_ring", "heartbeat", "gasp")
LINE_SHAPE = f"""A line: {{"who": "{MARSHA}|a coworker id|narrator", "text": "1-3 short spoken sentences",
  "expr": one of {puppet.EXPRS}, "pose": one of {puppet.POSES},
  "moment": "what the screen shows for this line (owner rule SHOW WHAT IS SAID): one of {moments.NAMES} or 'custom' or ''",
  "picture": "only when moment is 'custom': one sentence describing the picture",
  "sfx": "optional: {'|'.join(SFX)}",
  "pause": true only on the narrator's "Your call" line that hands the decision to the viewer}}"""


FORMAT = 3       # script layout version: 3 = ongoing story with talking patients, a question after each decision
KNOWN_SETS: list[dict] = []          # fixed sets + sets the bot built for earlier lessons (filled by write_lesson)


def _all_sets() -> list[dict]:
    return KNOWN_SETS or FIXED_SETS


WEBSITE_RULE = """LIBRARY VIDEO (website, owner rule): this video is one focused topic, start to finish, for paying members, who
pick topics in any order (never say "today", "day 1", "last time" or "next time"). Every case is about the program topic itself (no side topics, one class only), the cases build from the basics
to a harder judgment, and there is no continuing-story teaser."""


def plan(model: str, minutes: float, done_topics: list[str], focus: tuple[str, str], story: list | None = None,
         website: bool = False, next_topic: str = "") -> dict:
    """Outline today's lesson around the program topic in `focus` (course key, topic).
    website=True: a library video - one class, the topic only, no story thread."""
    rnd = random.Random()
    key, topic = focus
    keys = [key] if website else [key] + rnd.sample([k for k in CLASSES if k != key], 2)
    seeds = {k: CLASSES[k][1][:8] for k in keys}
    n_cases = 3                                   # fewer, richer cases: real ongoing situations with patient dialogue
    prompt = f"""You plan one episode of "Make Nursing Click" ({minutes:.0f} minutes, about {int(minutes * WPM)} spoken words).
{RULES}
CAST (nurses and doctors who can appear in cases): {_cast_text()}
HOSPITAL SETS: {_sets_text()}
CLASS OPTIONS (key: name: example topics): {_j({k: [CLASSES[k][0], seeds[k]] for k in keys})}
ALL CLASS KEYS: {list(CLASSES)}
RECENT LESSONS (use new angles): {done_topics[-30:]}
THE STORY SO FAR on the unit (continue a thread when it fits the topic - a returning patient, a nurse's storyline): {_j((story or [])[-6:])}
The last entry's "open" line was promised to viewers: when it fits today's topic, one case delivers it.
PATIENTS THE SHOW KNOWS (a returning patient keeps this exact name and age; a new patient needs a new last name): {_known_patients()}

TODAY'S PROGRAM TOPIC (required): "{topic}" from {CLASSES[key][0]}. Build the whole lesson around it.
{WEBSITE_RULE if website else ""}
Include an ER triage or nursing home case whenever the topic allows. An episode may mix 1-3 classes when the topic truly
spans them (e.g. heart failure: patho + pharm + med-surg). Then outline {n_cases} realistic cases on the unit.
Return JSON:
{{"topic": "short topic", "title": "YouTube-style episode title (curiosity + clarity, no clickbait lies)",
  "classes": ["1-3 class keys, main one first ({key})"],
  "client_need": "the NCLEX client-need category this lesson trains (one of {curriculum.CLIENT_NEEDS})",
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
  "recap_points": ["3-4 short think-like-a-nurse takeaways"],
  "story_note": "one sentence: what happened in this episode's story (for the next episodes)",
  "teaser": "{f'one sentence starting with Next time, that teases a moment on the unit about the NEXT lesson, whose topic is: {next_topic}. Promise nothing else' if next_topic else 'leave empty'}"}}
Each case has 1-3 steps (a step can be later the same shift or the next shift)."""
    out = _ask(prompt, model, 1.0)
    if website:
        out["classes"], out["teaser"] = [key], ""
    out["title"], out["topic"] = _str(out.get("title"), topic)[:120], _str(out.get("topic"), topic)[:120]
    for k in ("think_like_a_nurse", "real_life", "story_note", "teaser"):
        out[k] = _str(out.get(k))
    out["recap_points"] = [p for p in _list(out.get("recap_points")) if isinstance(p, str)]
    out["classes"] = [c for c in _list(out.get("classes")) if _one(c, CLASSES)][:3] or [key]
    if out["classes"][0] != key:
        out["classes"] = [key] + [c for c in out["classes"] if c != key][:2]
    out["client_need"] = _one(out.get("client_need"), curriculum.CLIENT_NEEDS)
    out["curriculum_topic"] = topic
    cases = [c for c in _list(out.get("cases")) if isinstance(c, dict) and (c.get("steps") or c.get("patient") or c.get("key_point"))]
    for c in cases:                                   # a new location the case needs: built from the kit, kept for later
        ns = c.get("new_set")
        if isinstance(ns, dict) and isinstance(ns.get("spec"), dict) and not _one(c.get("set"), {s["id"] for s in _all_sets()}):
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
        c["title"] = _str(c.get("title"), topic)[:100]
        c["set"] = _one(c.get("set"), set_ids - {"teaching_room"}, "patient_room")
        c["nurse"] = _one(c.get("nurse"), COWORKERS) or rnd.choice(COWORKERS[:3])
        c["helper"] = _one(c.get("helper"), [x for x in COWORKERS + [MARSHA] if x != c["nurse"]], MARSHA)
        c["class"] = _one(c.get("class"), CLASSES, out["classes"][0])
        c["doctor"] = _one(c.get("doctor"), DOCTORS)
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
She talks straight to the viewer like a friend who's a great nurse (about 200-240 words, 8-11 lines):
 - a warm hook in the first sentence (a real-shift moment students recognize)
 - exactly what this episode focuses on: {pl['topic']} ({', '.join(CLASSES[c][0] for c in pl['classes'])})
 - why this topic is IMPORTANT for nurses - what happens to patients when nurses get it right or miss it: {pl.get('real_life', '')}
 - how a nurse THINKS about it: {pl.get('think_like_a_nurse', '')} - and tell them to "think like a nurse"
 - a teaser for the story they're about to watch on the unit (no lecture, no "today's lesson plan")
Every line is who="{MARSHA}". {LINE_SHAPE}
Return JSON: {{"lines": [...]}}"""
    out = _ask(prompt, model, 0.9, "lines")
    return [ln for ln in _list(out.get("lines")) if isinstance(ln, dict) and str(ln.get("text", "")).strip()]


MIN_CASE_WORDS, MIN_CASE_QUESTIONS = 330, 2


def _size(written: dict) -> tuple[int, int]:
    """(questions, spoken words) of a case."""
    return len(written["questions"]), sum(len(l["text"].split()) for s in written["scenes"] for l in s["lines"])


def _has_sata(written: dict) -> bool:
    return any(q["type"] == "sata" for q in written["questions"])


def add_sata(written: dict, model: str) -> None:
    """OWNER RULE: every lesson has a select-all-that-apply question. Rewrites the case's last question as one (it goes
    through the clinical review afterwards like everything else). Never raises: the old question stays if it fails."""
    if not written["questions"] or _has_sata(written):
        return
    old = written["questions"][-1]
    try:
        out = _ask(f"""Rewrite this nursing exam question as an NCLEX-style SELECT ALL THAT APPLY question on the same
decision and the same patient. Exactly four options; two or three are correct. Textbook-standard facts only.
QUESTION: {_j(old)}
THE CASE: {_j(written["scenes"])}
Return JSON: {{"stem": "one or two sentences ending in Select all that apply.", "options": ["four options, no letters"],
 "answer": [index numbers of the correct options, 0-3], "rationale": "2-3 plain sentences"}}""", model, 0.5)
        new = _clean_case({"scenes": written["scenes"], "questions": [dict(out, type="sata", after_scene=old["after_scene"])]},
                          {"set": written["scenes"][0]["set"]}, written.get("patient_char"))["questions"]
        if new and len(new[0]["answer"]) in (2, 3) and new[0]["rationale"]:
            written["questions"][-1] = new[0]
    except Exception as e:
        print("[lesson] select-all question skipped:", e)


def write_case(pl: dict, case: dict, k: int, model: str, used: set | None = None) -> dict:
    pat = patient_character(case, k, used)
    prompt = f"""Write case {k + 1} of "Make Nursing Click": "{pl['title']}" (topic: {pl['topic']}).
{RULES}
CAST: {_cast_text([pat])}
THE PATIENT TALKS: {pat['id']} is {pat['name']} - give them real lines (how they feel, what they're scared of, questions).
CASE PLAN: {_j(case)}

THIS IS A STORY, NOT A CLASSROOM (owner rule): the case plays out live like an anime episode worth watching.
ONLY the cast and {pat['id']} speak. Family and other people are at the bedside but have no lines: the patient, a nurse or
the narrator tells us what they say.
Write 2-4 scenes of a REAL ONGOING SITUATION (about 420-520 words of dialogue in total): nurses working, the patient
talking with them ({pat['id']}), maybe the doctor, small realistic moments (call light, vitals, meds,
a worried question). Scenes are not built around one question - the story flows, and 2-3 NURSING DECISIONS come up
naturally along the way (who/what first, an order to check, a change in the patient, delegation, teaching).
 - {case['nurse']} and {case['helper']} work the case together; at the first decision {case['helper']} answers {'correctly, explaining why' if case.get('helper_right', True) else 'WRONG at first (a common student mistake); then someone corrects it clearly with the reason'}.
 - later scenes continue the same patient ("Later that night...") as the situation changes.
 - {('DOCTOR: ' + case['doctor'] + ' is in this case - e.g. gives a verbal/phone/written order or gets an SBAR call. One decision is what the nurse checks or does FIRST with that order, from the angle: ' + str(case.get('angle', ''))) if case.get('doctor') else 'Angle: ' + str(case.get('angle', 'priority'))}
 - right before a decision, add the narrator's "Your call" line with "pause": true (always who="narrator").
"questions": ONE NCLEX-style question per decision (2-3 in the case), with "after_scene": the index of the scene where
 that decision happens (0, 1, 2...). The video shows it right after that scene. The question tests the decision that was
 just made, asked the way nursing school and the NCLEX ask it. Its rationale ends with one sentence on how exams ask it.
 At least ONE of the questions is "type": "sata" (select all that apply) with two or three correct options (owner rule).
BEFORE each question there is NO classroom intro. Instead (owner rule):
 - "reflect": 1-2 narrator lines, still inside the hospital moment, that reflect on what just happened and quickly
   explain the nurse's decision and why it was right (or why the first answer was wrong).
 - "lead_in": one short narrator line that bridges to the question, e.g. "On an exam, this exact moment could look like this."
Question shape: {{"after_scene": 0, "reflect": ["..."], "lead_in": "...", "type": "single|sata", "stem": "You are the nurse... (one or two sentences)",
  "options": ["four options, no letters"], "answer": [index numbers of the correct options, 0-3],
  "rationale": "2-3 plain sentences: why the answer is right, why the most tempting wrong option is wrong, how exams ask it"}}
Scene shape: {{"set": "{case['set']}" (or another set id of the plan when the story moves), "clock": "HH:MM",
  "card": "short on-screen card like 'ROOM 512 - 7:40 AM' or 'LATER THAT NIGHT'", "characters": ["ids on screen, max 3"],
  "lines": [the lines of this scene, in order]}}
{LINE_SHAPE.replace("a coworker id|", f"a coworker id|{pat['id']}|")}
Use exactly these key names. What someone says goes in "text" and is really said out loud by "who"; what happens is told by the narrator.
Return JSON: {{"scenes": [2-4 scene objects], "questions": [...]}}"""
    out = _ask(prompt, model, 0.85, "scenes")
    written = _clean_case(out, dict(case, nurse=case.get("nurse")), pat)
    if not written["scenes"]:                     # says what came back, so a new answer shape is easy to fix
        sample = _unwrap(out)
        first = (sample.get("scenes") or [{}])[0] if isinstance(sample.get("scenes"), list) else sample.get("scenes")
        print(f"[lesson] case {k + 1} came back unreadable: keys {list(sample)[:8]}, first scene {str(first)[:300]}")
    return written


def _speaker(raw, ids: set) -> str:
    """The speaker id from what Gemini wrote: an id ('priya'), a name ('Nurse Priya', 'Dr. Reyes') or 'Narrator'."""
    w = str(raw or "").strip()
    if w in ids or w == NARRATOR:
        return w
    if _GUESTS and re.fullmatch(r"(the )?(patient|client|resident|pt)[\s_-]*\d*", w.lower()):
        return _GUESTS[0]["id"]                       # "patient" / a wrong patient number: never the narrator's voice
    low = re.sub(r"^(nurse|dr\.?|doctor)\s+", "", w.lower()).strip()
    for c in CAST + [p for p in _GUESTS if p.get("id") in ids]:
        names = {c["id"], c.get("name", "").lower(), *c.get("name", "").lower().replace("dr.", "").split()}
        if low and (low in names or low.replace(" ", "_") == c["id"]):
            return c["id"]
    return NARRATOR


_GUESTS: list[dict] = []          # the case's patient, so a line written as "Mrs. Alvarez" finds patient1


# the names Gemini has used for a line's words: said out loud, or a stage direction (the narrator tells it)
SPOKEN = ("text", "line", "dialogue", "says", "said", "speech", "quote", "words")
TOLD = ("what", "action", "narration", "what_happens")


def _as_scenes(raw, case: dict) -> list:
    """The scenes in one layout: [{scene}, ...], [[line, ...], ...] (scenes without a frame) or [line, line, ...]."""
    items = _list(raw)
    steps = [s for s in _list(case.get("steps")) if isinstance(s, dict)]
    is_line = lambda x: isinstance(x, dict) and not isinstance(x.get("lines") or x.get("dialogue"), list) and any(k in x for k in ("who", "speaker"))
    if items and all(is_line(x) for x in items):
        items = [items]
    out, last = [], "10:00"
    for i, sc in enumerate(items):
        if isinstance(sc, list):
            last = _str(steps[i].get("clock"), last) if i < len(steps) else last
            sc = {"lines": sc, "clock": last}
        if isinstance(sc, dict):
            out.append(sc)
    return out


def _clean_line(ln: dict, ids: set) -> dict | None:
    if not isinstance(ln, dict):
        return None
    said = next((ln[k] for k in SPOKEN if isinstance(ln.get(k), str) and ln[k].strip()), None)
    told = next((ln[k] for k in TOLD if isinstance(ln.get(k), str) and len(ln[k].split()) > 3), None)
    if not said and not told:                                  # nothing a voice can read
        return None
    ln = dict(ln, text=said or told, who=(ln.get("who") or ln.get("speaker") or ln.get("character") or "") if said else NARRATOR)
    if not str(ln["text"]).strip():
        return None
    who = _speaker(ln["who"], ids)
    raw = re.sub(r"[\s_]+", " ", re.sub(r"\d+$", "", str(ln["who"]))).strip()
    if who == NARRATOR and _GUESTS and raw and not re.search(r"narrat|voice|host|viewer|you\b", raw, re.I):
        # someone with no drawing or voice of their own (a daughter, a porter): the narrator says who is talking
        ln["text"] = f'{raw[:1].upper() + raw[1:]} says, "{str(ln["text"]).strip()}"'
        ln["pause"] = False
    your_call = bool(re.match(r"\s*your call\b", str(ln["text"]), re.I))
    if your_call:                                     # owner rule: the narrator hands the decision over, then it pauses
        who = NARRATOR
    out = {"who": who, "text": re.sub(r"\s+", " ", str(ln["text"])).strip(),
           "expr": _one(ln.get("expr"), puppet.EXPRS, "neutral"),
           "pose": _one(ln.get("pose"), puppet.POSES, "stand"), "style": "say"}
    m = ln.get("moment")
    if isinstance(m, dict):                           # {"type": "library", "name": ...} or {"type": "custom", "picture": ...}
        ln["picture"] = ln.get("picture") or m.get("picture") or m.get("description") or ""
        m = m.get("name") or m.get("id") or m.get("type")
    m = str(m or "").strip()
    if m in moments.NAMES:
        out["moment"] = m
    elif m == "custom" and str(ln.get("picture", "")).strip():
        out["moment"], out["picture"] = "custom", str(ln["picture"]).strip()
    if _one(ln.get("sfx"), SFX):
        out["sfx"] = ln["sfx"]
    if (ln.get("pause") is True or your_call) and who == NARRATOR:
        out["pause"] = True
    return out


def _answer_index(a) -> int | None:
    """An answer key as 0-3, whether the writer gave 1, "1", "B" or "B)"."""
    t = str(a).strip().upper().rstrip(").:")
    if t.isdigit() and 0 <= int(t) <= 3:
        return int(t)
    return "ABCD".index(t) if len(t) == 1 and t in "ABCD" else None


def _unwrap(out) -> dict:
    """Gemini sometimes wraps the case ({"case": {...}}) - find the object that holds the scenes."""
    if isinstance(out, dict) and "scenes" not in out:
        for v in out.values():
            if isinstance(v, dict) and "scenes" in v:
                return v
    return out if isinstance(out, dict) else {}


def _clean_case(out: dict, case: dict, patient: dict | None = None) -> dict:
    out = _unwrap(out)
    patient = patient or case.get("patient_char")
    _GUESTS[:] = [patient] if patient else []
    ids = {c["id"] for c in CAST} | ({patient["id"]} if patient else set())
    set_ids = {s["id"] for s in _all_sets()}
    scenes = []
    for sc in _as_scenes(out.get("scenes"), case):
        lines = [x for x in (_clean_line(l, ids) for l in _list(sc.get("lines") or sc.get("dialogue"))) if x]
        if not lines:
            continue
        chars = [c for c in dict.fromkeys(x for x in _list(sc.get("characters")) if isinstance(x, str)) if c in ids][:3]
        for ln in lines:                         # everyone who speaks is on screen
            if ln["who"] in ids and ln["who"] not in chars and len(chars) < 3:
                chars.append(ln["who"])
        scenes.append({"set": _one(sc.get("set"), set_ids, case["set"]), "clock": _str(sc.get("clock"), "10:00"),
                       "card": _str(sc.get("card"))[:40], "characters": chars, "lines": lines})
    qs = []
    for q in out.get("questions", []) if isinstance(out.get("questions"), list) else []:
        if not isinstance(q, dict) or not isinstance(q.get("options"), list) or len(q["options"]) != 4 \
                or not all(isinstance(o, (str, int, float)) and str(o).strip() for o in q["options"]):       # every option must be readable
            continue
        ans = sorted({_answer_index(a) for a in (q.get("answer") if isinstance(q.get("answer"), list) else [q.get("answer")])} - {None})
        if not ans or not _str(q.get("stem")) or not _str(q.get("rationale")):
            continue
        after = q.get("after_scene")
        after = int(after) if re.fullmatch(r"\d{1,2}", str(after).strip()) else len(qs)
        bridge = [str(x).strip() for x in _list(q.get("reflect"))[:2] if _str(x)]
        if _str(q.get("lead_in")):
            bridge.append(_str(q["lead_in"]))
        qs.append({"after_scene": min(after, max(0, len(scenes) - 1)), "_bridge": bridge,
                   "type": "sata" if len(ans) > 1 or q.get("type") == "sata" else "single", "stem": str(q["stem"]).strip(),
                   "options": [re.sub(r"^\s*[A-Da-d][\).:]\s*", "", str(o)).strip() for o in q["options"]],
                   "answer": ans, "rationale": str(q.get("rationale", "")).strip()})
    qs.sort(key=lambda q: q["after_scene"])
    for q in qs:
        # the reflection and the bridge are the last narrator lines of the decision's scene (hospital, not classroom)
        bridge = q.pop("_bridge", [])
        if not scenes:
            continue
        lines = scenes[q["after_scene"]]["lines"]
        said = {ln["text"] for ln in lines}
        for text in bridge:
            if text not in said:
                lines.append({"who": NARRATOR, "text": text, "reflect": True})
    return {"title": case.get("title", ""), "class": case.get("class"), "nurse": case.get("nurse"),
            "patient_char": patient, "scenes": scenes, "questions": qs[:3]}


def _review_prompt(pl: dict, shape: str) -> str:
    return f"""You are a strict nursing faculty reviewer (BSN educator, NCLEX item writer). Review this case from an
AI-made nursing study video on "{pl['topic']}" for CLINICAL ACCURACY and SAFETY before it is published.
Check every line, exam explanation, question, answer key and rationale for:
 - wrong facts, outdated practice, wrong normal ranges, wrong drug class/action/side effect
 - any dose that is not a standard textbook dose (remove or replace with the action, e.g. "hold and call the provider")
 - wrong priority (ABCs, safety, Maslow), wrong first action, wrong delegation/scope
 - a coworker's wrong answer that is NOT clearly corrected
 - vital signs or labs in the story that do not fit the treatment given (e.g. fluids, electrolytes, drug choice)
 - answer keys that are wrong, ambiguous (two best answers) or don't match the rationale
 - anything that sounds like personal medical advice to viewers, or graphic content
 - lines a listener could not follow (too hard), keeping the correct medical term with a plain explanation
{shape}
If something cannot be made accurate, delete it from the case."""


def _verdict(out: dict, written: dict) -> tuple[bool, dict, list]:
    """What the reviewer said about one case: (ok, the corrected case, issues)."""
    fixed = out.get("case") if isinstance(out.get("case"), dict) and out["case"] else None
    issues = [x for x in _list(out.get("issues")) if _str(x)]
    if fixed:
        fixed = _clean_case(fixed, {"set": written["scenes"][0]["set"] if written["scenes"] else "patient_room",
                                    "title": written["title"], "class": written["class"], "nurse": written.get("nurse"),
                                    "patient_char": written.get("patient_char")})
        if not fixed["scenes"]:
            fixed = None
    return out.get("ok") is True or str(out.get("ok")).lower() == "true", fixed or written, issues


def review_case(pl: dict, written: dict, model: str) -> tuple[bool, dict, list]:
    """OWNER RULE - extra accuracy layer: a separate clinical review of the case while the lesson is being written.
    Returns (ok, case, issues). The reviewer fixes what it can; anything unsafe or uncertain is removed.
    This first check uses the lite model. The finished lesson then goes to the best model in review_again()."""
    return _verdict(_ask(_review_prompt(pl, f"""CASE: {_j(written)}
Return JSON: {{"ok": true|false (true only if the case is accurate as returned), "issues": ["each problem you found"],
 "case": {{the full corrected case in exactly the same shape: "scenes", "questions" (keep each question's "after_scene")}} }}"""),
                         model, 0.2, "case"), written)


def review_all(pl: dict, cases: list[dict], model: str) -> list[tuple[bool, dict, list] | None]:
    """The best model reads every case of the lesson in ONE request: its free limit is only a few requests a day, and one
    per case left most library videos waiting. A case it says nothing about comes back as None and keeps waiting."""
    out = _ask(_review_prompt(pl, f"""There are {len(cases)} cases. Check each one completely, as strictly as if it were the only one.
CASES: {_j(cases)}
Return JSON: {{"reviews": [exactly one per case, in the same order: {{"n": the case's place in the list (the first is 1),
 "ok": true|false (true only if the case is accurate as returned), "issues": ["each problem you found"],
 "case": null when nothing had to change, otherwise {{the full corrected case in exactly the same shape: "scenes",
 "questions" (keep each question's "after_scene")}} }}]}}"""), model, 0.2, "reviews", strong=True)
    said = {str(r.get("n")): r for r in _list(out.get("reviews")) if isinstance(r, dict)}
    found = []
    for i, case in enumerate(cases, 1):
        one = said.get(str(i))
        if one is None or "ok" not in one:
            found.append(None)
            continue
        ok, fixed, issues = _verdict(one, case)
        if issues and not isinstance(one.get("case"), dict):   # it names a problem but did not send the corrected case
            ok = False
        found.append((ok, fixed, issues))
    return found


def write_recap(pl: dict, model: str, website: bool = False) -> list[dict]:
    if website:                                   # library video: "Marsha's key points" to rewatch before the exam
        prompt = f"""Write "Marsha's key points" closing a library video on {pl['topic']} (about 170-220 words,
7-9 lines, who="{MARSHA}").
{RULES}
She says these are the key points to remember for the exam, then gives 4-6 short numbered points ("Key point one: ...")
covering how to think like a nurse about {pl['topic']}: {_j(pl.get('recap_points', []))}
End warmly: download today's practice set, log your score in the tracker, and see them tomorrow. No medical advice.
{LINE_SHAPE}
Return JSON: {{"lines": [...]}}"""
        out = _ask(prompt, model, 0.7, "lines")
        return [ln for ln in _list(out.get("lines")) if isinstance(ln, dict) and str(ln.get("text", "")).strip()]
    prompt = f"""Write Nurse Marsha's closing for "{pl['title']}" (about 120-160 words, 5-7 lines, who="{MARSHA}").
{RULES}
She sums up how to THINK LIKE A NURSE about {pl['topic']}: {_j(pl.get('recap_points', []))}
{('Then tease what happens next on the unit: ' + pl['teaser']) if pl.get('teaser') else ''}
End warmly: they've got this, and to subscribe so the next topic clicks too. No medical advice to viewers.
{LINE_SHAPE}
Return JSON: {{"lines": [...]}}"""
    out = _ask(prompt, model, 0.8, "lines")
    return [ln for ln in _list(out.get("lines")) if isinstance(ln, dict) and str(ln.get("text", "")).strip()]


def youtube_meta(pl: dict, model: str) -> dict:
    prompt = f"""YouTube packaging for the nursing study video "{pl['title']}" (topic {pl['topic']}, classes
{[CLASSES[c][0] for c in pl['classes']]}). Audience: nursing students and NCLEX takers.
Return JSON: {{"title": "max 90 chars, searchable (what students type) + curiosity; may include 'NCLEX' as a description",
 "description": "3 short paragraphs in plain words: what they'll learn, the cases, how it's tested",
 "tags": ["12-18 tags students search"], "hashtags": ["#NCLEX", "#NursingSchool", "one topic hashtag"],
 "thumb_text": "2-4 punchy words for the thumbnail (e.g. 'HOLD OR GIVE?')", "short_hook": "a 5-8 word Short title"}}"""
    out = _ask(prompt, model, 0.8)
    for k in ("description", "thumb_text", "short_hook"):
        out[k] = str(out[k]).strip() if isinstance(out.get(k), str) else ""
    out["hashtags"] = ["#" + re.sub(r"\W", "", h) for h in _list(out.get("hashtags")) if _str(h) and re.sub(r"\W", "", h)]
    out["tags"] = [t for t in _list(out.get("tags")) if isinstance(t, str) and not re.search(r"\b20\d\d\b", str(t))]      # no old years in tags
    out["title"] = _str(out.get("title"), pl["title"])[:95]
    return out


def write_lesson(n: int, minutes: float, model: str, done_topics: list[str], bible: dict | None = None,
                 story: list | None = None, website: bool = False) -> dict:
    """The whole episode script. Raises if fewer than 2 cases survive the clinical review.
    New locations a case needs are added to bible["sets"] so later lessons (and the renderer) have them.
    website=True: a library video (one topic, the first 2 cases that clear review, Marsha's key points)."""
    KNOWN_SETS[:] = list((bible or {}).get("sets") or FIXED_SETS)
    focus = curriculum.library_topic(done_topics) if website else curriculum.next_topic(done_topics)
    print(f"[lesson] program topic: {focus[1]} ({CLASSES[focus[0]][0]}) - {curriculum.coverage(done_topics)}")
    PATIENTS.clear()
    PATIENTS.update((bible or {}).get("patients") or {})
    following = "" if website else curriculum.next_topic(done_topics + [focus[1]])[1]     # the teaser promises what really comes
    pl = plan(model, minutes, done_topics, focus, None if website else story, website, following)
    if bible is not None:
        bible["sets"] = list(KNOWN_SETS)
    voices_used: set = set()
    print(f"[lesson] Ep{n}: \"{pl['title']}\" ({pl['topic']}; {', '.join(pl['classes'])}), {len(pl['cases'])} cases planned")
    _GUESTS[:] = []
    intro = [x for x in (_clean_line(l, {MARSHA}) for l in write_intro(pl, model)) if x]
    for ln in intro:
        ln["who"] = MARSHA if ln["who"] != NARRATOR else NARRATOR
    if not intro:
        raise RuntimeError("the opening came back empty - writing a new episode")
    cases, review_log, dropped = [], [], []
    for k, case in enumerate(pl["cases"]):
        if website and len(cases) == 2:                       # 2 cases fit the ~12-minute members' video
            break
        written = write_case(pl, case, k, model, voices_used)
        n_q, n_w = _size(written)
        if n_q < MIN_CASE_QUESTIONS or n_w < MIN_CASE_WORDS:   # empty or too thin: one more try, the fuller one is kept
            print(f"[lesson] case {k + 1} is thin ({n_q} questions, {n_w} words) - writing it once more")
            again = write_case(pl, case, k, model, voices_used)
            if again["scenes"] and (min(_size(again)[0], 2), _size(again)[1]) > (min(n_q, 2), n_w):
                written = again
        if not written["scenes"]:
            continue
        voices_used.add(written["patient_char"]["voice"])
        if not any(_has_sata(c) for c in cases):
            add_sata(written, model)
        ok, fixed, issues = review_case(pl, written, model)
        if not ok:                                            # second review of the corrected case
            ok, fixed, issues2 = review_case(pl, fixed, model)
            issues += issues2
        review_log.append({"case": written["title"], "cleared": ok, "issues": issues, "light": gemini.last_was_lite()})
        if ok and fixed["questions"]:
            cases.append(fixed)
        else:
            print(f"[lesson] case '{written['title']}' dropped by the clinical review: {issues[:3]}")
            dropped.append((k, case, issues))
    for k, case, issues in dropped:                           # too few cases left: a dropped one is written again with the
        if len(cases) >= 2:                                   # reviewer's notes, so the good work is never thrown away
            break
        print(f"[lesson] writing '{case['title']}' again with the reviewer's notes")
        written = write_case(pl, dict(case, reviewer_said_to_fix=issues[:8]), k, model, voices_used)
        if not written["scenes"] or not written["questions"]:
            continue
        ok, fixed, more = review_case(pl, written, model)
        if ok and fixed["questions"]:
            cases.append(fixed)
            next(r for r in review_log if r["case"] == written["title"]).update(cleared=True, issues=issues + more, light=gemini.last_was_lite())
    if len(cases) < 2:
        raise RuntimeError("fewer than 2 cases passed the clinical review - writing a new episode")
    if not any(_has_sata(c) for c in cases):                  # the review removed it: one more try, reviewed like the rest
        extra = json.loads(json.dumps(cases[-1]))
        add_sata(extra, model)
        if _has_sata(extra):
            ok, fixed, _ = review_case(pl, extra, model)
            if ok and _has_sata(fixed) and len(fixed["questions"]) >= len(extra["questions"]):
                cases[-1] = fixed
                next(r for r in review_log if r["case"] == fixed["title"])["light"] = gemini.last_was_lite()
    _GUESTS[:] = []                                           # the closing is Marsha's alone
    recap = [x for x in (_clean_line(l, {MARSHA}) for l in write_recap(pl, model, website)) if x]
    if not recap:
        recap = [{"who": MARSHA, "text": t, "expr": "happy", "pose": "stand", "style": "say"} for t in
                 [*pl["recap_points"][:4], pl["teaser"], "You've got this. Subscribe, and I will see you in the next lesson."] if t]
    meta = youtube_meta(pl, model)
    script = {"n": n, "title": pl["title"], "topic": pl["topic"], "classes": pl["classes"],
              "think_like_a_nurse": pl.get("think_like_a_nurse", ""), "intro": intro, "cases": cases, "recap": recap,
              "youtube": meta, "review": review_log, "curriculum_topic": pl["curriculum_topic"], "format": FORMAT,
              "client_need": pl.get("client_need", ""), "story_note": str(pl.get("story_note") or "")[:300],
              "teaser": str(pl.get("teaser") or "")[:200],
              "guests": [c["patient_char"] for c in cases if c.get("patient_char")], "website": website,
              "course": focus[0]}
    if bible is not None:
        bible["patients"] = dict(PATIENTS)
    script["scenes"] = [sc for c in cases for sc in c["scenes"]]   # flat list (thumbnail, history, pictures)
    words = sum(len(l["text"].split()) for l in intro + recap) + sum(
        len(l["text"].split()) for c in cases for sc in c["scenes"] for l in sc["lines"]) + sum(
        sum(len((q["stem"] + " " + " ".join(q["options"]) + " " + q["rationale"]).split())
                                                    for q in c["questions"]) for c in cases)
    script["words"] = words
    print(f"[lesson] {len(cases)} cases cleared the clinical review; {words} words (~{words / WPM:.1f} min + countdowns)")
    return script


def light_reviews(script: dict) -> list[str]:
    """Cases whose clinical review came from the lite model (the best one had no free quota left)."""
    return [r["case"] for r in script.get("review", []) if r.get("light") and r.get("cleared")]


def review_again(script: dict, model: str) -> None:
    """A saved draft whose reviews were light: those cases are reviewed again, now with the best model if it has room."""
    names = light_reviews(script)
    todo = [c for c in script["cases"] if c["title"] in names]
    log = {c["title"]: next(r for r in script["review"] if r["case"] == c["title"] and r.get("light")) for c in todo}
    now, done = {c["title"]: c for c in todo}, {}
    for _ in range(2):                                         # a case it refuses is corrected and checked one more time
        waiting = [now[t] for t in now if t not in done or not done[t]]
        if not waiting:
            break
        answers = review_all(script, waiting, model)
        if gemini.last_was_lite():                             # no room left: whatever is not cleared keeps waiting
            break
        for case, said in zip(waiting, answers):
            if said is None:
                continue
            ok, fixed, issues = said
            now[case["title"]] = fixed
            done[case["title"]] = ok and bool(fixed["questions"])
            log[case["title"]]["issues"] = log[case["title"]]["issues"] + issues
    kept = []
    for c in script["cases"]:
        t = c["title"]
        if t in done:
            log[t].update(cleared=done[t], light=False)
            print(f"[lesson] '{t}' reviewed again with the best model: {'cleared' if done[t] else 'dropped'}")
            if not done[t]:
                continue
            c = now[t]
        kept.append(c)
    if len(kept) < 2:
        raise RuntimeError("fewer than 2 cases passed the stronger clinical review - writing a new episode")
    script["cases"] = kept
    script["scenes"] = [sc for c in kept for sc in c["scenes"]]
