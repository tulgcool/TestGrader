"""Project filesystem layout + CRUD. A "project" is a folder holding the exam
questions, the official solution, and one PDF per student, plus generated
caches and graded output. All paths are derived, never hardcoded per-OS."""
import json
import os
import re
import shutil
import time

# Skill scripts. Prefer the globally-installed copy (~/.claude/skills) so a
# spawned `claude` also auto-discovers /grade-tests, then the ClaudeHome copy,
# then a copy bundled next to the app (PyInstaller). First existing wins.
HOME = os.path.expanduser("~")
_SKILL_CANDIDATES = [
    os.path.join(HOME, ".claude", "skills", "grade-tests"),
    os.path.join(HOME, "ClaudeHome", "skills", "grade-tests"),
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                 "skills", "grade-tests"),
]
SKILL_DIR = next((d for d in _SKILL_CANDIDATES
                  if os.path.isfile(os.path.join(d, "SKILL.md"))),
                 _SKILL_CANDIDATES[1])
SKILL_SCRIPTS = os.path.join(SKILL_DIR, "scripts")

# Where projects are stored. Overridable via env for tests/packaging.
PROJECTS_ROOT = os.environ.get(
    "TESTGRADER_PROJECTS", os.path.join(HOME, "ClaudeHome", "TestGrader", "projects"))

SUBDIRS = ("questions", "solution", "tests", "build", "grading", "graded")
_SAFE = re.compile(r"[^A-Za-z0-9 _.\-֐-׿]")


def safe_name(name):
    name = _SAFE.sub("", name).strip()
    return name or "untitled"


def project_path(name):
    return os.path.join(PROJECTS_ROOT, safe_name(name))


def ensure_root():
    os.makedirs(PROJECTS_ROOT, exist_ok=True)


def create_project(name):
    p = project_path(name)
    for sub in SUBDIRS:
        os.makedirs(os.path.join(p, sub), exist_ok=True)
    cfg = os.path.join(p, "project.json")
    if not os.path.isfile(cfg):
        save_config(name, {
            "name": safe_name(name),
            "language": "he",
            "margin_side": "right",
            "points": "",  # optional override; empty => read printed points from exam
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        })
    return p


def delete_project(name):
    """Remove a project folder and everything in it. Guarded so we only ever
    delete a real project directory directly under PROJECTS_ROOT."""
    full = os.path.abspath(project_path(name))
    root = os.path.abspath(PROJECTS_ROOT)
    if (os.path.dirname(full) == root and os.path.isdir(full)
            and os.path.isfile(os.path.join(full, "project.json"))):
        shutil.rmtree(full)
        return True
    return False


def list_projects():
    ensure_root()
    out = []
    for d in sorted(os.listdir(PROJECTS_ROOT)):
        full = os.path.join(PROJECTS_ROOT, d)
        if os.path.isdir(full) and os.path.isfile(os.path.join(full, "project.json")):
            out.append(load_config(d))
    return out


def load_config(name):
    cfg = os.path.join(project_path(name), "project.json")
    try:
        return json.load(open(cfg, encoding="utf-8"))
    except Exception:
        return {"name": safe_name(name)}


def save_config(name, cfg):
    p = project_path(name)
    os.makedirs(p, exist_ok=True)
    json.dump(cfg, open(os.path.join(p, "project.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    return cfg


def save_upload(name, role, filename, data):
    """role in {questions, solution, tests}. Writes bytes to that subdir."""
    assert role in ("questions", "solution", "tests"), role
    dest_dir = os.path.join(project_path(name), role)
    os.makedirs(dest_dir, exist_ok=True)
    safe_file = os.path.basename(filename).replace("\\", "_").replace("/", "_")
    dest = os.path.join(dest_dir, safe_file)
    with open(dest, "wb") as f:
        f.write(data)
    return dest


def list_files(name):
    p = project_path(name)
    out = {}
    for role in ("questions", "solution", "tests", "graded"):
        d = os.path.join(p, role)
        out[role] = sorted(os.listdir(d)) if os.path.isdir(d) else []
    return out


def delete_file(name, role, filename):
    if role not in ("questions", "solution", "tests"):
        return False
    target = os.path.join(project_path(name), role, os.path.basename(filename))
    if os.path.isfile(target):
        os.remove(target)
        return True
    return False


def students(name):
    """Student ids = test file stems."""
    tdir = os.path.join(project_path(name), "tests")
    if not os.path.isdir(tdir):
        return []
    return sorted({os.path.splitext(f)[0] for f in os.listdir(tdir)
                   if not f.startswith(".")})
