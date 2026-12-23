"""Code check run on every change: the whole pipeline with Gemini answers and voices faked.

Uses no Gemini quota and uploads nothing, so it can never use up the real runs' daily limit.
Checks: public lesson (script, timeline, a few seconds of video, Short window, description) and the members'
website study day (script, practice PDF, a few seconds of video).
python tests/fake_run.py
"""
import json
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
from engine import voices
SR = 24000
def fake_speak(text, voice, speed=1.0, style="say"):
    n = int(SR * max(0.6, len(text.split()) * 0.33))
    a = np.zeros(n, np.float32); words, t = [], 0.0
    for w in text.split():
        words.append((w, t, t + 0.3)); t += 0.33
    return a, words
voices.speak = fake_speak
voices.mouth_track = lambda a, fps: [0] * (len(a) * fps // SR + 2)

from engine import lesson, story, episode, main, vertical
CASE = {"scenes": [
  {"set": "nursing_home_room", "clock": "14:00", "characters": ["priya", "marsha"], "lines": [
    {"who": "narrator", "text": "You walk into Mrs. Alvarez's room at Willow Creek for your 2 PM rounds. Her heel has a red spot that does not fade when you press it.", "moment": "pressure_injury"},
    {"who": "priya", "text": "Marsha, her Braden score is 13. What do I do first?", "expr": "worried", "pose": "clipboard"},
    {"who": "narrator", "text": "Your call: what do you do first?", "pause": True},
    {"who": "marsha", "text": "Offload that heel right away and turn her every 2 hours. That is a stage 1 pressure injury.", "moment": "turning"}]},
  {"set": "nursing_home_room", "clock": "16:30", "characters": ["priya", "dr_reyes"], "lines": [
    {"who": "narrator", "text": "Later that afternoon her sugar is 54 and she is sweaty.", "moment": "glucose_check"},
    {"who": "dr_reyes", "text": "Give 15 grams of fast sugar and recheck in 15 minutes.", "moment": ""},
    {"who": "priya", "text": "Reading back: 15 grams of fast sugar, recheck in 15 minutes.", "moment": ""}]}],
  "questions": [
    {"after_scene": 0, "reflect": ["Priya saw a red spot that would not fade. That is pressure damage, so taking the pressure off came first."], "lead_in": "On an exam, this exact moment could look like this.", "stem": "You are the nurse caring for a resident with a non-blanchable red heel. Which action first?", "options": ["Massage the area", "Offload the heel", "Apply a heat pack", "Document only"], "answer": ["B"], "rationale": "Offloading removes the pressure. Massage can damage tissue.", "type": "single"},
    {"after_scene": 1, "stem": "Which findings need follow-up? Select all that apply.", "options": ["Sugar 54", "BP 118/76", "Sweating", "SpO2 97%"], "answer": ["A", "C"], "rationale": "Low sugar and sweating point to hypoglycemia.", "type": "sata"}]}
def fake_ask(prompt, model, temperature=0.9, key=None, strong=False):
    if "plan one episode" in prompt:
        return {"topic": "pressure injuries", "title": "Pressure Injuries Made Simple", "classes": ["fundamentals", "medsurg"],
                "client_need": "Basic Care and Comfort", "think_like_a_nurse": "Pressure first, then everything else.", "real_life": "Every shift.",
                "cases": [{"title": f"Case {i}", "class": "fundamentals", "set": "nursing_home_room", "nurse": "priya", "helper": "marsha",
                           "helper_right": i != 1, "doctor": "dr_reyes" if i < 2 else "", "angle": ["triage", "priority", "teaching"][i],
                           "patient": {"name": "Mrs. Alvarez", "age": 82, "sex": "female", "story": "hip fracture"},
                           "steps": [{"clock": "14:00", "what_happens": "red heel", "the_question": "what first?"}], "key_point": "offload"} for i in range(3)],
                "recap_points": ["Offload", "Turn q2h", "Treat low sugar first"], "story_note": "Mrs. Alvarez's heel was caught early.", "teaser": "Tomorrow her daughter arrives with questions."}
    if "Write case" in prompt:
        c = json.loads(json.dumps(CASE)); pid = re.search(r"THE PATIENT TALKS: (patient\d)", prompt).group(1)
        c["scenes"][0]["characters"] = ["priya", pid]
        c["scenes"][0]["lines"].insert(1, {"who": pid, "text": "My heel has been burning since this morning. Is that bad?", "expr": "worried"})
        return c
    if "faculty" in prompt.lower():
        return {"ok": True, "issues": [], "case": json.loads(prompt.split("CASE: ", 1)[1].split("\nReturn JSON", 1)[0])}
    if "opening" in prompt: return {"lines": [{"who": "marsha", "text": "Hey future nurse, today pressure injuries finally click.", "pose": "wave"}]}
    if "recap" in prompt.lower(): return {"lines": [{"who": "marsha", "text": "Remember: offload, turn, and treat low sugar first."}]}
    return {"title": "Pressure Injuries Made Simple | NCLEX", "description": "Cases and questions.", "tags": ["nursing"], "hashtags": ["#NCLEX"], "thumb_text": "STAGE 1?", "short_hook": "Red heel that won't fade?"}
lesson._ask = fake_ask
story._ask = lambda *a, **k: {"lines": []}
story.make_plain = lambda script, model: None
from engine import practice
Q = lambda i, sata=False: {"stem": f"Question {i}: a resident at Willow Creek has a non-blanchable red area on the heel and a Braden score of 13. Which action should the nurse take first?",
     "options": ["Massage the reddened area to restore blood flow", "Float the heels off the bed with a pillow under the calves", "Apply a warm pack for 20 minutes", "Document the finding and recheck next shift"] + (["Reposition at least every 2 hours"] if sata else []),
     "answers": [1, 4] if sata else [1], "sata": sata, "rationale": "Offloading removes the pressure that is damaging the tissue; it is the first priority.",
     "why_not": ["Massage can tear fragile tissue.", "", "Heat raises tissue oxygen demand.", "Waiting lets the injury progress."] + ([""] if sata else [])}
NOTES = {"big_idea": "Pressure damages skin; take the pressure off first.", "know": ["Stage 1 is red skin that does not turn white when you press it & stays warm"] * 7,
         "first": ["Take the pressure off", "Look at all bony areas", "Tell the provider"], "call": ["Open skin", "Pus or fever"], "traps": ["Massaging red skin", "Waiting for the next shift"]}
def fake2(prompt, model, temperature=0.9, key=None, strong=False):
    if "practice set" in prompt or "Review this practice set" in prompt:
        return {"questions": [Q(i, i in (4, 8, 11)) for i in range(1, 13)], "refresher": NOTES}
    if "key points" in prompt:
        return {"lines": [{"who": "marsha", "text": "Here are the key points to remember for the exam. Key point one: offload the heel."}]}
    return fake_ask(prompt, model, temperature, key)
lesson._ask = fake2
practice._ask = fake2

# --- owner rules that broke before: checked on every change
show = {"hospital": "St. Aurelia Medical Center", "unit": "5 East"}
bible = lesson.new_bible(show)
vance = lambda age: {"patient": {"name": "Mrs. Evelyn Vance", "age": age, "sex": "female", "story": "heart failure"}}
lesson.PATIENTS.clear()
first, again = lesson.patient_character(vance(78), 0), lesson.patient_character(vance(71), 2)
assert (first["voice"], first["spec"]) == (again["voice"], again["spec"]) and "78" in again["role"], "a returning patient changed"
assert lesson.patient_character({"patient": {"name": "Mrs. Ada Stone", "age": 70, "sex": "female"}}, 1, {first["voice"]})["voice"] != first["voice"]
lesson._GUESTS[:] = [first]
assert lesson._clean_line({"who": "patient", "text": "My gums bled."}, {first["id"]})["who"] == first["id"], "patient line read by the narrator"
call = lesson._clean_line({"who": "marsha", "text": "Your call: what first?"}, {"marsha"})
assert call["who"] == "narrator" and call["pause"], "Your call must pause"
assert practice._clean([Q(1, True) | {"stem": "Which are objective? (Select all that apply.)"}])[0]["stem"] == "Which are objective?"
from engine import clinical
assert clinical._bp("His blood pressure is 92 over 54.") == "92/54" and clinical._bp("BP 118/76") == "118/76", "wrong numbers on screen"
assert clinical._bp("ninety-two over fifty-four") == "92/54" and clinical._bp("Check her pressure.") == "---"
assert clinical._hr("Heart rate is one hundred and twelve beats per minute.") == "112" and clinical._spo2("oxygen saturation is eighty-eight percent") == "88"
assert clinical.vitals(["Heart rate is only 48. Blood pressure is 92 over 54.", "The monitor shows tall T-waves."]) == ("48", "---", "92/54")
assert clinical.digits("potassium level of six point eight") == "potassium level of 6.8"
said = voices.speakable("Sodium 152 mEq/L, 24 mL/hr, 5 mg/kg, BP 92/56 mm Hg")
assert "152 milliequivalents per liter, 24 milliliters per hour, 5 milligrams per kilogram" in said and "millimeters of mercury" in said, said
shown = voices.caption_words([(w, 0, 1) for w in said.replace(",", "").split()], "Sodium 152 mEq/L, 24 mL/hr, 5 mg/kg, BP 92/56 mm Hg")
assert "mEq/L" in [w[0] for w in shown] and "mg/kg" in [w[0] for w in shown], shown
from engine import moments
assert moments.pick_moment("How many milliliters does Leo get?") != "oxygen" and moments.pick_moment("He is in septic shock.") != "code_blue"
assert moments.pick_moment("The train of thought by the restaurant") is None and not {"heart", "subway", "restaurant", "driving"} & set(moments.MOMENTS)
assert clinical.has_labs("Her potassium is 3.0.") and not clinical.has_labs("Check her labs.")
_e = episode.Episode.__new__(episode.Episode)
for cast in (["jordan", "priya", "dr_reyes", "p"], ["p", "a", "b", "c"], ["a", "p", "b"], ["a", "b", "p", "c", "d"]):
    pos = _e._positions(cast, "hospital", "scene", {"p"})
    assert len(pos) == len(cast) and all(abs(x - pos["p"][0]) > 500 for c, (x, _) in pos.items() if c != "p"), pos
OUT = tempfile.mkdtemp(prefix="check_")

class FakeYT:                                          # one playlist fails: the others still get the video, and it is retried
    def __init__(self): self.has, self.fail = set(), True
    def ensure_playlist(self, title, *a, **k): return title
    def add_to_playlist(self, vid, pl):
        if self.fail and pl.startswith("Health"): raise RuntimeError("409")
        self.has.add((vid, pl))
yt, st, rep = FakeYT(), {"history": [{"n": 2, "video_id": "v2", "classes": ["assessment", "fundamentals"]}]}, []
main.file_in_playlists(yt, st, rep)
assert len(yt.has) == 1 and rep and not st["history"][0]["playlists_ok"]
yt.fail = False
main.file_in_playlists(yt, st, rep)
assert len(yt.has) == 2 and st["history"][0]["playlists_ok"]

for website in (False, True):
    bible = lesson.new_bible(show)
    script = lesson.write_lesson(1, 12 if website else 17, "x", [], bible, None, website=website)
    assert len(script["cases"]) >= 2, "fewer than 2 cases"
    assert any(q["type"] == "sata" for c in script["cases"] for q in c["questions"]), "no select-all question"
    if website:
        assert script["website"] and len(script["cases"]) == 2 and script["classes"] == [script["course"]]
        got = practice.write_set(script, "x")
        practice.build_pdf(script, got["questions"], got["refresher"], os.path.join(OUT, "library.pdf"))
        assert len(got["questions"]) >= practice.MIN_QUESTIONS and got["refresher"]["know"], "practice set too small"
        assert not practice._clean_notes({"big_idea": "x"}) and not practice._clean_notes(["bad"]) and not practice._clean_notes({"know": 3})
    main.prepare_pictures(script, bible, "x")
    ep = episode.Episode(script, bible, 24).build()
    wav, mp4 = os.path.join(OUT, f"{website}.wav"), os.path.join(OUT, f"{website}.mp4")
    ep.write_audio(wav)
    ep.render(mp4, wav, seconds=8)
    episode.thumbnail(script, bible, os.path.join(OUT, f"{website}.jpg"))
    if not website:
        assert vertical.Vertical(ep, script["youtube"]["short_hook"]).total <= vertical.LIMIT
        main.description(script, main.load_cfg())
    assert os.path.getsize(mp4) > 10000, "video not written"
    print(f"[check] {'website study day' if website else 'public lesson'} OK: {len(script['cases'])} cases, "
          f"{ep.total / 60:.1f} min timeline")
# OWNER RULE: nobody on screen ever has a third arm - people come only from engine/puppet.py
from engine import moments as _m  # noqa: E402
assert not hasattr(_m, "_person_side")
for _kind in ("person", "nurse", "doctor"):
    for _pose in ("stand", "walk", "run", "sit", "lie", "wave", "arms_up", "kneel", "point", "clipboard", "crossed"):
        _drawn, _real = [], _m._who
        _m._who = lambda *a, **k: (_drawn.append(1), _real(*a, **k))
        _m.render_custom({"background": "plain", "parts": [dict(_m.clean_spec({"parts": [{"type": _kind}]})["parts"][0], pose=_pose)]}, 1.0, {})
        _m._who = _real
        assert len(_drawn) == (0 if _pose == "lie" else 1), (_kind, _pose)
from engine import voices as _v  # noqa: E402
assert _v.speakable("ADPIE and SBAR: BP 88/52 mm Hg, 101.4 F (38.6 C), 24/7.") == (
    "add pie and ess bar: BP 88 over 52 millimeters of mercury, 101.4 degrees Fahrenheit (38.6 degrees Celsius), 24/7.")
# OWNER RULE: the nurse in a clinical picture is the one the line is about, and a student never phones a doctor
_b = {"chars": ["mike", "patient1", "priya", "jordan", "dr_reyes"]}
_n = lambda who, text, mom: ep._nurse_in({"who": who, "text": text, "moment": mom}, _b)
assert _n("jordan", "Let me listen to her back.", "lung_sounds") == "jordan" and _n("narrator", "Jordan listens to her lungs.", "lung_sounds") == "jordan"
assert _n("patient1", "My chest hurts.", "bp_cuff") == "mike" and _n("narrator", "Time to call the doctor.", "sbar") == "priya"
print("[check] all good")
