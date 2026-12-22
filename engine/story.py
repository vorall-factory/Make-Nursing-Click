"""The writers' room: show bible, season plan, episode scripts, continuity.

Everything the show knows lives in one JSON "bible" kept in Drive:
  show, hospital, characters (look + voice + why they exist), sets (look + why),
  threads (open storylines with planted/payoff episodes), season plan, episode log.

Per episode:
  1. outline  - recap beats, tonight's intro, 7-10 scenes with goals, lesson, cliffhanger
  2. check    - code + Gemini continuity review of the outline (fixes it if needed)
  3. scenes   - dialogue written in batches so a 15-minute episode is long enough
  4. validate - every speaker/set exists, nothing random, length on target
  5. after it is uploaded: the bible is updated (summary, threads, relationships)
"""
from __future__ import annotations

import json
import re

from . import moments, puppet, sets
from .gemini import ask

WPM = 150                       # Kokoro speaks ~150 words a minute
NARRATOR = "narrator"

RULES = """SHOW RULES (from the owner, always follow):
- "Nurse Marie Pierre" is FICTIONAL entertainment: an animated hospital drama. Never medical advice,
  never real hospitals or real people. The hospital is fictional.
- Marie LIVES AND WORKS IN THE UNITED STATES (the hospital, her apartment, her daily life are all in a US city).
  Haiti is where she was born and raised: it lives in her backstory (told by the NARRATOR), family calls,
  visits from family, food, language and culture. NEVER set a scene in Haiti and never show a Haiti location:
  every scene takes place in the US (Brooklyn). Backstory is narrated over a US scene, e.g. Marie in her
  apartment looking at family photos, or on her commute.
- Lead: Nurse Marie Pierre, a fictional Haitian-born nurse: curvy, fitted navy scrubs, braids with gold
  cuffs, gold hoops, stethoscope, clipboard. Smart, warm, funny, proud of where she comes from, does
  not let people walk over her - but she has flaws and makes mistakes.
- WORK DRAMA is the core: short staffing, double shifts, write-ups, gossip, cliques, favoritism, new
  managers, promotions, burnout, blame for mistakes, difficult patient families, hospital politics.
  Dating/romance is ONE thread, never the whole show. Each episode: an A-plot (usually work) and a
  B-plot (often personal: romance, friendship, family, money), cutting between them, often colliding.
- It should feel like REAL-LIFE hospital drama, told like a true story by a narrator.
- Every episode teaches a bigger LESSON (boundaries, standing up for yourself, office gossip, owning
  mistakes, loyalty, not mixing work and love, self-worth, money, family...). The story shows it;
  at the end the narrator (or Marie) states it in 1-2 sentences ("Tonight's lesson...").
- Make it GRIPPING: a hook in the first 15 seconds after the recap, secrets the viewer knows before
  Marie does, characters whose goals clash (no pure villains, everyone has reasons), twists planted
  episodes ahead, humor between the drama, a cliffhanger every episode, a bigger one on Fridays.
- Romance stays PG-13: flirting, dates, a kiss told by the narrator. No sexual content, no graphic
  violence, no slurs. Medical details stay light and believable, never instructions.
- ANIMATION IS LIMITED: characters can stand, talk, react with expressions, use poses (point, cross
  arms, hands on hip, shrug, phone call, hands up, wave), enter and leave. Anything else (running,
  a code blue, a kiss, a slap, a fall, driving, a long shift, travel) is told by the NARRATOR over
  the scene with a sound effect and/or an on-screen card. Never stage what the puppets can't do.
- SHOW WHAT IS NARRATED (owner rule): when a line talks about something happening, the screen must
  show it. Give that line a "moment" (a full-screen picture drawn in code, with motion and sound):
  a patient in the room -> patient_bed; an IV -> iv_drip; a monitor/vitals -> heart_monitor; an alarm or
  a crash -> monitor_alarm; a code -> code_blue; a stretcher -> stretcher; rushing down the hall ->
  hallway; an ambulance -> ambulance; driving -> driving or car_inside; the subway -> subway; a call ->
  phone_call; a text -> phone_text; time passing -> clock; charting/paperwork -> charting; meds -> meds;
  a break -> coffee; sleeping -> sleeping; rain -> rain_street; the elevator -> elevator; family waiting
  -> waiting_room; a dinner date -> restaurant; a kiss or romance -> heart; outside the hospital ->
  hospital_outside. Every action the narrator describes gets the moment that shows it.
  NEVER LIMITED TO THIS LIST: when nothing in it fits (a birthday party, a police car, a wheelchair at
  discharge, a funeral, a graduation, a fight in the parking lot...), set "moment": "custom" and describe
  the picture in "picture" - the show draws a NEW picture for it in code and keeps it for later episodes.
- SENSE OF TIME (owner rule): every scene has a story clock ("clock": "HH:MM", 24-hour). The clock moves
  forward through the episode and matches what is said: a graveyard/night shift is between 23:00 and
  07:00 (dark outside, night lighting), a day shift 07:00-19:00, mornings are morning, evenings are
  evening. Never call it the middle of the night in a daytime scene or the reverse. Cards like
  "2 HOURS LATER" move the clock by that much.
- NARRATOR is used when needed: the recap, introducing tonight's episode, transitions, actions,
  inner context, and the lesson. Characters speak their own lines.
- NOTHING RANDOM: every new character, location or storyline must serve the current episode or the
  season plan, and must be recorded with WHY it exists. No characters that appear from nowhere,
  no dropped threads. Prefer existing characters and sets.
- Keep continuity perfect with the bible (names, relationships, secrets, who knows what).
"""

