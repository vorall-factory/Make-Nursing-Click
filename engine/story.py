"""Story helpers shared by the lesson engine.

- make_plain(script)        the plain-language pass on spoken lines before voices are recorded (exam text stays exact)
- fix_story_time(scenes)    keeps each case's clock consistent ("later that night" really is later)
- design_pictures(bible)    lines marked moment "custom" get a picture laid out from the drawing kit and kept for reuse
- _fix_set(set)             checks a location the bot built (only props the kit can draw)
"""
from __future__ import annotations

import json
import re

from . import moments, plain, sets
from .gemini import ask

NARRATOR = "narrator"


def make_plain(script: dict, model: str) -> None:
    """Rewrite only the lines that read too hard, before the voices are recorded. Never raises."""
    items = [ln for sc in script.get("scenes", []) if isinstance(sc, dict)
             for ln in sc.get("lines", []) if isinstance(ln, dict) and ln.get("text")]
    items += [ln for k in ("recap", "intro") for ln in (script.get(k) or []) if isinstance(ln, dict) and ln.get("text")]
    plain.simplify(items, lambda p, m, temperature=0.4: _ask(p, m, temperature), model, "Make Nursing Click",
                   text_key="text", caption_key=None, label="episode")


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
    out = _as_dict(ask(prompt, model, temperature, light=True), key)
    if not out:
        raise RuntimeError("Gemini did not answer (picture designer)")
    return out


def _fix_set(st: dict) -> dict:
    st["name"] = str(st.get("name") or st.get("id") or "Hospital hallway").strip()[:60]
    st.setdefault("ambience", "hospital")
    if st["ambience"] not in ("hospital", "office", "quiet"):
        st["ambience"] = "hospital"
    st["id"] = re.sub(r"[^a-z0-9_]", "", (st["id"] if isinstance(st.get("id"), str) and st["id"] else st["name"]).lower().replace(" ", "_"))[:30]
    sp = st.setdefault("spec", {})
    sp["id"] = st["id"]
    sp.pop("place_sign", None)
    if sp.get("kind") not in ("hospital", "room"):
        sp["kind"] = "room"
    items = lambda v: [p for p in v if isinstance(p, str)] if isinstance(v, list) else []
    base = sets.PALETTE[sp["kind"]]
    for k in ("wall", "trim"):                              # only real colors and materials: this place is kept for good
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(sp.get(k))):
            sp[k] = base[k]
    sp["floor"] = sp["floor"] if sp.get("floor") in ("tile", "wood", "carpet") else base["floor"]
    sp["light"] = sp["light"] if sp.get("light") in ("fluorescent", "warm") else "fluorescent"
    sp["window"] = sp["window"] if sp.get("window") in ("city", "trees") else "trees"
    sp["sign"] = str(sp.get("sign") or "")[:14]
    sp["back"] = [p for p in items(sp.get("back")) if p in sets.BACK_PROPS][:4]
    for side in ("left", "right"):
        sp[side] = [p for p in items(sp.get(side)) if p in sets.SIDE_PROPS][:1]
    if not isinstance(sp.get("front"), str) or sp["front"] not in sets.FRONT_PROPS:
        sp["front"] = "none"
    return st


# ---------------------------------------------------------------- OWNER RULE: sense of time
# Every scene gets a story clock (HH:MM). What the lines SAY wins: "3 a.m.", "midnight", "graveyard shift",
# "the next morning"... set or correct the clock, so a night-shift scene is never drawn in daylight.
# The clock moves forward from scene to scene; the set's wall clock, windows, sky and lighting follow it.
_SAID_NIGHT = r"graveyard|overnight|night shift|middle of the night|nightshift|after midnight|3 ?a\.?m|dead of night|night nurse"
_SAID_MORNING = r"next morning|this morning|in the morning|sunrise|dawn|breakfast|morning shift|day shift started|7 ?a\.?m"
_SAID_AFTERNOON = r"this afternoon|in the afternoon|midday"
_SAID_EVENING = r"this evening|in the evening|sunset|after work"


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
    for ln, _sc in todo:                               # Marsha talking to the viewer is shown as herself, in the studio
        if re.search(r"\b(marsha|host)\b", str(ln.get("picture") or ""), re.I) and ln.get("who") == "marsha":
            ln["moment"] = None
    todo = [(ln, sc) for ln, sc in todo if ln.get("moment")]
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
 "caption": "optional 1-4 word on-screen label or ''"}}]}}""", model, 0.6, light=True)
        pics = _as_dict(out, "pictures").get("pictures")
        got = {p["n"]: p for p in (pics if isinstance(pics, list) else []) if isinstance(p, dict) and isinstance(p.get("n"), int)}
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


