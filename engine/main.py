"""Make Nursing Click engine: one run = the next lesson written, clinically reviewed, voiced, animated and scheduled.

python -m engine.main                          # normal run: makes the lesson for the next open slot
python -m engine.main --dry-run --seconds 90   # test: render the first 90 s, no upload (files in out/)
python -m engine.main --publish-now            # schedule this lesson ~20 min after upload instead of the next slot
python -m engine.main --check                  # check every login
python -m engine.main --website                # the next video of the paid library (unlisted video + refresher and questions PDF)
python -m engine.main --remake 3               # make lesson 3 again with today's code and swap it in before it airs
python -m engine.main --website --remake 1     # the same for a library video

OWNER RULES
- 3 lessons a day (5:00 AM, 12:00 PM, 7:00 PM New York), 7 days a week, each with its own Short 2 hours later.
- Work up to 2 days ahead: a slot is made once it is within 44 hours, so a bad day never means a missed video.
- Every lesson goes into the playlist of each class it covers (11 class playlists).
- Every description carries the AI note and the NCLEX trademark notice.
- Topics never repeat: the topics already taught are kept in state and passed to the planner.
- Shorts are a whole mini-case (75 s - 2:50), long enough to understand.

WEBSITE LIBRARY (owner rules - a 4th video a day, built up now to sell the study plans later)
- 3 library videos a day (students pay to pick any topic they need): one program topic each, about 12 minutes, 2 cases, ending with "Marsha's key points".
- Uploaded UNLISTED, live at once, no Short, never linked from the public videos.
- Goes into the unlisted "Website Videos" playlist and the unlisted website playlist of its course (Pharmacology, ...).
- A copy of the video and that day's practice-question PDF are saved in Drive:
  Make Nursing Click / Website Videos / <course>.
- Its own topic order and its own state file (website_state.json), so it never touches the public schedule or story.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import shutil
import tempfile
import time
import traceback
from zoneinfo import ZoneInfo

import yaml

from . import curriculum, episode, gemini, google_io, instagram, lesson, practice, sound, story, vertical

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
YT_SECRET = "YT_REFRESH_TOKEN"
SHOW = "Make Nursing Click"

# OWNER RULE: 3 lessons a day, every day - enforced here so an edited or blank setting can never change it
OWNER_TZ = "America/New_York"
OWNER_SLOTS = ["05:00", "12:00", "19:00"]
SHORT_DELAY_H = 2
AHEAD_H = 44                       # work up to 2 days ahead
REVIEW_WAIT_H = 14                 # a lesson reviewed only by the lite model waits for the best one until this close to its slot
LIBRARY_A_DAY = 3                  # OWNER RULE (Dec 22, 2026): 3 library videos a day, next to the 3 public lessons
REMAKE_MIN = 20                    # a scheduled video is only swapped if it is still this many minutes from going public
RETRY_WITHIN_S = 85 * 60          # later than this a new try would be cut off by the 200-minute limit: the next run does it
SOUND_FOLDERS = ("hospital", "office", "quiet")

AI_NOTE = "Lessons are created with AI tools for study purposes only. Always follow your instructor, your facility's policy and current references."
NCLEX_NOTE = "NCLEX® is a registered trademark of the National Council of State Boards of Nursing (NCSBN). This channel is not affiliated with or endorsed by NCSBN."
NOT_ADVICE = "Educational content only - not medical advice. Characters, patients and the hospital are fictional."
WEBSITE_MINUTES = 12
WEBSITE_FOLDER = "Website Videos"
WEBSITE_PLAYLIST = f"Website Videos | {SHOW}"


def load_cfg() -> dict:
    cfg = yaml.safe_load(open(os.path.join(ROOT, "config.yaml")))
    s = cfg.setdefault("schedule", {})
    if (s.get("slots"), s.get("timezone")) != (OWNER_SLOTS, OWNER_TZ):
        print("[schedule] config.yaml differs from the owner rule - using 5 AM, 12 PM and 7 PM New York, every day")
    s.update(slots=list(OWNER_SLOTS), timezone=OWNER_TZ)
    return cfg


def slot_key(t: dt.datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M")


def next_slot(cfg: dict, taken: set[str], now: dt.datetime) -> dt.datetime:
    """The earliest open slot (date + time) that is still far enough away to upload and schedule safely."""
    tz = ZoneInfo(cfg["schedule"]["timezone"])
    earliest = now.astimezone(tz) + dt.timedelta(minutes=105)
    day = earliest.date()
    for _ in range(14):
        for hm in cfg["schedule"]["slots"]:
            hh, mm = map(int, hm.split(":"))
            t = dt.datetime(day.year, day.month, day.day, hh, mm, tzinfo=tz)
            if t >= earliest and slot_key(t) not in taken:
                return t
        day += dt.timedelta(days=1)
    raise RuntimeError("no publish slot found")


def description(script: dict, cfg: dict) -> str:
    yt = script.get("youtube", {})
    classes = ", ".join(lesson.CLASSES[c][0] for c in script.get("classes", []) if c in lesson.CLASSES)
    cases = "\n".join(f"• Case {i + 1}: {c.get('title', '')}" for i, c in enumerate(script.get("cases", [])))
    parts = [str(yt.get("description") or "").strip(),
             f"📚 Classes: {classes}" if classes else "",
             f"🎯 NCLEX focus: {script['client_need']}" if script.get("client_need") else "",
             f"🩺 In this lesson:\n{cases}" if cases else "",
             f"🧠 Think like a nurse: {script['think_like_a_nurse']}" if script.get("think_like_a_nurse") else "",
             "🎬 New lessons every day at 5 AM, 12 PM and 7 PM (New York time). Subscribe and study without the pain.",
             AI_NOTE, NCLEX_NOTE, NOT_ADVICE,
             " ".join((yt["hashtags"] if isinstance(yt.get("hashtags"), list) and yt["hashtags"] else ["#MakeNursingClick", "#NursingSchool", "#NCLEX"])[:3])]
    return "\n\n".join(p for p in parts if p)[:4900]


def yt_tags(raw: list, fill: list | None = None) -> list[str]:
    """The lesson's own tags, then the show's tag_fill list; google_io.fit_tags keeps 400-450 characters."""
    out = []
    for t in list(raw) + [SHOW] + list(fill or []):
        t = str(t).replace("<", "").replace(">", "").replace("#", "").strip()
        if t and t.lower() not in {x.lower() for x in out}:
            out.append(t)
    return out


def check_logins() -> int:
    cid = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    print(f"[check] client id length {len(cid)}, ends with apps.googleusercontent.com: {cid.endswith('apps.googleusercontent.com')}")
    sec = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
    print(f"[check] client secret: length {len(sec)}, starts with GOCSPX: {sec.startswith('GOCSPX')}")
    for env in ("DRIVE_REFRESH_TOKEN", YT_SECRET):
        tok = os.environ.get(env, "").strip()
        print(f"[check] {env}: length {len(tok)}, starts with 1//: {tok.startswith('1//')}")
    ok = True
    try:
        print(f"[check] YouTube login OK -> channel: {google_io.YouTube(YT_SECRET).channel()['snippet']['title']}")
    except Exception as e:
        ok = False
        print(f"[check] YouTube login FAILED: {e}")
    try:
        drive = google_io.Drive()
        print("[check] Drive login OK")
        folder, yt = drive.ensure_folder(load_cfg()["drive_folder"], "root"), google_io.YouTube(YT_SECRET)
        for name, key in (("state.json", "n"), ("website_state.json", "day")):      # no library links here: this log is public
            for h in (drive.read_json(folder, name, None) or {}).get("history", []):
                there = [yt.status(v).get("privacyStatus", "DELETED") if v else "none" for v in (h.get("video_id"), h.get("short_id"))]
                print(f"[check] {'lesson' if key == 'n' else 'library'} {h.get(key)} {h.get('publish_at', '')}: video {there[0]}, Short {there[1]}")
    except Exception as e:
        ok = False
        print(f"[check] Drive login FAILED: {e}")
    for name in gemini.KEY_SECRETS:                # key 1 is required; keys 2 and 3 are optional backups
        key = os.environ.get(name, "").strip()
        print(f"[check] {name}: {'present, length ' + str(len(key)) if key else ('MISSING' if name == gemini.KEY_SECRETS[0] else 'not set (optional backup)')}")
    print(f"[check] Gemini keys in use: {len(gemini.keys())} of 3")
    tested = gemini.test_keys()
    for name, result in tested:
        print(f"[check] {name}: {result}")
    keys_ok = bool(tested) and all(r.startswith("works") for _, r in tested)
    return 0 if ok and keys_ok else 1


def prepare_pictures(script: dict, bible: dict, model: str) -> None:
    """'custom' pictures get designed from the drawing kit; scene clocks are made consistent per case."""
    for c in script.get("cases", []):
        story.fix_story_time(c.get("scenes", []))
    every = list(script.get("scenes", [])) + [{"lines": script.get("intro", [])}, {"lines": script.get("recap", [])}]
    try:
        story.design_pictures(bible, {"scenes": every}, model)
    except Exception as e:                       # never stops a lesson: lines fall back to the built-in pictures
        print("[pictures] custom pictures skipped:", e)


def load_sounds(drive, folder: str) -> None:
    """The owner's own recordings (Drive: Make Nursing Click / sounds / hospital, office or quiet). Never stops a run."""
    if not drive:
        return
    try:
        top = drive.ensure_folder("sounds", folder)
        for kind in SOUND_FOLDERS:
            files = [f for f in drive.list_files(drive.ensure_folder(kind, top))
                     if f["mimeType"].startswith(("audio/", "video/")) and int(f.get("size", 0)) < 40_000_000][:5]
            for f in files:
                with tempfile.NamedTemporaryFile() as tmp:
                    drive.download(f["id"], tmp.name)
                    print(f"[sound] {kind}: {f['name']} {'added' if sound.add_recording(kind, tmp.name) else 'could not be read'}")
    except Exception as e:
        print("[sound] recordings skipped:", e)