# OWNER RULE (all channels): easy to understand - same quality, simpler words (engine/plain.py).
from . import plain  # noqa: E402
RULES += "\n" + plain.RULE + "\n- This applies to the narrator AND to every character's dialogue (a doctor can use a medical word, but someone explains it right away in plain words)."


def make_plain(script: dict, model: str) -> None:
    """Rewrite only the lines that read too hard, before the voices are recorded. Never raises."""
    items = [ln for sc in script.get("scenes", []) if isinstance(sc, dict)
             for ln in sc.get("lines", []) if isinstance(ln, dict) and ln.get("text")]
    items += [ln for k in ("recap", "intro") for ln in (script.get(k) or []) if isinstance(ln, dict) and ln.get("text")]
    plain.simplify(items, lambda p, m, temperature=0.4: _ask(p, m, temperature), model, "Make Nursing Click",
                   text_key="text", caption_key=None, label="episode")


PUPPET_OPTIONS = f"""CHARACTER LOOK (pick from these only):
build: {puppet.BUILDS}  hair: {puppet.HAIRS}  outfit: {puppet.OUTFITS}
extras: {puppet.EXTRAS}
skin: a hex color (diverse, realistic tones); hair_color, top, bottom, shoes, lips(optional), eyes(optional): hex colors.
Nurses wear scrubs in a color that is THEIR signature; doctors wear 'coat'; managers 'suit'; others casual/dress/hoodie."""

SET_OPTIONS = f"""LOCATION LOOK (pick from these only):
kind: hospital | room | street | car | park   (all locations are in the US - never Haiti)
for hospital/room: wall, trim (hex), floor: tile|wood|carpet|concrete|marble, light: fluorescent|warm|dim|neon|candle,
  window view: city|trees|sea, back: up to 4 of {sets.BACK_PROPS},
  left/right: up to 1 each of {sets.SIDE_PROPS}, front: one of {sets.FRONT_PROPS},
  sign: short text on double doors (hospital), door_label.
for street/park/car: just kind.
time: day | evening | night (choose per scene, not per set)."""

FEMALE_VOICES = ["af_heart", "af_bella", "af_nicole", "af_sarah", "af_jessica", "af_kore", "af_nova", "af_river",
                 "af_aoede", "af_alloy", "af_sky", "bf_emma", "bf_isabella", "bf_alice", "bf_lily"]
MALE_VOICES = ["am_michael", "am_adam", "am_eric", "am_liam", "am_onyx", "am_fenrir", "am_puck", "am_echo",
               "bm_daniel", "bm_lewis", "bm_fable"]
NARRATOR_VOICE = "bm_george"
MARIE_VOICE = "af_heart"
COLORS = ["#b3202b", "#2b6cb0", "#c2588f", "#2f7d4b", "#d9822b", "#7d5ba6", "#1f8a8a", "#8a5a36", "#c0392b", "#4a6fa5"]


# ------------------------------------------------------------------ helpers
def _j(x) -> str:
    return json.dumps(x, ensure_ascii=False, indent=1)


def _as_dict(out, key: str | None = None) -> dict:
    """Gemini sometimes answers with a bare JSON list instead of the object we asked for
    (more often on its 'lite' fallback model). Turn that into the expected shape instead of crashing."""
    if isinstance(out, dict):
        return out
    if isinstance(out, list):
        if len(out) == 1 and isinstance(out[0], dict) and (key is None or key in out[0]):
            return out[0]
        return {key or "items": out}
    return {}


def _ask(prompt: str, model: str, temperature: float = 1.0, key: str | None = None) -> dict:
    out = _as_dict(ask(prompt, model, temperature), key)
    if not out:
        raise RuntimeError("Gemini did not answer (writers' room)")
    return out


def assign_voice(bible: dict, ch: dict) -> None:
    """Every character gets a voice nobody else has (narrator included)."""
    used = {c.get("voice") for c in bible.get("characters", []) if c is not ch} | {NARRATOR_VOICE}
    g = str(ch.get("gender", "")).lower()
    female = g.startswith("f") or g.startswith("w") if g else puppet.BODY.get(ch.get("spec", {}).get("build", "slim"), {}).get("female", True)
    pool = FEMALE_VOICES if female else MALE_VOICES
    if ch.get("voice") and ch["voice"] not in used:
        return
    for v in pool:
        if v not in used:
            ch["voice"], ch["speed"] = v, 1.0
            return
    # pool used up: blend two voices of the same accent into a new one
    for i, a in enumerate(pool):
        for b in pool[i + 1:]:
            if a[0] == b[0] and f"{a},{b}" not in used:
                ch["voice"], ch["speed"] = f"{a},{b}", 0.96 + 0.02 * (len(used) % 4)
                return


def _fix_character(bible: dict, ch: dict) -> dict:
    ch["name"] = str(ch.get("name") or ch.get("id") or "Nurse").strip()
    ch["id"] = re.sub(r"[^a-z0-9_]", "", ch.get("id") or ch["name"].lower().replace(" ", "_"))[:30]
    sp = ch.setdefault("spec", {})
    sp["name"] = ch["name"]
    sp["build"] = sp.get("build") if sp.get("build") in puppet.BUILDS else "slim"
    sp["hair"] = sp.get("hair") if sp.get("hair") in puppet.HAIRS else "bun"
    sp["outfit"] = sp.get("outfit") if sp.get("outfit") in puppet.OUTFITS else "scrubs"
    sp["extras"] = [e for e in sp.get("extras", []) if e in puppet.EXTRAS]
    for k, d in (("skin", "#a0674a"), ("hair_color", "#1c120f"), ("top", "#3d6fa8"), ("bottom", "#2b3a55"), ("shoes", "#333a44")):
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(sp.get(k, ""))):
            sp[k] = d
    if not ch.get("color"):
        ch["color"] = COLORS[len(bible.get("characters", [])) % len(COLORS)]
    assign_voice(bible, ch)
    return ch


