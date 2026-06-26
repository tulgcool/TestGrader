---
name: grade-tests
description: "Grade scanned/handwritten exams against an official answer key and burn short per-question comments (Hebrew or any language) into a graded PDF margin — fast and token-cheap. Use whenever the user has a test project (questions + official solution + student test PDFs) and wants them graded with inline feedback, or says /grade. Builds on read-handwriting for legible single-pass reads."
---

# /grade-tests

Grade a whole project of student exams against an official solution, then write
short per-question comments into the **margin** of each student's PDF — without
re-reading pages or re-parsing the question doc every run.

## The economics that drive the design

Two things waste tokens in test grading: (1) re-parsing the question/solution
`.docx` (equations are embedded WMF/OLE objects) on every run, and (2) the vision
server's blind downscale of raw scans → smeared strokes → re-reads. This skill
removes both: `build_cache.py` converts the docs to PDF **once** (LibreOffice
rasterizes the equations) and renders every page — questions, solution, and each
student test — to capped, enhanced JPEGs the model reads in **one pass**. The
model then emits a structured JSON of grades+comments, and `annotate.py` burns the
PDF deterministically. **The model never lays out the PDF or re-reads its output.**

## Project layout

```
<project>/
  questions/   one exam file (.docx/.pdf/images)
  solution/    official answer key (.docx/.pdf/images) + point values
  tests/       one PDF (or image) per student   -> <student>.pdf
  build/       CACHE (generated): questions/*.jpg, solution/*.jpg, prepped/<student>/*.jpg
  grading/     <student>.json  (you write these)
  graded/      <student>_graded.pdf  (annotate.py writes these)
```

Run scripts with the project's Python (the bundled venv): `~/ClaudeHome/TestGrader/.venv/bin/python`.

## Workflow

1. **Build the cache (once; cheap to re-run — it skips unchanged inputs):**
   ```
   <venv>/python ~/ClaudeHome/skills/grade-tests/scripts/build_cache.py <project>
   ```
   For `.docx/.doc` it converts via Microsoft Word when available (Windows/macOS,
   best equation fidelity), else LibreOffice. Produces `build/questions/*.jpg`,
   `build/solution/*.jpg`, `build/prepped/<student>/*.jpg`, each ≈1530 tokens.

2. **Read the key once.** Read `build/questions/*.jpg` and `build/solution/*.jpg`
   to learn the questions, the correct answers, and the **points per sub-question**.
   Hold this as the rubric. Don't re-read it per student.

3. **Grade each student, one page at a time.** Read `build/prepped/<student>/page*.jpg`
   in a single pass each (read-handwriting discipline). For every sub-question
   decide: correct? points awarded? one short comment in the user's language
   (Hebrew by default) explaining any deduction. Note the **vertical position** of
   the answer on the page as `y_frac` (0=top, 1=bottom) so the comment lands beside it.
   - Only escalate if a page is genuinely unreadable: re-prep that page in bands
     `python ~/ClaudeHome/skills/read-handwriting/scripts/prep.py <png> --out <dir> --bands 3`
     or crop the answer region. Don't escalate by default.

4. **Write `grading/<student>.json`** (schema below).

5. **Burn the graded PDF:**
   ```
   <venv>/python ~/ClaudeHome/skills/grade-tests/scripts/annotate.py <project>/grading/<student>.json
   ```
   → `graded/<student>_graded.pdf`.

6. **Report** each student's total and the key deductions. If the user asks to
   refine ("regrade Q3 stricter", "drop the g=3 deduction"), edit the JSON and
   re-run only `annotate.py` — no re-reading needed.

## grading/<student>.json schema

```json
{
  "student": "test1",
  "source_pdf": "tests/test1.pdf",
  "margin_side": "right",
  "total_awarded": 91,
  "total_max": 100,
  "items": [
    {
      "qid": "1ה",
      "page": 2,
      "awarded": 3,
      "max": 5,
      "correct": false,
      "comment_he": "צורת העקומה של Cv שגויה — חסר המקסימום",
      "anchor": { "y_frac": 0.45 }
    }
  ]
}
```
- `page` is 1-based, matching the student's source PDF.
- `correct: true` → green ✓; `false` → red ✗ + the comment. Leave `comment_he`
  empty for correct parts.
- `anchor.y_frac` is optional; omit it and comments stack from the top.
- `margin_side` `"right"` (default) or `"left"`.

## Rules that keep it fast and cheap

- **Read each image once.** If unsure, re-prep (bands/crop), don't re-Read.
- **The cache is the source of truth.** Never read the raw `.docx`/scan during grading.
- **Comments are short** — one line, the reason for a deduction, not a re-derivation.
- **Layout is the script's job.** Emit JSON; let `annotate.py` place text, colors,
  scores, and the margin strip. Re-running annotate is free (no model tokens).
- **Grade strictly against the official solution + its point scheme.** When the key
  is silent on an edge case, flag it for the user rather than inventing a rule.

## Scripts

- `scripts/build_cache.py` — docs→PDF→capped JPEGs + manifest (incremental).
- `scripts/annotate.py` — JSON → graded PDF with RTL margin comments + score box.
- `scripts/_common.py` — cross-platform binary/font resolution (Win10/11, Debian).
- Bundled font: `assets/fonts/DejaVuSans*.ttf` (Hebrew + Latin + digits + ✓/✗).
