"""The free lessons on makenursingclick.com.

Every hour (in the Instagram job) the list of lessons that are public on YouTube goes to the pre-release "site-data" of this
repository as lessons.json; the website reads it from there. Only public lessons, only what YouTube shows anyway. Library videos
are never in it.
"""
from __future__ import annotations

import datetime as dt
import json

from engine import instagram

RELEASE = "site-data"
NAME = "lessons.json"


def public_lessons(history: list, now: dt.datetime) -> list[dict]:
    """Newest first: one line per lesson whose time has come."""
    out = []
    for h in history:
        try:
            at = dt.datetime.fromisoformat(h["publish_at"])
        except (KeyError, TypeError, ValueError):
            continue
        course, topic = (h.get("classes") or [""])[0], h.get("curriculum_topic") or h.get("topic")
        if h.get("video_id") and course and topic and at <= now:
            out.append({"id": h["video_id"], "title": h.get("title", ""), "public": at.isoformat(), "course": course, "topic": topic})
    return sorted(out, key=lambda x: dt.datetime.fromisoformat(x["public"]), reverse=True)


def update(history: list, now: dt.datetime) -> bool:
    """Puts the list online when it changed. True when it did."""
    lessons = public_lessons(history, now)
    if not lessons:
        return False
    body = json.dumps(lessons, indent=1, ensure_ascii=False).encode()
    r = instagram._gh("GET", f"/releases/tags/{RELEASE}")
    if r.status_code == 404:
        r = instagram._gh("POST", "/releases", json={"tag_name": RELEASE, "name": "Lessons on makenursingclick.com (used by the website)", "prerelease": True,
                                                     "make_latest": "false", "body": "The free lessons the website shows. Written by the bot; please keep."})
    if r.status_code >= 300:
        raise RuntimeError(f"no place for the list: {r.status_code} {r.text[:150]}")
    rel = r.json()
    old = next((a for a in rel.get("assets", []) if a["name"] == NAME), None)
    mark = f"{len(lessons)} {lessons[0]['id']} " + " ".join(sorted(x["id"] for x in lessons))
    if old and old.get("label") == mark[-250:]:
        return False
    if old:
        instagram._gh("DELETE", f"/releases/assets/{old['id']}")
    r = instagram._gh("POST", f"{rel['upload_url'].split('{')[0]}", params={"name": NAME, "label": mark[-250:]}, data=body, headers={"Content-Type": "application/json"})
    if r.status_code >= 300:
        raise RuntimeError(f"the list did not go up: {r.status_code} {r.text[:150]}")
    print(f"[site] {len(lessons)} free lessons listed on the website")
    return True
