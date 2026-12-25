"""The whole run from start to finish with a pretend Drive, YouTube and Gemini (seconds, no quota, nothing uploaded):
slots, saved drafts, waiting for the best model's review, playlists, Shorts, website days, remakes and the watchdog."""
import datetime as dt
import json
import os
import re
import sys
import types
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["DRIVE_REFRESH_TOKEN"] = "test"
from engine import curriculum, episode, gemini, google_io, lesson, main, practice, story, watchdog  # noqa: E402

NY = ZoneInfo("America/New_York")
FILES, VIDEOS, LISTS, MAIL = {}, {}, {}, []
LITE_ONLY, REJECT = [False], [False]


class Drive:
    def ensure_folder(self, name, parent): return name
    def read_json(self, f, n, d): return json.loads(FILES[n]) if n in FILES else d
    def write_json(self, f, n, o): FILES[n] = json.dumps(o)
    def list_files(self, f): return []
    def upload_file(self, f, path, name, mime): return "file:" + name


MADE = []
BIG = [0]                   # how many times the best model was asked to review


class YouTube:
    def __init__(self, env): pass
    def upload(self, path, meta, when, category_id="", notify=True):
        meta = google_io.safe_meta(meta)
        m = google_io.safe_meta(meta)
        assert m["tags"] == [] and "#" not in m["title"] + m["description"], "no tags, no hashtags (owner rule)"
        vid = f"v{max([int(v[1:]) for v in VIDEOS if v[1:].isdigit()] or [0]) + len(MADE) + 1}"; MADE.append(vid)
        VIDEOS[vid] = {"title": meta["title"], "publishAt": when, "privacyStatus": "private" if when else "unlisted", "about": meta["description"]}
        return vid
    def set_thumbnail(self, *a): pass
    def ensure_playlist(self, title, *a, **k): LISTS.setdefault(title, []); return title
    def add_to_playlist(self, vid, pl): LISTS[pl].append(vid)
    def remove_from_playlist(self, vid, pl): LISTS[pl] = [v for v in LISTS[pl] if v != vid]
    def status(self, vid): return VIDEOS.get(vid, {})
    def channel(self): return {}
    def video_at(self, when):
        z = when.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return next(({"id": k, "title": v["title"]} for k, v in VIDEOS.items() if v["publishAt"] == z and "#shorts" not in v["title"]), None)
    def retire(self, vid): VIDEOS.get(vid, {}).update(privacyStatus="private", publishAt=None)


def answer(prompt, model="", temperature=1.0, light=False):
    gemini.LAST["model"] = gemini.LITE if light or LITE_ONLY[0] else "gemini-flash-latest"
    say = lambda who, text, **k: dict(who=who, text=text, **k)
    if prompt.startswith("You plan one episode"):
        case = lambda i, name, sex: {"title": f"Case {i}", "class": "fundamentals", "set": "patient_room", "nurse": "jordan", "helper": "marsha",
                                     "patient": {"name": name, "age": 70, "sex": sex, "story": "short of breath"}, "steps": [{"clock": "10:00"}]}
        nxt = re.search(r"whose topic is: (.+?)\. Promise", prompt)
        return {"topic": "t", "title": "A lesson", "classes": ["fundamentals", "medsurg"], "recap_points": ["x"], "story_note": "note",
                "teaser": "Next time, " + nxt.group(1) if nxt else "", "cases": [case(1, "Mrs. Ann Reed", "female"), case(2, "Mr. Bo Lane", "male"), case(3, "Mrs. Cy Dean", "female")]}
    if "strict nursing faculty reviewer (BSN" in prompt:
        if REJECT[0] and not LITE_ONLY[0]:
            if "CASES: " not in prompt:
                return {"ok": True, "issues": [], "case": json.loads(prompt.split("CASE: ", 1)[1].split("\nReturn JSON", 1)[0])}
            return {"reviews": [{"n": i, "ok": False, "issues": ["wrong"], "case": None} for i in (1, 2, 3)]}
        if "CASES: " in prompt:                                # the whole lesson in one request
            BIG[0] += 1
            n = len(json.loads(prompt.split("CASES: ", 1)[1].split("\nReturn JSON", 1)[0]))
            return {"reviews": [{"n": i + 1, "ok": True, "issues": [], "case": None} for i in range(n)]}
        body = prompt.split("CASE: ", 1)[1].split("\nReturn JSON", 1)[0]
        return {"ok": True, "issues": [], "case": json.loads(body)}
    if "SELECT ALL THAT APPLY question" in prompt:
        return {"stem": "Which? Select all that apply.", "options": list("wxyz"), "answer": [0, 2], "rationale": "Because."}
    if prompt.startswith("Write case"):
        return {"scenes": [{"set": "patient_room", "clock": "10:00", "characters": ["jordan"], "lines": [
                    say("jordan", "word " * 340), say("patient", "I feel weak."), say("Daughter", "Is mom okay?"), say("marsha", "Your call: what first?")]}],
                "questions": [{"after_scene": 0, "type": "single", "stem": "First?", "options": list("abcd"), "answer": [1], "rationale": "Why."}] * 2}
    if prompt.startswith("YouTube packaging"):
        return {"title": "Lesson title", "description": "About.", "tags": ["nclex 2024", "vitals"], "short_hook": "Short hook"}
    return {"lines": [say("marsha", "Hello there."), say("marsha", "Think like a nurse.")]}


