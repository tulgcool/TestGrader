#!/usr/bin/env python3
"""
annotate.py — burn a grading JSON into a graded PDF, deterministically and with
ZERO model tokens. The model only emits structured JSON; this script does all
layout: it widens each page with a blank margin strip on the chosen side and
writes short Hebrew (RTL) comments next to each question, plus per-page and
overall score boxes.

Input  : grading/<student>.json  (schema in SKILL.md)
Source : the original student PDF (json.source_pdf, relative to project)
Output : graded/<student>_graded.pdf

Run with the project's venv python.
"""
import argparse
import json
import os
import sys

import fitz  # PyMuPDF
from bidi.algorithm import get_display

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import find_hebrew_font, eprint  # noqa: E402

GREEN = (0.0, 0.45, 0.0)
RED = (0.80, 0.0, 0.0)
DARK = (0.10, 0.10, 0.10)
STRIP_BG = (1.0, 1.0, 0.96)
SEP = (0.75, 0.75, 0.70)


def shape(text):
    """Logical -> visual order for RTL rendering (Hebrew needs reordering, not
    glyph reshaping). Keeps embedded digits/Latin correct via the bidi algo."""
    return get_display(text, base_dir="R")


def wrap(font, text, fontsize, max_w):
    """Word-wrap logical text to fit max_w; returns list of logical lines."""
    words = text.split()
    lines, cur = [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if font.text_length(trial, fontsize) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines or [""]


def draw_rtl_block(page, font, fontname, lines, x_right, y, fontsize, color, lh):
    """Draw right-aligned RTL lines starting at baseline y; return new y."""
    for ln in lines:
        vis = shape(ln)
        w = font.text_length(vis, fontsize)
        page.insert_text((x_right - w, y), vis, fontname=fontname,
                         fontsize=fontsize, color=color)
        y += lh
    return y


def main():
    ap = argparse.ArgumentParser(description="Burn grading JSON into a graded PDF.")
    ap.add_argument("grading_json", help="path to grading/<student>.json")
    ap.add_argument("--project", help="project root (default: parent of grading/)")
    ap.add_argument("--out", help="output PDF path (default graded/<student>_graded.pdf)")
    ap.add_argument("--side", choices=["right", "left"], default=None,
                    help="margin side (default: from json.margin_side or 'right')")
    ap.add_argument("--margin-frac", type=float, default=0.34,
                    help="margin width as fraction of page width (default 0.34)")
    ap.add_argument("--fontsize", type=float, default=11.0)
    args = ap.parse_args()

    data = json.load(open(args.grading_json, encoding="utf-8"))
    project = args.project or os.path.dirname(
        os.path.dirname(os.path.abspath(args.grading_json)))
    side = args.side or data.get("margin_side", "right")
    student = data.get("student") or os.path.splitext(
        os.path.basename(args.grading_json))[0]

    src_pdf = data.get("source_pdf")
    if not src_pdf:
        src_pdf = os.path.join(project, "tests", f"{student}.pdf")
    if not os.path.isabs(src_pdf):
        src_pdf = os.path.join(project, src_pdf)
    if not os.path.isfile(src_pdf):
        eprint(f"!! source PDF not found: {src_pdf}")
        sys.exit(2)

    font_path = find_hebrew_font()
    font = fitz.Font(fontfile=font_path)
    fs = args.fontsize
    lh = fs * 1.35

    src = fitz.open(src_pdf)
    out = fitz.open()

    # group items by 1-based page
    by_page = {}
    for it in data.get("items", []):
        by_page.setdefault(int(it.get("page", 1)), []).append(it)

    for pidx in range(len(src)):
        sp = src[pidx]
        w, h = sp.rect.width, sp.rect.height
        mw = w * args.margin_frac
        np = out.new_page(width=w + mw, height=h)
        np.insert_font(fontname="heb", fontfile=font_path)

        if side == "right":
            content_rect = fitz.Rect(0, 0, w, h)
            strip = fitz.Rect(w, 0, w + mw, h)
        else:
            content_rect = fitz.Rect(mw, 0, mw + w, h)
            strip = fitz.Rect(0, 0, mw, h)

        np.show_pdf_page(content_rect, src, pidx)
        np.draw_rect(strip, color=SEP, fill=STRIP_BG, width=0.5)

        pad = 8
        x_right = strip.x1 - pad
        items = sorted(by_page.get(pidx + 1, []),
                       key=lambda i: float(i.get("anchor", {}).get("y_frac", 0.5)))
        cursor = pad + lh
        for it in items:
            y_anchor = float(it.get("anchor", {}).get("y_frac", None)
                             if it.get("anchor") else None) if it.get("anchor") else None
            target = (y_anchor * h) if y_anchor is not None else cursor
            y = max(cursor, target)
            correct = bool(it.get("correct", it.get("awarded", 0) == it.get("max", 0)))
            color = GREEN if correct else RED
            qid = it.get("qid", "")
            awarded, mx = it.get("awarded"), it.get("max")
            score = f" {awarded}/{mx}" if awarded is not None and mx is not None else ""
            mark = "✓" if correct else "✗"
            head = f"{mark} {qid}{score}".strip()
            y = draw_rtl_block(np, font, "heb", [head], x_right, y, fs, color, lh)
            comment = (it.get("comment_he") or "").strip()
            if comment:
                lines = wrap(font, comment, fs, mw - 2 * pad)
                y = draw_rtl_block(np, font, "heb", lines, x_right, y, fs, DARK, lh)
            cursor = y + lh * 0.4

    # overall score box on page 1 of the output, top of the margin strip
    ta, tm = data.get("total_awarded"), data.get("total_max")
    if ta is not None and tm is not None and len(out) > 0:
        p0 = out[0]
        w0 = src[0].rect.width
        mw0 = w0 * args.margin_frac
        if side == "right":
            box = fitz.Rect(w0 + 6, 6, w0 + mw0 - 6, 6 + lh * 1.8)
        else:
            box = fitz.Rect(6, 6, mw0 - 6, 6 + lh * 1.8)
        p0.draw_rect(box, color=DARK, fill=(1, 1, 1), width=1.0)
        txt = shape(f"ציון: {ta}/{tm}")  # "ציון: a/m"
        tw = font.text_length(txt, fs + 3)
        p0.insert_text((box.x1 - 8 - tw, box.y0 + lh + 2), txt,
                       fontname="heb", fontsize=fs + 3, color=DARK)

    out_path = args.out
    if not out_path:
        gdir = os.path.join(project, "graded")
        os.makedirs(gdir, exist_ok=True)
        out_path = os.path.join(gdir, f"{student}_graded.pdf")
    out.save(out_path, deflate=True)
    out.close()
    src.close()
    print(out_path)


if __name__ == "__main__":
    main()
