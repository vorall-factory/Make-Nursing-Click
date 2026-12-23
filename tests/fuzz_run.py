"""Bad answers on purpose: whatever shape Gemini sends back, a run must end in a good lesson or a clean "try again",
never in a crash an hour later while drawing. Seeds are fixed, so a failure can be repeated."""
import collections
import copy
import os
import random
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np  # noqa: E402
from engine import episode, gemini, google_io, lesson, main, story, vertical, voices  # noqa: E402

JUNK = [None, "", 0, -3, 7.5, True, [], {}, "???", ["x"], {"a": 1}, "beige", "#12", "12 years", [None], [{}], "A" * 900, "<b>5 < 6 & 7</b>", "25:99"]


def spoil(x, rnd, p):
    """The same answer with some values replaced by junk, dropped, or wrapped."""
    if isinstance(x, dict):
        return {k: (rnd.choice(JUNK) if rnd.random() < p else spoil(v, rnd, p)) for k, v in x.items() if rnd.random() > p / 2}
    if isinstance(x, list):
        return [rnd.choice(JUNK) if rnd.random() < p else spoil(v, rnd, p) for v in x]
    return x


def good(prompt):
    ln = lambda who, text, **k: dict(who=who, text=text, expr="neutral", pose="stand", **k)
    if prompt.startswith("You plan one episode"):
        return {"topic": "t", "title": "A lesson", "classes": ["medsurg"], "client_need": "Management of Care", "recap_points": ["x"], "story_note": "n", "teaser": "t",
                "think_like_a_nurse": "x", "real_life": "y", "cases": [
            {"title": f"Case {i}", "class": "medsurg", "set": "new_place" if i == 2 else "patient_room", "nurse": "jordan", "helper": "marsha", "doctor": "dr_chen",
             "new_set": {"id": "new_place", "name": "Dialysis", "spec": {"kind": "hospital", "wall": "#dbe9ef", "trim": "#8fb0bd", "floor": "tile", "light": "warm", "back": ["bed", "clock"], "left": ["curtain"], "right": [], "front": "none"}},
             "patient": {"name": f"Mr. Bo Lane{i}", "age": 60 + i, "sex": "male", "story": "weak"}, "steps": [{"clock": "10:00"}]} for i in range(3)]}
    if prompt.startswith("Write case") or "strict nursing faculty reviewer (BSN" in prompt:
        case = {"scenes": [{"set": "patient_room", "clock": "10:00", "card": "LATER", "characters": ["jordan", "patient1"], "lines": [
                    ln("jordan", "Your potassium is 3.0 and your blood pressure is 92 over 54.", moment="lab_results", sfx="door"), ln("patient1", "I feel weak."),
                    ln("narrator", "Your call: what first?", pause=True), ln("priya", "Show the picture.", moment="custom", picture="a nurse and a clock")]}] * 2,
                "questions": [{"after_scene": i, "reflect": ["Because."], "lead_in": "On an exam.", "type": "sata", "stem": "Which first?", "options": ["a", "b", "c", "d"], "answer": [0, 2], "rationale": "Why."} for i in range(2)]}
        return {"ok": True, "issues": [], "case": case} if "reviewer" in prompt else case
    if prompt.startswith("YouTube packaging"):
        return {"title": "T", "description": "About.", "tags": ["vitals", "labs"], "hashtags": ["#NCLEX"], "thumb_text": "HOLD?", "short_hook": "Hook"}
    if "drawing kit" in prompt:
        return {"pictures": [{"n": i, "slug": f"p{i}", "background": "plain", "sound": "page", "caption": "Look", "parts": [
            {"type": k, "x": .3, "y": .9, "size": 1, "color": "#336699", "skin": "#8d5524", "pose": "stand", "facing": "right", "motion": "none", "text": "Hi", "angle": 0}
            for k in ("person", "clock", "bed", "text")]} for i in range(6)]}
    return {"lines": [ln("marsha", "Think like a nurse."), ln("marsha", "Your sodium is 152.", moment="lab_results")]}


