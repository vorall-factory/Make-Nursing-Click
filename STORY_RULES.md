# Nurse Marie Pierre — story rules (from the owner)
- Fictional entertainment drama, not medical advice. Hospital is the backdrop.
- Pilot (episode 1): narrator overview — who Marie is, where she's from in Haiti, why nursing,
  how she got to this hospital, the main cast, what viewers should expect (work drama, hospital
  politics, rivalries, friendships, romance, life lessons). Ends by launching the first storyline.
- Work drama is the core; dating/romance is one thread. A-plot usually work, B-plot personal.
- Every episode carries a bigger lesson that teaches viewers something; stated at the end.
- Narrator used when needed: recap, transitions, inner thoughts, the lesson.
- A new episode EVERY DAY (7 days a week, 5:00 AM New York); each opens with a recap of the previous one and continues the story; cliffhanger endings.
- Episodes ~15 minutes (14-16). Posting every day at 5:00 AM New York; Short ~2 h later.
- Episode order: "Previously on..." recap -> narrator introduces tonight's episode (title + setup) -> cold-open hook -> A/B plots -> lesson -> cliffhanger.
- Narration should feel like real-life hospital drama: grounded, realistic workplace situations
  (short staffing, double shifts, write-ups, gossip, favoritism, burnout, new managers, patient
  families, cliques, promotions), told like a true story.
- Every character (and the narrator) has a unique voice, never shared.
- Locations include outside the hospital (dates, restaurant, bar/lounge, coffee shop, apartment,
  street at night, car, park, church/family) and Haiti flashbacks.
- Sound: location ambience + script-called sound effects, always under the dialogue.
- Speech bubbles per character (shout/whisper/thought variants); narrator in a caption box.
- Make every episode gripping: hook in the first 15 s, secrets the viewer knows first, clashing goals,
  planted twists, Friday mega-cliffhanger, humor between the drama.
- Own Gemini key (separate Google Cloud project), own repo, no code shared with other engines.
- Animation is limited (characters stand, talk, pose, react). The narrator fills the gaps:
  any action the puppets can't show (running down a hallway, a code blue, a kiss, a slap, a car
  crash, a long night shift, travel) is told by the narrator over the scene, backed by sound
  effects, camera moves and short on-screen cards ("2 HOURS LATER", "CODE BLUE - ROOM 214").
  The writer must only stage what the animation can do; everything else goes to narration.
- The hospital is fictional (name, city, units invented in the show bible; used on signs, badges, PA calls).
  No real hospital names.
- Locations are built by the bot itself from "set" settings (room type + walls + props + lighting),
  the same way characters are; the engine ships the building blocks (room shells + prop library).
- Nothing random: every new character, location, prop, sound or storyline the bot creates must be
  required by the current episode's script or the season plan, and must be recorded in the show bible
  with WHY it exists (which plot/arc it serves). A continuity check rejects anything that isn't tied
  to the story (no characters that appear from nowhere, no sets nobody visits, no dropped threads).
- Marie lives and works in the US; Haiti = birthplace, backstory, flashbacks, family, culture.
- Hospital: St. Celestine Memorial Hospital ("St. Celestine"), Brooklyn, New York. Marie works on 4 West Med-Surg.
- No Haiti locations on screen, ever. Marie lives in Brooklyn; her Haitian background is told by the narrator over US scenes.
- Narration plays over the actual scene (location + characters), voice only - no caption box.
- SCHEDULE (owner rule): a new episode EVERY DAY, 7 days a week, at 5:00 AM New York (Short ~2 h later). Locked in engine/main.py.
- SHOW WHAT IS NARRATED (owner rule): when the narration (or a line) describes something happening, the screen must show it,
  drawn in code with motion and sound (engine/moments.py): a patient in the room -> a patient lying in a hospital bed with a monitor
  and IV; an IV -> the IV bag dripping into an arm; vitals -> the heart monitor; an alarm/crash -> the monitor flashing red; a code ->
  red lights and a crash cart rushing; a stretcher; rushing down the hall; an ambulance; driving -> a car on the road (headlights at
  night) or hands on the wheel; the subway; a phone call; a text (the messages appear on the phone); time passing -> a clock racing;
  charting; meds; coffee/break; sleeping; rain; the elevator; family in the waiting room; a dinner date; a romantic moment.
  The writer picks the "moment" for each such line; if it forgets, the engine finds it from the words.
- NEVER LIMITED TO THE BUILT-IN PICTURES (owner rule): when a scene needs a picture the library doesn't have (a birthday party,
  a police car, a wheelchair at discharge, a funeral...), the writer marks the line "custom" and describes it; Gemini lays out a
  NEW picture from the drawing kit in engine/moments.py (backgrounds + 70 parts: people in any pose, vehicles, furniture, medical
  gear, signs, weather... each with motion), the code draws it in the show's style and time of day, and it is saved in the show
  bible ("pictures") so later episodes reuse it. Gemini only arranges parts - it never writes code - so a bad answer can't break
  a run; if a design fails, the line falls back to a built-in picture. Never leave an action without a picture.
- SENSE OF TIME (owner rule): every scene has a story clock (HH:MM). The clock moves forward through the episode and always
  matches what is said: a graveyard/night shift is 23:00-07:00 (dark windows, night sky, night lighting), mornings are morning,
  evenings are evening. If a line says "3 a.m.", "midnight", "graveyard shift" or "the next morning", the clock follows it
  (engine/story.py fix_story_time). Wall clocks, windows, skies, car dashboards and the on-screen time all show the story time.

