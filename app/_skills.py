"""Robust access to the grade-tests skill's shared helpers (find_claude,
find_libreoffice) from the app.

The skill ships its helpers in <skill>/scripts/_common.py. Reaching that file via
a single relative path is fragile: the layout differs between a source checkout
and a PyInstaller bundle (where data lives under sys._MEIPASS). This module tries
every known layout and, if it still can't find the skill, falls back to small
self-contained implementations so the app always launches.
"""
import os
import shutil
import sys


def _candidate_scripts_dirs():
    dirs = []
    # PyInstaller bundle: data files are extracted under sys._MEIPASS.
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        dirs.append(os.path.join(meipass, "skills", "grade-tests", "scripts"))
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        dirs.append(os.path.join(exe_dir, "_internal", "skills", "grade-tests", "scripts"))
        dirs.append(os.path.join(exe_dir, "skills", "grade-tests", "scripts"))
    # Source checkout: app/ -> TestGrader/ -> ClaudeHome/skills/grade-tests/scripts
    here = os.path.dirname(os.path.abspath(__file__))
    dirs.append(os.path.join(here, "..", "..", "skills", "grade-tests", "scripts"))
    # Last resort: a globally-installed skill copy.
    home = os.path.expanduser("~")
    dirs.append(os.path.join(home, ".claude", "skills", "grade-tests", "scripts"))
    dirs.append(os.path.join(home, "ClaudeHome", "skills", "grade-tests", "scripts"))
    return dirs


def _load_common():
    for d in _candidate_scripts_dirs():
        if os.path.isfile(os.path.join(d, "_common.py")):
            if d not in sys.path:
                sys.path.insert(0, d)
            try:
                import _common  # type: ignore
                return _common
            except Exception:
                continue
    return None


_common = _load_common()


def _find_binary(names, extra_dirs=()):
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    for d in extra_dirs:
        for n in names:
            cand = os.path.join(d, n)
            if os.path.isfile(cand) and (os.name == "nt" or os.access(cand, os.X_OK)):
                return cand
    return None


if _common is not None:
    find_claude = _common.find_claude
    find_libreoffice = _common.find_libreoffice
else:
    def find_claude():
        names = ["claude.cmd", "claude.exe", "claude"] if os.name == "nt" else ["claude"]
        return _find_binary(names, [
            os.path.expanduser("~/.local/bin"),
            os.path.expanduser("~/AppData/Roaming/npm"),
            "/usr/local/bin",
        ])

    def find_libreoffice():
        names = ["soffice.exe", "soffice.com"] if os.name == "nt" else ["soffice", "libreoffice"]
        return _find_binary(names, [
            r"C:\Program Files\LibreOffice\program",
            r"C:\Program Files (x86)\LibreOffice\program",
            "/usr/bin", "/usr/local/bin", "/snap/bin",
        ])
