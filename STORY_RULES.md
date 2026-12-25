# Make Nursing Click - show rules (from the owner)

The code is what the bot follows; this page is the plain-words copy for people and for the next agent. When a rule
changes, change the code named beside it and this page together. Do not copy rules from the other channels.

## The show
- An animated study channel for nursing students and new nurses. Goal: every concept finally clicks. Warm, calm, smart.
- Host: **Nurse Marsha** (voice af_sky). Narrator: am_echo, nobody else's voice. af_nicole is never used. (`lesson.py`)
- Fictional hospital: St. Aurelia Medical Center, unit 5 East. Long-term care: Willow Creek Care Center.
- Fictional people only. For study, never medical advice. Every description carries the AI and NCLEX notes. (`main.py`)

## Schedule (locked in `main.py`)
- 3 lessons a day, 7 days a week: 5 AM, 12 PM and 7 PM New York. 15-20 minutes each. Each has a Short 2 hours later.
- **The vertical edition is the standard for every Short and Instagram Reel (Dec 22, 2026):** a true 1080x1920 video of at
  most 2:50 - title on top, two people at a time, big word-by-word captions above the app's buttons, "Your call", one exam
  question with countdown, answer and why, then "Watch the full lesson, free on YouTube". Never a crop of the wide video.
  The tests fail if this changes.
- **Instagram and Facebook (Dec 22, 2026):** the same vertical video goes to both about an hour after the lesson, always leading
  to YouTube (Facebook gets the direct link). Strong nursing hashtags on both: the major schools (Columbia, NYU, Johns Hopkins,
  Yale, Penn, Duke, Emory ...), the unit (ED nurse, ICU nurse ...), new grads and the NCLEX, rotating: 5 on Instagram (its
  limit), 10 on Facebook. The lists are at the top of `engine/instagram.py`.
- Works up to 2 days ahead. Topics follow the program list in `curriculum.py`; none repeats until all are taught.
- **3 library videos a day (Dec 22, 2026)**, next to the 3 public lessons: unlisted, about 12 minutes, no Short, each with a PDF
  (one-page refresher, 12 quick questions, answers). No "Day 1, Day 2": paying students pick any topic. Fundamentals,
  Pharmacology and Med-Surg are filled first. Nothing goes in before the best Gemini model has checked all of it.
- Comments: Monday, Wednesday, Friday, up to 15 replies. Personal health questions go to the owner, never answered.

## Stories (`lesson.py`)
- Anime first: a real, ongoing situation on the unit, with a patient who talks. Never a classroom scene.
- 3 cases. Each has 2-3 nursing decisions. The narrator says "Your call", the video pauses, then the decision is explained.
- A wrong answer from a coworker is always corrected, with the reason. Doctors are respectful; nurses speak up politely.
- Only the cast and the patient speak. For anyone else (a daughter, a porter) the narrator says who is talking.
- A nursing student never takes, reads back or carries out a phone order. The licensed nurse does.
- **The same patient is always the same person**: one voice, one look, one age, kept in `bible.json` under "patients".
- **"Next time" is a promise**: the teaser is about the topic that really comes next.
- ER triage, nursing home and isolation cases come up often.

## Exam questions
- NCLEX-style, in our own words, right after the decision they test. Marsha stands beside the card; the narrator reads it.
- **At least one select-all-that-apply question in every lesson.** The whole question and all options always show.

## Accuracy comes first
- Every case passes a separate clinical review or is dropped. The best Gemini model is kept for these reviews.
- If only the lighter model is free, the script waits for the best one while there is time. If the slot is close, it goes
  out and the email asks the owner to watch those cases.
- Standard textbook facts and doses only. The numbers on screen are the numbers said; the pump never shows a made-up rate.

## Picture and sound
- Show what is said: every line about something visible gets a picture, in a real hospital setting, with whole people.
- Close-ups show the case's own nurse and patient. Patients in bed sit up, in a gown and non-skid socks.
- Devices and lab boards show only numbers that were said; anything not said shows as ---. (`clinical.py`)
- Nobody who speaks is hidden behind the bed. Children are drawn smaller than adults.
- Only hospital and study pictures and sounds exist in this bot. The story always serves the lesson: no romance or gossip.
- 1440p, drawn at full size, never stretched. (`res.py`)
- Everyone who speaks is on screen. Nursing words are said the way nurses say them ("add pie", "N-clex"). (`voices.py`)
- Real sound recordings: put audio files in Drive, `Make Nursing Click / sounds / hospital` (or `office`, `quiet`).

## Words
- Easy to follow by listening once. The correct medical word stays, then plain words explain it. (`plain.py`)
- YouTube: no tags, no hashtags, only a brief description (owner rule, Dec 25, 2026).

## Changing a finished video
- `remake` in the lesson or website workflow makes a video again with today's code and swaps it in. The old one is set to
  private, never deleted. A lesson that is already public is left alone. A corrected script goes in `fixes/`.
