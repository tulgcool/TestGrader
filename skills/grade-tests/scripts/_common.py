"""
_common.py — cross-platform helpers shared by the grade-tests scripts.

No hardcoded paths: every external binary (LibreOffice, claude) is resolved at
runtime against PATH and the usual per-OS install locations, so the same code
runs on Windows 10/11 and Debian-based Linux.
"""
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(HERE)
# DejaVu Sans is the bundled face: unlike Noto Sans Hebrew it covers Hebrew AND
# Latin/digits/punctuation/symbols (✓ ✗) in one font, so mixed comment lines like
# "✓ 1ה 3/5" render without tofu boxes.
FONT_DIR = os.path.join(SKILL_ROOT, "assets", "fonts")
FONT_REGULAR = os.path.join(FONT_DIR, "DejaVuSans.ttf")
FONT_BOLD = os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf")


def find_binary(names, extra_dirs=()):
    """Return the first existing executable from `names`, searching PATH then
    a list of well-known install dirs. `names` may include .exe/.cmd variants."""
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    for d in extra_dirs:
        for n in names:
            cand = os.path.join(d, n)
            if os.path.isfile(cand) and os.access(cand, os.X_OK):
                return cand
            # Windows: os.access X_OK is unreliable, accept presence
            if os.name == "nt" and os.path.isfile(cand):
                return cand
    return None


def find_libreoffice():
    """Locate the LibreOffice headless binary across OSes."""
    names = ["soffice", "libreoffice"]
    if os.name == "nt":
        names = ["soffice.exe", "soffice.com"]
    extra = [
        r"C:\Program Files\LibreOffice\program",
        r"C:\Program Files (x86)\LibreOffice\program",
        "/usr/bin", "/usr/local/bin", "/snap/bin",
        "/Applications/LibreOffice.app/Contents/MacOS",
    ]
    return find_binary(names, extra)


def find_claude():
    """Locate the Claude Code CLI across OSes."""
    names = ["claude"]
    if os.name == "nt":
        names = ["claude.cmd", "claude.exe", "claude"]
    extra = [
        os.path.expanduser("~/.local/bin"),
        os.path.expanduser("~/AppData/Roaming/npm"),
        "/usr/local/bin",
    ]
    return find_binary(names, extra)


def find_hebrew_font(bold=False):
    """Return a path to a Hebrew-capable TTF: the bundled Noto Sans Hebrew first,
    then common system locations as a fallback."""
    bundled = FONT_BOLD if bold else FONT_REGULAR
    if os.path.isfile(bundled):
        return bundled
    stem = "DejaVuSans-Bold" if bold else "DejaVuSans"
    candidates = [
        f"/usr/share/fonts/truetype/dejavu/{stem}.ttf",
        "C:\\Windows\\Fonts\\arialuni.ttf",  # Arial Unicode (Hebrew+Latin)
        "C:\\Windows\\Fonts\\arial.ttf",      # Arial has Hebrew + Latin on Windows
        "/Library/Fonts/Arial Unicode.ttf",
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    raise FileNotFoundError("No Hebrew-capable font found; bundled font missing.")


def eprint(*a, **k):
    print(*a, file=sys.stderr, **k)