voices.speak = lambda text, v, sp=1.0, style="say": (np.zeros(2400, np.float32), [(w, 0, .1) for w in str(text).split()])
gemini.time.sleep = lambda s: None
clean, stopped, broken = 0, collections.Counter(), collections.Counter()
detail = {}
for seed in range(int(os.environ.get("FUZZ", 120))):
    rnd = random.Random(seed)
    random.seed(seed)
    p = rnd.choice([0.02, 0.05, 0.12])
    answer = lambda prompt, model="", temperature=1.0, light=False: spoil(copy.deepcopy(good(prompt)), rnd, p)
    lesson.ask = story.ask = answer
    bible = lesson.new_bible({"hospital": "St. Aurelia Medical Center"})
    try:
        script = lesson.write_lesson(seed + 1, 17, "m", [], bible, [], website=seed % 4 == 0)
    except RuntimeError as e:                        # a clean "write it again"
        stopped[str(e)[:60]] += 1
        continue
    except Exception as e:
        k = "writing: " + traceback.format_exc().strip().split("\n")[-3].strip()[:110] + " " + repr(e)[:90]
        broken[k] += 1; detail[k] = seed
        continue
    try:                                            # from here on nothing may fail: this is the hour of drawing and the upload
        lesson.sync_patients(script, bible)
        main.prepare_pictures(script, bible, "m")
        ep = episode.Episode(script, bible, 24).build()
        ev = [e for e in ep.events if e["kind"] == "line"]
        for e in rnd.sample(ev, min(5, len(ev))) + [x for x in ev if str(x.get("moment")).startswith("pic:")][:2]:
            ep.frame((e["start"] + e["end"]) / 2, e["block"], e)
        for b in ep.scenes[:3] + ep.scenes[-1:]:
            ep.frame(b["start"] + .5, b, None)
        episode.thumbnail(script, bible, "/tmp/fuzz.jpg")
        v = vertical.Vertical(ep, script["title"])
        assert v.total <= vertical.LIMIT, "vertical edition too long"
        v.frame(v.total / 2)
        google_io.safe_meta({"title": (script["youtube"].get("title") or script["title"])[:100], "description": main.description(script, {}), "tags": main.yt_tags(script["youtube"].get("tags", []), [])})
        clean += 1
    except Exception as e:
        k = "drawing: " + traceback.format_exc().strip().split("\n")[-3].strip()[:110] + " " + repr(e)[:90]
        broken[k] += 1; detail[k] = seed
print(f"[fuzz] {clean} good lessons, {sum(stopped.values())} clean stops {dict(stopped)}")
for k, n in broken.most_common():
    print(f"[fuzz] CRASH x{n} (seed {detail[k]}): {k}")

# every layout Gemini has really sent for a case (Dec 22, 2026: a whole run was lost to these)
_pat = {"id": "patient1", "name": "Mrs. Clara Higgins"}
_plan = {"set": "patient_room", "steps": [{"clock": "07:10"}, {"clock": "21:30"}], "patient_char": _pat}
_said = lambda k: [{"who": "narrator", k: "The doors slide open and the morning begins."}, {"who": "patient1", k: "My chest feels very heavy."}]
for _k in lesson.SPOKEN:
    for _shape in ([_said(_k), _said(_k)], _said(_k), [{"set": "patient_room", "clock": "09:00", "lines": _said(_k)}]):
        _c = lesson._clean_case({"scenes": _shape, "questions": []}, dict(_plan), _pat)
        assert _c["scenes"] and [l["who"] for l in _c["scenes"][0]["lines"]] == ["narrator", "patient1"], (_k, _shape)
assert [s["clock"] for s in lesson._clean_case({"scenes": [_said("line")] * 2}, dict(_plan), _pat)["scenes"]] == ["07:10", "21:30"]
_c = lesson._clean_case({"scenes": [[{"who": "tasha", "what": "Tasha walks up with a stack of new charts."},
                                     {"who": "narrator", "text": "Look here.", "moment": {"type": "custom", "picture": "A clean blue chart"}}]]}, dict(_plan), _pat)
assert _c["scenes"][0]["lines"][0]["who"] == "narrator", "a stage direction must never be spoken by the character"
assert _c["scenes"][0]["lines"][1]["picture"] == "A clean blue chart"
_sent = []
_real, lesson._ask = lesson._ask, lambda prompt, *a, **k: _sent.append(prompt) or {"scenes": [_said("text")], "questions": []}
lesson.write_case({"title": "T", "topic": "t"}, {"title": "C", "class": "medsurg", "set": "patient_room", "nurse": "jordan", "helper": "mike",
                                                 "patient": {"name": "Mrs. Clara Higgins", "age": 70, "sex": "female", "story": "short of breath"}, "steps": []}, 0, "m")
lesson._ask = _real
assert '"lines": [' in _sent[0] and '"text": "' in _sent[0] and "a coworker id|patient1|narrator" in _sent[0], "the writer must be told the layout, and that the patient talks"
print("[fuzz] every known layout is read")
sys.exit(1 if broken else 0)
