"""The refresher + quick questions PDF of each library video (same topic as the video).

write_set(script, model) -> the questions and the one-page refresher, reviewed; build_pdf(...) -> the PDF
  1. Gemini writes NCLEX-style questions on the day's topic (own words, never copied from a real test bank)
  2. a separate strict faculty review fixes or removes anything wrong or ambiguous (same rule as the video cases)
  3. the PDF: questions first (room to answer), then the answer key with a short rationale for every option

OWNER RULES: questions match the day's video topic; every PDF carries the AI note and the NCLEX trademark notice.
"""
from __future__ import annotations

import re

from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from xml.sax.saxutils import escape

from . import curriculum, gemini
from .lesson import CLASSES, _ask, _j

N_QUESTIONS = 12
MIN_QUESTIONS = 8                 # fewer than this after the review: written again once, then the run fails
DEEP, MINT, CORAL, INK, SOFT = (HexColor(c) for c in ("#0B3C49", "#2FB89A", "#C8402F", "#1B2A30", "#EAF7F3"))
AI_NOTE = "Questions are created with AI tools for study purposes only. Always follow your instructor, your facility's policy and current references."
NCLEX_NOTE = "NCLEX® is a registered trademark of the National Council of State Boards of Nursing (NCSBN). Make Nursing Click is not affiliated with or endorsed by NCSBN."
LETTERS = "ABCDEF"


# ---------------------------------------------------------------- writing and review
def _questions_prompt(script: dict) -> str:
    notes = " ".join(str(l.get("text", "")) for l in script.get("recap", []))
    cases = "; ".join(c.get("title", "") for c in script.get("cases", []))
    return f"""You write the practice set and the one-page refresher for a nursing library video on "{script['curriculum_topic']}"
({CLASSES[script['course']][0]}). The video covered: {script.get('topic', '')} - cases: {cases}.
Write {N_QUESTIONS} NCLEX-style questions on this topic, in your own words, never copied from any real test bank.
{curriculum.NCLEX_RULE}
- Mix: priority, first action, which finding needs follow-up, teaching check, delegation, and 3 select-all-that-apply.
- Single-answer items have exactly 4 options and one clearly best answer. Select-all items have 5-6 options.
- Standard textbook facts and ranges only. No doses unless it is a standard textbook dose. Fictional patients.
- Plain words a student can follow, keeping the correct medical term.
REFRESHER: what a student rereads the night before the exam, from this topic only. The video ended with: "{notes[:900]}"
Return JSON: {{"refresher": {{"big_idea": "the topic in 1-2 plain sentences", "know": ["6-8 facts to know cold, one line each"],
  "first": ["3-4 things the nurse does first, in order"], "call": ["3-4 findings to report to the provider right away"],
  "traps": ["2-3 mistakes students make on exams"]}},
 "questions": [{{"stem": "...", "options": ["...", "..."], "answers": [0-based index of each correct option],
  "sata": true|false, "rationale": "why the answer is right (1-2 sentences)",
  "why_not": ["one short reason per option, same order as options"]}}]}}"""


def _review(script: dict, qs: list[dict], notes: dict, model: str) -> tuple[list[dict], dict]:
    prompt = f"""You are a strict nursing faculty reviewer and NCLEX item writer. Review this practice set and refresher on
"{script['curriculum_topic']}" for accuracy before nursing students study it. Fix wrong facts, wrong ranges, wrong
priority or delegation, answer keys that are wrong or ambiguous (two best answers), rationales that don't match the key,
and anything that sounds like personal medical advice. Delete any question that cannot be made accurate.
REFRESHER: {_j(notes)}
SET: {_j(qs)}
Return JSON: {{"refresher": {{the corrected refresher in exactly the same shape}}, "questions": [the corrected questions in exactly the same shape]}}"""
    out = _ask(prompt, model, 0.2, "questions", strong=True)
    return _clean(out.get("questions", [])), _clean_notes(out.get("refresher"))


