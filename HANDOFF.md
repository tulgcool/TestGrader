# TestGrader — handoff / architecture notes

Read this instead of re-reading the whole codebase. It captures what the project
is, how it's laid out, the non-obvious decisions, and how to do common tasks.

## What it is

Two deliverables that make grading scanned/handwritten exams fast and token-cheap:

1. **`grade-tests` skill** — the grading engine. Lives in the repo at
   `skills/grade-tests/` (vendored) and is also installed to
   `~/.claude/skills/grade-tests/` so a spawned `claude` auto-discovers
   `/grade-tests`. Builds on the separate `read-handwriting` skill (`prep.py`).
2. **TestGrader desktop app** (`~/ClaudeHome/TestGrader/`) — a Python FastAPI
   backend + single-file web UI shown in a pywebview window (browser fallback on
   Linux). Manages "test projects", a **Grade** button drives `claude` headless
   running the skill, previews graded PDFs, and has dual chat (global + project).
   Cross-platform: Windows 10/11 + Debian-based Linux.

## How grading works (the token-efficiency core)

- `build_cache.py`: converts questions+solution `.docx`→PDF **once** (Word on
  Win/macOS via `docx2pdf`, else LibreOffice — equations get rasterized), renders
  every page + each student test to capped, contrast-enhanced JPEGs (~1530 tok ea),
  incremental via sha1 manifest. Output under `<project>/build/`.
- The model reads the cached questions/solution once to fix the rubric+points, then
  reads each `build/prepped/<student>/*.jpg` in a single pass and emits
  `grading/<student>.json` (per-part: qid, page, awarded, max, correct, comment, y_frac).
- `annotate.py`: deterministically burns the JSON into `graded/<student>_graded.pdf`
  — widens each page with a margin strip, writes RTL Hebrew comments (✓/✗, scores,
  wrapped notes) + an overall score box. **Zero model tokens; re-running is free**,
  which is how refinements work.

## File map (repo root: `~/ClaudeHome/TestGrader/`)

```
app/
  main.py         FastAPI: project CRUD, uploads, graded-PDF serving,
                  /api/preflight, /api/version, /api/update/{check,apply},
                  WS /ws/grade (autonomous) and /ws/chat (global+project, --resume)
  projects.py     project filesystem layout/CRUD; resolves SKILL_DIR/SKILL_SCRIPTS
  preflight.py    detects Claude CLI, document converter (Word/LibreOffice), renderer
  claude_bridge.py spawns `claude -p --output-format stream-json`; async event gen.
                  imports find_claude from app/_skills.py (cursor split this out)
  updater.py      in-app updater; GITHUB_REPO="tulgcool/TestGrader" -> reads
                  .../releases/latest/download/update-manifest.json; apply() only
                  works in a frozen build (source returns "run from source")
  version.py      __version__ (single source of truth; build scripts read it)
  _skills.py      cross-platform binary resolution (find_claude/find_libreoffice)
  static/index.html  the whole UI (sidebar, drop zones, points editor, Grade,
                  progress log, PDF preview, chat panes, "Check for updates")
run.py            launcher: free port -> uvicorn thread -> pywebview window or
                  browser fallback; `--install-skill` copies skill to ~/.claude/skills
skills/grade-tests/  vendored skill: SKILL.md + scripts/{build_cache,annotate,_common}.py
                  + assets/fonts/DejaVuSans*.ttf
installer/
  testgrader.iss  Inno Setup (Windows): InitializeSetup() prereq GATE (aborts if no
                  Claude or no Word/LibreOffice), WebView2 auto-install, shortcuts
  build_installer.ps1  Windows build: venv -> PyInstaller -> WebView2 dl -> ISCC
  build_deb.sh    Linux build: wraps PyInstaller dist into a .deb with a preinst GATE
  Output/         built artifacts (gitignored)
testgrader.spec   PyInstaller; bundles app/static + skills/grade-tests (+ icon)
.github/workflows/release.yml  CI: on tag v* -> build win .exe + linux .deb -> publish
requirements.txt  pymupdf, pillow, python-bidi, arabic-reshaper, fastapi, uvicorn,
                  python-multipart, pywebview, pyinstaller; docx2pdf (non-Linux)
```

## Non-obvious decisions / gotchas (don't relearn these)

- **Font = DejaVu Sans**, NOT Noto Sans Hebrew. Noto Sans Hebrew has no Latin/
  digit/symbol glyphs → "91/100", "3/5", ✓/✗ render as tofu. DejaVu covers all.
- **LibreOffice under the command sandbox fails** ("no valid pipe path found") —
  run conversions with the sandbox disabled.
