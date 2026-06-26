# PyInstaller spec for TestGrader — build a single-folder desktop app.
# Build per-OS (run on the OS you want to target):
#   <venv>/python -m PyInstaller testgrader.spec
#
# Produces dist/TestGrader/ with the launcher binary. The grading skill (scripts
# + bundled DejaVu fonts) and the web UI are bundled as data so the app is
# self-contained; on first run, run install_skill.py to expose /grade-tests to
# the user's Claude Code.
import os
from PyInstaller.utils.hooks import collect_submodules

block_cipher = None
ROOT = os.path.abspath(".")
# Prefer the in-repo vendored skill (so CI builds bundle it); fall back to the
# developer's ClaudeHome copy when building locally.
SKILL_SRC = os.path.join(ROOT, "skills", "grade-tests")
if not os.path.isdir(SKILL_SRC):
    SKILL_SRC = os.path.join(os.path.expanduser("~"), "ClaudeHome", "skills", "grade-tests")
ICON = os.path.join(ROOT, "installer", "testgrader.ico")
ICON = ICON if os.path.isfile(ICON) else None

datas = [
    (os.path.join(ROOT, "app", "static"), "app/static"),
    (os.path.join(ROOT, "install_skill.py"), "."),
]
# bundle the skill (scripts + fonts) under skills/grade-tests next to the app
if os.path.isdir(SKILL_SRC):
    for sub in ("scripts", "assets", "SKILL.md"):
        s = os.path.join(SKILL_SRC, sub)
        if os.path.isdir(s):
            datas.append((s, f"skills/grade-tests/{sub}"))
        elif os.path.isfile(s):
            datas.append((s, "skills/grade-tests"))

hiddenimports = (collect_submodules("uvicorn") + collect_submodules("fitz")
                 + ["bidi", "bidi.algorithm", "arabic_reshaper", "webview",
                    "fastapi", "multipart"])

a = Analysis(["run.py"], pathex=[ROOT], binaries=[], datas=datas,
             hiddenimports=hiddenimports, hookspath=[], runtime_hooks=[],
             excludes=[], cipher=block_cipher, noarchive=False)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="TestGrader",
          debug=False, strip=False, upx=True, console=False, icon=ICON)
coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, strip=False, upx=True,
               name="TestGrader")
