"""Instagram Reels and Facebook videos for Make Nursing Click: every lesson's vertical edition (up to 2:50), posted by itself.

The lesson run saves the vertical video in Drive ("reels" folder) with its caption and time in instagram.json. The
"Instagram" workflow looks every hour and posts what is due:
  1. the video gets a public web link for a few minutes (a pre-release of this repository, deleted right after)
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
UNITS = [(r"\bbirth|pregnan|\blabor\b|postpartum|newborn|fetal|preeclampsia|obstetric|maternity|prenatal|breastfeed|gestation|placenta|\brh\b", ["#laboranddeliverynurse", "#obnurse"]),
         (r"pediatric|\bchild|infant|toddler|\brsv\b|croup|congenital|cystic fibrosis|immunization|growth and development|febrile", ["#pedsnurse", "#pediatricnurse"]),
         (r"triage|emergency room|emergency department|\ber\b|\btrauma\b(?!-)|\bstroke\b|overdose|naloxone|anaphyla|disaster|head injury", ["#ednurse", "#ernurse"]),
         (r"psych|\bmental|schizo|bipolar|\bmajor depress|\bdepression and|anxiety|\bptsd\b|suicid|ciwa|eating disorder|personality|agitated|seclusion", ["#psychnurse", "#mentalhealthnurse"]),
         (r"\bicu\b|ventilator|\bshock\b|sepsis|septic|\bards\b|intubat|critical care|code blue|cardiac arrest|intracranial|rapid response|\babg\b", ["#icunurse", "#criticalcarenurse"]),
         (r"\bheart\b|cardiac|\be[ck]g\b|rhythm|telemetry|infarction|\bmi\b|angina|hypertension|atherosclerosis|digoxin|beta blocker|ace inhibitor", ["#cardiacnurse", "#telemetrynurse"]),
         (r"\bdrugs?\b|medication|\bmeds?\b|dosage|insulin|heparin|pharmacol|antibiotic|opioid|analgesic|vancomycin|corticosteroid|antiplatelet", ["#nursingpharmacology", "#pharmacology"]),
         (r"cancer|oncolog|neutropeni|chemo", ["#oncologynurse", "#medsurgnurse"]),
         (r"dialysis|kidney|\brenal\b", ["#dialysisnurse", "#medsurgnurse"]),
         (r"older adult|dementia|nursing home|long-term care|polypharmacy|hospice|end-of-life", ["#geriatricnurse", "#medsurgnurse"]),
         (r"delegat|prioriti|\bsbar\b|leadership|charge nurse|chain of command|staffing|scope of practice|incident report", ["#nurseleader", "#chargenurse"]),
         (r"surger|surgical|post-op|pre-op|wound|ostomy|chest tube|joint replacement|fracture", ["#medsurgnurse", "#surgicalnurse"])]
# no word of the topic says it: the course does
COURSES = {"maternal": UNITS[0][1], "peds": UNITS[1][1], "mental": UNITS[3][1], "pharm": UNITS[6][1],
           "leadership": UNITS[10][1], "community": ["#publichealthnurse", "#communityhealthnurse"],
           "newgrad": ["#newgradnurse", "#nurseresidency"]}
OTHER_UNIT = ["#medsurgnurse", "#bedsidenurse"]
PLAIN = set(PEOPLE + POPULAR + EXAM) | {"#makenursingclick", "#shorts", "#nursing", "#nurse", "#reels"}


def facts(script: dict, video_id: str = "") -> dict:
    """What a caption needs, kept with the waiting video, so captions are always written by the newest rules."""
    yt = script.get("youtube") or {}
    return {"hook": str(yt.get("short_hook") or script.get("title") or "").strip().rstrip("."), "title": str(script.get("title") or ""),
            "about": str(yt.get("description") or "").strip().split("\n")[0][:600], "video_id": video_id,
            "topic": str(script.get("curriculum_topic") or script.get("topic") or ""), "course": str((script.get("classes") or [""])[0]), "tags": [str(t) for t in yt.get("hashtags") or []][:6]}


def schools(n: int, more: int) -> list[tuple[str, str]]:
    """Columbia or NYU plus `more` others; the others move on with every lesson."""
    return [HOME[n % len(HOME)]] + [SCHOOLS[(n * more + i) % len(SCHOOLS)] for i in range(more)]


def hashtags(f: dict, n: int, facebook: bool = False) -> list[str]:
    unit = next((tags for text in (f["topic"] or f["title"], ) for rule, tags in UNITS if re.search(rule, text.lower())), None) \
        or COURSES.get(f.get("course", "")) or OTHER_UNIT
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
    if any(d.get("n") == n for d in (drive.read_json(folder, QUEUE, {}) or {}).get("posted", [])):
        print(f"[instagram] lesson {n} was posted before - not queued again")
        return {}
    fid = drive.upload_file(_reels(drive, folder), path, f"reel_lesson_{n:04d}.mp4", "video/mp4")
    q = drive.read_json(folder, QUEUE, {}) or {}      # read after the upload: the list is never older than a second
    before = next((i for i in q.get("waiting", []) if i.get("n") == n), {})
    items = [i for i in q.get("waiting", []) if i.get("n") != n]
    items.append({"n": n, "file_id": fid, "facts": facts(script, video_id), "tries": 0, "links": before.get("links") or {},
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

    def reel(self, url: str, text: str, hidden: bool = False) -> str:
        c = self.call("POST", f"{self.id}/media", media_type="REELS", video_url=url, caption=text, share_to_feed="true", thumb_offset=1500)
        for _ in range(72):                          # Instagram fetches and checks the video first
            st = self.call("GET", c["id"], fields="status_code,status")
            if st.get("status_code") == "FINISHED":
                break
            if st.get("status_code") in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"Instagram could not take the video: {st.get('status')}")
            time.sleep(10)
        else:
            raise RuntimeError("Instagram was still working on the video after 12 minutes")
        if hidden:                                   # a test: an unpublished video disappears by itself after a day
            return c["id"]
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
        for _ in range(72):
            v = self.call("GET", vid, fields="status,permalink_url,length")
            st = (v.get("status") or {}).get("video_status")
            if st == "ready":
                print(f"[facebook] video ready, {float(v.get('length') or 0):.0f} s")
                return vid, fb_link(v.get("permalink_url")) or vid
            if st in ("error", "expired"):
                raise RuntimeError(f"Facebook could not take the video: {str(v.get('status'))[:300]}")
            time.sleep(10)
        raise RuntimeError("Facebook was still working on the video after 12 minutes")


def fb_link(path) -> str:
    return "" if not path else path if str(path).startswith("http") else f"https://www.facebook.com{path}"


# ------------------------------------------------------------------ a web link for a few minutes
# The video hangs on one hidden-away "pre-release" of this repository while Meta fetches it, and is deleted right after. (It used
# to be a branch, but every video ever pushed there stays inside the repository: about 100 MB a day.)
RELEASE = "social-video"


def _gh(method: str, url: str, **k) -> requests.Response:
    head = {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"} | k.pop("headers", {})
    if url.startswith("/"):
        url = f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}{url}"
    r = None
    for n in range(3):
        try:
            r = requests.request(method, url, headers=head, timeout=300, **k)
            if r.status_code < 500:
                break
        except requests.RequestException as e:
            if n == 2:
                raise RuntimeError(f"GitHub did not answer: {type(e).__name__}") from None
        time.sleep(5)
    return r


def _release() -> dict:
    r = _gh("GET", f"/releases/tags/{RELEASE}")
    if r.status_code == 404:
        r = _gh("POST", "/releases", json={"tag_name": RELEASE, "name": "Social video (used by the bot)", "prerelease": True, "make_latest": "false",
                                           "body": "Holds one video for a few minutes while Instagram and Facebook fetch it. Always safe to delete."})
    if r.status_code >= 300:
        raise RuntimeError(f"could not make the web link: {r.status_code} {r.text[:200]}")
    return r.json()


def web_link(path: str) -> str:
    """Puts the video online under a new name and returns the public link once it answers."""
    wipe()                                       # whatever a stopped run left behind
    rel, size = _release(), os.path.getsize(path)
    with open(path, "rb") as f:
        body = f.read()
    r = _gh("POST", f"{rel['upload_url'].split('{')[0]}?name={uuid.uuid4().hex}.mp4", data=body, headers={"Content-Type": "video/mp4"})
    if r.status_code >= 300:
        raise RuntimeError(f"could not put the video online: {r.status_code} {r.text[:200]}")
    url = r.json()["browser_download_url"]
    for _ in range(20):
        r = requests.get(url, timeout=60, stream=True, headers={"Accept-Encoding": "identity"})
        ok = r.status_code == 200 and int(r.headers.get("content-length", 0)) == size
        r.close()
        if ok:
            return url
        time.sleep(6)
    raise RuntimeError("the web link did not answer (is the repository still public?)")


def wipe():
    for a in _release().get("assets", []):
        _gh("DELETE", f"/releases/assets/{a['id']}")


# ------------------------------------------------------------------ one run
def on_youtube(video_id: str) -> bool:
    """False only when YouTube clearly says the lesson can't be watched (private, deleted): these posts send people there."""
    if not video_id:
        return True
    try:
        v = google_io.YouTube("YT_REFRESH_TOKEN").status(video_id)
        return v.get("privacyStatus") in ("public", None) if v else False
    except Exception as e:
        print(f"[instagram] YouTube could not be asked ({str(e)[:120]}) - going on")
        return True


