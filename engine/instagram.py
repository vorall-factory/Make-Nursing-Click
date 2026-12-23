"""Instagram Reels and Facebook videos for Make Nursing Click: every lesson's vertical edition (up to 2:50), posted by itself.

The lesson run saves the vertical video in Drive ("reels" folder) with its caption and time in instagram.json. The
"Instagram" workflow looks every hour and posts what is due:
  1. the video gets a public web link for a few minutes (branch "ig-media" of this repository, one file, wiped afterwards)
  2. Instagram fetches it from that link - its direct upload cuts off anything over about 30 seconds, the link does not
  3. the Facebook Page gets the same video, with the YouTube link to the full lesson
  4. both are noted down; before any second try the account is checked, so nothing is ever posted twice

One secret connects it: META_MNC_TOKEN, a never-expiring Facebook PAGE token of the Page the Instagram account is linked to.
The Page and the Instagram account are found from the token.

python -m engine.instagram            # post what is due
python -m engine.instagram --check    # prove the connection works (posts nothing)
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import os
import re
import subprocess
import tempfile
import time
import uuid

import requests
import yaml

from . import google_io

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = "https://graph.facebook.com/v27.0"
QUEUE = "instagram.json"
KEEP = 9                       # reels waiting at most (3 days); older ones make room
STALE_DAYS = 4
TRIES = 4
APART_H = 2.5                  # never two Reels closer together than this
BRANCH = "ig-media"

# ------------------------------------------------------------------ captions and hashtags
# OWNER RULE (Dec 22, 2026): strong nursing hashtags on both Instagram and Facebook - the major nursing schools and top programs,
# and the popular ones nurses follow (new grad nurse, ED nurse ...) - and always the way to YouTube.
# Instagram allows 5 hashtags per Reel (since Dec 2025); Facebook has no limit, but long walls read as spam, so it gets 10.
# The sets rotate from lesson to lesson so every school and every tag gets its turn. The schools are also named in the text,
# because search reads the caption. One school of each set is always Columbia or NYU.
IG_TAGS, FB_TAGS = 5, 10
HOME = [("Columbia University School of Nursing (CUMC)", "#columbianursing"), ("NYU Rory Meyers College of Nursing", "#nyunursing"),
        ("Columbia University School of Nursing (CUMC)", "#cumc"), ("NYU Rory Meyers College of Nursing", "#nyumeyers")]
SCHOOLS = [("Johns Hopkins", "#hopkinsnursing"), ("Yale", "#yalenursing"), ("Penn", "#pennnursing"), ("Duke", "#dukenursing"),
           ("Emory", "#emorynursing"), ("UCSF", "#ucsfnursing"), ("Michigan", "#umichnursing"), ("Vanderbilt", "#vanderbiltnursing"),
           ("UNC", "#uncnursing"), ("Rush", "#rushnursing"), ("Boston College", "#bcnursing"), ("Villanova", "#villanovanursing"),
           ("Ohio State", "#osunursing"), ("Pitt", "#pittnursing"), ("Hunter-Bellevue", "#hunternursing")]
PEOPLE = ["#nursingstudent", "#newgradnurse", "#nursingschool", "#futurenurse", "#studentnurse", "#newnurse", "#nursingstudents"]
POPULAR = ["#nurselife", "#nursesofinstagram", "#registerednurse", "#rnlife", "#nurses", "#futurern"]
EXAM = ["#nclex", "#nclexprep", "#nclexrn", "#nclexreview"]
# the unit the lesson belongs to -> what those nurses follow (the first match wins)
UNITS = [(r"triage|emergency|\ber\b|\bed\b|trauma|stroke|overdose|anaphyla", ["#ednurse", "#ernurse"]),
         (r"pregnan|labor|postpartum|newborn|fetal|preeclampsia|obstetric|maternity", ["#laboranddeliverynurse", "#obnurse"]),
         (r"pediatric|child|infant|toddler", ["#pedsnurse", "#pediatricnurse"]),
         (r"psych|mental|schizo|bipolar|depress|anxiety|alcohol withdrawal", ["#psychnurse", "#mentalhealthnurse"]),
         (r"\bicu\b|ventilat|shock|sepsis|septic|\bards\b|intubat|critical care|code blue|cardiac arrest", ["#icunurse", "#criticalcarenurse"]),
         (r"heart|cardiac|ecg|ekg|rhythm|telemetry|infarction|angina|potassium", ["#cardiacnurse", "#telemetrynurse"]),
         (r"drug|medication|dosage|insulin|heparin|pharm|antibiotic|opioid", ["#nursingpharmacology", "#pharmacology"]),
         (r"surg|post-op|postop|drain|wound|ostomy", ["#medsurgnurse", "#surgicalnurse"])]
OTHER_UNIT = ["#medsurgnurse", "#bedsidenurse"]
PLAIN = set(PEOPLE + POPULAR + EXAM) | {"#makenursingclick", "#shorts", "#nursing", "#nurse", "#reels"}


def facts(script: dict, video_id: str = "") -> dict:
    """What a caption needs, kept with the waiting video, so captions are always written by the newest rules."""
    yt = script.get("youtube") or {}
    return {"hook": str(yt.get("short_hook") or script.get("title") or "").strip().rstrip("."), "title": str(script.get("title") or ""),
            "about": str(yt.get("description") or "").strip().split("\n")[0][:600], "video_id": video_id,
            "topic": str(script.get("curriculum_topic") or script.get("topic") or ""), "tags": [str(t) for t in yt.get("hashtags") or []][:6]}


def schools(n: int, more: int) -> list[tuple[str, str]]:
    """Columbia or NYU plus `more` others; the others move on with every lesson."""
    return [HOME[n % len(HOME)]] + [SCHOOLS[(n * more + i) % len(SCHOOLS)] for i in range(more)]


def hashtags(f: dict, n: int, facebook: bool = False) -> list[str]:
    text = f"{f['topic']} {f['title']} {f['hook']}".lower()
    unit = next((tags for rule, tags in UNITS if re.search(rule, text)), OTHER_UNIT)
    own = ["#" + re.sub(r"[^a-z0-9]", "", t.lower()) for t in f["tags"]]
    topic = [t for t in own if 3 < len(t) <= 26 and t not in PLAIN and t not in unit]
    if facebook:
        want = [*topic[:1], *unit, "#newgradnurse", PEOPLE[n % len(PEOPLE)], EXAM[n % len(EXAM)], *[t for _, t in schools(n, 3)],
                "#nursingstudent", *[t for t in POPULAR[n % 3:] if "instagram" not in t]]
        return list(dict.fromkeys(want))[:FB_TAGS]
    wide = (PEOPLE + POPULAR)[n % len(PEOPLE + POPULAR)]
    want = [unit[n % len(unit)], wide, EXAM[n % len(EXAM)], *[t for _, t in schools(n, 1)], "#nursingstudent"]
    return list(dict.fromkeys(want))[:IG_TAGS]


def caption(f: dict, n: int, facebook: bool = False) -> str:
    about = ""
    for s in re.split(r"(?<=[.!?])\s+", f["about"]):                 # whole sentences only
        if len(about) + len(s) > 230:
            break
        about = (about + " " + s).strip()
    asks = ["Did you get it right? Tell us your answer in the comments. 👇", "Which answer did you pick, A, B, C or D? Comment below. 👇",
            "Save this for your next exam, and send it to your study group. 📌", "Tag a classmate who needs this before the next exam. 👇"]
    if facebook and f["video_id"]:
        way = f"▶️ Watch the FULL lesson free on YouTube: https://youtu.be/{f['video_id']}"
    elif facebook:
        way = "▶️ The FULL lesson is free on YouTube. Search \"Make Nursing Click\"."
    else:
        way = "▶️ The FULL lesson is free on YouTube. Tap the link in our bio, or search \"Make Nursing Click\" on YouTube."
    names = [x for x, _ in schools(n, 3)]
    other = HOME[(n + 1) % len(HOME)][0]
    text = "\n\n".join(x for x in [
        f"{f['hook']} 🩺", about.replace("In this video, you", "You").replace("in this video", "in this lesson"), way if facebook else "",
        asks[n % len(asks)], "" if facebook else way,
        f"🎓 For nursing students and new grad nurses everywhere: {names[0]}, {other}, {', '.join(names[1:])}, and every nursing program "
        "getting ready for the NCLEX.",
        "Independent study channel, not affiliated with any school or with NCSBN. Made with AI tools, for study only.",
        " ".join(hashtags(f, n, facebook))] if x)
    return text[:2150]


# ------------------------------------------------------------------ the queue (filled by the lesson run)
def _reels(drive, folder: str) -> str:
    return drive.ensure_folder("reels", folder)


def clear(drive, items: list):
    """Removes the videos of Reels that are done or too old, so Drive never fills up."""
    for i in items:
        try:
            drive.delete(i["file_id"])
        except Exception:
            pass


def queue(drive, folder: str, script: dict, n: int, path: str, slot: dt.datetime, video_id: str = "") -> dict:
    """Saves the vertical video for Instagram and Facebook: it goes up an hour after the lesson is public. A lesson made again replaces its
    own waiting Reel."""
    fid = drive.upload_file(_reels(drive, folder), path, f"reel_lesson_{n:04d}.mp4", "video/mp4")
    q = drive.read_json(folder, QUEUE, {}) or {}
    items = [i for i in q.get("waiting", []) if i.get("n") != n]
    if any(d.get("n") == n for d in q.get("posted", [])):
        print(f"[instagram] lesson {n} was posted before - not queued again")
        return q
    items.append({"n": n, "file_id": fid, "facts": facts(script, video_id), "tries": 0,
                  "post_after": (slot + dt.timedelta(hours=1)).astimezone(dt.timezone.utc).isoformat()})
    items.sort(key=lambda i: i["post_after"])
    clear(drive, items[:-KEEP])
    q["waiting"] = items[-KEEP:]
    drive.write_json(folder, QUEUE, q)
    print(f"[instagram] Reel of lesson {n} is waiting for {slot + dt.timedelta(hours=1):%a %b %d %I:%M %p}")
    return q


# ------------------------------------------------------------------ Meta
class Instagram:
    def __init__(self, token: str):
        self.token = token
        me = self.call("GET", "me", fields="id,name,instagram_business_account{id,username}")
        ig = me.get("instagram_business_account") or {}
        self.page_id = me.get("id", "")
        self.page, self.id, self.name = me.get("name", ""), ig.get("id"), ig.get("username", "")
        if not self.id:
            raise RuntimeError(f"the token opens \"{self.page}\", but no Instagram account is linked to it. Use the PAGE token of the "
                               "Make Nursing Click Facebook Page, and link the Instagram account to that Page")
        plain = re.sub(r"[^a-z]", "", (self.page + self.name).lower())
        if "nursingclick" not in plain and "makenursing" not in plain:      # never post on another channel's account
            raise RuntimeError(f"the token opens Page \"{self.page}\" / @{self.name}, not Make Nursing Click")

    def call(self, method: str, path: str, host: str = API, **params) -> dict:
        args = params | {"access_token": self.token}
        r = requests.request(method, f"{host}/{path}", timeout=120, **({"params": args} if method == "GET" else {"data": args}))
        if r.status_code >= 400:
            raise RuntimeError(f"Meta {path.split('/')[-1]}: {r.status_code} {r.text[:400]}".replace(self.token, "***"))
        return r.json()

    def find(self, text: str) -> str | None:
        """The link of a recent post with this caption, or None."""
        head = " ".join(text.split())[:80]
        for m in self.call("GET", f"{self.id}/media", fields="caption,permalink", limit=12).get("data", []):
            if " ".join(str(m.get("caption") or "").split()).startswith(head):
                return m.get("permalink") or "posted"
        return None

    def reel(self, url: str, text: str) -> str:
        c = self.call("POST", f"{self.id}/media", media_type="REELS", video_url=url, caption=text, share_to_feed="true", thumb_offset=1500)
        for _ in range(90):                          # Instagram fetches and checks the video first
            st = self.call("GET", c["id"], fields="status_code,status")
            if st.get("status_code") == "FINISHED":
                break
            if st.get("status_code") in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"Instagram could not take the video: {st.get('status')}")
            time.sleep(10)
        else:
            raise RuntimeError("Instagram was still working on the video after 15 minutes")
        pid = self.call("POST", f"{self.id}/media_publish", creation_id=c["id"])["id"]
        try:
            return self.call("GET", pid, fields="permalink").get("permalink") or pid
        except Exception:
            return pid

    # -- the Facebook Page (the same video; every video on Facebook is a Reel now). The Reels-only upload stops at 90 seconds, the
    #    general one takes the whole 2:50
    def find_facebook(self, text: str) -> str | None:
        head = " ".join(text.split())[:80]
        for v in self.call("GET", f"{self.page_id}/videos", fields="description,permalink_url", limit=12).get("data", []):
            if " ".join(str(v.get("description") or "").split()).startswith(head):
                return fb_link(v.get("permalink_url")) or "posted"
        return None

    def facebook(self, url: str, title: str, text: str, hidden: bool = False) -> tuple[str, str]:
        """Posts the video on the Page. Returns (video id, link) once Facebook has fetched and checked it."""
        extra = {"published": "false"} if hidden else {}
        vid = self.call("POST", f"{self.page_id}/videos", host="https://graph-video.facebook.com/v27.0", file_url=url, title=title[:200],
                        description=text, **extra)["id"]
        for _ in range(90):
            v = self.call("GET", vid, fields="status,permalink_url,length")
            st = (v.get("status") or {}).get("video_status")
            if st == "ready":
                print(f"[facebook] video ready, {float(v.get('length') or 0):.0f} s")
                return vid, fb_link(v.get("permalink_url")) or vid
            if st in ("error", "expired"):
                raise RuntimeError(f"Facebook could not take the video: {str(v.get('status'))[:300]}")
            time.sleep(10)
        raise RuntimeError("Facebook was still working on the video after 15 minutes")


def fb_link(path) -> str:
    return "" if not path else path if str(path).startswith("http") else f"https://www.facebook.com{path}"


# ------------------------------------------------------------------ a web link for a few minutes
def _push(folder: str, message: str):
    run = lambda *a: subprocess.run(["git", "-C", folder, *a], check=True, capture_output=True, text=True)
    repo, tok = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"]
    run("init", "-q", "-b", BRANCH)
    run("add", "-A")
    run("-c", "user.name=Make Nursing Click bot", "-c", "user.email=noreply@github.com", "commit", "-q", "--allow-empty", "-m", message)
    try:
        run("push", "-q", "-f", f"https://x-access-token:{tok}@github.com/{repo}.git", f"HEAD:{BRANCH}")
    except subprocess.CalledProcessError as e:
        raise RuntimeError("could not make the web link: " + (e.stderr or "")[-300:].replace(tok, "***")) from None


def web_link(path: str) -> str:
    """Puts the video on its own branch (a new name every time) and returns the public link once it answers."""
    if os.path.getsize(path) > 95 * 1024 * 1024:
        raise RuntimeError("the vertical video is over 95 MB")
    name = f"{uuid.uuid4().hex}.mp4"
    with tempfile.TemporaryDirectory() as d:
        os.replace(path, os.path.join(d, name)) if os.stat(path).st_dev == os.stat(d).st_dev else subprocess.run(["cp", path, os.path.join(d, name)], check=True)
        size = os.path.getsize(os.path.join(d, name))
        _push(d, "Reel on its way to Instagram (wiped right after)")
    url = f"https://raw.githubusercontent.com/{os.environ['GITHUB_REPOSITORY']}/{BRANCH}/{name}"
    for _ in range(20):
        r = requests.head(url, timeout=30, headers={"Accept-Encoding": "identity"})
        if r.status_code == 200 and int(r.headers.get("content-length", 0)) == size:
            return url
        time.sleep(6)
    raise RuntimeError("the web link did not answer")


def wipe():
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, "README.md"), "w") as f:
            f.write("Holds one video for a few minutes while Instagram fetches it. Always safe to delete.\n")
        _push(d, "Empty")


# ------------------------------------------------------------------ one run
def due(q: dict, now: dt.datetime) -> dict | None:
    when = dt.datetime.fromisoformat
    last = max((when(p["at"]) for p in q.get("posted", []) if p.get("at")), default=None)
    if last and now - last < dt.timedelta(hours=APART_H):
        return None
    ready = [i for i in q.get("waiting", []) if when(i["post_after"]) <= now]
    return ready[0] if ready else None


def run(check: bool = False) -> int:
    cfg = yaml.safe_load(open(os.path.join(ROOT, "config.yaml")))
    token = os.environ.get("META_MNC_TOKEN", "").strip()
    if check and os.environ.get("GITHUB_TOKEN"):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "test.mp4")
            with open(path, "wb") as f:
                f.write(os.urandom(200_000))
            web_link(path)
            wipe()
        print("[instagram] the web link works")
    if not token:
        print("[instagram] not connected yet (the secret META_MNC_TOKEN is missing) - nothing to do")
        return 1 if check else 0
    now = dt.datetime.now(dt.timezone.utc)
    if check:
        ig = Instagram(token)
        info = {}
        try:
            info = ig.call("GET", "debug_token", input_token=token).get("data", {})
        except Exception as e:
            print(f"[instagram] could not read the token's details: {str(e)[:150]}")
        print(f"[instagram] Page \"{ig.page}\" -> @{ig.name}: connected")
        bad = {"instagram_basic", "instagram_content_publish", "pages_show_list", "pages_read_engagement", "pages_manage_posts"} - set(info.get("scopes") or [])
        if info.get("scopes") and bad:
            print("[instagram] PROBLEM: the token is missing these permissions:", ", ".join(sorted(bad)))
            return 1
        if info.get("expires_at"):
            print(f"[instagram] PROBLEM: the token stops working on {dt.datetime.fromtimestamp(info['expires_at'], dt.timezone.utc):%b %d, %Y} - "
                  "make the never-expiring Page token")
            return 1
        print("[instagram] ready to post")
        return 0

    drive = google_io.Drive()
    folder = drive.ensure_folder(cfg["drive_folder"], "root")
    q = drive.read_json(folder, QUEUE, {}) or {}
    old = [i for i in q.get("waiting", []) if now - dt.datetime.fromisoformat(i["post_after"]) > dt.timedelta(days=STALE_DAYS)]
    item = due(dict(q, waiting=[i for i in q.get("waiting", []) if i not in old]), now)

    def save(links: dict | None = None, tried: bool = False):
        """Reads the list again first: a lesson run may have added a video in the meantime. A video leaves the list when both
        places have it, or after the last try."""
        fresh = drive.read_json(folder, QUEUE, {}) or {}
        gone = {i["n"] for i in old}
        for i in fresh.get("waiting", []):
            if item and i["n"] == item["n"]:
                i["links"] = (i.get("links") or {}) | (links or {})
                i["tries"] = i.get("tries", 0) + (1 if tried else 0)
                if len(i["links"]) == 2 or i["tries"] >= TRIES:
                    gone.add(i["n"])
                    if i["links"]:
                        fresh["posted"] = (fresh.get("posted", []) + [{"n": i["n"], "at": now.isoformat(), "links": i["links"]}])[-60:]
        fresh["waiting"] = [i for i in fresh.get("waiting", []) if i["n"] not in gone]
        drive.write_json(folder, QUEUE, fresh)

    if not item:
        if old:
            save()
            clear(drive, old)
        print(f"[instagram] nothing due ({len(q.get('waiting', []))} waiting)")
        return 0
    n, links, wrong, login = item["n"], dict(item.get("links") or {}), [], False
    f = item.get("facts") or old_facts(item, (drive.read_json(folder, "state.json", {}) or {}).get("history", []))
    try:
        meta = Instagram(token)
        words = {"instagram": caption(f, n), "facebook": caption(f, n, facebook=True)}
        if item.get("tries"):                         # an earlier try may have gone through after all
            for place, look in (("instagram", meta.find), ("facebook", meta.find_facebook)):
                if place not in links and (there := look(words[place])):
                    print(f"[{place}] an earlier try did post it")
                    links[place] = there
                    save({place: there})
        if len(links) < 2:
            with tempfile.TemporaryDirectory() as d:
                path = os.path.join(d, "reel.mp4")
                drive.download(item["file_id"], path)
                try:
                    url = web_link(path)
                    for place in ("instagram", "facebook"):        # one failing never stops the other
                        if place in links:
                            continue
                        try:
                            links[place] = meta.reel(url, words[place]) if place == "instagram" else meta.facebook(url, f["hook"], words[place])[1]
                            save({place: links[place]})
                            print(f"[{place}] posted lesson {n}: {links[place]}")
                        except Exception as e:
                            print(f"[{place}] lesson {n} did not post: {e}")
                            wrong.append(f"{place.title()}: {e}")
                finally:
                    try:
                        wipe()
                    except Exception as e:
                        print("[instagram] the web link could not be wiped:", str(e)[:150])
    except Exception as e:
        print(f"[instagram] lesson {n} did not post: {e}")
        wrong.append(str(e))
    if not wrong:
        clear(drive, old + [item])
        return 0
    save(tried=True)
    tries, text = item.get("tries", 0) + 1, "\n".join(wrong)
    login = "OAuthException" in text or "the token opens" in text
    if tries >= TRIES:
        clear(drive, [item])
    if tries in (2, TRIES) or (login and tries == 1):
        google_io.send_email(cfg["alert_email"], "Make Nursing Click: Instagram / Facebook needs attention",
                             f"<p>The vertical video of lesson {n} did not post everywhere (try {tries} of {TRIES}).</p><pre>{html.escape(text[:1200])}</pre>"
                             + ("<p>The Facebook login (secret META_MNC_TOKEN) may have to be renewed.</p>" if login else ""))
    return 0 if tries < TRIES else 1


def old_facts(item: dict, history: list) -> dict:
    """A video that was saved before captions were written at posting time (lesson 5): its own caption and the lesson list."""
    parts = str(item.get("caption") or "").split("\n\n")
    h = next((x for x in history if x.get("n") == item["n"]), {})
    return {"hook": parts[0].replace("🩺", "").strip(), "about": parts[1] if len(parts) > 3 else "", "title": h.get("title", ""),
            "video_id": h.get("video_id", ""), "topic": h.get("curriculum_topic", ""), "tags": []}


def try_facebook() -> int:
    """Sends a hidden 2:50 test video to the Page, checks that Facebook keeps its full length, and removes it again."""
    import imageio_ffmpeg
    meta = Instagram(os.environ["META_MNC_TOKEN"].strip())
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "t.mp4")
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=1080x1920:r=24:d=170", "-f", "lavfi",
                        "-i", "sine=f=330:d=170", "-c:v", "libx264", "-preset", "veryfast", "-b:v", "900k", "-pix_fmt", "yuv420p", "-g", "48", "-c:a", "aac",
                        "-shortest", "-movflags", "+faststart", path], check=True)
        try:
            vid, link = meta.facebook(web_link(path), "Hidden test", "Hidden test of the bot", hidden=True)
        finally:
            wipe()
    v = meta.call("GET", vid, fields="length,published")
    print(f"[facebook] hidden test: {float(v.get('length', 0)):.0f} s, published: {v.get('published')}")
    meta.find_facebook("nothing like this")
    print("[facebook] the list of videos can be read")
    print("[facebook] test video removed:", meta.call("DELETE", vid))
    return 0 if float(v.get("length", 0)) > 165 else 1


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--check", action="store_true")
    p.add_argument("--try-facebook", action="store_true")
    a = p.parse_args()
    raise SystemExit(try_facebook() if a.try_facebook else run(a.check))
