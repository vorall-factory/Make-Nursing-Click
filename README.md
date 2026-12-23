# Make Nursing Click — lesson bot

Animated nursing study lessons (15–20 min) with Nurse Marsha, made and scheduled automatically on GitHub Actions.

**Schedule:** 3 lessons a day (5 AM, 12 PM, 7 PM New York), 7 days a week, each with its own Short (a full mini-case,
75 s – 2:50) 2 hours later. The bot works up to 2 days ahead.

**Each lesson:** Marsha's intro and "think like a nurse" → 3 hospital cases (2 at least) (ER triage, doctor orders, coworkers who
answer right or wrong, "Your call" pauses where the viewer decides) → NCLEX-style questions with countdowns and
rationales → recap. Every case passes a strict clinical review or is dropped.

**Show, don't tell:** anything a line mentions (insulin, IV push, glucose, BP, oxygen, bleeding, labs, triage…) is drawn
on screen in a real hospital setting, with whole people and a close-up of the device and numbers.

**Playlists:** one per class (11): Fundamentals, Health Assessment, Pathophysiology, Pharmacology, Med-Surg,
Maternal-Newborn, Pediatrics, Mental Health, Community & Public Health, EBP/Research, Leadership & Management.

**Comments:** Mon / Wed / Fri, up to 15 replies; personal health questions are flagged to the owner, never answered.

**Paid library (3 videos a day):** one program topic each (~12 min, 2 cases, ending with "Marsha's key points"), uploaded
**unlisted** with no Short, added to the unlisted *Website Videos* playlist and the unlisted playlist of its class. The video
and its PDF (one-page refresher, 12 reviewed NCLEX-style questions, answers with reasons) go to Drive:
`Make Nursing Click / Website Videos / <class>`. Topic order: `curriculum.library_topic` (Fundamentals, Pharmacology, Med-Surg
first). A draft waits until the best Gemini model has checked it. State: `website_state.json`.
Workflow: *Make Nursing Click library video* (5 runs a day, each makes one, 3 at most).

**Picture quality (owner rule):** videos are 1440p (2560×1440). Every room, person and picture is drawn at full
size, 16% larger than the screen, so camera zooms only ever shrink them (never stretched); cards, captions and bubbles
are drawn at 1440p; encoded at high quality (x264 medium, CRF 17). Layout numbers stay in 1920×1080 design units
(`engine/res.py`).

**Returning patients:** each patient keeps one voice, look and age for good (`bible.json`, "patients").

**Gemini use:** the best model's small free limit is kept for the clinical reviews; the lite model writes the rest. A lesson
reviewed only by the lite model waits for the best one until 14 hours before its slot, then airs with a warning email.

**Real sounds (optional):** audio files in Drive, `Make Nursing Click / sounds / hospital` (or `office`, `quiet`), play softly
under the scenes.

**Make a finished video again:** run the lesson (or website) workflow with mode `normal` and its number in `remake`. It takes
the same slot; the old video is set to private. Lessons that are public or about to air are left alone. A corrected script
in `fixes/lesson_N.json` is used when there is one.

## Files
- `engine/lesson.py` — classes, cast (nurses + doctors), rules, planner, case writer, clinical reviewer
- `engine/episode.py` — timeline, cards, quiz countdowns, Your-call pauses, thumbnail
- `engine/vertical.py` — the vertical edition (standard format of every Short and Reel)
- `engine/instagram.py` — posts the Reels, captions and hashtags; workflow `instagram.yml`, secret `META_MNC_TOKEN`
- `engine/clinical.py` — clinical pictures; `engine/puppet.py` — characters (Nurse Marsha); `engine/sets.py` — locations
- `engine/res.py` — the resolution: 1440p output, design units, the never-stretch headroom
- `engine/main.py` — the run: slot, write, review, render, upload, playlists, Short, email; `--website` library video
- `engine/practice.py` — the website practice-question PDF (written, reviewed, built)
- `engine/comments.py`, `engine/watchdog.py` — replies and the safety checks (lessons and the library videos)
- `STORY_RULES.md` — the owner's show rules in plain words; `fixes/` — corrected scripts used by a remake

## Secrets (Settings → Secrets and variables → Actions) — the owner pastes the values
`GEMINI_API_KEY` (+ optional backups `GEMINI_API_KEY_2`, `GEMINI_API_KEY_3`, each from its own Google project — when one is used up the bot uses the others), `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `DRIVE_REFRESH_TOKEN`, `YT_REFRESH_TOKEN`

## Runs
`python -m engine.main --dry-run --seconds 90` (test, no upload) · `--check` (logins) · `--publish-now` · `--website` (library video; add `--dry-run` to test) · `--remake N`

Lessons are created with AI tools for study purposes only. NCLEX® is a registered trademark of NCSBN; not affiliated.
