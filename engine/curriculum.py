"""The whole nursing school program, topic by topic - the bot works through all of it.

next_topic(done) picks what the next lesson teaches: the course with the fewest lessons so far, then the first of its
topics not taught yet. When every topic has been taught, a new round starts (new cases, new angles, same list).

Every lesson is also tied to the NCLEX test plan (client needs) and uses the clinical judgment steps nursing exams
are built on, so each case doubles as an NCLEX-style scenario.
"""
from __future__ import annotations

from collections import Counter

PROGRAM: dict[str, tuple[str, list[str]]] = {
    "fundamentals": ("Fundamentals of Nursing", [
        "the nursing process (ADPIE)", "vital signs and what is abnormal", "pain assessment and comfort", "hand hygiene and standard precautions",
        "isolation precautions: airborne vs droplet vs contact vs protective", "C. diff: contact precautions, soap and water not alcohol gel",
        "skin integrity: pressure injury stages 1-4", "Braden scale, turning every 2 hours and floating heels", "wound care and dressing changes",
        "fall risk: a patient found on the floor, what to do first", "fall prevention and bed safety", "restraints and restraint alternatives",
        "body mechanics, transfers and the gait belt", "immobility complications", "hygiene and oral care", "nutrition and enteral feeding",
        "intake and output", "elimination: catheters and CAUTI prevention", "bowel care and constipation", "oxygen delivery devices",
        "sleep and rest", "documentation and charting", "patient rights, consent and HIPAA", "therapeutic communication",
        "medication administration: the rights of med safety", "specimen collection", "admission, transfer and discharge"]),
    "assessment": ("Health Assessment", [
        "head-to-toe assessment", "lung sounds: crackles, wheezes, stridor", "heart sounds and pulses", "abdominal assessment order",
        "neuro checks and the Glasgow Coma Scale", "pupils and level of consciousness", "skin assessment and turgor", "edema grading",
        "pain scales for adults, children and nonverbal patients", "health history interview", "focused vs comprehensive assessment",
        "assessing the older adult", "cultural considerations in assessment"]),
    "patho": ("Pathophysiology", [
        "fluid and electrolyte imbalances", "acid-base: ABG interpretation", "inflammation and infection", "sepsis and septic shock",
        "types of shock", "heart failure", "hypertension", "atherosclerosis and MI", "COPD vs asthma", "pneumonia",
        "diabetes type 1 vs type 2", "DKA vs HHS", "kidney failure: AKI vs CKD", "liver failure and cirrhosis", "stroke",
        "increased intracranial pressure", "thyroid disorders", "adrenal disorders: Addison's vs Cushing's", "cancer basics",
        "immune disorders and anaphylaxis", "anemia", "clotting disorders and DVT/PE"]),
    "pharm": ("Pharmacology", [
        "dosage calculations and drip rates", "insulin types and timing", "anticoagulants: heparin vs warfarin vs DOACs", "antiplatelets",
        "digoxin and when to hold it", "beta blockers", "ACE inhibitors and ARBs", "diuretics and potassium", "opioids and naloxone",
        "non-opioid analgesics", "antibiotics and allergic reactions", "vancomycin and peak/trough", "corticosteroids", "thyroid meds",
        "psych meds: SSRIs, antipsychotics, lithium", "seizure meds", "respiratory meds: inhalers and bronchodilators", "GI meds",
        "IV fluids: isotonic vs hypotonic vs hypertonic", "blood transfusion and reactions", "high-alert medications",
        "polypharmacy and the Beers criteria in older adults", "medication reconciliation", "pediatric dosing safety"]),
    "medsurg": ("Medical-Surgical Nursing", [
        "ER triage: who gets seen first", "triage red flags at the front door", "chest pain in the ER", "post-op care and complications",
        "pre-op checklist", "GI bleed", "diabetic emergencies", "hypoglycemia at the bedside", "respiratory distress", "chest tubes",
        "tracheostomy care and suctioning", "stroke: BE FAST and tPA timing", "seizure precautions", "head injury", "spinal cord injury",
        "fractures, casts and compartment syndrome", "joint replacement care", "burns", "renal: dialysis and fistula care",
        "delirium vs dementia", "UTI that shows up as confusion in an older adult", "dysphagia and aspiration precautions",
        "oncology: neutropenic precautions", "pain management after surgery", "rapid response: recognizing deterioration"]),
    "maternal": ("Maternal-Newborn Nursing", [
        "prenatal care and danger signs", "stages of labor", "fetal heart rate patterns and decelerations", "preeclampsia and magnesium",
        "postpartum hemorrhage", "postpartum assessment (BUBBLE-HE)", "newborn assessment and Apgar", "newborn jaundice",
        "breastfeeding support", "gestational diabetes", "placenta previa vs abruption", "Rh incompatibility", "newborn safety and security"]),
    "peds": ("Pediatric Nursing", [
        "growth and development milestones", "pediatric vital signs", "dehydration in children", "respiratory: croup, RSV, bronchiolitis",
        "asthma in children", "fever and febrile seizures", "immunization schedule basics", "child abuse warning signs", "pediatric pain",
        "congenital heart defects", "cystic fibrosis", "talking to children and including the parent", "pediatric med safety"]),
    "mental": ("Psychiatric & Mental Health Nursing", [
        "therapeutic communication in mental health: what to say and what not to say", "suicide risk assessment and safety", "depression", "bipolar disorder and lithium", "schizophrenia",
        "anxiety and panic", "substance withdrawal: alcohol and CIWA", "eating disorders", "de-escalation of an agitated patient",
        "restraint and seclusion rules", "personality disorders", "dementia care and communication", "PTSD and trauma-informed care"]),
    "community": ("Community & Public Health Nursing", [
        "home health visit safety check", "home visit: spotting a declining patient", "vaccination", "disease outbreaks and contact tracing",
        "levels of prevention", "health promotion and screening", "long-term care and nursing home nursing",
        "end-of-life comfort care and hospice", "disaster triage", "social determinants of health", "school nursing"]),
    "ebp": ("Evidence-Based Practice & Research", [
        "the evidence pyramid", "PICO questions", "reading a research article", "quality improvement", "patient safety and reporting errors",
        "ethics in research and informed consent"]),
    "leadership": ("Leadership & Management", [
        "prioritization: who do you see first", "delegation to LPNs and CNAs", "SBAR handoff", "speaking up about an unsafe order",
        "chain of command", "conflict on the unit", "staffing and assignments", "legal: negligence and malpractice",
        "scope of practice", "incident reports", "time management on a busy shift"]),
    "newgrad": ("New Grad Nurse: the First Year", [   # owner rule (Dec 22, 2026): a class for new nurses
        "your first shift as a new nurse", "a shift report that misses nothing", "calling the provider at 3 AM: what to have ready",
        "planning your shift with 5 patients", "your first code blue: what the new nurse does", "when you do not know: asking for help safely",
        "working with your preceptor", "charting that protects you and your patient", "your first medication error: what to do next",
        "your first patient death", "answering an upset patient or family member", "handling incivility from a coworker",
        "surviving night shift", "burnout and compassion fatigue in the first year", "when to call a rapid response as a new nurse"]),
}