def is_haiti(st: dict) -> bool:
    sp = st.get("spec") or {}
    text = " ".join(str(x) for x in (st.get("id"), st.get("name"), st.get("ambience"), sp.get("kind"), sp.get("place_sign"))).lower()
    return "haiti" in text or "jacmel" in text or sp.get("kind") in ("haiti_street", "beach")


def remove_haiti(bible: dict, script: dict | None = None) -> None:
    """Marie lives in the US: drop any Haiti location and move its scenes to a US one."""
    keep = [s for s in bible.get("sets", []) if not is_haiti(s)]
    if not keep:
        return
    dropped = {s["id"] for s in bible["sets"]} - {s["id"] for s in keep}
    bible["sets"] = keep
    home = next((s["id"] for s in keep if "apart" in s["id"] or "home" in s["id"]), keep[0]["id"])
    for sc in (script or {}).get("scenes", []):
        if sc.get("set") in dropped or sc.get("set") not in {s["id"] for s in keep}:
            sc["set"] = home
    if dropped:
        print(f"[story] removed Haiti locations: {sorted(dropped)}")


def _fix_set(st: dict) -> dict:
    st["name"] = str(st.get("name") or st.get("id") or "Hospital hallway").strip()
    st.setdefault("ambience", "hospital")
    if st["ambience"] not in ("hospital", "office", "apartment", "restaurant", "bar", "street", "park", "car", "quiet"):
        st["ambience"] = "hospital"
    st["id"] = re.sub(r"[^a-z0-9_]", "", st.get("id") or st["name"].lower().replace(" ", "_"))[:30]
    sp = st.setdefault("spec", {})
    sp["id"] = st["id"]
    sp.pop("place_sign", None)
    if sp.get("kind") not in ("hospital", "room", "street", "car", "park"):
        sp["kind"] = "room"
    sp["back"] = [p for p in sp.get("back", []) if p in sets.BACK_PROPS][:4]
    for side in ("left", "right"):
        sp[side] = [p for p in sp.get(side, []) if p in sets.SIDE_PROPS][:1]
    if sp.get("front") not in sets.FRONT_PROPS:
        sp["front"] = "none"
    return st


MARIE_CHARACTER = {
    "id": "marie", "name": "Marie Pierre", "role": "Registered nurse, lead character",
    "spec": dict(puppet.MARIE), "voice": MARIE_VOICE, "speed": 1.0, "color": "#b3202b",
}


# ------------------------------------------------------------------ bible
def create_bible(model: str, show: dict | None = None) -> dict:
    show = show or {}
    fixed = (f"FIXED FACTS (use exactly): the hospital is {show.get('hospital')} in {show.get('city')}; "
             f"Marie works on {show.get('unit')}."
             + (f" Marie is from {show['marie_hometown']}, Haiti." if show.get("marie_hometown") else "")) if show else ""
    out = _ask(f"""You are the showrunner of an animated YouTube drama series.
{RULES}
{fixed}
{PUPPET_OPTIONS}
{SET_OPTIONS}

Create the SHOW BIBLE for "Nurse Marie Pierre". Return JSON:
{{
 "hospital": {{"name": "fictional hospital name", "city": "a US city", "unit": "Marie's unit (e.g. 4 West Med-Surg)", "vibe": "1 sentence"}},
 "marie": {{"hometown": "a real town in Haiti", "backstory": "4-6 sentences: childhood in Haiti, family, why she became a nurse, how she came to the US and to this hospital",
            "personality": "...", "flaws": "...", "wants": "...", "catchphrases": ["2-3 short lines, can include a Kreyòl word"]}},
 "characters": [ 6 to 8 main cast members besides Marie: coworkers (charge nurse, rival nurse, best friend at work, a doctor or two,
                 a manager) and 1-2 from her personal life. Each:
   {{"id": "snake_case", "name": "...", "gender": "female|male", "age": number, "role": "...", "personality": "...", "wants": "...", "secret": "...",
     "relationship_to_marie": "...", "why": "what storylines this character drives",
     "spec": {{"build": ..., "skin": "#hex", "hair": ..., "hair_color": "#hex", "outfit": ..., "top": "#hex", "bottom": "#hex",
              "shoes": "#hex", "extras": [...]}} }} ],
 "sets": [ 8-10 locations the show will use: the nurses' station, break room, a patient room, the manager's office, the parking lot,
           Marie's apartment (with family photos), a restaurant or lounge, a Brooklyn street - all in the US, none in Haiti. Each:
   {{"id": "snake_case", "name": "...", "why": "...", "ambience": "hospital|office|apartment|restaurant|bar|street|park|car",
     "spec": {{...LOCATION LOOK...}} }} ],
 "threads": [ 5-7 long-running storylines to start the series, each {{"id": "...", "desc": "...", "status": "open", "payoff_hint": "..."}} ],
 "tone": "2 sentences on the show's voice"
}}""", model)
    if show:
        out["hospital"].update({"name": show.get("hospital"), "city": show.get("city"), "unit": show.get("unit")})
    out.setdefault("hospital", {})
    out.setdefault("marie", {})
    bible = {"hospital": out["hospital"], "marie": out["marie"], "tone": out.get("tone", ""),
             "characters": [dict(MARIE_CHARACTER, personality=out["marie"].get("personality", ""),
                                 why="the lead", wants=out["marie"].get("wants", ""))],
             "sets": [], "threads": out.get("threads", []), "episodes": [], "season": None,
             "narrator_voice": NARRATOR_VOICE}
    for ch in out.get("characters", [])[:9]:
        if not isinstance(ch, dict) or ch.get("id") == "marie" or not (ch.get("name") or ch.get("id")):
            continue
        bible["characters"].append(_fix_character(bible, dict(ch, introduced=1)))
    for st in out.get("sets", [])[:12]:
        if not isinstance(st, dict) or not isinstance(st.get("spec"), dict) or is_haiti(st):
            continue
        bible["sets"].append(_fix_set(dict(st, introduced=1)))
    return bible