class Ep:
    total = 900.0
    def __init__(self, script, bible, fps): self.script = script
    def build(self): return self
    def write_audio(self, p): open(p, "w").close()
    def render(self, p, wav, seconds=None): open(p, "w").close()


lesson.ask = answer
google_io.Drive, google_io.YouTube, google_io.send_email = Drive, YouTube, lambda to, s, h: MAIL.append((s, h))
episode.Episode, episode.thumbnail = Ep, lambda s, b, p: open(p, "w").close()
main.vertical = types.SimpleNamespace(Vertical=lambda ep, hook: types.SimpleNamespace(render=lambda wav, out: open(out, "w").close() or 165.0))
practice.write_set = lambda *a: {"questions": [{}] * 12, "refresher": {"big_idea": "x"}, "light": LITE_ONLY[0]}
practice.build_pdf = lambda *a: open(a[-1], "w").close()
story.make_plain, story.design_pictures = lambda s, m: None, lambda *a: None
NOW = [dt.datetime(2026, 12, 23, 0, 30, tzinfo=NY)]


class Clock(dt.datetime):
    @classmethod
    def now(cls, tz=None): return NOW[0].astimezone(tz) if tz else NOW[0].replace(tzinfo=None)


main.dt = types.SimpleNamespace(datetime=Clock, timedelta=dt.timedelta, timezone=dt.timezone)
ARGS = dict(dry_run=False, publish_now=False, check=False, website=False, remake=None, take_down=False, seconds=None, rewrite=False)
go = lambda **k: main.run(types.SimpleNamespace(**(ARGS | k)))
state = lambda n="state.json": json.loads(FILES[n])

# 1. three lessons fill the day's slots in order, each with a Short, playlists and an honest teaser
for hm in ("05:00", "12:00", "19:00"):
    assert go() == 0
    h = state()["history"][-1]
    assert h["slot"] == f"2026-12-23T{hm}", h["slot"]
    assert h["playlists_ok"] and h["video_id"] in LISTS["Fundamentals of Nursing | Make Nursing Click"], LISTS
    assert VIDEOS[h["short_id"]]["publishAt"] == (dt.datetime.fromisoformat(h["publish_at"]) + dt.timedelta(hours=2)).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert h["video_id"] in VIDEOS[h["short_id"]]["about"]
topics = [h["curriculum_topic"] for h in state()["history"]]
assert [i["n"] for i in state("instagram.json")["waiting"]] == [1, 2, 3], "every lesson must leave a Reel for Instagram"
log = json.loads(FILES["bible.json"])["story_log"]
assert log[0]["open"] == f"Next time, {topics[1]}" and log[1]["open"] == f"Next time, {topics[2]}", "a teaser promised the wrong topic"
d = json.loads(FILES["draft_lesson_1.json"])
assert any(q["type"] == "sata" for c in d["cases"] for q in c["questions"])
lines = d["cases"][0]["scenes"][0]["lines"]
assert [ln["who"] for ln in lines] == ["jordan", "patient1", "narrator", "narrator"] and lines[2]["text"].startswith("Daughter says") and lines[3]["pause"]
assert "nclex 2024" not in d["youtube"]["tags"]
assert {p["story"] for p in json.loads(FILES["bible.json"])["patients"].values()} == {"short of breath"}

# 2. only the lite model is free: the lesson waits, then the best model reviews it and it goes out
LITE_ONLY[0] = True
before = len(VIDEOS)
assert go() == 0 and len(VIDEOS) == before and "draft_lesson_4.json" in FILES, "a lite-only lesson must wait while there is time"
LITE_ONLY[0], BIG[0] = False, 0
assert go() == 0 and state()["history"][-1]["n"] == 4 and not lesson.light_reviews(json.loads(FILES["draft_lesson_4.json"]))
assert BIG[0] == 1, f"the best model must check a whole lesson in one request, not {BIG[0]}: its free limit is small"