# NCLEX test plan (client needs) - each lesson names the one it trains
CLIENT_NEEDS = ["Management of Care", "Safety and Infection Control", "Health Promotion and Maintenance", "Psychosocial Integrity",
                "Basic Care and Comfort", "Pharmacological and Parenteral Therapies", "Reduction of Risk Potential",
                "Physiological Adaptation"]

# the clinical judgment steps nursing exams are built on - every case walks through them
JUDGMENT_STEPS = ["recognize cues", "analyze cues", "prioritize hypotheses", "generate solutions", "take action", "evaluate outcomes"]

NCLEX_RULE = f"""NCLEX SCENARIOS (owner rule - cover the whole nursing program and prepare students for the NCLEX):
- Every case is an NCLEX-style scenario: realistic, with the cues a test item would give (vitals, labs, what the
  patient says, what you see), and it walks through the clinical judgment steps: {', '.join(JUDGMENT_STEPS)}.
- Name the NCLEX client-need category the lesson trains (one of: {', '.join(CLIENT_NEEDS)}).
- Mix question styles across a lesson: priority ("which patient first"), first action, "which finding needs follow-up",
  select all that apply, "which statement shows the teaching worked", and a case-study item where a cue changes and the
  answer changes with it. Written in your own words, never copied from any real test bank."""


def next_topic(done: list[str]) -> tuple[str, str]:
    """(course key, topic): the least-covered course first, then its first topic not taught in this round."""
    count = Counter(done)
    round_no = min(count.get(t, 0) for _, topics in PROGRAM.values() for t in topics)
    per_course = {k: sum(1 for t in topics if count.get(t, 0) > round_no) for k, (_, topics) in PROGRAM.items()}
    share = {k: per_course[k] / len(PROGRAM[k][1]) for k in PROGRAM}
    for key in sorted(PROGRAM, key=lambda k: (share[k], list(PROGRAM).index(k))):
        for topic in PROGRAM[key][1]:
            if count.get(topic, 0) <= round_no:
                return key, topic
    return "fundamentals", PROGRAM["fundamentals"][1][0]


# OWNER RULE (Dec 22, 2026): the paid library opens with full shelves in the classes students struggle with most
LIBRARY_FIRST = ("fundamentals", "pharm", "medsurg")


def library_topic(done: list[str]) -> tuple[str, str]:
    """What the next library video teaches: the three first classes in turn until every topic of theirs is there, then the
    others, evenly. When the whole program is there, next_topic starts a new round."""
    have = Counter(done)
    for group in (LIBRARY_FIRST, tuple(k for k in PROGRAM if k not in LIBRARY_FIRST)):
        left = {k: [t for t in PROGRAM[k][1] if not have.get(t)] for k in group}
        open_ = [k for k in group if left[k]]
        if open_:
            key = min(open_, key=lambda k: (len(PROGRAM[k][1]) - len(left[k]), group.index(k)))
            return key, left[key][0]
    return next_topic(done)


def coverage(done: list[str]) -> str:
    """One line for the email report: how much of the program has been taught."""
    total = sum(len(t) for _, t in PROGRAM.values())
    taught = len({t for t in done if any(t in topics for _, topics in PROGRAM.values())})
    return f"{taught} of {total} program topics taught"