def _cast_text(bible: dict) -> str:
    rows = []
    for c in bible["characters"]:
        rows.append({k: c.get(k) for k in ("id", "name", "role", "personality", "wants", "secret", "relationship_to_marie", "status")
                     if c.get(k)})
    return _j(rows)


def _story_so_far(bible: dict, last: int = 12) -> str:
    eps = bible.get("episodes", [])
    older = " ".join(f"Ep{e['n']}: {e.get('logline', '')}" for e in eps[:-last])
    recent = "\n".join(f"Ep{e['n']} \"{e['title']}\": {e.get('summary', '')}\n  ended on: {e.get('cliffhanger', '')}"
                       for e in eps[-last:])
    return (("Earlier: " + older + "\n") if older else "") + (recent or "(no episodes yet - this is the pilot)")


# ------------------------------------------------------------------ season plan
def plan_season(bible: dict, model: str, n_eps: int = 20) -> dict:
    start = len(bible.get("episodes", [])) + 1
    out = _ask(f"""You are the showrunner of "Nurse Marie Pierre".
{RULES}
SHOW BIBLE (hospital, Marie, tone): {_j({k: bible[k] for k in ('hospital', 'marie', 'tone')})}
CAST: {_cast_text(bible)}
OPEN THREADS: {_j(bible.get('threads', []))}
STORY SO FAR: {_story_so_far(bible)}

Plan the next {n_eps} episodes (episodes {start}-{start + n_eps - 1}; one a day, every day; Sunday episodes end the week with a bigger cliffhanger).
{"Episode 1 is the PILOT: the narrator introduces Marie (her hometown in Haiti, her backstory, why nursing, how she got to this hospital), introduces the main cast, tells viewers what to expect from the show (work drama, hospital politics, rivalries, friendships, romance, life lessons), then launches the first storyline and ends on a hook." if start == 1 else ""}
Build 2-3 big arcs across the block with twists planted early and paid off later. Every episode: A-plot (work) + B-plot (personal), a lesson.
Return JSON: {{"arc": "3-4 sentences", "episodes": [{{"n": number, "title": "short catchy title", "a_plot": "...", "b_plot": "...",
 "lesson": "...", "plants": "clues/secrets set up for later", "cliffhanger": "...", "new_characters": "only if truly needed, with why",
 "new_sets": "only if truly needed, with why"}}]}}""", model, key="episodes")
    eps = [e for e in out.get("episodes", []) if isinstance(e, dict)]
    for i, e in enumerate(eps):
        e["n"] = start + i
    return {"arc": out.get("arc", ""), "episodes": eps}


# ------------------------------------------------------------------ episode
def _plan_for(bible: dict, n: int) -> dict | None:
    season = bible.get("season") or {}
    return next((e for e in season.get("episodes", []) if e.get("n") == n), None)