# 3. close to its slot it goes out anyway, with a warning email; a lesson the best model rejects is written again
LITE_ONLY[0], NOW[0] = True, dt.datetime(2026, 12, 23, 23, 0, tzinfo=NY)
assert go() == 0 and state()["history"][-1]["slot"] == "2026-12-24T12:00" and "Please watch" in MAIL[-1][1]
NOW[0] = dt.datetime(2026, 12, 24, 1, 0, tzinfo=NY)
assert go() == 0 and state()["history"][-1]["n"] == 5
LITE_ONLY[0], REJECT[0] = False, True
try:
    go()
    raise AssertionError("a rejected lesson went out")
except RuntimeError:
    assert json.loads(FILES["draft_lesson_6.json"]) == {}, "a rejected draft must be thrown away"
REJECT[0] = False
assert go() == 0 and state()["history"][-1]["n"] == 6

# 4. nothing to do when the next slot is more than 44 hours away
NOW[0] = dt.datetime(2026, 12, 23, 0, 30, tzinfo=NY)
while (n := len(state()["history"])) and go() == 0 and len(state()["history"]) > n:
    pass
last = dt.datetime.fromisoformat(state()["history"][-1]["publish_at"])
assert last - NOW[0] <= dt.timedelta(hours=main.AHEAD_H)

# 5. remake: same slot, new video and Short, old ones private and out of the playlists; a public lesson is refused
old = state()["history"][2]
assert go(remake=3) == 0
new = state()["history"][2]
assert new["slot"] == old["slot"] and new["video_id"] != old["video_id"] and new["short_id"] != old["short_id"]
assert VIDEOS[old["video_id"]] | {"publishAt": None, "privacyStatus": "private"} == VIDEOS[old["video_id"]]
assert all(old["video_id"] not in v for v in LISTS.values()) and VIDEOS[new["video_id"]]["publishAt"]
VIDEOS[state()["history"][0]["video_id"]]["privacyStatus"] = "public"
try:
    go(remake=1)
    raise AssertionError("a public lesson was replaced")
except SystemExit as e:
    assert "left as it is" in str(e)

v1 = state()["history"][0]["video_id"]               # a lesson that missed its time (someone made it unlisted) airs at 9:30 AM instead
VIDEOS[v1]["privacyStatus"] = "unlisted"
NOW[0] = max(NOW[0], dt.datetime.fromisoformat(state()["history"][0]["publish_at"]) + dt.timedelta(minutes=30))
assert go(remake=1) == 0
r1 = state()["history"][0]
assert r1["video_id"] != v1 and VIDEOS[v1]["privacyStatus"] == "private" and r1["slot"] != r1["publish_at"][:16] and "T09:30" in r1["publish_at"]
assert dt.datetime.fromisoformat(VIDEOS[r1["video_id"]]["publishAt"].replace("Z", "+00:00")) == dt.datetime.fromisoformat(r1["publish_at"])
v2, s2 = state()["history"][1]["video_id"], state()["history"][1]["short_id"]      # the owner takes a public lesson down to make it again
NOW[0] = max(NOW[0], dt.datetime.fromisoformat(state()["history"][1]["publish_at"]) + dt.timedelta(minutes=30))
VIDEOS[v2]["privacyStatus"] = VIDEOS[s2]["privacyStatus"] = "public"
assert go(remake=2, take_down=True) == 0
r2 = state()["history"][1]
assert r2["video_id"] != v2 and VIDEOS[v2]["privacyStatus"] == VIDEOS[s2]["privacyStatus"] == "private"
assert len({h["publish_at"] for h in state()["history"]}) == len(state()["history"]), "two lessons at the same time"
del VIDEOS[r2["video_id"]], VIDEOS[r2["short_id"]]                                 # the owner deleted it himself: it can still be made again
NOW[0] = max(NOW[0], dt.datetime.fromisoformat(r2["publish_at"]) + dt.timedelta(minutes=30))
assert go(remake=2, take_down=True) == 0 and VIDEOS[state()["history"][1]["video_id"]]["publishAt"]
free = dt.datetime(2026, 12, 23, 0, 10, tzinfo=NY)
assert main.extra_time(main.load_cfg(), free).hour == 9
assert main.extra_time(main.load_cfg(), free, ["2026-12-23T09:30:00-05:00"]) == dt.datetime(2026, 12, 23, 15, 30, tzinfo=NY)

