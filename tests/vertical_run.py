"""The vertical edition and the Instagram poster: every corrected lesson fits 2:50 and ends on an answered question, the video
file is what Instagram accepts, captions keep the rules, and nothing is ever posted twice. No network."""
import datetime as dt
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import numpy as np  # noqa: E402
from engine import episode, google_io, instagram, lesson, main, vertical, voices  # noqa: E402


def quick(text, voice, speed=1.0, style="say"):          # as long as a real voice, but silent: the test stays short
    w = str(text).split()
    return np.zeros(int(voices.SR * max(0.6, len(w) * 0.36)), np.float32), [(x, i * 0.36, i * 0.36 + 0.33) for i, x in enumerate(w)]


voices.speak = quick

OUT = tempfile.mkdtemp()
tried = False
for path in sorted(glob.glob(os.path.join(ROOT, "fixes", "lesson_*.json"))):
    s = json.load(open(path))
    bible = lesson.new_bible(main.load_cfg()["show"])
    lesson.sync_patients(s, bible)
    main.prepare_pictures(s, bible, "x")
    ep = episode.Episode(s, bible, 24).build()
    v = vertical.Vertical(ep, s["youtube"].get("short_hook") or s["title"])
    assert 20 < v.total <= 170, (path, v.total)
    assert any(b["kind"] == "quiz" and v.a <= b["start"] and b["end"] <= v.z + 0.7 for b in ep.scenes), f"{path}: no answered question"
    for ln in (e for e in ep.events if e["kind"] == "line"):
        words = ln["text"].split()
        got = vertical.pages(words)
        assert [i for a, z in got for i in range(a, z)] == list(range(len(words))), "a caption lost words"
    steps = int(v.total / 6)
    for i in range(steps):
        f = v.frame(i * v.total / steps)
        assert f.shape == (1920, 1080, 3)
    if not tried:                       # one real file, checked against Instagram's rules
        tried = True
        wav, mp4 = os.path.join(OUT, "ep.wav"), os.path.join(OUT, "v.mp4")
        ep.write_audio(wav)
        v.render(wav, mp4, seconds=5)
        info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", mp4], capture_output=True, text=True).stdout)
        vid, aud = (next(x for x in info["streams"] if x["codec_type"] == k) for k in ("video", "audio"))
        assert (vid["codec_name"], vid["width"], vid["height"], vid["pix_fmt"], vid["r_frame_rate"]) == ("h264", 1080, 1920, "yuv420p", "24/1"), vid
        assert aud["codec_name"] == "aac" and int(aud["sample_rate"]) <= 48000
        head = open(mp4, "rb").read()
        assert head.index(b"moov") < head.index(b"mdat"), "the index must be at the front"
    print(f"[check] {os.path.basename(path)}: {v.total:.0f} s vertical OK")

# OWNER RULE: this is the standard format of every Short and Reel - the size, the safe areas and the length are locked, and no
# other way to make a Short exists
assert (vertical.VW, vertical.VH, vertical.STAGE_Y, vertical.LEFT, vertical.RIGHT, vertical.LIMIT) == (1080, 1920, 420, 55, 965, 170.0)
assert not hasattr(episode, "short") and not hasattr(episode, "short_window"), "the old cropped Short is back"
code = open(os.path.join(ROOT, "engine", "main.py")).read()
assert code.count("vertical_cut(ep, script, wav,") == 2 and code.count("post_short(yt, ep, script, wav,") == 2, "every Short goes through the vertical edition"

# captions: 5 hashtags on Instagram, 10 on Facebook, a home school in each, the way to YouTube, never too long
seen = {False: set(), True: set()}
F = instagram.facts({"title": "ER triage", "curriculum_topic": "ER triage: who gets seen first", "youtube": {
    "short_hook": "Who goes first?", "hashtags": ["#Triage", "#NCLEX"], "description": "You meet Mrs. Lee. " * 40}}, "abc123")
