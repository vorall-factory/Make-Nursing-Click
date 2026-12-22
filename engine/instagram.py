"""Instagram Reels for Make Nursing Click: every lesson's vertical edition (up to 2:50), posted by itself.

The lesson run saves the vertical video in Drive ("reels" folder) with its caption and time in instagram.json. The
"Instagram" workflow looks every hour and posts what is due:
  1. the video gets a public web link for a few minutes (branch "ig-media" of this repository, one file, wiped afterwards)
  2. Instagram fetches it from that link - its direct upload cuts off anything over about 30 seconds, the link does not
  3. the Reel is published and noted down; before any second try the account is checked, so nothing is ever posted twice

One secret connects it: META_MNC_TOKEN, a never-expiring Facebook PAGE token of the Page the Instagram account is linked to.
The Page and the Instagram account are found from the token.

python -m engine.instagram            # post what is due
python -m engine.instagram --check    # prove the connection works (posts nothing)
"""
from __future__ import annotations

import argparse
import datetime as dt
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

# ------------------------------------------------------------------ the caption
# OWNER RULE: reach nursing students and new grad nurses, above all at Columbia (CUMC) and NYU Rory Meyers, and lead them to
# YouTube. Instagram allows 5 hashtags per Reel (since Dec 2025), so the sets rotate from Reel to Reel; the schools are also
# named in the text, because Instagram search reads the caption.
MAX_TAGS = 5
SCHOOLS = [("#columbianursing", "#nyunursing"), ("#cumc", "#rorymeyers"), ("#nyumeyers", "#columbiauniversity"), ("#nyunursing", "#cumc")]
PEOPLE = ["#nursingstudent", "#newgradnurse", "#studentnurse", "#nursingschool", "#futurenurse", "#newnurse", "#bsnstudent"]
EXAM = ["#nclexprep", "#nclexrn", "#nclex", "#nextgennclex"]
PLAIN = {t.lower() for t in PEOPLE + EXAM} | {"#makenursingclick", "#shorts", "#nursing", "#nurse", "#nurses"}


def hashtags(script: dict, n: int) -> list[str]:
    """Five tags: the topic, who it is for, the exam, and two schools."""
    own = ["#" + re.sub(r"[^A-Za-z0-9]", "", str(t)) for t in (script.get("youtube") or {}).get("hashtags") or []]
    topic = next((t for t in own if 3 < len(t) <= 26 and t.lower() not in PLAIN), None)
    if not topic:
        words = re.findall(r"[a-z]{4,}", str(script.get("curriculum_topic") or script.get("topic") or "").lower())
        topic = "#" + "".join(words[:2]) if words else "#medsurg"
    want = [topic.lower(), PEOPLE[n % len(PEOPLE)], EXAM[n % len(EXAM)], *SCHOOLS[n % len(SCHOOLS)]]
    return list(dict.fromkeys(want))[:MAX_TAGS]


def caption(script: dict, n: int) -> str:
    yt = script.get("youtube") or {}
    hook = str(yt.get("short_hook") or script.get("title") or "").strip().rstrip(".")
    first = re.split(r"(?<=[.!?])\s+", str(yt.get("description") or "").strip().split("\n")[0])
    about = ""
    for s in first:                                   # whole sentences only
        if len(about) + len(s) > 230:
            break
        about = (about + " " + s).strip()
    asks = ["Did you get it right? Tell us your answer in the comments. 👇", "Which answer did you pick, A, B, C or D? Comment below. 👇",
            "Save this for your next exam, and send it to your study group. 📌", "Tag a classmate who needs this before the next exam. 👇"]
    text = "\n\n".join(x for x in [
        f"{hook} 🩺",
        about.replace("In this video, you", "You").replace("in this video", "in this lesson"),
        asks[n % len(asks)],
        "▶️ The FULL lesson is free on YouTube. Tap the link in our bio, or search \"Make Nursing Click\" on YouTube.",
        "🎓 For nursing students and new grad nurses at Columbia University School of Nursing (CUMC), NYU Rory Meyers College of "
        "Nursing, and every nursing program getting ready for the NCLEX.",
        "Independent study channel, not affiliated with any school or with NCSBN. Made with AI tools, for study only.",
        " ".join(hashtags(script, n))] if x)
    return text.replace("#shorts", "")[:2150]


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