def _clean(raw) -> list[dict]:
    out = []
    for q in raw if isinstance(raw, list) else []:
        if not isinstance(q, dict):
            continue
        opts = [str(o).strip() for o in q.get("options", []) if str(o).strip()][:6]
        ans = sorted({int(a) for a in q.get("answers", []) if str(a).lstrip("-").isdigit() and 0 <= int(a) < len(opts)})
        # the PDF prints its own red "Select all that apply" tag, so the writer's copy of it is taken off the question
        stem = re.sub(r"\s*\(?\s*select all that apply\.?\s*\)?\s*$", "", str(q.get("stem", "")).strip(), flags=re.I)
        why = str(q.get("rationale", "")).strip()
        sata = bool(q.get("sata")) or len(ans) > 1
        if not stem or not why or len(opts) < 4 or not ans or (not sata and len(ans) != 1):
            continue
        why_not = [str(w).strip() for w in q.get("why_not", [])][:len(opts)]
        out.append({"stem": stem, "options": opts, "answers": ans, "sata": sata, "rationale": why,
                    "why_not": why_not + [""] * (len(opts) - len(why_not))})
    return out[:N_QUESTIONS]


PARTS = (("know", "Know this cold", 8), ("first", "What the nurse does first", 4), ("call", "Call the provider for", 4), ("traps", "Exam traps", 3))