for n in range(60):
    for fb in (False, True):
        c = instagram.caption(F, n, fb)
        tags = re.findall(r"#\w+", c)
        assert len(tags) == (10 if fb else 5) == len(set(tags)) and len(c) <= 2200, c
        assert {"#ednurse", "#ernurse"} & set(tags) and {t for _, t in instagram.HOME} & set(tags), tags
        assert "YouTube" in c and "Columbia" in c and "NYU Rory Meyers" in c and "not affiliated" in c
        assert ("https://youtu.be/abc123" in c) == fb and (not fb or not any("instagram" in t for t in tags))
        seen[fb] |= set(tags)
for fb in (False, True):
    assert {t for _, t in instagram.SCHOOLS} | {t for _, t in instagram.HOME} | {"#newgradnurse", "#nursingstudent"} <= seen[fb], "a school never gets its turn"
tag = lambda topic: instagram.hashtags(instagram.facts({"title": topic}), 0)[0]
assert [tag(x) for x in ("Septic shock bundle", "Newborn care", "Insulin dosage", "Delegation", "Edema and fluid")] == [
    "#icunurse", "#laboranddeliverynurse", "#nursingpharmacology", "#nurseleader", "#medsurgnurse"]
old = instagram.old_facts({"n": 5, "caption": "Master ER Triage 🩺\n\nThree cases.\n\nAsk\n\nWay\n\n#a"}, [{"n": 5, "video_id": "v5", "title": "ER Triage"}])
assert (old["hook"], old["about"], old["video_id"]) == ("Master ER Triage", "Three cases.", "v5")

# the poster: two places, each posted once
FILES, IG, FB, MAIL, GONE = {}, [], [], [], []
MODE = {"ig": 0, "fb": 0}                     # 1 = refused, 2 = it did post, but the answer got lost


class Drive:
    def ensure_folder(self, n, p): return n
    def read_json(self, f, n, d): return json.loads(FILES[n]) if n in FILES else d
    def write_json(self, f, n, o): FILES[n] = json.dumps(o)
    def upload_file(self, f, p, n, m): return n
    def download(self, i, p): open(p, "wb").write(b"x")
    def delete(self, i): GONE.append(i)


def put(where, name, text):
    if MODE[name] != 1:
        where.append(text)
    if MODE[name]:
        raise RuntimeError(f"Meta {name}: 500")


def call(self, method, path, **k):
    if path == "me":
        return {"name": "Make Nursing Click", "id": "1", "instagram_business_account": {"id": "9", "username": "makenursingclick"}}
    if path == "9/media" and method == "GET":
        return {"data": [{"caption": c, "permalink": "old-link"} for c in IG]}
    if path == "1/videos" and method == "GET":
        return {"data": [{"description": c, "permalink_url": "/old"} for c in FB]}
    if path == "1/videos":
        put(FB, "fb", k["description"])
        return {"id": "f1"}
    if path == "f1":
        return {"status": {"video_status": "ready"}, "permalink_url": "/reel/1", "length": 150}
    if path == "9/media":
        self.text = k["caption"]
        return {"id": "c1"}
    if path == "c1":
        return {"status_code": "FINISHED"}
    if path == "9/media_publish":
        put(IG, "ig", self.text)
        return {"id": "p1"}
    return {"permalink": "https://www.instagram.com/reel/x/"}


ON = {}


class YouTube:
    def __init__(self, env): pass
    def status(self, vid): return {"privacyStatus": ON.get(vid, "public")}


google_io.YouTube = YouTube
google_io.Drive, google_io.send_email = Drive, lambda *a: MAIL.append(a)
instagram.Instagram.call, instagram.web_link, instagram.wipe = call, lambda p: "https://x/y.mp4", lambda: None
q = lambda: json.loads(FILES["instagram.json"])


def rest():                                   # pretend the last Reel went up long ago
    x = q()
    for p in x.get("posted", []):
        p["at"] = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=9)).isoformat()
    FILES["instagram.json"] = json.dumps(x)