def queue(drive, folder: str, script: dict, n: int, path: str, slot: dt.datetime) -> dict:
    """Saves the vertical video for Instagram: it goes up an hour after the lesson is public. A lesson made again replaces its
    own waiting Reel."""
    fid = drive.upload_file(_reels(drive, folder), path, f"reel_lesson_{n:04d}.mp4", "video/mp4")
    q = drive.read_json(folder, QUEUE, {}) or {}
    items = [i for i in q.get("waiting", []) if i.get("n") != n]
    if any(d.get("n") == n for d in q.get("posted", [])):
        print(f"[instagram] lesson {n} was posted before - not queued again")
        return q
    items.append({"n": n, "file_id": fid, "caption": caption(script, n), "tries": 0,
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
        self.page, self.id, self.name = me.get("name", ""), ig.get("id"), ig.get("username", "")
        if not self.id:
            raise RuntimeError(f"the token opens \"{self.page}\", but no Instagram account is linked to it. Use the PAGE token of the "
                               "Make Nursing Click Facebook Page, and link the Instagram account to that Page")
        plain = re.sub(r"[^a-z]", "", (self.page + self.name).lower())
        if "nursingclick" not in plain and "makenursing" not in plain:      # never post on another channel's account
            raise RuntimeError(f"the token opens Page \"{self.page}\" / @{self.name}, not Make Nursing Click")

    def call(self, method: str, path: str, **params) -> dict:
        args = params | {"access_token": self.token}
        r = requests.request(method, f"{API}/{path}", timeout=120, **({"params": args} if method == "GET" else {"data": args}))
        if r.status_code >= 400:
            raise RuntimeError(f"Instagram {path.split('/')[-1]}: {r.status_code} {r.text[:400]}".replace(self.token, "***"))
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
        bad = {"instagram_basic", "instagram_content_publish", "pages_show_list", "pages_read_engagement"} - set(info.get("scopes") or [])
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

    def save(done: dict | None = None, tried: bool = False):
        """Reads the list again first: a lesson run may have added a Reel in the meantime."""
        fresh = drive.read_json(folder, QUEUE, {}) or {}
        gone = {i["n"] for i in old} | ({done["n"]} if done else set())
        fresh["waiting"] = [i for i in fresh.get("waiting", []) if i["n"] not in gone]
        for i in fresh["waiting"]:
            if tried and i["n"] == item["n"]:
                i["tries"] = i.get("tries", 0) + 1
                if i["tries"] >= TRIES:
                    fresh["waiting"] = [x for x in fresh["waiting"] if x is not i]
                    break
        if done:
            fresh["posted"] = (fresh.get("posted", []) + [done])[-60:]
        drive.write_json(folder, QUEUE, fresh)

    if not item:
        if old:
            save()
            clear(drive, old)
        print(f"[instagram] nothing due ({len(q.get('waiting', []))} waiting)")
        return 0
    try:
        ig = Instagram(token)
        link = ig.find(item["caption"]) if item.get("tries") else None       # an earlier try may have gone through after all
        if link:
            print("[instagram] an earlier try did post it")
        else:
            with tempfile.TemporaryDirectory() as d:
                path = os.path.join(d, "reel.mp4")
                drive.download(item["file_id"], path)
                try:
                    link = ig.reel(web_link(path), item["caption"])
                finally:
                    try:
                        wipe()
                    except Exception as e:
                        print("[instagram] the web link could not be wiped:", str(e)[:150])
        save(done={"n": item["n"], "at": now.isoformat(), "link": link})
        print(f"[instagram] posted lesson {item['n']}: {link}")
        clear(drive, old + [item])
        return 0
    except Exception as e:
        print(f"[instagram] lesson {item['n']} did not post: {e}")
        save(tried=True)
        tries = item.get("tries", 0) + 1
        login = "OAuthException" in str(e) or "the token opens" in str(e)
        if tries in (2, TRIES) or (login and tries == 1):
            google_io.send_email(cfg["alert_email"], "Make Nursing Click: Instagram needs attention",
                                 f"<p>The Reel of lesson {item['n']} did not post (try {tries} of {TRIES}).</p><pre>{str(e)[:900]}</pre>"
                                 + ("<p>The Facebook login (secret META_MNC_TOKEN) has to be renewed.</p>" if login else ""))
        return 0 if tries < TRIES else 1


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--check", action="store_true")
    raise SystemExit(run(p.parse_args().check))