FATAL = ("invalid_grant", "quotaExceeded", "uploadLimitExceeded", "youtubeSignupRequired", "Missing secret", "insufficientPermissions",
         "insufficient authentication scopes", "accountSuspended", "channelClosed")


def is_fatal(err) -> bool:
    """Errors that trying again today can't fix (an expired login, a used-up YouTube limit)."""
    return any(w.lower() in str(err).lower() for w in FATAL)


def patiently(step, tries: int = 4):
    """A small save that must not be lost: tried again for a few minutes when Google has a hiccup."""
    for i in range(1, tries + 1):
        try:
            return step()
        except Exception as e:
            if i == tries or is_fatal(e):
                raise
            print(f"[safety] {str(e)[:150]} - trying again")
            time.sleep(20 * i)


def settle_reviews(script: dict, model: str, save) -> bool:
    """OWNER RULE - accuracy: cases reviewed only by the lite model are reviewed again by the best one.
    True when nothing is waiting any more. If the best model rejects the lesson, its draft is thrown away so the next try
    writes a new one instead of paying for the same review again."""
    if lesson.light_reviews(script):
        try:
            lesson.review_again(script, model)
        except RuntimeError:
            save({})
            raise
        save(script)
    return not lesson.light_reviews(script)


def file_in_playlists(yt, state: dict, report: list[str]) -> None:
    """Every recent lesson into the playlist of each of its classes. One playlist failing never stops the others, and a
    lesson that missed one is repaired by the next run."""
    for h in state["history"][-20:]:
        if h.get("playlists_ok"):
            continue
        bad = []
        for c in h.get("classes", []):
            try:
                for pl in class_playlists(yt, state, [c]):
                    yt.add_to_playlist(h["video_id"], pl)
            except Exception as e:
                bad.append(f"{c}: {str(e)[:200]}")
        h["playlists_ok"] = not bad
        if bad:
            report.append(f"<p>⚠️ Lesson {h['n']} is not in every playlist yet ({html.escape('; '.join(bad))}). The next run tries again.</p>")


