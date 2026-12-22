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

# captions: 5 hashtags at most, a school among them, the way to YouTube, never too long
seen = set()
for n in range(40):
    c = instagram.caption({"title": "T", "curriculum_topic": "Sepsis care", "youtube": {"short_hook": "Fever and confusion?", "hashtags": ["#Sepsis", "#NCLEX"],
                                                                                       "description": "You meet Mrs. Lee. " * 40}}, n)
    tags = re.findall(r"#\w+", c)
    assert len(tags) == 5 == len(set(tags)) and "#sepsis" in tags and len(c) <= 2200, c
    assert "YouTube" in c and "Columbia" in c and "NYU Rory Meyers" in c and "not affiliated" in c
    seen |= set(tags)
assert {"#columbianursing", "#cumc", "#nyunursing", "#rorymeyers", "#newgradnurse", "#nursingstudent"} <= seen
assert len(re.findall(r"#\w+", instagram.caption({"title": "T"}, 1))) == 5

# the poster
FILES, POSTS, MAIL, GONE = {}, [], [], []
MODE = {"fail": 0}


class Drive:
    def ensure_folder(self, n, p): return n
    def read_json(self, f, n, d): return json.loads(FILES[n]) if n in FILES else d
    def write_json(self, f, n, o): FILES[n] = json.dumps(o)
    def upload_file(self, f, p, n, m): return n
    def download(self, i, p): open(p, "wb").write(b"x")
    def delete(self, i): GONE.append(i)


def call(self, method, path, **k):
    if path == "me":
        return {"name": "Make Nursing Click", "id": "1", "instagram_business_account": {"id": "9", "username": "makenursingclick"}}
    if path == "9/media" and method == "GET":
        return {"data": [{"caption": c, "permalink": "old-link"} for c in POSTS]}
    if path == "9/media":
        self.text = k["caption"]
        return {"id": "c1"}
    if path == "c1":
        return {"status_code": "FINISHED"}
    if path == "9/media_publish":
        if MODE["fail"] != 1:                # 2 = it did post, but the answer got lost
            POSTS.append(self.text)
        if MODE["fail"]:
            raise RuntimeError("Instagram media_publish: 500")
        return {"id": "p1"}
    return {"permalink": "https://www.instagram.com/reel/x/"}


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
    instagram.queue(Drive(), "f", S(n), n, "x.mp4", now + dt.timedelta(hours=h))
instagram.queue(Drive(), "f", S(2), 2, "x.mp4", now - dt.timedelta(hours=20))
assert [i["n"] for i in q()["waiting"]] == [1, 2, 3], "a lesson made again must replace its own Reel"
assert instagram.run() == 0 and len(POSTS) == 1 and GONE == ["reel_lesson_0001.mp4"]
assert instagram.run() == 0 and len(POSTS) == 1, "two Reels too close together"
rest(); MODE["fail"] = 2
instagram.run()
assert len(POSTS) == 2 and q()["waiting"][0]["tries"] == 1
MODE["fail"] = 0
instagram.run()
assert len(POSTS) == 2 and q()["posted"][-1] == dict(q()["posted"][-1], n=2, link="old-link"), "posted twice"
rest(); instagram.run()
assert len(POSTS) == 2, "posted before its time"
instagram.queue(Drive(), "f", S(1), 1, "x.mp4", now)
assert [i["n"] for i in q()["waiting"]] == [3], "a posted lesson must not come back"
instagram.queue(Drive(), "f", S(4), 4, "x.mp4", now - dt.timedelta(hours=3)); MODE["fail"] = 1
codes = [instagram.run() for _ in range(4)]
assert codes == [0, 0, 0, 1] and [i["n"] for i in q()["waiting"]] == [3] and len(MAIL) == 2, (codes, len(MAIL))
print("[check] Instagram all good")
