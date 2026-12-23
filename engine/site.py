"""The lessons on makenursingclick.com, always up to date without anyone touching the website.

Every hour (in the Instagram job) two lists go to the pre-release "site-data" of this repository; the website reads them there:
- lessons.json: the lessons that are public on YouTube.
- library.json: the paid library videos, by name only. This repository is public, so their YouTube links, Drive files and
  answers must NEVER be in it (tested).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re

from engine import instagram

RELEASE = "site-data"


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


def library_lessons(history: list) -> list[dict]:
    """Newest first: what a visitor may know about a library video, and nothing that opens it."""
    out = []
    for h in history:
        if h.get("video_id") and h.get("course") and h.get("curriculum_topic"):
            out.append({"title": re.sub(r"^Day \d+ · ", "", h.get("title", "")), "course": h["course"], "topic": h["curriculum_topic"],
                        "minutes": h.get("minutes", 0), "questions": h.get("questions", 0), "added": h.get("made", "")})
    return sorted(out, key=lambda x: x["added"], reverse=True)


def put(rel: dict, name: str, items: list) -> bool:
    """Puts one list online when it changed. True when it did."""
    body = json.dumps(items, indent=1, ensure_ascii=False).encode()
    mark = hashlib.sha256(body).hexdigest()[:16]
    old = next((a for a in rel.get("assets", []) if a["name"] == name), None)
    if old and old.get("label") == mark:
        return False
    if old:
        instagram._gh("DELETE", f"/releases/assets/{old['id']}")
    r = instagram._gh("POST", rel["upload_url"].split("{")[0], params={"name": name, "label": mark}, data=body, headers={"Content-Type": "application/json"})
    if r.status_code >= 300:
        raise RuntimeError(f"{name} did not go up: {r.status_code} {r.text[:150]}")
    print(f"[site] {name}: {len(items)} lessons listed on the website")
    return True


def update(history: list, library: list, now: dt.datetime) -> int:
    """Both lists. Returns how many changed."""
    lists = {"lessons.json": public_lessons(history, now), "library.json": library_lessons(library)}
    if not any(lists.values()):
        return 0
    r = instagram._gh("GET", f"/releases/tags/{RELEASE}")
    if r.status_code == 404:
        r = instagram._gh("POST", "/releases", json={"tag_name": RELEASE, "name": "Lessons on makenursingclick.com (used by the website)", "prerelease": True,
                                                     "make_latest": "false", "body": "What the website lists. Written by the bot; please keep."})
    if r.status_code >= 300:
        raise RuntimeError(f"no place for the lists: {r.status_code} {r.text[:150]}")
    return sum(put(r.json(), name, items) for name, items in lists.items() if items)      # an empty list never wipes a full one
