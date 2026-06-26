#!/usr/bin/env python3
"""
build_cache.py — turn a test project's raw inputs into a compact, token-cheap
cache the grader reads ONCE. Converts .docx/.doc questions+solution to PDF
(LibreOffice rasterizes embedded WMF/OLE equations in the process, so no
separate equation extraction is needed), then renders every page and the
student tests to capped JPEGs via the read-handwriting prep pipeline.

Layout consumed/produced (see SKILL.md):
  <project>/questions/<exam>.docx|pdf|img   -> build/questions/pageN.jpg
  <project>/solution/<key>.docx|pdf|img     -> build/solution/pageN.jpg
  <project>/tests/<student>.pdf|img         -> build/prepped/<student>/pageN.jpg
  <project>/build/manifest.json             (hashes + page lists; skips rebuild)

Run with the project's venv python. Rebuilds only what changed unless --force.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys

import fitz  # PyMuPDF
from PIL import Image, ImageOps, ImageFilter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import find_libreoffice, eprint  # noqa: E402

DOC_EXTS = {".doc", ".docx", ".odt", ".rtf"}
PDF_EXTS = {".pdf"}
IMG_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
MAX_EDGE = 1568
MAX_MP = 1.15


def sha1(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def first_source(folder):
    if not os.path.isdir(folder):
        return None
    files = sorted(
        f for f in os.listdir(folder)
        if os.path.splitext(f)[1].lower() in (DOC_EXTS | PDF_EXTS | IMG_EXTS)
    )
    return os.path.join(folder, files[0]) if files else None


def _convert_with_word(src, pdf):
    """Convert via Microsoft Word automation (docx2pdf -> Word COM). Windows/
    macOS only; renders native + WMF/OLE equations with full fidelity. Raises on
    any failure so the caller can fall back."""
    if os.name not in ("nt", "posix") or sys.platform.startswith("linux"):
        raise RuntimeError("Word automation is only available on Windows/macOS")
    from docx2pdf import convert  # requires Word installed (+ pywin32 on Windows)
    convert(src, pdf)
    if not os.path.isfile(pdf):
        raise RuntimeError("Word did not produce the PDF")
    return pdf


def _convert_with_libreoffice(src, out_dir, pdf):
    soffice = find_libreoffice()
    if not soffice:
        raise RuntimeError("LibreOffice not found")
    subprocess.run(
        [soffice, "--headless", "--convert-to", "pdf", "--outdir", out_dir, src],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if not os.path.isfile(pdf):
        raise RuntimeError(f"LibreOffice did not produce {pdf}")
    return pdf


def to_pdf(src, out_dir):
    """Return a PDF path for `src`, converting `.docx/.doc/...` if needed.

    Engine preference: Microsoft Word (best equation fidelity) when available on
    Windows/macOS, then LibreOffice (cross-platform). PDFs pass through; images
    are handled directly by the caller.
    """
    ext = os.path.splitext(src)[1].lower()
    if ext in PDF_EXTS:
        return src
    if ext in IMG_EXTS:
        return None  # handled directly as an image
    os.makedirs(out_dir, exist_ok=True)
    base = os.path.splitext(os.path.basename(src))[0]
    pdf = os.path.join(out_dir, base + ".pdf")

    errors = []
    # 1) Word, on platforms that can run it
    if not sys.platform.startswith("linux"):
        try:
            eprint("converting via Microsoft Word...")
            return _convert_with_word(src, pdf)
        except Exception as e:
            errors.append(f"Word: {e}")
            eprint(f"   Word unavailable ({e}); trying LibreOffice")
    # 2) LibreOffice fallback (the only path on Linux)
    try:
        return _convert_with_libreoffice(src, out_dir, pdf)
    except Exception as e:
        errors.append(f"LibreOffice: {e}")

    raise RuntimeError(
        "Could not convert "
        f"{os.path.basename(src)} to PDF — install Microsoft Word (Windows/macOS) "
        "or LibreOffice, or provide questions/solution as PDF or images. "
        f"Details: {'; '.join(errors)}")


def fit_cap(im):
    w, h = im.size
    scale = min(1.0, MAX_EDGE / max(w, h))
    if (w * scale) * (h * scale) > MAX_MP * 1_000_000:
        scale = min(scale, (MAX_MP * 1_000_000 / (w * h)) ** 0.5)
    if scale < 1.0:
        im = im.resize((max(1, round(w * scale)), max(1, round(h * scale))),
                       Image.LANCZOS)
    return im


def enhance(im):
    g = ImageOps.grayscale(im)
    g = ImageOps.autocontrast(g, cutoff=1)
    return g.filter(ImageFilter.UnsharpMask(radius=1.5, percent=120, threshold=2))


def save_prepped(pil_img, out_path, quality=90):
    im = enhance(pil_img)
    im = fit_cap(im)
    im = im.convert("L")
    im.save(out_path, "JPEG", quality=quality, optimize=True)
    return im.size


def render_source(src, out_dir, dpi):
    """Render a PDF (or single image) source to prepped pageN.jpg files."""
    os.makedirs(out_dir, exist_ok=True)
    ext = os.path.splitext(src)[1].lower()
    pages = []
    if ext in IMG_EXTS:
        with Image.open(src) as im:
            im = ImageOps.exif_transpose(im)
            op = os.path.join(out_dir, "page1.jpg")
            save_prepped(im, op)
            pages.append(os.path.basename(op))
        return pages
    doc = fitz.open(src)
    zoom = dpi / 72.0
    mat = fitz.Matrix(zoom, zoom)
    for i, page in enumerate(doc, 1):
        pix = page.get_pixmap(matrix=mat, alpha=False)
        mode = "RGB" if pix.n >= 3 else "L"
        im = Image.frombytes(mode, (pix.width, pix.height), pix.samples)
        op = os.path.join(out_dir, f"page{i}.jpg")
        save_prepped(im, op)
        pages.append(os.path.basename(op))
    doc.close()
    return pages


def process_role(project, role, build, dpi, manifest, force):
    """role in {'questions','solution'}: single source -> build/<role>/*.jpg"""
    src = first_source(os.path.join(project, role))
    if not src:
        eprint(f"!! no {role} source found")
        return
    key = f"{role}:{os.path.basename(src)}"
    digest = sha1(src)
    out_dir = os.path.join(build, role)
    if not force and manifest.get(key, {}).get("sha1") == digest and os.path.isdir(out_dir):
        eprint(f"== {role}: cache fresh, skipped")
        return
    pdf = to_pdf(src, os.path.join(build, "_pdf"))
    shutil.rmtree(out_dir, ignore_errors=True)
    pages = render_source(pdf or src, out_dir, dpi)
    manifest[key] = {"sha1": digest, "source": os.path.basename(src), "pages": pages}
    print(f"{role}: {len(pages)} page(s) -> {out_dir}")


def process_tests(project, build, dpi, manifest, force):
    tdir = os.path.join(project, "tests")
    if not os.path.isdir(tdir):
        eprint("!! no tests/ folder")
        return
    students = {}
    for f in sorted(os.listdir(tdir)):
        ext = os.path.splitext(f)[1].lower()
        if ext not in (PDF_EXTS | IMG_EXTS):
            continue
        student = os.path.splitext(f)[0]
        src = os.path.join(tdir, f)
        digest = sha1(src)
        key = f"test:{f}"
        out_dir = os.path.join(build, "prepped", student)
        if not force and manifest.get(key, {}).get("sha1") == digest and os.path.isdir(out_dir):
            eprint(f"== test {student}: cache fresh, skipped")
            students[student] = manifest[key]
            continue
        shutil.rmtree(out_dir, ignore_errors=True)
        pages = render_source(src, out_dir, dpi)
        manifest[key] = {"sha1": digest, "source": f, "student": student, "pages": pages}
        students[student] = manifest[key]
        print(f"test {student}: {len(pages)} page(s) -> {out_dir}")
    return students


def main():
    ap = argparse.ArgumentParser(description="Build the token-cheap grading cache.")
    ap.add_argument("project", help="path to the test project directory")
    ap.add_argument("--dpi", type=int, default=200,
                    help="render DPI before capping (default 200)")
    ap.add_argument("--force", action="store_true", help="rebuild even if unchanged")
    args = ap.parse_args()

    project = os.path.abspath(args.project)
    build = os.path.join(project, "build")
    os.makedirs(build, exist_ok=True)
    mpath = os.path.join(build, "manifest.json")
    manifest = {}
    if os.path.isfile(mpath) and not args.force:
        try:
            manifest = json.load(open(mpath, encoding="utf-8"))
        except Exception:
            manifest = {}

    process_role(project, "questions", build, args.dpi, manifest, args.force)
    process_role(project, "solution", build, args.dpi, manifest, args.force)
    process_tests(project, build, args.dpi, manifest, args.force)

    json.dump(manifest, open(mpath, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"# cache ready: {build}")


if __name__ == "__main__":
    main()
