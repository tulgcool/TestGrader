"""In-app updater for TestGrader.

Flow (driven by the "Update" button in the UI):
  1. check()  — fetch a small JSON manifest from UPDATE_MANIFEST_URL and compare
     its version with the running one.
  2. apply()  — if a newer version exists, download the platform installer to a
     temp dir, verify its SHA-256, then launch a small *detached* helper that
     installs it and relaunches the app. The app then exits so its files unlock.

"Restart only if the update succeeded": the disruptive part (exit + install) is
only reached after the download is fully downloaded AND its checksum verifies, so
a failed/unreachable download never touches the running app. The detached helper
relaunches TestGrader after the installer finishes (the new build on success, or
the still-present old build if the OS install failed) so the app always comes
back.

Updates only apply to an installed/packaged (frozen) build. Running from source
returns a friendly "run from source" message instead.

Hosting your own updates: publish a JSON manifest anywhere reachable over HTTPS
(GitHub Releases asset, S3, a static file, ...) shaped like
installer/update-manifest.example.json, and point UPDATE_MANIFEST_URL (or the
TESTGRADER_UPDATE_URL env var) at it.
"""
import hashlib
import json
import os
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

from .version import __version__ as CURRENT_VERSION

# In-app updates pull from GitHub Releases. Set GITHUB_REPO to your "owner/repo"
# (one line) and release.yml does the rest: each tagged release publishes
# update-manifest.json, and the "latest/download" URL below always resolves to
# the newest release's manifest. Override at runtime with TESTGRADER_UPDATE_URL.
# Empty repo => "updates not configured" (no requests to a bogus host).
GITHUB_REPO = "tulgcool/TestGrader"
UPDATE_MANIFEST_URL = (
    f"https://github.com/{GITHUB_REPO}/releases/latest/download/update-manifest.json"
    if GITHUB_REPO else ""
)

_DOWNLOAD_TIMEOUT = 60


def manifest_url():
    return (os.environ.get("TESTGRADER_UPDATE_URL") or UPDATE_MANIFEST_URL).strip()


def is_frozen():
    return bool(getattr(sys, "frozen", False))


def platform_key():
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "darwin"
    return "linux"


def parse_version(s):
    """Lenient numeric version compare: '1.10.2' -> (1, 10, 2). Non-numeric
    suffixes are ignored so '1.2.0' and '1.2' compare sensibly."""
    parts = []
    for chunk in str(s).strip().lstrip("vV").replace("-", ".").split("."):
        num = ""
        for ch in chunk:
            if ch.isdigit():
                num += ch
            else:
                break
        if num == "":
            break
        parts.append(int(num))
    return tuple(parts) or (0,)


def _fetch_json(url):
    ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers={"User-Agent": "TestGrader-Updater"})
    with urllib.request.urlopen(req, timeout=20, context=ctx) as r:
        return json.loads(r.read().decode("utf-8"))


def check():
    """Return the update status as a JSON-able dict. Never raises."""
    url = manifest_url()
    status = {
        "current": CURRENT_VERSION,
        "configured": bool(url),
        "frozen": is_frozen(),
        "platform": platform_key(),
        "update_available": False,
    }
    if not url:
        status["message"] = "Updates are not configured for this build."
        return status
    try:
        m = _fetch_json(url)
    except Exception as e:
        status["error"] = f"Could not reach the update server: {e}"
        return status

    latest = str(m.get("version", "")).strip()
    status["latest"] = latest
    status["notes"] = m.get("notes", "")
    asset = (m.get("assets") or {}).get(platform_key())
    status["has_asset"] = bool(asset and asset.get("url"))
    if latest and parse_version(latest) > parse_version(CURRENT_VERSION):
        status["update_available"] = True
    if status["update_available"] and not status["has_asset"]:
        status["message"] = (f"Version {latest} is available but has no installer "
                             f"for {platform_key()}.")
    return status


def _download(url, sha256, dest, progress=None):
    """Stream `url` to `dest`, verifying sha256 (if provided). Raises on mismatch."""
    ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers={"User-Agent": "TestGrader-Updater"})
    h = hashlib.sha256()
    with urllib.request.urlopen(req, timeout=_DOWNLOAD_TIMEOUT, context=ctx) as r:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        with open(dest, "wb") as f:
            while True:
                chunk = r.read(65536)
                if not chunk:
                    break
                f.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if progress and total:
                    progress(done, total)
    if sha256:
        got = h.hexdigest().lower()
        if got != sha256.strip().lower():
            os.remove(dest)
            raise ValueError(f"checksum mismatch (expected {sha256}, got {got})")


