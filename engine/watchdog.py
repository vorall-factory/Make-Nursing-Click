"""SAFETY WATCHDOG - runs several times a day (its own GitHub schedule).

1. Asks YouTube directly whether the next lesson slot (5 AM, 12 PM or 7 PM New York) has its video scheduled.
2. If one is missing and the bot is not already working on it, it starts the bot again by itself.
3. Lists any run of this bot that failed in the last 24 hours.
4. From 1 PM New York: checks that the day's library videos are on pace, and starts a run if they are not.
5. Emails a report whenever something was wrong (and what it did about it). Silent when all is well.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import urllib.request
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
GH = "https://api.github.com"


SLOT_HOURS = (5, 12, 19)              # OWNER RULE: 5 AM, 12 PM, 7 PM New York


def next_slot(now: dt.datetime, hours=SLOT_HOURS) -> dt.datetime:
    """The next lesson slot more than 20 minutes away."""
    local = now.astimezone(NY)
    for add in range(3):
        day = (local + dt.timedelta(days=add)).date()
        for h in hours:
            slot = dt.datetime(day.year, day.month, day.day, h, tzinfo=NY)
            if slot - dt.timedelta(minutes=20) > local:
                return slot
    raise RuntimeError("no slot")


def scheduled_near(yt, slot: dt.datetime, window_min: int = 45) -> list[str]:
    """Titles of this channel's videos set to go public within `window_min` of the slot
    (or already public within that window)."""
    uploads = yt.channel()["contentDetails"]["relatedPlaylists"]["uploads"]
    ids = [i["contentDetails"]["videoId"] for i in yt.svc.playlistItems().list(
        part="contentDetails", playlistId=uploads, maxResults=25).execute(num_retries=3).get("items", [])]
    if not ids:
        return []
    found = []
    for v in yt.svc.videos().list(part="status,snippet", id=",".join(ids)).execute(num_retries=3).get("items", []):
        when = v["status"].get("publishAt") or (v["snippet"].get("publishedAt")
                                                 if v["status"].get("privacyStatus") == "public" else None)
        if not when:
            continue
        t = dt.datetime.fromisoformat(when.replace("Z", "+00:00"))
        if abs((t - slot).total_seconds()) <= window_min * 60:
            found.append(v["snippet"]["title"])
    return found


def _gh(method: str, path: str, body: dict | None = None):
    req = urllib.request.Request(GH + path, method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
                                          "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        txt = r.read()
    return json.loads(txt) if txt else {}


def busy(workflow: str) -> bool:
    repo = os.environ["GITHUB_REPOSITORY"]
    for st in ("in_progress", "queued", "pending"):
        if _gh("GET", f"/repos/{repo}/actions/workflows/{workflow}/runs?status={st}&per_page=5").get("total_count"):
            return True
    return False


def start(workflow: str, inputs: dict):
    repo = os.environ["GITHUB_REPOSITORY"]
    _gh("POST", f"/repos/{repo}/actions/workflows/{workflow}/dispatches", {"ref": "main", "inputs": inputs})


def failed_runs(hours: int = 24) -> list[str]:
    """Failures to tell the owner about - each one ONCE, and only if it is still a problem:
    - only failures since the previous watchdog check (so the same failure isn't emailed 5 times a day),
    - and only if that workflow has not succeeded since (a failure that was fixed or retried is skipped)."""
    repo = os.environ["GITHUB_REPOSITORY"]
    now = dt.datetime.now(dt.timezone.utc)
    since = now - dt.timedelta(hours=hours)
    me = os.environ.get("GITHUB_RUN_ID", "")
    try:                                       # start of the window = the previous watchdog run
        wd = _gh("GET", f"/repos/{repo}/actions/runs?per_page=30").get("workflow_runs", [])
        prev = [r for r in wd if "watchdog" in r["name"].lower() and str(r["id"]) != me]
        if prev:
            since = max(since, dt.datetime.fromisoformat(prev[0]["created_at"].replace("Z", "+00:00")))
    except Exception as e:
        print("[watchdog] could not find the previous check:", e)
    stamp = since.strftime("%Y-%m-%dT%H:%M:%SZ")
    runs = _gh("GET", f"/repos/{repo}/actions/runs?status=failure&created=%3E{stamp}&per_page=20").get("workflow_runs", [])
    out = []
    for r in runs:
        if "watchdog" in r["name"].lower():
            continue
        try:                                   # skip it if the same workflow has succeeded since
            ok = _gh("GET", f"/repos/{repo}/actions/workflows/{r['workflow_id']}/runs?status=success&per_page=1"
                            f"&created=%3E{r['created_at']}").get("total_count", 0)
            if ok:
                continue
        except Exception:
            pass
        when = dt.datetime.fromisoformat(r["created_at"].replace("Z", "+00:00")).astimezone(NY)
        out.append(f"{r['name']} ({r['event']}, {when:%a %I:%M %p}) <a href='{r['html_url']}'>open</a>")
    return out


def run(bot: str, channels: list[tuple[str, object]], workflow: str, inputs_for, email, extra=None) -> int:
    """channels: [(channel name, YouTube object)], inputs_for(missing names) -> workflow inputs."""
    now = dt.datetime.now(dt.timezone.utc)
    slot = next_slot(now)
    print(f"[watchdog] {bot}: checking the {slot:%a %b %d %I:%M %p} videos")
    missing, errors, notes = [], [], []
    for name, yt in channels:
        try:
            got = scheduled_near(yt, slot)
            print(f"[watchdog] {name}: {'OK - ' + got[0] if got else 'NOTHING SCHEDULED'}")
            if not got:
                missing.append(name)
        except Exception as e:
            errors.append(f"{name}: could not check YouTube ({str(e)[:200]})")
            print(f"[watchdog] {name}: check failed: {e}")
    if missing:
        if busy(workflow):
            notes.append(f"Missing for {slot:%a %I:%M %p}: {', '.join(missing)} - the bot is already running, "
                         "so it was left to finish (the next watchdog check confirms).")
        else:
            start(workflow, inputs_for(missing))
            notes.append(f"Missing for {slot:%a %I:%M %p}: {', '.join(missing)} - the watchdog started the bot "
                         "again to make it.")
        print("[watchdog]", notes[-1])
    fails = failed_runs()
    if extra:
        try:
            notes += extra()
        except Exception as e:
            errors.append(f"extra checks failed: {e}")
    if missing or errors or fails or notes:
        html = f"<h3>{bot} - safety check {now.astimezone(NY):%a %b %d, %I:%M %p}</h3>"
        html += "".join(f"<p>⚠️ {n}</p>" for n in notes)
        html += "".join(f"<p>❗ {e}</p>" for e in errors)
        if fails:
            html += "<p><b>Runs that failed since the last check (and have not worked since):</b></p><ul>" + "".join(f"<li>{f}</li>" for f in fails) + "</ul>"
        try:
            email(f"{bot}: safety check found something", html)
            print("[watchdog] report emailed")
        except Exception as e:
            print("[watchdog] email failed:", e)
            return 1                             # the run goes red, so GitHub itself emails the owner
    else:
        print("[watchdog] all good - nothing to report")
    return 0


def website_missing(read_state, now: dt.datetime | None = None, a_day: int = 3) -> list[str]:
    """Is the library on pace for its 3 videos today? One should be there by 1 PM and two by 6 PM; the late runs can still catch
    up. Only a day with none at all is worth an email: a video that waits for its clinical review is not an error."""
    local = (now or dt.datetime.now(dt.timezone.utc)).astimezone(NY)
    want = 0 if local.hour < 13 else 1 if local.hour < 18 else a_day - 1
    made = sum(1 for h in (read_state() or {}).get("history", []) if h.get("date") == local.date().isoformat())
    if made >= want:
        print(f"[watchdog] library videos today: {made} - OK")
        return []
    if not busy("website.yml"):
        start("website.yml", {"mode": "normal"})
    print(f"[watchdog] library videos today: {made} - a run is on it")
    return ["No library video was made yet today - the bot is working on it."] if made == 0 else []


if __name__ == "__main__":
    import yaml
    from . import google_io
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg = yaml.safe_load(open(os.path.join(ROOT, "config.yaml")))

    def website():
        drive = google_io.Drive()
        return website_missing(lambda: drive.read_json(drive.ensure_folder(cfg["drive_folder"], "root"), "website_state.json", {}))
    raise SystemExit(run("Make Nursing Click", [("Make Nursing Click", google_io.YouTube("YT_REFRESH_TOKEN"))],
                         "episode.yml", lambda m: {"mode": "normal"},
                         lambda s, h: google_io.send_email(cfg["alert_email"], s, h), extra=website))
