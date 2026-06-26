# TestGrader

Desktop app for grading scanned/handwritten exams with Claude Code. Create a
**project** (exam questions + official solution + one PDF per student), click
**Grade**, and Claude reads every test once and burns short per-question comments
(Hebrew by default) into each student's PDF margin — plus an overall score box.
A chat panel lets you talk to Claude globally, or inside a project to refine
grades ("regrade Q3 stricter", "drop the g=3 deduction") and re-annotate instantly.

Runs on **Windows 11, Windows 10, and Debian-based Linux** (Ubuntu/Debian/Mint).

## Why it's fast and cheap

- The question/solution docs are converted to PDF **once** (LibreOffice rasterizes
  embedded equations) and every page is rendered to a capped, contrast-enhanced
  image (~1530 tokens/page) — so Claude reads each page in a single clean pass
  instead of squinting at a blind-downscaled scan and re-reading.
- Claude emits only a structured grading JSON; a Python script lays out the PDF.
  Re-running the annotation (after a refinement) costs **zero** model tokens.
- The cache is incremental: re-grading after a fix re-reads nothing unchanged.

## Setup

**1. Claude Code** — install it and authenticate once (`claude`, then log in).
The app drives your existing Claude Code; no API key is stored by this app.

**2. A document converter** — only needed if your questions/solution are
`.docx/.doc` (skip it if you upload PDFs or images):
- **Microsoft Word** (Windows/macOS) — used automatically when installed; renders
  embedded WMF/OLE equations with the best fidelity (via `docx2pdf` → Word COM).
- **LibreOffice** (free, cross-platform) — the fallback, and the only option on
  Linux. https://www.libreoffice.org

On Windows, Word is preferred and LibreOffice is used only if Word isn't present.

**3. The app itself:**

| OS | Extra runtime | Notes |
|----|---------------|-------|
| Windows 11 | none | WebView2 is preinstalled. |
| Windows 10 | WebView2 runtime | Bundled with the installer, or install the free Evergreen WebView2 runtime once. |
| Debian/Ubuntu/Mint | WebKitGTK | `sudo apt install python3-gi gir1.2-webkit2-4.1 libgtk-3-0` (use `4.0` on older releases). |

If no native renderer is present, the app automatically opens in your default browser.

## Install on Windows (end users)

Download **`TestGrader-Setup-<version>.exe`** and run it — no terminal needed.
The installer:

- installs the app into `Program Files` and adds Start Menu (and optional Desktop)
  shortcuts plus an uninstaller,
- sets up the **WebView2** runtime automatically on Windows 10 (no-op on Win 11),
- registers the `/grade-tests` skill with your Claude Code (so it just works), and
- offers to launch the app when it finishes.

You still need **Claude Code** installed and signed in once (see Setup above);
TestGrader drives your existing Claude Code and stores no API key. To remove the
app later, use *Add or remove programs* → *TestGrader*.

## Install on Debian/Ubuntu/Mint (.deb)

Download **`testgrader_<version>_<arch>.deb`** and install it (terminal install is
fine on Linux):
```
sudo apt install ./testgrader_<version>_<arch>.deb
```
This installs the app to `/opt/testgrader`, adds a `testgrader` launcher and an
apps-menu entry. The `/grade-tests` skill is registered for your user
automatically on first launch. Start it from your apps menu or run `testgrader`.
Uninstall with `sudo apt remove testgrader`.