def due(q: dict, now: dt.datetime) -> list[dict]:
    when = dt.datetime.fromisoformat
    last = max((when(p["at"]) for p in q.get("posted", []) if p.get("at")), default=None)
    if last and now - last < dt.timedelta(hours=APART_H):
        return []
    return [i for i in q.get("waiting", []) if when(i["post_after"]) <= now]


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
        if info.get("data_access_expires_at"):
            print(f"[instagram] Meta may ask for a new login after {dt.datetime.fromtimestamp(info['data_access_expires_at'], dt.timezone.utc):%b %d, %Y}")
        print("[instagram] ready to post")
        return 0

    drive = google_io.Drive()
    folder = drive.ensure_folder(cfg["drive_folder"], "root")
    q = drive.read_json(folder, QUEUE, {}) or {}
    old = [i for i in q.get("waiting", []) if now - dt.datetime.fromisoformat(i["post_after"]) > dt.timedelta(days=STALE_DAYS)]
    history = (drive.read_json(folder, "state.json", {}) or {}).get("history", [])
    if os.environ.get("GITHUB_TOKEN"):
        try:                                     # the website's lists of lessons; never stops a post
            from engine import site
            site.update(history, (drive.read_json(folder, "website_state.json", {}) or {}).get("history", []), now)
        except Exception as e:
            print(f"[site] the website list was not updated ({str(e)[:150]})")
    item = f = None
    for i in due(dict(q, waiting=[i for i in q.get("waiting", []) if i not in old]), now):
        f = i.get("facts") or old_facts(i, history)
        if on_youtube(f["video_id"]):
            item = i
            break
        print(f"[instagram] lesson {i['n']} is not public on YouTube - its video waits (dropped after {STALE_DAYS} days)")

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
    n, links, wrong = item["n"], dict(item.get("links") or {}), []
    try:
        meta = Instagram(token)
        words = {"instagram": caption(f, n), "facebook": caption(f, n, facebook=True)}
        for place, look in (("instagram", meta.find), ("facebook", meta.find_facebook)):     # always look first: never twice
            if place not in links and (there := look(words[place])):
                print(f"[{place}] it is already there")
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
    clear(drive, old)
    tries, text = item.get("tries", 0) + 1, "\n".join(wrong)
    login = '"code":190' in text or "the token opens" in text     # 190 = the login; Meta calls every error "OAuthException"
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
            "video_id": h.get("video_id", ""), "topic": h.get("curriculum_topic", ""), "course": (h.get("classes") or [""])[0], "tags": []}


def try_hidden() -> int:
    """Sends a hidden 2:50 test video to Instagram and the Page, checks that the full length is taken, and removes it again."""
    import imageio_ffmpeg
    meta = Instagram(os.environ["META_MNC_TOKEN"].strip())
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "t.mp4")
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=1080x1920:r=24:d=170", "-f", "lavfi",
                        "-i", "sine=f=330:d=170", "-c:v", "libx264", "-preset", "veryfast", "-b:v", "900k", "-pix_fmt", "yuv420p", "-g", "48", "-c:a", "aac",
                        "-shortest", "-movflags", "+faststart", path], check=True)
        try:
            url = web_link(path)
            meta.reel(url, "Hidden test of the bot", hidden=True)
            print("[instagram] hidden test: the 2:50 video was accepted (not published)")
            vid, link = meta.facebook(url, "Hidden test", "Hidden test of the bot", hidden=True)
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
    p.add_argument("--try-hidden", action="store_true")
    a = p.parse_args()
    raise SystemExit(try_hidden() if a.try_hidden else run(a.check))