now = dt.datetime.now(dt.timezone.utc)
S = lambda n: {"title": f"Lesson {n}", "youtube": {"short_hook": f"Hook number {n}"}}
os.environ.pop("META_MNC_TOKEN", None)
assert instagram.run() == 0 and instagram.run(check=True) == 1       # not connected: quiet, and the check says so
os.environ["META_MNC_TOKEN"] = "t"
for n, h in ((1, -30), (2, -20), (3, 5)):
    instagram.queue(Drive(), "f", S(n), n, "x.mp4", now + dt.timedelta(hours=h), f"yt{n}")
instagram.queue(Drive(), "f", S(2), 2, "x.mp4", now - dt.timedelta(hours=20))
assert [i["n"] for i in q()["waiting"]] == [1, 2, 3], "a lesson made again must replace its own Reel"
assert instagram.run() == 0 and (len(IG), len(FB)) == (1, 1) and GONE == ["reel_lesson_0001.mp4"]
assert "youtu.be/yt1" in FB[0] and "youtu.be" not in IG[0]
assert instagram.run() == 0 and len(IG) == 1, "two posts too close together"
rest(); MODE.update(ig=2, fb=0)               # Instagram's answer got lost, Facebook was fine
instagram.run()
assert (len(IG), len(FB)) == (2, 2) and q()["waiting"][0]["tries"] == 1 and list(q()["waiting"][0]["links"]) == ["facebook"]
MODE.update(ig=0)
instagram.run()
assert (len(IG), len(FB)) == (2, 2) and q()["posted"][-1]["links"]["instagram"] == "old-link", "posted twice"
rest(); instagram.run()
assert len(IG) == 2, "posted before its time"
instagram.queue(Drive(), "f", S(1), 1, "x.mp4", now)
assert [i["n"] for i in q()["waiting"]] == [3], "a posted lesson must not come back"
instagram.queue(Drive(), "f", S(4), 4, "x.mp4", now - dt.timedelta(hours=3)); MODE.update(fb=1)       # Facebook refuses, Instagram works
codes = [instagram.run() for _ in range(4)]
assert codes == [0, 0, 0, 1] and (len(IG), len(FB)) == (3, 2) and [i["n"] for i in q()["waiting"]] == [3] and len(MAIL) == 2, (codes, len(MAIL))
assert q()["posted"][-1]["n"] == 4 and list(q()["posted"][-1]["links"]) == ["instagram"]
# a private lesson never gets a post, and never blocks the next one
rest(); MODE.update(ig=0, fb=0); ON["yt6"] = "private"
for n in (6, 7):
    instagram.queue(Drive(), "f", S(n), n, "x.mp4", now - dt.timedelta(hours=9 - n), f"yt{n}")
instagram.run()
assert q()["posted"][-1]["n"] == 7 and [i["n"] for i in q()["waiting"]] == [6, 3], q()
# a lesson made again keeps the note that Instagram already has it
x = q(); x["waiting"][0]["links"] = {"instagram": "there"}; FILES["instagram.json"] = json.dumps(x); ON.clear(); rest()
instagram.queue(Drive(), "f", S(6), 6, "x.mp4", now - dt.timedelta(hours=3), "yt6b")
before = len(IG); instagram.run()
assert len(IG) == before and "youtu.be/yt6b" in FB[-1], "posted twice after a remake"
# the list was overwritten and forgot the post: the account itself is asked first
instagram.queue(Drive(), "f", S(8), 8, "x.mp4", now - dt.timedelta(hours=3), "yt8"); rest(); instagram.run()
FILES["instagram.json"] = json.dumps({"waiting": [{"n": 8, "file_id": "z", "tries": 0, "post_after": (now - dt.timedelta(hours=2)).isoformat(), "facts": instagram.facts(S(8), "yt8")}]})
before = (len(IG), len(FB)); instagram.run()
assert (len(IG), len(FB)) == before, "posted twice after the list was lost"
# every program topic gets the tags of its own unit
from engine import curriculum  # noqa: E402
unit = lambda topic, course: instagram.hashtags(instagram.facts({"title": "x", "curriculum_topic": topic, "classes": [course]}), 0, True)[0]
want = {"laboratory values": "#medsurgnurse", "Fundamentals of Nursing": "#medsurgnurse", "stages of labor": "#laboranddeliverynurse", "hypertension": "#cardiacnurse",
        "suicide risk assessment and safety": "#psychnurse", "placenta previa vs abruption": "#laboranddeliverynurse", "PTSD and trauma-informed care": "#psychnurse",
        "cancer basics": "#oncologynurse", "thyroid meds": "#nursingpharmacology", "stroke": "#ednurse", "congenital heart defects": "#pedsnurse"}