def outline_episode(bible: dict, n: int, minutes: float, model: str, weekday: str) -> dict:
    plan = _plan_for(bible, n) or {}
    words = int(minutes * WPM * 1.2)      # writers come in ~20% short; aim high so episodes land near target
    pilot = n == 1
    out = _ask(f"""You are the head writer of "Nurse Marie Pierre". Outline episode {n} ({weekday}).
{RULES}
{PUPPET_OPTIONS}
{SET_OPTIONS}
SHOW BIBLE: {_j({k: bible[k] for k in ('hospital', 'marie', 'tone')})}
CAST (use these ids): {_cast_text(bible)}
SETS (use these ids): {_j([{k: s.get(k) for k in ('id', 'name')} for s in bible['sets']])}
OPEN THREADS: {_j([t for t in bible.get('threads', []) if t.get('status') != 'closed'])}
STORY SO FAR: {_story_so_far(bible)}
SEASON PLAN FOR THIS EPISODE: {_j(plan) if plan else "(none - continue the story naturally)"}

The episode runs about {minutes:.0f} minutes = about {words} spoken words in total.
Structure:
{"1. NO recap (pilot). Start with the narrator's overview of the show: who Marie is, where she is from in Haiti and her backstory (told by the narrator over a US scene such as her Brooklyn apartment - never a Haiti location), the hospital, the main cast one by one, and what viewers should expect. Then the story begins." if pilot else "1. RECAP: 'Previously on Nurse Marie Pierre...' 3-5 narrator lines summarizing the last episode's key moments and its cliffhanger."}
2. INTRO: the narrator introduces tonight's episode in 1-2 lines (title + what's at stake).
3. A cold-open HOOK scene picking up exactly where the last episode ended.
4. 10-13 scenes total, cutting between the A-plot (work) and B-plot (personal), each in one set with 2-3 characters.
5. LESSON: narrator (or Marie) states tonight's lesson.
6. CLIFFHANGER{" (Sunday, end of the week: make it big)" if weekday == "Sun" else ""}, then 'Next time on Nurse Marie Pierre...' tease.

Return JSON:
{{"title": "...", "logline": "1 sentence", "lesson": "...", "cliffhanger": "...", "next_time": "1 teasing sentence",
 "recap": [{{"text": "narrator line", "show": {{"set": "set id", "characters": ["ids"]}}, "moment": "optional, one of {moments.NAMES}"}}],
 "intro": [{{"text": "narrator line", "show": {{"set": "set id", "characters": ["ids"]}}, "moment": "optional, one of {moments.NAMES}"}}],
 "new_characters": [ only if this episode truly needs someone new: full character objects like the cast (id, name, gender, age, role, personality,
                     wants, secret, relationship_to_marie, why, spec) ],
 "new_sets": [ only if truly needed: {{"id","name","why","ambience","spec"}} ],
 "scenes": [{{"set": "set id", "clock": "HH:MM story time, 24-hour (must match the shift and what is said)", "time": "day|evening|night", "card": "optional on-screen card like '2 HOURS LATER' or ''",
             "characters": ["ids on screen, 1-3"], "plot": "A|B|both", "goal": "what happens and what changes",
             "words": approx spoken words for this scene}}],
 "thumbnail": {{"text": "2-4 punchy words", "character": "id", "expr": one of {puppet.EXPRS}, "other": "optional second id"}},
 "youtube": {{"title": "max 70 chars, includes 'Ep. {n}', curiosity-driven, no clickbait lies",
             "description": "3 short paragraphs teasing the episode (no spoilers of the cliffhanger)",
             "tags": ["35-45 search tags that people who would enjoy THIS video actually type on YouTube: strictly about this video's topic, no random, generic or unrelated words, no other creators' names (the show, hospital drama, nurse story, this episode's situations)"], "hashtags": ["#NurseMariePierre", "...2 more"]}}
}}
Scene words must add up to about {words - 150}.""", model, key="scenes")
    return out


def review_outline(bible: dict, outline: dict, model: str) -> dict:
    """Continuity editor: fixes anything random, inconsistent or unstageable."""
    out = ask(f"""You are the continuity editor of "Nurse Marie Pierre".
{RULES}
CAST: {_cast_text(bible)}
SETS: {_j([s['id'] for s in bible['sets']])}
STORY SO FAR: {_story_so_far(bible, 6)}
OUTLINE: {_j(outline)}

Check: continuity with the story so far, nothing random (every new character/set has a real story reason and is used),
the lesson is clear, work drama leads, hook and cliffhanger are strong, nothing the puppets can't do is staged
(it must be narrated instead), PG-13. Return the corrected outline as JSON with exactly the same structure
(return it unchanged if it is already good).""", model, 0.4)
    if isinstance(out, dict) and isinstance(out.get("scenes"), list) and out["scenes"]:
        return {**outline, **{k: v for k, v in out.items() if v}}     # keep anything the editor dropped
    return outline


def write_scenes(bible: dict, outline: dict, idx: list[int], model: str, prev_tail: str) -> list[dict]:
    scenes = [outline["scenes"][i] for i in idx]
    clock_note = "; ".join(f"scene {i + 1} at {outline['scenes'][i].get('clock', '?')}" for i in idx)
    prompt = f"""You write the dialogue for "Nurse Marie Pierre", episode "{outline['title']}".
{RULES}
CAST: {_cast_text(bible)}
EPISODE OUTLINE: {_j({k: outline[k] for k in ('title', 'logline', 'lesson', 'cliffhanger')})}
ALL SCENES (for context): {_j([{'n': i + 1, 'goal': s.get('goal'), 'set': s.get('set')} for i, s in enumerate(outline['scenes'])])}
THE STORY JUST BEFORE THESE SCENES: {prev_tail or '(start of the episode)'}

Write scenes {', '.join(str(i + 1) for i in idx)} in full (keep each scene's clock):
{_j(scenes)}

Each scene is a list of lines. For NARRATOR lines, add "show": {{"set": "set id", "characters": ["ids"]}} whenever the
narration talks about a place or person that is not already on screen, so the picture shows what is being said
(talking about the hospital -> a hospital set; introducing a character -> that character). A line:
 {{"who": "character id or 'narrator'", "text": "what is said (1-3 sentences)",
  "style": "say|shout|whisper|thought" (thought = inner voice shown as a thought bubble),
  "expr": one of {puppet.EXPRS}, "pose": one of {puppet.POSES},
  "moment": "for a line that describes something happening, what the screen shows (owner rule, see SHOW WHAT IS
             NARRATED): one of {moments.NAMES}, or "custom" when none fits (then fill "picture") - narrator lines mostly;
             leave empty for normal dialogue",
  "picture": "when moment is 'custom': what the new picture must show, in one sentence (who/what/where)",
  "caller": "for phone_call / phone_text moments: the name on the phone screen (optional)",
  "to": "character id they speak to (optional)", "sfx": "optional sound: door|phone_ring|text_ping|footsteps|heels|monitor_alarm|pager|overhead_page|slam|slap|gasp|dramatic_sting|crowd_gasp|car_horn|rain|kiss|glass_clink|cash_register|heartbeat"}}
Rules: real, sharp, funny-when-it-fits dialogue; each character sounds like THEMSELF; subtext and tension; the narrator only
explains what the animation can't show, sets the scene, or reveals inner context - and every action it describes gets
a "moment" so the viewer SEES it; times of day said in the lines must match the scene's clock ({clock_note});
hit each scene's word count;
the last scene in this batch must flow into the next one.
Return JSON: {{"scenes": [{{"n": scene number, "lines": [...]}}]}}"""
    if bible.get("_recent_moments"):                  # OWNER RULE: new pictures instead of the same ones again
        prompt += ("\nPICTURES USED IN THE LAST 2 EPISODES: " + ", ".join(bible["_recent_moments"]) +
                   " - for these, prefer \"custom\" with a NEW picture description (different place, angle or details), "
                   "unless the exact same thing is really happening again.")
    out = _as_dict(ask(prompt, model), "scenes")
    got = _scene_lines(out, idx)
    if not any(got.values()):                    # unusable answer: ask once more before giving up on these scenes
        print("[story] the writer's answer had no usable dialogue - asking again")
        got = _scene_lines(ask(prompt, model, 0.8), idx)
    return [got.get(i + 1, []) for i in idx]


