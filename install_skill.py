#!/usr/bin/env python3
"""Install the bundled grade-tests skill into the user's global Claude skills
directory (~/.claude/skills/grade-tests) so that `claude` — including the
sessions this app spawns — auto-discovers the /grade-tests skill. Cross-platform:
~ expands to the right home on Windows 10/11 and Debian-based Linux.

Run once after install:  <venv>/python install_skill.py
"""
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def find_source():
    for cand in (
        os.path.join(HERE, "skills", "grade-tests"),          # bundled next to app
        os.path.join(os.path.expanduser("~"), "ClaudeHome", "skills", "grade-tests"),
    ):
        if os.path.isfile(os.path.join(cand, "SKILL.md")):
            return cand
    return None


def main():
    src = find_source()
    if not src:
        print("Could not find the grade-tests skill source.", file=sys.stderr)
        sys.exit(1)
    dest = os.path.join(os.path.expanduser("~"), ".claude", "skills", "grade-tests")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.abspath(src) == os.path.abspath(dest):
        print(f"Skill already at {dest}")
        return
    if os.path.exists(dest):
        shutil.rmtree(dest)
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns("__pycache__"))
    print(f"Installed grade-tests skill -> {dest}")


if __name__ == "__main__":
    main()
