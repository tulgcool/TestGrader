#!/usr/bin/env python3
"""TestGrader launcher. Starts the FastAPI server on a free localhost port in a
background thread, then opens a native desktop window via pywebview. If no native
web renderer is available (headless box, missing WebKitGTK), it falls back to the
default browser so the app still works everywhere.

Run:  <venv>/python run.py        (from the TestGrader dir)
"""
import os
import shutil
import socket
import sys
import threading
import time
import webbrowser

# allow running both as `python run.py` and `python -m TestGrader.run`
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

HOST = "127.0.0.1"


def _bundled_skill_dir():
    """Locate the grade-tests skill whether frozen (PyInstaller) or from source."""
    roots = []
    if getattr(sys, "frozen", False):
        roots.append(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)))
        roots.append(os.path.dirname(sys.executable))
    here = os.path.dirname(os.path.abspath(__file__))
    roots += [here, os.path.dirname(here),
              os.path.join(os.path.expanduser("~"), "ClaudeHome")]
    for r in roots:
        cand = os.path.join(r, "skills", "grade-tests")
        if os.path.isfile(os.path.join(cand, "SKILL.md")):
            return cand
    return None


def install_skill():
    """Copy the bundled skill into the user's global Claude skills dir so a
    spawned `claude` auto-discovers /grade-tests. Called by the installer with
    `--install-skill` and safe to re-run."""
    src = _bundled_skill_dir()
    if not src:
        print("grade-tests skill source not found; skipping", file=sys.stderr)
        return 1
    dest = os.path.join(os.path.expanduser("~"), ".claude", "skills", "grade-tests")
    if os.path.abspath(src) == os.path.abspath(dest):
        print(f"skill already at {dest}")
        return 0
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.exists(dest):
        shutil.rmtree(dest)
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns("__pycache__"))
    print(f"installed grade-tests skill -> {dest}")
    return 0


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind((HOST, 0))
    port = s.getsockname()[1]
    s.close()
    return port


def serve(port):
    import uvicorn
    from app.main import app
    uvicorn.run(app, host=HOST, port=port, log_level="warning")


def wait_until_up(port, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((HOST, port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.2)
    return False


def main():
    # The Windows/Linux installer invokes `TestGrader --install-skill` post-install
    # to register /grade-tests with the user's Claude Code — no terminal needed.
    if "--install-skill" in sys.argv[1:]:
        sys.exit(install_skill())

    # Best-effort safety net: if the skill was never registered (e.g. the
    # post-install step was skipped), install it now. The installer's explicit
    # `--install-skill` call is what force-updates it on install/upgrade, so here
    # we only act when it's missing to keep normal launches fast.
    try:
        installed = os.path.join(os.path.expanduser("~"), ".claude", "skills",
                                 "grade-tests", "SKILL.md")
        if not os.path.isfile(installed):
            install_skill()
    except Exception:
        pass

    port = free_port()
    threading.Thread(target=serve, args=(port,), daemon=True).start()
    url = f"http://{HOST}:{port}/"
    if not wait_until_up(port):
        print("Server failed to start", file=sys.stderr)
        sys.exit(1)

    if _native_window(url):
        return  # window opened and was closed by the user -> quit

    # No native renderer (e.g. a frozen Linux build can't use the system GTK, or
    # WebView2 is missing): serve as a localhost web app in the default browser
    # and keep the server alive until the process is stopped.
    print(f"Opening TestGrader in your browser:\n  {url}")
    webbrowser.open(url)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


def _gui_backend_available():
    """True only if pywebview can actually create a native window in THIS
    interpreter. Crucially, a PyInstaller build does not bundle the system GTK
    (gi) or Qt, so on a frozen Linux app this returns False and we use the
    browser instead of silently exiting with no window."""
    if sys.platform.startswith("win") or sys.platform == "darwin":
        return True  # EdgeChromium (Win) / Cocoa-WebKit (mac) ship with pywebview
    for mod in ("gi", "qtpy"):  # Linux needs GTK or Qt importable here
        try:
            __import__(mod)
            return True
        except Exception:
            pass
    return False


def _native_window(url):
    """Try to show the desktop window. Returns True if a window was shown (and
    has since been closed), False if no native renderer is usable."""
    try:
        import webview  # pywebview
    except Exception:
        return False
    if not _gui_backend_available():
        return False
    try:
        webview.create_window("TestGrader", url, width=1180, height=820,
                              min_size=(900, 600))
        webview.start()  # blocks until the window closes
        return True
    except Exception as e:
        print(f"Native window unavailable ({e}); falling back to the browser.")
        return False


if __name__ == "__main__":
    main()