def _scene_lines(out, idx: list[int]) -> dict:
    """{scene number: [lines]} from the writer's answer, whatever shape it came back in."""
    items = out.get("scenes", []) if isinstance(out, dict) else (out if isinstance(out, list) else [])
    if items and all(isinstance(x, dict) and "who" in x for x in items) and len(idx) == 1:
        return {idx[0] + 1: items}                # a bare list of lines for a single scene
    got = {}
    for k, s in enumerate(items):
        if isinstance(s, dict):
            got[s.get("n") if isinstance(s.get("n"), int) else idx[min(k, len(idx) - 1)] + 1] = s.get("lines", [])
        elif isinstance(s, list) and k < len(idx):   # a list of line-lists, in scene order
            got[idx[k] + 1] = s
    return got


def validate(bible: dict, ep: dict) -> list[str]:
    ids = {c["id"] for c in bible["characters"]}
    sids = {s["id"] for s in bible["sets"]}
    problems = []
    for k, sc in enumerate(ep["scenes"]):
        if sc.get("set") not in sids:
            problems.append(f"scene {k + 1}: unknown set {sc.get('set')}")
        for ln in sc.get("lines", []):
            if ln.get("who") not in ids | {NARRATOR}:
                problems.append(f"scene {k + 1}: unknown speaker {ln.get('who')}")
    return problems


# ---------------------------------------------------------------- OWNER RULE: sense of time
# Every scene gets a story clock (HH:MM). What the lines SAY wins: "3 a.m.", "midnight", "graveyard shift",
# "the next morning"... set or correct the clock, so a night-shift scene is never drawn in daylight.
# The clock moves forward from scene to scene; the set's wall clock, windows, sky and lighting follow it.
_SAID_NIGHT = r"graveyard|overnight|night shift|middle of the night|nightshift|after midnight|3 ?a\.?m|dead of night|night nurse"
_SAID_MORNING = r"next morning|this morning|in the morning|sunrise|dawn|breakfast|morning shift|day shift started|7 ?a\.?m"
_SAID_AFTERNOON = r"this afternoon|in the afternoon|midday"
_SAID_EVENING = r"this evening|in the evening|sunset|dinner date|after work"


def parse_clock(v) -> tuple[int, int] | None:
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)?", str(v or ""), re.I)
    if not m:
        return None
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower().replace(".", "")
    if ap == "pm" and h < 12:
        h += 12
    if ap == "am" and h == 12:
        h = 0
    return (h, mi) if 0 <= h < 24 and 0 <= mi < 60 else None


def time_of_day(h: int) -> str:
    return "night" if (h >= 21 or h < 6) else ("evening" if h >= 17 else "day")


def _said_time(text: str) -> tuple[int, int] | None:
    """A clock time the lines state outright: '3 a.m.', '7:15 pm', 'midnight', 'noon'."""
    m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)(?=\W|$)", text, re.I)
    if m:
        return parse_clock(m.group(0))
    if re.search(r"\bmidnight\b", text, re.I):
        return (0, 0)
    if re.search(r"\bnoon\b", text, re.I):
        return (12, 0)
    return None


def _fits(h: int, rx_kind: str) -> bool:
    return {"night": h >= 23 or h < 7, "morning": 6 <= h < 11, "afternoon": 11 <= h < 17, "evening": 17 <= h < 23}[rx_kind]