def _spawn_windows_helper(installer_path, app_exe):
    """Detached PowerShell: wait for the app to exit, run the installer silently
    (elevated via UAC), then relaunch the app."""
    ps = (
        "Start-Sleep -Seconds 3; "
        f"try {{ Start-Process -FilePath '{installer_path}' "
        "-ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/CLOSEAPPLICATIONS' "
        "-Verb RunAs -Wait }} catch {{}}; "
        f"Start-Sleep -Seconds 1; Start-Process -FilePath '{app_exe}'"
    )
    creationflags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
        creationflags=creationflags, close_fds=True,
    )


def _spawn_linux_helper(deb_path, relaunch):
    """Detached shell: wait for the app to exit, install the .deb with graphical
    privilege escalation (pkexec/sudo), then relaunch the app."""
    # Escalate once (a single password prompt) and try apt-get, then dpkg, inside
    # that one elevated shell — two separate `pkexec` calls would prompt twice.
    script = f"""#!/bin/sh
sleep 3
DEB="{deb_path}"
if command -v pkexec >/dev/null 2>&1; then
    pkexec sh -c 'apt-get install -y "$1" || dpkg -i "$1"' _ "$DEB"
elif command -v sudo >/dev/null 2>&1; then
    sudo sh -c 'apt-get install -y "$1" || dpkg -i "$1"' _ "$DEB"
fi
sleep 1
setsid "{relaunch}" >/dev/null 2>&1 &
"""
    fd, path = tempfile.mkstemp(suffix=".sh", prefix="testgrader-update-")
    with os.fdopen(fd, "w") as f:
        f.write(script)
    os.chmod(path, 0o755)
    subprocess.Popen(["/bin/sh", path], start_new_session=True, close_fds=True)


def _schedule_exit(delay=2.0):
    """Give the HTTP response time to flush, then hard-exit so the installer can
    replace our files."""
    def _bye():
        time.sleep(delay)
        os._exit(0)
    threading.Thread(target=_bye, daemon=True).start()


def apply(progress=None):
    """Download + verify the update, then kick off install & restart. Returns a
    JSON-able dict. Only triggers the app exit/restart on a verified download."""
    if not is_frozen():
        return {"ok": False, "error": "Running from source — update with your "
                "package manager or `git pull` instead of the in-app updater."}

    url = manifest_url()
    if not url:
        return {"ok": False, "error": "Updates are not configured for this build."}
    try:
        m = _fetch_json(url)
    except Exception as e:
        return {"ok": False, "error": f"Could not reach the update server: {e}"}

    latest = str(m.get("version", "")).strip()
    if not (latest and parse_version(latest) > parse_version(CURRENT_VERSION)):
        return {"ok": True, "applied": False, "message": "Already up to date.",
                "current": CURRENT_VERSION}

    asset = (m.get("assets") or {}).get(platform_key()) or {}
    asset_url = asset.get("url")
    if not asset_url:
        return {"ok": False, "error": f"No installer for {platform_key()} in the "
                f"update manifest."}

    suffix = ".exe" if platform_key() == "windows" else ".deb"
    tmpdir = tempfile.mkdtemp(prefix="testgrader-update-")
    dest = os.path.join(tmpdir, f"TestGrader-{latest}{suffix}")
    try:
        _download(asset_url, asset.get("sha256"), dest, progress=progress)
    except Exception as e:
        return {"ok": False, "error": f"Download failed: {e}"}

    # From here on the update is verified on disk; begin install + restart.
    app_exe = os.path.abspath(sys.executable)
    try:
        if platform_key() == "windows":
            _spawn_windows_helper(dest, app_exe)
        elif platform_key() == "linux":
            relaunch = "/usr/bin/testgrader" if os.path.exists("/usr/bin/testgrader") else app_exe
            _spawn_linux_helper(dest, relaunch)
        else:
            return {"ok": False, "error": "Automatic update isn't supported on this "
                    "platform yet."}
    except Exception as e:
        return {"ok": False, "error": f"Could not start the installer: {e}"}

    _schedule_exit()
    return {"ok": True, "applied": True, "restarting": True,
            "from": CURRENT_VERSION, "to": latest,
            "message": f"Updating to {latest}. TestGrader will restart."}