def class_playlists(yt, state: dict, classes: list[str]) -> list[str]:
    ids = state.setdefault("playlists", {})
    out = []
    for c in classes:
        if c not in lesson.CLASSES:
            continue
        if c not in ids:
            name = lesson.CLASSES[c][0]
            ids[c] = yt.ensure_playlist(f"{name} | {SHOW}",
                                        f"{name} made simple: hospital cases, think-like-a-nurse tips and NCLEX-style "
                                        f"questions. {AI_NOTE} {NCLEX_NOTE}")
        out.append(ids[c])
    return out


def website_playlists(yt, wstate: dict, course: str) -> list[str]:
    """The unlisted 'Website Videos' playlist and the unlisted website playlist of the day's course."""
    ids = wstate.setdefault("playlists", {})
    note = f"Members' library. {AI_NOTE} {NCLEX_NOTE}"
    if "all" not in ids:
        ids["all"] = yt.ensure_playlist(WEBSITE_PLAYLIST, note, privacy="unlisted")
    if course not in ids:
        ids[course] = yt.ensure_playlist(f"Website · {lesson.CLASSES[course][0]} | {SHOW}", note, privacy="unlisted")
    return [ids["all"], ids[course]]


def library_name(n: int, topic: str) -> str:
    return f"{n:03d} - {topic}"[:120].replace("/", "-")