def _clean_notes(raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    out = {"big_idea": str(raw.get("big_idea") or "").strip()[:400]}
    for key, _, most in PARTS:
        items = raw.get(key) if isinstance(raw.get(key), list) else []
        out[key] = [str(x).strip()[:220] for x in items if isinstance(x, (str, int, float)) and str(x).strip()][:most]
    return out if out["big_idea"] and len(out["know"]) >= 4 and out["first"] else {}


def write_set(script: dict, model: str) -> dict:
    """{"questions", "refresher", "light"}: light = the best model had no room, so a lighter one did the review."""
    for attempt in (1, 2):
        out = _ask(_questions_prompt(script), model, 0.8, "questions")
        qs, notes = _review(script, _clean(out.get("questions", [])), _clean_notes(out.get("refresher")), model)
        if len(qs) >= MIN_QUESTIONS and notes:
            return {"questions": qs, "refresher": notes, "light": gemini.last_was_lite()}
        print(f"[practice] only {len(qs)} questions cleared the review{'' if notes else ', and no refresher'} (try {attempt})")
    raise RuntimeError("the practice set did not clear the review")


# ---------------------------------------------------------------- the PDF
def _styles() -> dict:
    base = dict(fontName="Helvetica", textColor=INK, alignment=TA_LEFT)
    return {
        "title": ParagraphStyle("t", **base | dict(fontName="Helvetica-Bold", fontSize=20, leading=24, textColor=DEEP)),
        "sub": ParagraphStyle("s", **base | dict(fontSize=10.5, leading=14, textColor=MINT, fontName="Helvetica-Bold")),
        "h": ParagraphStyle("h", **base | dict(fontName="Helvetica-Bold", fontSize=14, leading=18, textColor=DEEP,
                                               spaceBefore=6, spaceAfter=8)),
        "stem": ParagraphStyle("q", **base | dict(fontName="Helvetica-Bold", fontSize=11, leading=15, spaceAfter=4)),
        "opt": ParagraphStyle("o", **base | dict(fontSize=10.5, leading=14, leftIndent=18, spaceAfter=1)),
        "key": ParagraphStyle("k", **base | dict(fontSize=10, leading=13.5, leftIndent=18, spaceAfter=1)),
        "note": ParagraphStyle("n", **base | dict(fontSize=8, leading=10.5, textColor=HexColor("#5A6B70"))),
    }


def _footer(canvas, doc):
    canvas.saveState()
    canvas.setFillColor(DEEP)
    canvas.rect(0, letter[1] - 8, letter[0], 8, fill=1, stroke=0)
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(HexColor("#5A6B70"))
    canvas.drawString(0.75 * inch, 0.5 * inch, "Make Nursing Click · members' library · for study purposes only")
    canvas.drawRightString(letter[0] - 0.75 * inch, 0.5 * inch, f"Page {doc.page}")
    canvas.restoreState()


def build_pdf(script: dict, qs: list[dict], notes: dict, path: str) -> None:
    st = _styles()
    course = CLASSES[script["course"]][0]
    title = escape(script["curriculum_topic"][:1].upper() + script["curriculum_topic"][1:])
    story = [Paragraph(f"{escape(course.upper())} · REFRESHER", st["sub"]), Spacer(1, 4), Paragraph(title, st["title"]), Spacer(1, 8)]
    big = Table([[Paragraph(f"<b>The big idea:</b> {escape(notes['big_idea'])}", st["opt"])]], colWidths=[7 * inch])
    big.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), SOFT), ("BOX", (0, 0), (-1, -1), 0.6, MINT), ("TOPPADDING", (0, 0), (-1, -1), 8),
                             ("BOTTOMPADDING", (0, 0), (-1, -1), 8), ("LEFTPADDING", (0, 0), (-1, -1), 4)]))
    story += [big, Spacer(1, 8)]
    for key, head, _ in PARTS:
        if notes.get(key):
            mark = (lambda i: f"{i}.") if key == "first" else (lambda i: "•")
            story.append(KeepTogether([Paragraph(head, st["h"])] + [
                Paragraph(f"<font color='#2FB89A'><b>{mark(i)}</b></font>&nbsp;&nbsp;{escape(x)}", st["opt"]) for i, x in enumerate(notes[key], 1)] + [Spacer(1, 6)]))
    story += [PageBreak(), Paragraph(f"{escape(course.upper())} · QUICK QUESTIONS", st["sub"]), Spacer(1, 4),
              Paragraph(title, st["title"]), Spacer(1, 8)]
    howto = Table([[Paragraph(f"<b>{len(qs)} NCLEX-style questions</b> on this topic. Answer them all first, "
                              "then check the key at the end. "
                              "<b>Select all that apply</b> items are marked.", st["opt"])]],
                  colWidths=[7 * inch])
    howto.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), SOFT), ("BOX", (0, 0), (-1, -1), 0.6, MINT),
                               ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                               ("LEFTPADDING", (0, 0), (-1, -1), 4)]))
    story += [howto, Spacer(1, 14)]
    for i, q in enumerate(qs, 1):
        tag = " <font color='#C8402F'>(Select all that apply)</font>" if q["sata"] else ""
        block = [Paragraph(f"{i}. {escape(q['stem'])}{tag}", st["stem"])]
        block += [Paragraph(f"<font color='#2FB89A'><b>{LETTERS[j]}.</b></font>&nbsp;&nbsp;{escape(o)}", st["opt"])
                  for j, o in enumerate(q["options"])]
        story.append(KeepTogether(block + [Spacer(1, 12)]))
    story += [PageBreak(), Paragraph("Answer key and rationales", st["h"])]
    for i, q in enumerate(qs, 1):
        ans = ", ".join(LETTERS[a] for a in q["answers"])
        block = [Paragraph(f"{i}. Answer: <font color='#2FB89A'>{ans}</font>", st["stem"]),
                 Paragraph(escape(q["rationale"]), st["key"])]
        block += [Paragraph(f"<b>{LETTERS[j]}.</b> {escape(w)}", st["key"])
                  for j, w in enumerate(q["why_not"]) if w and j not in q["answers"]]
        story.append(KeepTogether(block + [Spacer(1, 10)]))
    story += [Spacer(1, 16), Paragraph(f"{AI_NOTE} {NCLEX_NOTE} Educational content only - not medical advice.", st["note"])]
    doc = SimpleDocTemplate(path, pagesize=letter, leftMargin=0.75 * inch, rightMargin=0.75 * inch,
                            topMargin=0.75 * inch, bottomMargin=0.8 * inch,
                            title=f"Make Nursing Click - {script['curriculum_topic']}", author="Make Nursing Click")
    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