- **pip is PEP-668 managed (Debian)** → always use the venv at `.venv/`.
- **`.deb` preinst runs as root** but Claude is per-user → the gate checks the
  invoking user via `$SUDO_USER`/`getent` home + `runuser`, not root's PATH.
  (`! cmd && cmd` parses ambiguously in dash — gate uses explicit flag vars.)
- **The in-app updater installs via `pkexec`, NOT `sudo`** → pkexec sets neither
  `SUDO_USER` nor a tty (so `logname` is empty); the preinst gate must read
  `PKEXEC_UID` to find the invoking user, or it fails the Claude check and dpkg
  aborts (symptom: "asks for password twice, doesn't update"). Fixed in 1.1.1.
  The Linux update helper now escalates once (`pkexec sh -c '… || …'`) instead of
  two separate `pkexec` calls, so it prompts for the password only once.
- **`.mcp.json` in the repo dir is a character device (/dev/null)** — gitignored;
  `git add -A` errors on it otherwise.
- **`.venv/` and `projects/` must stay gitignored** (an early commit wrongly
  included `.venv` → 6000+ files; fixed).
- Tag-triggered CI uses the workflow file **from the tagged commit**, so workflow
  edits require re-tagging, not just pushing main.

## Build & release

- **Local Linux .deb**: `.venv/bin/python -m PyInstaller testgrader.spec --noconfirm`
  then `bash installer/build_deb.sh` → `installer/Output/testgrader_<ver>_amd64.deb`.
  Install: `sudo dpkg -i …`.
- **Release**: bump `app/version.py`, commit, `git tag vX.Y.Z`, push tag. Auth is a
  **GitHub PAT** (HTTPS password auth is dead): username `tulgcool`, password = token.
  `release.yml` builds both installers and uploads them + `update-manifest.json`.
  **publish only needs the Linux job**; the Windows installer is optional.

## Current state (end of this session)

- Version **1.1.3**. Linux `.deb` builds, installs (gate passes), runs; in-app
  updater configured to `tulgcool/TestGrader`. 1.1.1 fixed the in-app update path
  (preinst now handles `pkexec` via `PKEXEC_UID`; single password prompt); 1.1.2
  +1.1.3 fix the Windows installer CI build in two layers (see below).
- **Points are read from the exam by default** (printed next to each question;
  the model reads the questions JPEGs anyway, so it's free). The UI "Points
  override" field is optional plain text — leave empty to use printed points;
  fill it only when the exam has no printed points or you want to reweight.
  (Was a mandatory raw-JSON box stored as a qid→max dict; legacy dicts still
  load and are rendered into the prompt for backward compat.)
- **Delete project**: hover a project in the sidebar → ✕ (confirm dialog);
  `DELETE /api/projects/{name}` → `projects.delete_project()` rmtrees the folder,
  guarded to only delete a real project dir directly under PROJECTS_ROOT.
- Repo `tulgcool/TestGrader` (public), default branch `main`.
- **Windows CI build FIXED in 1.1.2.** Root cause: `build_installer.ps1` passed
  the `.iss` path to ISCC wrapped in *literal* quotes (`@("`"$Iss`"", ...)`), so
  ISCC saw the quote chars as part of the filename → "The filename, directory name,
  or volume label syntax is incorrect", produced no `.exe`, and the script (whose
  `$ErrorActionPreference=Stop` does NOT catch native-exe exit codes) sailed past
  and threw the misleading "did not produce an installer". Fix: pass `$Iss` bare +
  added explicit `$LASTEXITCODE` checks after pip/PyInstaller/ISCC so native
  failures surface immediately instead of as a downstream symptom.
  That fix unmasked a SECOND, real ISCC error (1.1.3): `testgrader.iss` declared a
  local `const` block AFTER `var` inside `WebView2Version()` — Inno Setup Pascal
  Script rejects that ("'BEGIN' expected", "Compile aborted", ISCC exit 2). Fixed
  by hoisting it to a script-level `const WV2ClientKey`. (`var`→`const` order, or
  a local const at all, is the gotcha; keep registry-key constants script-level.)
  NOTE: the Windows `.exe` has still never been *run* — CI only proves it compiles.
  If the windows job goes green, the release gets the windows asset + manifest
  entry, and Windows install/auto-update become testable for the first time.
- Validated baselines for grading quality: test1 91/100, test2 92/100 (from prior
  session's manual grade of `~/ClaudeHome/TestGrade`).

## Next steps if asked

- Fix the Windows build: get the failing step log; likely a step in
  `build_installer.ps1` (PyInstaller deps, WebView2 download, or ISCC invocation).
- The in-app updater self-installs only in packaged builds; from source it just
  detects. To test the full update path, install the `.deb` then bump+tag a higher
  version.