def run_website(args, cfg: dict, model: str, drive, folder, read, write, local: str) -> int:
    """The next library video: written, reviewed, rendered, uploaded unlisted, filed by class with its PDF."""
    wstate = read("website_state.json", None)
    if not isinstance(wstate, dict):
        wstate = {}
    wstate.setdefault("history", [])
    save = (lambda: None) if args.dry_run else (lambda: write("website_state.json", wstate))
    today = dt.datetime.now(ZoneInfo(OWNER_TZ)).date().isoformat()
    made = sum(1 for h in wstate["history"] if h.get("date") == today)
    if not args.dry_run and made >= LIBRARY_A_DAY:
        print(f"[website] today's {LIBRARY_A_DAY} library videos ({today}) are already made - nothing to do")
        return 0
    day = len(wstate["history"]) + 1
    bible = read("bible.json", None)               # read only: the public runs own the bible and the story
    if not isinstance(bible, dict) or not bible.get("characters"):
        bible = lesson.new_bible(cfg["show"])
    bible["characters"] = lesson.new_bible(cfg["show"])["characters"]   # voices and looks always from the code
    draft_name = f"draft_website_{day}.json"
    script = None if args.rewrite else read(draft_name, None)
    if isinstance(script, dict) and script.get("format") != lesson.FORMAT:
        script = None
    if not isinstance(script, dict) or not script.get("cases"):
        done = [h.get("curriculum_topic", "") for h in wstate["history"]]
        script = lesson.write_lesson(day, WEBSITE_MINUTES, model, done, bible, None, website=True)
        write(draft_name, script)
    else:
        print(f"[website] using the saved draft of day {day}: \"{script.get('title', '')}\"")
    script["n"] = day
    if not script.get("plain_checked"):
        story.make_plain(script, model)
        script["plain_checked"] = True
        write(draft_name, script)
    # OWNER RULE: people pay for these - nothing goes in the library before the best model has checked all of it
    settled = settle_reviews(script, model, lambda s: write(draft_name, s))
    if settled and (not script.get("practice") or script["practice"].get("light")):
        script["practice"] = practice.write_set(script, model)
        write(draft_name, script)
    if not args.dry_run and (not settled or script["practice"]["light"]):
        print("[website] the best model has no free room left for the clinical review - the draft is saved, the next run goes on with it")
        return 0
    script["practice"] = script.get("practice") or practice.write_set(script, model)
    lesson.sync_patients(script, bible)
    prepare_pictures(script, bible, model)
    load_sounds(drive, folder)
    course = script.get("course") or script["classes"][0]
    course_name = lesson.CLASSES[course][0]
    name = library_name(day, script["curriculum_topic"])

    work = tempfile.mkdtemp(prefix="website_")
    try:
        pdf = os.path.join(work, "practice.pdf")
        n_q = len(script["practice"]["questions"])
        practice.build_pdf(script, script["practice"]["questions"], script["practice"]["refresher"], pdf)      # before the render: a bad set fails fast
        ep = episode.Episode(script, bible, cfg.get("fps", 24)).build()
        wav, mp4, jpg = (os.path.join(work, x) for x in ("ep.wav", "ep.mp4", "thumb.jpg"))
        ep.write_audio(wav)
        ep.render(mp4, wav, seconds=args.seconds)
        episode.thumbnail(script, bible, jpg)
        if args.dry_run:
            for src, out in ((mp4, f"website_{day}.mp4"), (jpg, f"website_thumb_{day}.jpg"), (pdf, f"website_{day}.pdf")):
                shutil.copy(src, os.path.join(local, out))
            json.dump(script, open(os.path.join(local, f"website_script_{day}.json"), "w"), indent=1, ensure_ascii=False)
            print(f"[website] dry run done: out/website_{day}.mp4 ({ep.total / 60:.1f} min), PDF with {n_q} questions")
            return 0

        yt = google_io.YouTube(YT_SECRET)
        title = script["title"][:100]
        meta = {"title": title, "tags": yt_tags(script.get("youtube", {}).get("tags", []), cfg.get("tag_fill")),
                "description": "\n\n".join([f"Make Nursing Click library: {script['curriculum_topic']} "
                                            f"({course_name}).", AI_NOTE, NCLEX_NOTE, NOT_ADVICE])}
        vid = yt.upload(mp4, meta, None, category_id="27", notify=False)          # unlisted, live at once
        entry = {"day": day, "date": today, "video_id": vid, "title": title, "course": course,
                 "curriculum_topic": script["curriculum_topic"], "topic": script.get("topic", ""),
                 "client_need": script.get("client_need", ""), "questions": n_q, "big_idea": script["practice"]["refresher"]["big_idea"],
                 "minutes": round(ep.total / 60, 1), "made": dt.datetime.now(dt.timezone.utc).isoformat()}
        wstate["history"].append(entry)
        save()                                         # saved first: a later error can never cause a double upload
        report = [f"<p>🔒 <b>Library video {day}: {title}</b> uploaded unlisted ({entry['minutes']} min) — "
                  f"<a href='https://studio.youtube.com/video/{vid}/edit'>open in Studio</a></p>",
                  f"<p>Course: {course_name} · Practice PDF: {n_q} questions<br>"
                  f"Library: {curriculum.coverage([h.get('curriculum_topic', '') for h in wstate['history']])}</p>"]
        steps = [("thumbnail", lambda: yt.set_thumbnail(vid, jpg)),
                 ("playlists", lambda: [yt.add_to_playlist(vid, pl) for pl in website_playlists(yt, wstate, course)])]
        if drive:
            def to_drive():
                sub = drive.ensure_folder(course_name, drive.ensure_folder(WEBSITE_FOLDER, folder))
                entry["pdf_file_id"] = drive.upload_file(sub, pdf, f"{name} - refresher and questions.pdf", "application/pdf")
                entry["mp4_file_id"] = drive.upload_file(sub, mp4, f"{name}.mp4", "video/mp4")
            steps.append(("Drive copy", to_drive))
        for label, step in steps:
            try:
                step()
            except Exception as e:
                report.append(f"<p>⚠️ {label} step skipped ({html.escape(str(e))}).</p>")
        save()
        try:
            google_io.send_email(cfg["alert_email"], f"{SHOW}: library video {day} added", "".join(report))
        except Exception as e:
            print("[website] email failed:", e)
        print(f"[website] library video {day} uploaded unlisted: {vid} ({made + 1} of {LIBRARY_A_DAY} today)")
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


def vertical_cut(ep, script: dict, wav: str, out: str) -> float:
    """OWNER RULE (Dec 22, 2026): engine/vertical.py is THE format of every Short and Reel - there is no other one. If it can't be
    made it is tried once more; after that there is no Short that day and the email says so. Returns its seconds."""
    hook = script.get("youtube", {}).get("short_hook") or script["title"]
    try:
        return vertical.Vertical(ep, hook).render(wav, out)
    except Exception as e:
        print(f"[vertical] stopped ({e}) - trying again")
        return vertical.Vertical(ep, script["title"]).render(wav, out)


def post_short(yt, ep, script: dict, wav: str, vid: str, slot: dt.datetime, tags: list, work: str, shelf=None):
    """Make, upload and schedule the lesson's vertical Short 2 hours after it; the same video waits for Instagram
    (shelf = (drive, folder)). Returns (video id, seconds, publish time)."""
    sm = os.path.join(work, "short.mp4")
    sl = vertical_cut(ep, script, wav, sm)
    hook = script.get("youtube", {}).get("short_hook") or script["title"]
    spub = (slot + dt.timedelta(hours=SHORT_DELAY_H)).astimezone(dt.timezone.utc)
    meta = {"title": f"{hook} #nursingschool #shorts"[:100],
            "description": f"▶️ Full lesson: https://youtu.be/{vid}\n\n{AI_NOTE}\n{NCLEX_NOTE}\n\n#shorts #MakeNursingClick #NursingSchool",
            "tags": tags}
    if shelf:
        try:                                     # Instagram never stops the YouTube side
            instagram.queue(*shelf, script, int(script["n"]), sm, slot, vid)
        except Exception as e:
            print("[instagram] Reel not saved:", e)
    sid = yt.upload(sm, meta, spub.strftime("%Y-%m-%dT%H:%M:%SZ"), category_id="27", notify=False)
    return sid, sl, spub