assert {k: unit(k, "") for k in want} == want, {k: unit(k, "") for k in want}
for course, (_, topics) in curriculum.PROGRAM.items():
    for topic in topics:
        for n in range(3):
            assert len(instagram.hashtags(instagram.facts({"title": "x", "curriculum_topic": topic, "classes": [course]}), n)) == 5
# the website's list of free lessons: only public ones, written once, again only after a change, never doubled
from engine import site  # noqa: E402
import datetime as _d, json as _j  # noqa: E402,E401
_now = _d.datetime(2026, 12, 23, 18, tzinfo=_d.timezone.utc)
_h = [{"n": 1, "video_id": "a" * 11, "title": "One", "classes": ["pharm"], "curriculum_topic": "beta blockers", "publish_at": "2026-12-22T05:00:00-05:00"},
      {"n": 2, "video_id": "b" * 11, "title": "Two", "classes": ["peds"], "curriculum_topic": "cystic fibrosis", "publish_at": "2026-12-24T05:00:00-05:00"},
      {"n": 3, "title": "no video"}, {"n": 4, "video_id": "c" * 11, "publish_at": "bad"}]
_rel, _sent = {}, []
class _R:
    def __init__(self, code, body=None): self.status_code, self._b, self.text = code, body, ""
    def json(self): return self._b
def _fake(method, url, **k):
    if method == "GET":
        return _R(200, _rel) if _rel else _R(404)
    if method == "DELETE":
        _rel["assets"] = [a for a in _rel["assets"] if a["id"] != url.split("/")[-1]]; return _R(204)
    if url == "/releases":
        _rel.update(upload_url="https://up/x{?name}", assets=[]); return _R(201, _rel)
    _sent.append((k["params"]["name"], _j.loads(k["data"]))); _rel["assets"].append({"id": k["params"]["name"], **k["params"]}); return _R(201, {})
_lib = [{"video_id": "SECRETSECRE", "title": "Day 1 · ADPIE", "course": "fundamentals", "curriculum_topic": "the nursing process (ADPIE)", "minutes": 14.8, "questions": 12,
         "pdf_file_id": "SECRETPDF", "mp4_file_id": "SECRETMP4", "big_idea": "SECRETANSWER", "replaced": ["SECRETOLD12"], "made": "2026-12-22T10:00:00+00:00"}]
_real, instagram._gh = instagram._gh, _fake
try:
    assert site.update(_h, _lib, _now) == 2 and [x["id"] for x in dict(_sent)["lessons.json"]] == ["a" * 11] and site.update(_h, _lib, _now) == 0
    assert dict(_sent)["library.json"][0]["title"] == "ADPIE" and "SECRET" not in _j.dumps(_sent), "a paid video's link must never be public"
    assert site.update(_h, _lib, _now + _d.timedelta(days=1)) == 1 and [x["id"] for x in dict(_sent)["lessons.json"]] == ["b" * 11, "a" * 11] and len(_rel["assets"]) == 2
    assert site.update(_h, [], _now + _d.timedelta(days=1)) == 0 and site.update([], [], _now) == 0
finally:
    instagram._gh = _real
print("[check] Instagram and Facebook all good")