# 6. library: 3 a day, unlisted, no "Day 1" in the title, and never before the best model has checked everything
LITE_ONLY[0], NOW[0] = True, dt.datetime(2026, 12, 23, 3, 30, tzinfo=NY)
for hour in (3, 7, 20):
    NOW[0] = dt.datetime(2026, 12, 23, hour, 30, tzinfo=NY)
    assert go(website=True) == 0 and "website_state.json" not in FILES, "an unchecked video went into the paid library"
LITE_ONLY[0] = False
for k in (1, 2, 3, 3):
    assert go(website=True) == 0 and len(state("website_state.json")["history"]) == k
lib = state("website_state.json")["history"]
assert [h["course"] for h in lib] == ["fundamentals", "pharm", "medsurg"] and len({h["curriculum_topic"] for h in lib}) == 3
NOW[0] = dt.datetime(2026, 12, 24, 3, 30, tzinfo=NY)
assert go(website=True) == 0 and len(state("website_state.json")["history"]) == 4
w = state("website_state.json")["history"][0]
assert VIDEOS[w["video_id"]]["privacyStatus"] == "unlisted" and "Next time" not in FILES["draft_website_1.json"] and not VIDEOS[w["video_id"]]["title"].startswith("Day")
done = []
for _ in range(sum(len(t) for _, t in curriculum.PROGRAM.values())):
    done.append(curriculum.library_topic(done)[1])
first = [t for c in curriculum.LIBRARY_FIRST for t in curriculum.PROGRAM[c][1]]
assert set(done[:len(first)]) == set(first) and len(set(done)) == len(done), "the library must fill the three first classes first, no topic twice"
started = []
watchdog.busy, watchdog.start = lambda *a: False, lambda *a: started.append(a)
at = lambda h, n: watchdog.website_missing(lambda: {"history": [{"date": "2026-12-23"}] * n}, dt.datetime(2026, 12, 23, h, 10, tzinfo=NY))
assert not at(8, 0) and not at(13, 1) and not at(19, 2) and not started
assert at(13, 0) and not at(19, 1) and len(started) == 2
assert go(website=True, remake=1) == 0 and state("website_state.json")["history"][0]["video_id"] != w["video_id"]

# 7. every slot has a watchdog check early enough to still make it (late start + a full lesson), summer and winter
import yaml  # noqa: E402
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
flows = [yaml.safe_load(open(os.path.join(root, ".github/workflows", f))) for f in os.listdir(os.path.join(root, ".github/workflows"))]
crons = [c["cron"] for f in flows if f["name"] == "Safety watchdog" for c in f[True]["schedule"]]
for month in (1, 7):
    for hour in watchdog.SLOT_HOURS:
        slot = dt.datetime(2027, month, 12, hour, tzinfo=NY)
        ok = False
        for c in crons:
            m, h = map(int, c.split()[:2])
            for day in (11, 12):
                late = dt.datetime(2027, month, day, h, m, tzinfo=dt.timezone.utc) + dt.timedelta(minutes=60)
                ok |= watchdog.next_slot(late) == slot and main.next_slot({"schedule": {"timezone": "America/New_York", "slots": main.OWNER_SLOTS}}, set(), late) == slot
        assert ok, f"no watchdog check can still save {slot}"

# 8. a run that died right after its upload is written down, never posted twice; someone else's video keeps its slot
LITE_ONLY[0], NOW[0] = False, dt.datetime(2026, 12, 26, 0, 30, tzinfo=NY)
assert go() == 0
kept = state()
last = kept["history"].pop()
FILES["state.json"] = json.dumps(kept)
n_videos = len(VIDEOS)
assert go() == 0
h = state()["history"]
assert h[-2]["video_id"] == last["video_id"] and h[-2]["slot"] == last["slot"] and h[-1]["n"] == last["n"] + 1 and len(VIDEOS) == n_videos + 2
VIDEOS["mine"] = {"title": "My own video", "publishAt": "2026-12-27T00:00:00Z", "privacyStatus": "private", "about": ""}
assert go() == 0 and state()["history"][-1]["slot"] == "2026-12-27T05:00"
FILES["state.json"] = json.dumps({"history": []})
try:
    go()
    raise AssertionError("started again from lesson 1")
except SystemExit as e:
    assert "missing" in str(e)
assert main.is_fatal("('invalid_grant: Token has been expired or revoked.')") and not main.is_fatal("Broken pipe")

# 9. the topic list itself
allt = [t for _, ts in curriculum.PROGRAM.values() for t in ts]
assert len(allt) == len(set(allt)), "a topic is in the program twice"
print("[flow] all good")