def extra_time(cfg: dict, now: dt.datetime, taken: list | None = None) -> dt.datetime:
    """The next 9:30 AM or 3:30 PM (New York) that is at least 4 hours away and that no other lesson has: between the daily lessons."""
    t = (now + dt.timedelta(hours=4)).astimezone(ZoneInfo(cfg["schedule"]["timezone"]))
    busy = {dt.datetime.fromisoformat(x) for x in taken or [] if x}
    return next(at for d in range(60) for h in (9, 15)
                if (at := (t + dt.timedelta(days=d)).replace(hour=h, minute=30, second=0, microsecond=0)) >= t and at not in busy)


def remake(args, cfg: dict, model: str, drive, folder, read, write, write_state, local: str) -> int:
    """Make a video again from its saved script with today's code, then swap it in: the new one takes the same slot and
    playlists, and the old one is set to private (never deleted). A corrected script in fixes/ is used when there is one.
    A lesson that is already public, or about to be, is left alone (unless the owner asks with --take-down). One that missed its time gets a new time (extra_time)."""
    web, n = args.website, args.remake
    kind, key = ("website", "day") if web else ("lesson", "n")
    name = "website_state.json" if web else "state.json"
    state = read(name, None) or {}
    entry = next((h for h in state.get("history", []) if h.get(key) == n), None)
    if not entry and not args.dry_run:
        raise SystemExit(f"[remake] {kind} {n} was never made")
    entry = entry or {}
    fixed = os.path.join(ROOT, "fixes", f"{kind}_{n}.json")
    script = json.load(open(fixed)) if os.path.exists(fixed) else read(f"draft_{kind}_{n}.json", None)
    if not script:
        raise SystemExit(f"[remake] no saved script for {kind} {n}")
    slot = dt.datetime.fromisoformat(entry["publish_at"]) if entry.get("publish_at") else None
    yt = None if args.dry_run else google_io.YouTube(YT_SECRET)

    # OWNER ONLY (--take-down): a public lesson goes private first, with its Short, and the new one airs at a time of its own
    if args.take_down and yt and not web and slot < dt.datetime.now(dt.timezone.utc):
        for v in filter(None, (entry["video_id"], entry.get("short_id"))):
            yt.retire(v)
            print(f"[remake] {v} is now {yt.status(v).get('privacyStatus', 'deleted')}")

    # a lesson whose air time passed but that nobody can find on the channel (private, unlisted or deleted): it airs at a time of its own
    missed = bool(yt and not web and slot < dt.datetime.now(dt.timezone.utc)
                  and yt.status(entry["video_id"]).get("privacyStatus") in (None, "private", "unlisted"))
    if missed:
        slot = extra_time(cfg, dt.datetime.now(dt.timezone.utc), [h.get("publish_at") for h in state["history"] if h is not entry])
        print(f"[remake] {kind} {n} never went public - the new one airs {slot:%a %b %d %I:%M %p}")

    def can_swap(minutes: int) -> bool:
        if web:
            return True
        if missed:
            return (slot - dt.datetime.now(dt.timezone.utc) > dt.timedelta(minutes=minutes)
                    and yt.status(entry["video_id"]).get("privacyStatus") != "public")
        left = slot - dt.datetime.now(dt.timezone.utc)
        return left > dt.timedelta(minutes=minutes) and yt.status(entry["video_id"]).get("privacyStatus") in (None, "private")

    if yt and not can_swap(REMAKE_MIN + 60):
        raise SystemExit(f"[remake] {kind} {n} is public or airs too soon to make again - left as it is")
    print(f"[remake] {kind} {n}: \"{script['title']}\" ({'corrected script' if os.path.exists(fixed) else 'saved script'})")
    bible = read("bible.json", None)
    if not isinstance(bible, dict) or not bible.get("sets"):
        bible = lesson.new_bible(cfg["show"])
    fresh = lesson.new_bible(cfg["show"])
    bible.update(characters=fresh["characters"], narrator_voice=fresh["narrator_voice"], hospital=fresh["hospital"])
    lesson.sync_patients(script, bible)
    prepare_pictures(script, bible, model)
    load_sounds(drive, folder)
    work = tempfile.mkdtemp(prefix="remake_")
    try:
        ep = episode.Episode(script, bible, cfg.get("fps", 24)).build()
        wav, mp4, jpg = (os.path.join(work, x) for x in ("ep.wav", "ep.mp4", "thumb.jpg"))
        ep.write_audio(wav)
        ep.render(mp4, wav, seconds=args.seconds)
        episode.thumbnail(script, bible, jpg)
        if args.dry_run:
            shutil.copy(mp4, os.path.join(local, f"{kind}_{n}.mp4"))
            print(f"[remake] dry run done ({ep.total / 60:.1f} min)")
            return 0
        if not can_swap(REMAKE_MIN):
            raise SystemExit(f"[remake] {kind} {n} is about to air - the new video was not uploaded")
        meta_yt = script.get("youtube", {})
        tags = yt_tags(meta_yt.get("tags", []), cfg.get("tag_fill"))
        old, old_short = entry["video_id"], entry.get("short_id")
        if web:
            title = re.sub(r"^Day \d+ · ", "", entry["title"])
            text = "\n\n".join([f"Make Nursing Click library: {entry['curriculum_topic']} "
                                f"({lesson.CLASSES[entry['course']][0]}).", AI_NOTE, NCLEX_NOTE, NOT_ADVICE])
            vid = yt.upload(mp4, {"title": title, "tags": tags, "description": text}, None, category_id="27", notify=False)
        else:
            title = (meta_yt.get("title") or script["title"])[:100]
            vid = yt.upload(mp4, {"title": title, "description": description(script, cfg), "tags": tags},
                            slot.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), category_id="27")
        entry.update(video_id=vid, title=title, replaced=entry.get("replaced", []) + [old])
        if missed:
            entry["publish_at"] = slot.isoformat()
        if web:
            entry["minutes"] = round(ep.total / 60, 1)
        write_state_now = (lambda: write(name, state)) if web else (lambda: write_state(state))
        write_state_now()                         # saved first: a later error can never cause a double upload
        report = [f"<p>🔁 <b>{SHOW} {kind} {n} was made again: {html.escape(title)}</b> — "
                  f"<a href='https://studio.youtube.com/video/{vid}/edit'>open in Studio</a></p>"]

        def playlists():
            for pl in (website_playlists(yt, state, entry["course"]) if web else class_playlists(yt, state, entry["classes"])):
                yt.add_to_playlist(vid, pl)
                yt.remove_from_playlist(old, pl)
            entry["playlists_ok"] = True

        def short():
            entry["short_id"], _, _ = post_short(yt, ep, script, wav, vid, slot, tags, work, (drive, folder))
            if old_short:
                entry["replaced"].append(old_short)
                yt.retire(old_short)

        def drive_copy():
            sub = drive.ensure_folder(lesson.CLASSES[entry["course"]][0], drive.ensure_folder(WEBSITE_FOLDER, folder))
            entry["mp4_file_id"] = drive.upload_file(sub, mp4, library_name(n, entry["curriculum_topic"]) + ".mp4", "video/mp4")

        def story_log():
            for h in bible.get("story_log", []):
                if h.get("n") == n:
                    h.update(note=script.get("story_note", ""), open=script.get("teaser", ""),
                             patients=[g["name"] for g in script.get("guests", [])])
            write("bible.json", bible)

        steps = [("old video set to private", lambda: yt.retire(old)), ("thumbnail", lambda: yt.set_thumbnail(vid, jpg)),
                 ("playlists", playlists)] + ([("Drive copy", drive_copy)] if web else [("Short", short), ("story log", story_log)])
        for label, step in steps:
            try:
                step()
                report.append(f"<p>✅ {label}</p>")
                print(f"[remake] {label}: done")
            except Exception as e:
                report.append(f"<p>⚠️ {label} did not work ({html.escape(str(e))}).</p>")
                print(f"[remake] {label} FAILED: {e}")
        write_state_now()
        try:
            google_io.send_email(cfg["alert_email"], f"{SHOW}: {kind} {n} replaced", "".join(report))
        except Exception as e:
            print("[remake] email failed:", e)
        print(f"[remake] {kind} {n} is now {vid} (was {old})")
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


