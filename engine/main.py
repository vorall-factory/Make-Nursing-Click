"""Make Nursing Click engine: one run = the next lesson written, clinically reviewed, voiced, animated and scheduled.

python -m engine.main                          # normal run: makes the lesson for the next open slot
python -m engine.main --dry-run --seconds 90   # test: render the first 90 s, no upload (files in out/)
python -m engine.main --publish-now            # schedule this lesson ~20 min after upload instead of the next slot
python -m engine.main --check                  # check every login

OWNER RULES
- 3 lessons a day (5:00 AM, 12:00 PM, 7:00 PM New York), 7 days a week, each with its own Short 2 hours later.
- Work up to 2 days ahead: a slot is made once it is within 44 hours, so a bad day never means a missed video.
- Every lesson goes into the playlist of each class it covers (11 class playlists).
- Every description carries the AI note and the NCLEX trademark notice.
- Topics never repeat: the topics already taught are kept in state and passed to the planner.
- Shorts are a whole mini-case (75 s - 2:50), long enough to understand.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import tempfile
import time
import traceback
from zoneinfo import ZoneInfo

import yaml

from . import curriculum, episode, google_io, lesson, story

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
YT_SECRET = "YT_REFRESH_TOKEN"
SHOW = "Make Nursing Click"

# OWNER RULE: 3 lessons a day, every day - enforced here so an edited or blank setting can never change it
OWNER_TZ = "America/New_York"
OWNER_SLOTS = ["05:00", "12:00", "19:00"]
SHORT_DELAY_H = 2
AHEAD_H = 44                       # work up to 2 days ahead

AI_NOTE = "Lessons are created with AI tools for study purposes only. Always follow your instructor, your facility's policy and current references."
NCLEX_NOTE = "NCLEX® is a registered trademark of the National Council of State Boards of Nursing (NCSBN). This channel is not affiliated with or endorsed by NCSBN."
NOT_ADVICE = "Educational content only - not medical advice. Characters, patients and the hospital are fictional."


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
    parts = [yt.get("description", "").strip(),
             f"📚 Classes: {classes}" if classes else "",
             f"🎯 NCLEX focus: {script['client_need']}" if script.get("client_need") else "",
             f"🩺 In this lesson:\n{cases}" if cases else "",
             f"🧠 Think like a nurse: {script['think_like_a_nurse']}" if script.get("think_like_a_nurse") else "",
             "🎬 New lessons every day at 5 AM, 12 PM and 7 PM (New York time). Subscribe and study without the pain.",
             AI_NOTE, NCLEX_NOTE, NOT_ADVICE,
             " ".join((yt.get("hashtags") or ["#MakeNursingClick", "#NursingSchool", "#NCLEX"])[:3])]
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
        google_io.Drive().find_folder("root-check-nothing")
        print("[check] Drive login OK")
    except Exception as e:
        ok = False
        print(f"[check] Drive login FAILED: {e}")
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    print(f"[check] Gemini key: {'present, length ' + str(len(key)) if key else 'MISSING'}")
    return 0 if ok and key else 1


def prepare_pictures(script: dict, bible: dict, model: str) -> None:
    """'custom' pictures get designed from the drawing kit; scene clocks are made consistent per case."""
    for c in script.get("cases", []):
        story.fix_story_time(c.get("scenes", []))
    every = list(script.get("scenes", [])) + [{"lines": script.get("intro", [])}, {"lines": script.get("recap", [])}]
    try:
        story.design_pictures(bible, {"scenes": every}, model)
    except Exception as e:                       # never stops a lesson: lines fall back to the built-in pictures
        print("[pictures] custom pictures skipped:", e)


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
    write_state = (lambda o: None) if args.dry_run else (lambda o: write("state.json", o))

    state = read("state.json", None)
    if not isinstance(state, dict):
        state = {}
    state.setdefault("history", [])
    bible = read("bible.json", None)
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
    prepare_pictures(script, bible, model)
    write("bible.json", bible)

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
                s0, sl = episode.short_window(ep, 0)
                episode.short(mp4, s0, sl, script["youtube"].get("short_hook") or script["title"],
                              os.path.join(local, f"short_{n}.mp4"))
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
            report.append(f"<p>⚠️ Thumbnail not set ({e}). Phone-verify the channel in YouTube Studio to allow custom thumbnails.</p>")
        try:
            for pl in class_playlists(yt, state, script.get("classes", [])):
                yt.add_to_playlist(vid, pl)
            write_state(state)
        except Exception as e:
            report.append(f"<p>⚠️ Playlist step skipped ({e}).</p>")
        try:
            sm = os.path.join(work, "short.mp4")
            s0, sl = episode.short_window(ep, 0)
            hook = meta_yt.get("short_hook") or script["title"]
            episode.short(mp4, s0, sl, hook, sm)
            spub = (slot + dt.timedelta(hours=SHORT_DELAY_H)).astimezone(dt.timezone.utc)
            smeta = {"title": f"{hook} #nursingschool #shorts"[:100],
                     "description": f"▶️ Full lesson: https://youtu.be/{vid}\n\n{AI_NOTE}\n{NCLEX_NOTE}\n\n#shorts #MakeNursingClick #NursingSchool",
                     "tags": meta["tags"]}
            sid = yt.upload(sm, smeta, spub.strftime("%Y-%m-%dT%H:%M:%SZ"), category_id="27", notify=False)
            state["history"][-1]["short_id"] = sid
            write_state(state)
            report.append(f"<p>📱 Short ({sl:.0f} s) scheduled for {spub.astimezone(tz):%a %I:%M %p}.</p>")
        except Exception as e:
            report.append(f"<p>⚠️ Short not posted ({e}).</p>")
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
    p.add_argument("--seconds", type=float)
    p.add_argument("--rewrite", action="store_true", help="ignore the saved draft and write the lesson again")
    args = p.parse_args()
    # Safety: a crash before upload is retried (3 tries; the last with a fresh script). Never after upload.
    uploaded = {"main": False}
    real_upload = google_io.YouTube.upload

    def guarded_upload(self, *a, **k):
        vid = real_upload(self, *a, **k)
        uploaded["main"] = True
        return vid
    google_io.YouTube.upload = guarded_upload
    err = ""
    for attempt in range(1, 4):
        try:
            raise SystemExit(run(args))
        except SystemExit:
            raise
        except Exception:
            err = traceback.format_exc()
            print(err)
            if uploaded["main"] or args.dry_run or attempt == 3:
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
                google_io.send_email(cfg["alert_email"], f"{SHOW}: a lesson run FAILED",
                                     f"<p>No lesson was scheduled this run.</p><pre>{err[-3000:]}</pre>")
        except Exception:
            pass
        raise SystemExit(1)


if __name__ == "__main__":
    main()