On Linux the packaged build runs as a **local web app**: it starts a private
`127.0.0.1` server and opens it in your default browser (a frozen build can't
drive the system GTK, so there's no separate native window). Closing the browser
tab leaves the background server running — quit it from the terminal (`Ctrl+C` if
you launched it there) or `pkill -f /opt/testgrader/TestGrader`. For a true native
window on Linux, run from source in a venv created with
`--system-site-packages` so pywebview can use your distro's `python3-gi` +
`gir1.2-webkit2-4.1`.

You still need **Claude Code** installed and signed in once (see Setup above);
TestGrader drives your existing Claude Code and stores no API key.

## Staying up to date (in-app updater)

The app's sidebar shows the current version and a **Check for updates** button. If
a newer version is published it becomes **Update to vX.Y.Z**; clicking it
downloads the new installer, verifies its SHA-256, installs it (you'll see a UAC
prompt on Windows / a pkexec password prompt on Linux), and **restarts the app**.
The download is fully verified before anything is touched, so a failed or
unreachable update never disrupts the running app.

### Publishing updates (maintainer)

1. Bump the version in `app/version.py` (the installers read it automatically).
2. Build the new installer(s) — `installer/build_installer.ps1` and/or
   `installer/build_deb.sh`. Each prints the artifact's **SHA-256**.
3. Upload the `.exe`/`.deb` somewhere reachable over HTTPS (GitHub Releases, S3, a
   static host, …) and publish a JSON manifest next to them shaped like
   `installer/update-manifest.example.json` (version, notes, and per-platform
   `url` + `sha256`).
4. Point the app at the manifest: set `UPDATE_MANIFEST_URL` in `app/updater.py`
   (baked into the build) or the `TESTGRADER_UPDATE_URL` environment variable
   (overrides at runtime). Until this is set, the app reports "updates not
   configured" and the button is a no-op — everything else works.

Updates only apply to an installed build; running from source the button tells you
to use your package manager / `git pull` instead.

On other platforms (or a source install), expose the grading skill to Claude Code
once (the installers do this for you):
```
<venv>/python install_skill.py
```

## Run from source (dev)

```
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt    # Windows: .venv\Scripts\python
.venv/bin/python install_skill.py
.venv/bin/python run.py
```

## Build a standalone app

Run on the OS you're targeting (PyInstaller is not a cross-compiler):
```
.venv/bin/python -m PyInstaller testgrader.spec
# -> dist/TestGrader/   (ship this folder; entrypoint: TestGrader[.exe])
```

### Build the Windows installer (.exe)

Build on a **Windows 10/11** machine (the installer toolchain doesn't
cross-compile). One-time prerequisites: [Python 3](https://www.python.org/) and
[Inno Setup 6](https://jrsoftware.org/isdl.php). Then, from the `TestGrader`
folder, just run:

```
powershell -ExecutionPolicy Bypass -File installer\build_installer.ps1
```
(or double-click `installer\build_installer.bat`). It creates the venv, builds the
app with PyInstaller, downloads the WebView2 Evergreen bootstrapper into
`installer\redist\`, and compiles `installer\testgrader.iss` with Inno Setup. The
finished installer lands in **`installer\Output\TestGrader-Setup-<version>.exe`**.

Useful switches: `-SkipBuild` (reuse `dist\TestGrader\`), `-SkipWebView2` (don't
bundle the runtime; relies on the browser fallback), `-Iscc <path>` (point at
`ISCC.exe` if it isn't auto-detected).

### Build the Linux installer (.deb)

Build on a **Debian-based Linux** box (PyInstaller doesn't cross-compile). Needs
`python3`, `python3-venv`, and `dpkg-deb` (preinstalled on Debian/Ubuntu). From
the `TestGrader` folder:

```
installer/build_deb.sh
```
It creates the venv, builds the app with PyInstaller, stages the package tree
(`/opt/testgrader`, launcher, `.desktop`, icon), and produces
**`installer/Output/testgrader_<version>_<arch>.deb`**. Switches: `--skip-build`
(reuse `dist/TestGrader/`), `--version=X.Y.Z`. The package's architecture matches
the build host (`dpkg --print-architecture`).

## Project layout on disk

```
projects/<name>/
  questions/  solution/  tests/      # your inputs
  build/                             # generated image cache (token-cheap)
  grading/<student>.json             # Claude's structured grades
  graded/<student>_graded.pdf        # the deliverable
  project.json                       # margin side, language, points
```

## Grading the skill standalone (without the app)

The same engine is a Claude Code skill. In any project laid out as above, run
`/grade-tests` (or ask Claude to "grade the tests"). See
`~/.claude/skills/grade-tests/SKILL.md`.