def run(args) -> int:
    cfg = load_cfg()
    model = cfg.get("gemini_model", "gemini-flash-latest")
    now = dt.datetime.now(dt.timezone.utc)
    if args.check:
        return check_logins()

    drive = google_io.Drive() if os.environ.get("DRIVE_REFRESH_TOKEN") else None
    folder = drive.ensure_folder(cfg["drive_folder"], "root") if drive else None
    local = os.path.join(ROOT, "out")
    os.makedirs(local, exist_ok=True)
    read = (lambda n, d: drive.read_json(folder, n, d)) if drive else (
        lambda n, d: json.load(open(os.path.join(local, n))) if os.path.exists(os.path.join(local, n)) else d)
    write = (lambda n, o: drive.write_json(folder, n, o)) if drive else (
        lambda n, o: json.dump(o, open(os.path.join(local, n), "w"), indent=1, ensure_ascii=False))
    plain_read, plain_write = read, write
    read = lambda n, d: patiently(lambda: plain_read(n, d))
    write = lambda n, o: patiently(lambda: plain_write(n, o))
    write_state = (lambda o: None) if args.dry_run else (lambda o: write("state.json", o))
    if not args.dry_run:                         # a dead login shows up now, not after an hour of drawing
        patiently(lambda: google_io.YouTube(YT_SECRET).channel())
    if args.remake:
        return remake(args, cfg, model, drive, folder, read, write, write_state, local)
    if args.website:
        return run_website(args, cfg, model, drive, folder, read, write, local)

    state = read("state.json", None)
    if not isinstance(state, dict):
        state = {}
    state.setdefault("history", [])
    bible = read("bible.json", None)
    if not state["history"] and isinstance(bible, dict) and bible.get("story_log") and not args.dry_run:
        raise SystemExit("[engine] state.json is missing from Drive but lessons were already made - stopped, so nothing is "
                         "posted twice. Restore state.json from the Drive trash.")
    if not isinstance(bible, dict) or not bible.get("characters"):
        bible = lesson.new_bible(cfg["show"])
        write("bible.json", bible)
    else:                                        # code is the source of truth for the cast and sets
        fresh = lesson.new_bible(cfg["show"])
        learned = [st for st in bible.get("sets", []) if st.get("learned") and st["id"] not in {x["id"] for x in fresh["sets"]}]
        fresh["story_log"] = bible.get("story_log", [])
        bible.update(characters=fresh["characters"], sets=fresh["sets"] + learned, narrator_voice=fresh["narrator_voice"],
                     hospital=fresh["hospital"], story_log=fresh["story_log"])        # code owns the cast and fixed sets; places the bot built are kept

    tz = ZoneInfo(cfg["schedule"]["timezone"])
    taken = {h["slot"] for h in state["history"] if h.get("slot")}
    slot = now + dt.timedelta(minutes=20) if args.publish_now else next_slot(cfg, taken, now)
    while not args.publish_now and not args.dry_run and slot - now <= dt.timedelta(hours=AHEAD_H):
        there = patiently(lambda: google_io.YouTube(YT_SECRET).video_at(slot))      # a video our notes don't know about?
        if not there:
            break
        k = len(state["history"]) + 1
        made = read(f"draft_lesson_{k}.json", None)
        ours = isinstance(made, dict) and google_io.safe_meta({"title": (made.get("youtube") or {}).get("title") or made.get("title")})["title"] == there["title"]
        if ours:                                 # uploaded, but the run died before writing it down: write it down now
            print(f"[safety] lesson {k} is already on YouTube for {slot_key(slot.astimezone(tz))} - adding it to the records")
            state["history"].append({"n": k, "slot": slot_key(slot.astimezone(tz)), "video_id": there["id"], "title": there["title"],
                                     "topic": made.get("topic", ""), "curriculum_topic": made.get("curriculum_topic", ""),
                                     "client_need": made.get("client_need", ""), "classes": made.get("classes", []),
                                     "publish_at": slot.isoformat(), "made": now.isoformat()})
            write_state(state)
        else:
            print(f"[safety] {slot_key(slot.astimezone(tz))} already has another video (\"{there['title']}\") - using the next slot")
        taken.add(slot_key(slot.astimezone(tz)))
        slot = next_slot(cfg, taken, now)
    n = len(state["history"]) + 1
    print(f"[engine] lesson {n} for {slot.astimezone(tz):%a %b %d %I:%M %p}")
    if not args.publish_now and not args.dry_run and slot - now > dt.timedelta(hours=AHEAD_H):
        print(f"[engine] next open slot is {slot.astimezone(tz):%a %b %d %I:%M %p} - too early to make it, nothing to do")
        return 0

    draft_name = f"draft_lesson_{n}.json"
    script = None if args.rewrite else read(draft_name, None)
    if isinstance(script, dict) and script.get("format") != lesson.FORMAT:
        print("[lesson] saved draft is in an older layout - writing it again")
        script = None
    if not isinstance(script, dict) or not script.get("cases"):
        done = [h.get("curriculum_topic") or h.get("topic", "") for h in state["history"]]
        script = lesson.write_lesson(n, cfg["schedule"].get("minutes", 17), model, done, bible, bible.get("story_log"))
        write(draft_name, script)
        write("bible.json", bible)
    else:
        print(f"[lesson] using the saved draft of lesson {n}: \"{script.get('title', '')}\"")
    script["n"] = n
    if not script.get("plain_checked"):         # OWNER RULE: easy to understand (exam questions stay exact)
        story.make_plain(script, model)
        script["plain_checked"] = True
        write(draft_name, script)
    if not settle_reviews(script, model, lambda s: write(draft_name, s)) and not args.publish_now and not args.dry_run \
            and slot - now > dt.timedelta(hours=REVIEW_WAIT_H):
        write("bible.json", bible)
        print("[engine] the best model has no free quota left for the clinical review - the script is saved, and the "
              "next run reviews and renders it (there is still time before its slot)")
        return 0
    lesson.sync_patients(script, bible)
    prepare_pictures(script, bible, model)
    write("bible.json", bible)
    load_sounds(drive, folder)

    work = tempfile.mkdtemp(prefix="lesson_")
    try:
        ep = episode.Episode(script, bible, cfg.get("fps", 24)).build()
        wav, mp4, jpg = (os.path.join(work, x) for x in ("ep.wav", "ep.mp4", "thumb.jpg"))
        ep.write_audio(wav)
        ep.render(mp4, wav, seconds=args.seconds)
        episode.thumbnail(script, bible, jpg)
        if args.dry_run:
            for src, name in ((mp4, f"lesson_{n}.mp4"), (jpg, f"thumbnail_{n}.jpg")):
                shutil.copy(src, os.path.join(local, name))
            if not args.seconds:
                vertical_cut(ep, script, wav, os.path.join(local, f"short_{n}.mp4"))
                open(os.path.join(local, f"instagram_{n}.txt"), "w").write("\n\n=== FACEBOOK ===\n\n".join(instagram.caption(instagram.facts(script, vid_or), n, f) for f, vid_or in ((False, ""), (True, "VIDEO_ID"))))
            json.dump(script, open(os.path.join(local, f"script_{n}.json"), "w"), indent=1, ensure_ascii=False)
            print(f"[engine] dry run done: out/lesson_{n}.mp4 ({ep.total / 60:.1f} min)")
            return 0

        yt = google_io.YouTube(YT_SECRET)
        meta_yt = script.get("youtube", {})
        title = (meta_yt.get("title") or script["title"])[:100]
        meta = {"title": title, "description": description(script, cfg),
                "tags": yt_tags(meta_yt.get("tags", []), cfg.get("tag_fill"))}
        ready = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=20)
        if args.publish_now or slot < ready:      # rendering took long: never schedule in the past
            slot = ready
        vid = yt.upload(mp4, meta, slot.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), category_id="27")  # Education
        entry = {"n": n, "slot": slot_key(slot.astimezone(tz)), "video_id": vid, "title": title,
                 "topic": script.get("topic", ""), "curriculum_topic": script.get("curriculum_topic", ""),
                 "client_need": script.get("client_need", ""), "classes": script.get("classes", []),
                 "publish_at": slot.isoformat(), "made": now.isoformat()}
        state["history"].append(entry)
        write_state(state)                        # saved first: a later error can never cause a double upload
        if script.get("story_note"):              # the story continues: later lessons see what happened on the unit
            bible.setdefault("story_log", []).append({"n": n, "topic": script.get("topic", ""), "note": script["story_note"],
                                                      "open": script.get("teaser", ""),
                                                      "patients": [g["name"] for g in script.get("guests", [])]})
            bible["story_log"] = bible["story_log"][-30:]
            write("bible.json", bible)
        report = [f"<p>✅ <b>Lesson {n}: {title}</b> scheduled for {slot.astimezone(tz):%A %b %d, %I:%M %p} — "
                  f"<a href='https://studio.youtube.com/video/{vid}/edit'>review in Studio</a></p>",
                  f"<p>Topic: {script.get('topic', '')} · NCLEX: {script.get('client_need') or '-'}<br>"
                  f"Cases cleared by the clinical review: {len(script.get('cases', []))}<br>"
                  f"Program: {curriculum.coverage([h.get('curriculum_topic', '') for h in state['history']])}</p>"]
        dropped = [r for r in script.get("review", []) if not r.get("cleared")]
        if dropped:
            report.append("<p>Cases dropped by the review: " + "; ".join(r["case"] for r in dropped) + "</p>")
        try:
            yt.set_thumbnail(vid, jpg)
        except Exception as e:
            report.append(f"<p>⚠️ Thumbnail not set ({html.escape(str(e))}). Phone-verify the channel in YouTube Studio to allow custom thumbnails.</p>")
        light = lesson.light_reviews(script)
        if light:
            report.append("<p>⚠️ Please watch these cases before it airs: only the lighter model was free for their clinical "
                          "review - " + html.escape("; ".join(light)) + "</p>")
        file_in_playlists(yt, state, report)
        write_state(state)
        try:
            sid, sl, spub = post_short(yt, ep, script, wav, vid, slot, meta["tags"], work, (drive, folder))
            state["history"][-1]["short_id"] = sid
            write_state(state)
            report.append(f"<p>📱 Short ({sl:.0f} s) scheduled for {spub.astimezone(tz):%a %I:%M %p}.</p>")
        except Exception as e:
            report.append(f"<p>⚠️ Short not posted ({html.escape(str(e))}).</p>")
        try:
            google_io.send_email(cfg["alert_email"], f"{SHOW}: lesson {n} scheduled", "".join(report))
        except Exception as e:
            print("[engine] email failed:", e)
        print(f"[engine] uploaded {vid}, public at {slot.astimezone(tz):%a %b %d %I:%M %p}")
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--publish-now", action="store_true")
    p.add_argument("--check", action="store_true")
    p.add_argument("--website", action="store_true", help="make the next library video")
    p.add_argument("--remake", type=int, help="make this lesson (or website day) again and swap it in")
    p.add_argument("--take-down", action="store_true", help="with --remake: first set the public lesson and its Short to private")
    p.add_argument("--seconds", type=float)
    p.add_argument("--rewrite", action="store_true", help="ignore the saved draft and write the lesson again")
    args = p.parse_args()
    # Safety: a crash before upload is retried (3 tries; the last with a fresh script). Never after upload.
    uploaded = {"main": False}
    real_upload = google_io.YouTube.upload

    def guarded_upload(self, *a, **k):
        for n in (1, 2, 3):                      # the video is already drawn: only the upload is tried again
            try:
                vid = real_upload(self, *a, **k)
                break
            except Exception as e:
                if n == 3 or is_fatal(e):
                    raise
                print(f"[safety] upload stopped ({str(e)[:150]}) - trying the upload again")
                time.sleep(60 * n)
        uploaded["main"] = True
        return vid
    google_io.YouTube.upload = guarded_upload
    err, began = "", time.time()
    for attempt in range(1, 4):
        try:
            raise SystemExit(run(args))
        except SystemExit:
            raise
        except Exception:
            err = traceback.format_exc()
            print(err)
            if uploaded["main"] or args.dry_run or attempt == 3 or is_fatal(err) or time.time() - began > RETRY_WITHIN_S:
                break
            print(f"[safety] attempt {attempt} crashed before upload - trying again"
                  + (" with a fresh script" if attempt == 2 else ""))
            if attempt == 2:
                args.rewrite = True
            time.sleep(60)
    if err:
        try:
            cfg = load_cfg()
            if os.environ.get("DRIVE_REFRESH_TOKEN") and not args.dry_run:
                what = "library video" if args.website else "lesson"
                google_io.send_email(cfg["alert_email"], f"{SHOW}: a {what} run FAILED",
                                     f"<p>No {what} was made this run.</p>" + ("<p><b>This needs you:</b> a Google login has expired or a YouTube limit is used up.</p>"
                                                                                 if is_fatal(err) else "") + f"<pre>{err[-3000:]}</pre>")
        except Exception:
            pass
        raise SystemExit(1)


if __name__ == "__main__":
    main()