def fix_story_time(scenes: list[dict]) -> None:
    prev = None
    for sc in scenes:
        text = " ".join(str(l.get("text", "")) for l in sc.get("lines", []))
        clock = parse_clock(sc.get("clock"))
        card = str(sc.get("card") or "")
        if clock is None and prev:                                  # no clock: continue from the last scene
            add = 25
            m = re.search(r"(\d+|an?|one|two|three|four|five|six)\s+(hour|minute)s?\s+later", card + " " + text, re.I)
            if m:
                n = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}.get(m.group(1).lower(), None)
                n = n if n is not None else int(m.group(1))
                add = n * (60 if m.group(2).lower() == "hour" else 1)
            tot = (prev[0] * 60 + prev[1] + add) % (24 * 60)
            clock = (tot // 60, tot % 60)
        said = _said_time(text)
        if said:                                                    # the lines say the time outright
            clock = said
        else:
            for kind, rx, default in (("night", _SAID_NIGHT, (2, 40)), ("morning", _SAID_MORNING, (7, 30)),
                                      ("afternoon", _SAID_AFTERNOON, (14, 0)), ("evening", _SAID_EVENING, (19, 0))):
                if re.search(rx, text + " " + card, re.I):
                    if clock is None or not _fits(clock[0], kind):
                        print(f"[time] scene at {sc.get('clock')} says '{kind}' - clock set to {default[0]:02d}:{default[1]:02d}")
                        clock = default
                    break
        clock = clock or (8, 0)
        sc["clock"] = f"{clock[0]:02d}:{clock[1]:02d}"
        sc["time"] = time_of_day(clock[0])
        prev = clock


# ---------------------------------------------------------------- OWNER RULE: the bot makes its own pictures
def _words(s: str) -> set:
    return {w for w in re.findall(r"[a-z]{3,}", s.lower()) if w not in {"the", "and", "with", "her", "his", "for", "from", "into", "she", "him"}}


def design_pictures(bible: dict, ol: dict, model: str) -> None:
    """Every line marked moment 'custom' gets a picture: an earlier one from the library if it shows the same
    thing, otherwise Gemini lays out a new one from the drawing kit (engine/moments.py) and it's saved in the
    bible under "pictures" for later episodes. If anything fails, the line falls back to the built-in pictures."""
    lib = bible.setdefault("pictures", {})
    todo = []
    for sc in ol.get("scenes", []):
        for ln in sc.get("lines", []):
            if ln.get("moment") == "custom":
                todo.append((ln, sc))
    if not todo:
        return
    need = []
    for ln, sc in todo:
        want = _words(ln.get("picture") or ln["text"])
        best, score = None, 0.0
        for slug, pic in lib.items():                      # reuse a picture that shows the same thing
            have = _words(pic.get("desc", ""))
            j = len(want & have) / max(1, len(want | have))
            if j > score:
                best, score = slug, j
        if best and score >= 0.6:
            ln["moment"] = "pic:" + best
        else:
            need.append((ln, sc))
    if need:
        reqs = [{"n": i, "picture": ln.get("picture") or ln["text"], "place": sc.get("set"), "time": sc.get("time")}
                for i, (ln, sc) in enumerate(need)]
        out = ask(f"""You design clean, realistic illustrated pictures for the nursing study channel "Make Nursing Click"
(a real US hospital environment: {bible.get('hospital', {}).get('name', 'St. Aurelia Medical Center')}; whole people, never body parts alone; textbook-clean, never graphic).
Build each picture ONLY from this drawing kit:
{moments.kit_text()}
Coordinates: x 0 (left) .. 1 (right); y = where the part stands (its bottom), 0.15 (high) .. 1 (floor at the
bottom); people/furniture usually stand at y 0.85-0.95; wall things (window, clock, sign, tv) at y 0.3-0.5.
size 0.5-2 (1 = normal). Use 3-10 parts, a clear focal point, no overlaps that hide the action.
The picture must show exactly what is described. Keep it PG-13 and never show blood or injuries.
PICTURES TO DESIGN: {json.dumps(reqs, ensure_ascii=False)}
Return JSON: {{"pictures": [{{"n": number, "slug": "short_snake_case_name", "background": "...",
 "parts": [{{"type": "...", "x": 0.5, "y": 0.9, "size": 1, "color": "#hex or omit", "skin": "#hex or omit",
 "pose": "stand", "facing": "right", "motion": "none", "text": "", "angle": 0}}], "sound": "one sound or ''",
 "caption": "optional 1-4 word on-screen label or ''"}}]}}""", model, 0.6)
        got = {p.get("n"): p for p in _as_dict(out, "pictures").get("pictures", []) if isinstance(p, dict)}
        for i, (ln, sc) in enumerate(need):
            spec = moments.clean_spec(got.get(i))
            if not spec:
                ln["moment"] = None                        # the engine falls back to a built-in picture or the set
                continue
            slug = re.sub(r"[^a-z0-9_]", "", str(got[i].get("slug") or "").lower())[:40] or f"pic_{len(lib) + 1}"
            while slug in lib:
                slug += "_2"
            lib[slug] = {"desc": ln.get("picture") or ln["text"], "spec": spec, "made_in_episode": ol.get("n")}
            ln["moment"] = "pic:" + slug
            print(f"[pictures] new picture '{slug}': {lib[slug]['desc'][:70]}")


def _clean_line(ln: dict, ids: set, onstage: list) -> dict | None:
    text = re.sub(r"\s+", " ", str(ln.get("text", ""))).strip()
    text = re.sub(r"\*+|\[.*?\]|\(.*?\)", "", text).strip()
    if not text:
        return None
    who = ln.get("who") if ln.get("who") in ids | {NARRATOR} else NARRATOR
    if who != NARRATOR and who not in onstage:
        onstage.append(who)
    return {"who": who, "text": text,
            "style": ln.get("style") if ln.get("style") in ("say", "shout", "whisper", "thought") else "say",
            "expr": ln.get("expr") if ln.get("expr") in puppet.EXPRS else "neutral",
            "pose": ln.get("pose") if ln.get("pose") in puppet.POSES else "stand",
            "to": ln.get("to") if ln.get("to") in ids else None,
            "show": ln.get("show") if who == NARRATOR and isinstance(ln.get("show"), dict) else None,
            "moment": ln.get("moment") if ln.get("moment") in moments.MOMENTS or (ln.get("moment") == "custom" and ln.get("picture")) else None,
            "picture": str(ln.get("picture") or "")[:200] or None,
            "caller": str(ln.get("caller") or "")[:40] or None,
            "sfx": str(ln.get("sfx") or "")[:20]}


def write_episode(bible: dict, n: int, minutes: float, model: str, weekday: str = "Mon") -> dict:
    ol = outline_episode(bible, n, minutes, model, weekday)
    if not isinstance(ol.get("scenes"), list) or not ol["scenes"]:
        raise RuntimeError("the writer returned no scenes")
    ol.setdefault("title", f"Episode {n}")
    ol = review_outline(bible, ol, model)
    ol["scenes"] = [sc for sc in ol["scenes"] if isinstance(sc, dict)]
    # new characters / sets the story needs (must say why)
    for ch in ol.get("new_characters", []) or []:
        if isinstance(ch, dict) and ch.get("name") and ch.get("why") and ch.get("spec"):
            if not any(c["id"] == ch.get("id") for c in bible["characters"]):
                bible["characters"].append(_fix_character(bible, dict(ch, introduced=n)))
    for st in ol.get("new_sets", []) or []:
        if isinstance(st, dict) and st.get("name") and st.get("why") and st.get("spec") and not is_haiti(st):
            if not any(s["id"] == st.get("id") for s in bible["sets"]):
                bible["sets"].append(_fix_set(dict(st, introduced=n)))
    ids = {c["id"] for c in bible["characters"]}
    sids = {s["id"] for s in bible["sets"]}
    for sc in ol["scenes"]:
        if sc.get("set") not in sids:      # closest existing set
            sc["set"] = bible["sets"][0]["id"]
    # dialogue in batches of 3 scenes
    tail = ""
    k = 0
    while k < len(ol["scenes"]):
        idx = list(range(k, min(k + 3, len(ol["scenes"]))))
        batches = write_scenes(bible, ol, idx, model, tail)
        for i, lines in zip(idx, batches):
            onstage = [c for c in ol["scenes"][i].get("characters", []) if c in ids]
            ol["scenes"][i]["lines"] = [x for x in (_clean_line(l, ids, onstage) for l in lines if isinstance(l, dict)) if x]
            ol["scenes"][i]["characters"] = onstage[:4]
            tail = " / ".join(f"{l['who']}: {l['text']}" for l in ol["scenes"][i]["lines"][-6:])
        k += 3
    ol["scenes"] = [s for s in ol["scenes"] if s.get("lines")]
    if not ol["scenes"]:
        raise RuntimeError("the writer returned no dialogue")
    fix_story_time(ol["scenes"])                 # OWNER RULE: the picture's time follows the narrated time
    design_pictures(bible, ol, model)            # OWNER RULE: new pictures for scenes the library can't show
    for k in ("recap", "intro"):                 # narrator lines: text + optional "show"
        items = []
        for x in ol.get(k) or []:
            if isinstance(x, dict) and str(x.get("text", "")).strip():
                items.append({"text": str(x["text"]).strip(), "show": x.get("show") if isinstance(x.get("show"), dict) else None,
                              "moment": x.get("moment") if x.get("moment") in moments.MOMENTS else None})
            elif isinstance(x, str) and x.strip():
                items.append({"text": x.strip(), "show": None})
        ol[k] = items
    total = sum(len(l["text"].split()) for s in ol["scenes"] for l in s["lines"])
    total += sum(len(x["text"].split()) for x in ol.get("recap", []) + ol.get("intro", []))
    ol["words"], ol["n"] = total, n
    print(f"[story] Ep{n} \"{ol['title']}\": {len(ol['scenes'])} scenes, {total} words (~{total / WPM:.1f} min)")
    probs = validate(bible, ol)
    if probs:
        print("[story] fixed:", probs)
    return ol


def update_bible(bible: dict, ep: dict, model: str) -> None:
    """After an episode is made: log it and update threads/characters (continuity)."""
    script = " ".join(f"{l['who']}: {l['text']}" for s in ep["scenes"] for l in s["lines"])[:24000]
    out = ask(f"""You keep the continuity notes of "Nurse Marie Pierre".
CAST: {_cast_text(bible)}
OPEN THREADS: {_j(bible.get('threads', []))}
EPISODE {ep['n']} "{ep['title']}" SCRIPT: {script}
Return JSON: {{"summary": "5-7 sentences of what happened, including who now knows what",
 "threads": [the full updated list of threads: {{"id","desc","status": "open|closed","payoff_hint"}} - close threads that resolved,
            add new ones this episode opened],
 "character_updates": [{{"id": "...", "status": "short current situation of this character (relationships, secrets revealed)"}}]}}""",
              model, 0.3) or {}
    if not isinstance(out, dict):
        out = {}
    bible.setdefault("episodes", []).append({
        "n": ep["n"], "title": ep["title"], "logline": ep.get("logline", ""), "lesson": ep.get("lesson", ""),
        "cliffhanger": ep.get("cliffhanger", ""), "summary": out.get("summary", ep.get("logline", ""))})
    if isinstance(out.get("threads"), list) and out["threads"]:
        bible["threads"] = out["threads"]
    for u in out.get("character_updates", []) or []:
        if not isinstance(u, dict):
            continue
        c = next((c for c in bible["characters"] if c["id"] == u.get("id")), None)
        if c and u.get("status"):
            c["status"] = u["status"]
