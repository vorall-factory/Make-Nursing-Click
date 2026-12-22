# Make Nursing Click — lesson bot

Animated nursing study lessons (15–20 min) with Nurse Marsha, made and scheduled automatically on GitHub Actions.

**Schedule:** 3 lessons a day (5 AM, 12 PM, 7 PM New York), 7 days a week, each with its own Short (a full mini-case,
75 s – 2:50) 2 hours later. The bot works up to 2 days ahead.

**Each lesson:** Marsha's intro and "think like a nurse" → 3–4 hospital cases (ER triage, doctor orders, coworkers who
answer right or wrong, "Your call" pauses where the viewer decides) → NCLEX-style questions with countdowns and
rationales → recap. Every case passes a strict clinical review or is dropped.

**Show, don't tell:** anything a line mentions (insulin, IV push, glucose, BP, oxygen, bleeding, labs, triage…) is drawn
on screen in a real hospital setting, with whole people and a close-up of the device and numbers.

**Playlists:** one per class (11): Fundamentals, Health Assessment, Pathophysiology, Pharmacology, Med-Surg,
Maternal-Newborn, Pediatrics, Mental Health, Community & Public Health, EBP/Research, Leadership & Management.

**Comments:** Mon / Wed / Fri, up to 15 replies; personal health questions are flagged to the owner, never answered.

## Files
- `engine/lesson.py` — classes, cast (nurses + doctors), rules, planner, case writer, clinical reviewer
- `engine/episode.py` — timeline, cards, quiz countdowns, Your-call pauses, thumbnail, Shorts
- `engine/clinical.py` — clinical pictures; `engine/puppet.py` — characters (Nurse Marsha); `engine/sets.py` — locations
- `engine/main.py` — the run: slot, write, review, render, upload, playlists, Short, email
- `engine/comments.py`, `engine/watchdog.py` — replies and the safety checks

## Secrets (Settings → Secrets and variables → Actions) — the owner pastes the values
`GEMINI_API_KEY`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `DRIVE_REFRESH_TOKEN`, `YT_REFRESH_TOKEN`

## Runs
`python -m engine.main --dry-run --seconds 90` (test, no upload) · `--check` (logins) · `--publish-now`

Lessons are created with AI tools for study purposes only. NCLEX® is a registered trademark of NCSBN; not affiliated.
