"""Startup environment checks. Detects the external tools the app drives and
the native web renderer, returning clear, per-OS fix instructions."""
import os
import sys

try:
    from ._skills import find_claude, find_libreoffice
except ImportError:  # when run directly as a script (dev/standalone)
    from _skills import find_claude, find_libreoffice  # type: ignore


def _renderer_hint():
    if os.name == "nt":
        return ("WebView2 runtime", True,
                "Windows 11 ships it; on Windows 10 install the Evergreen "
                "WebView2 runtime (bundled with the installer).")
    return ("WebKitGTK", True,
            "Debian/Ubuntu: sudo apt install python3-gi gir1.2-webkit2-4.1 libgtk-3-0")


def check():
    """Return a list of {name, ok, detail, fix} dicts. The app shows any not-ok
    items but still launches (grading needs claude; the rest degrade gracefully)."""
    results = []

    claude = find_claude()
    results.append({
        "name": "Claude Code CLI", "ok": bool(claude),
        "detail": claude or "not found on PATH",
        "fix": "Install Claude Code and run `claude` once to authenticate.",
        "required": True,
    })

    # Document converter: Word (best equation fidelity, Win/macOS) or LibreOffice.
    lo = find_libreoffice()
    word_capable = False
    if not sys.platform.startswith("linux"):
        try:
            import docx2pdf  # noqa: F401
            word_capable = True
        except Exception:
            word_capable = False
    if word_capable and lo:
        detail = "Microsoft Word + LibreOffice"
    elif word_capable:
        detail = "Microsoft Word (docx2pdf) — ensure Word is installed"
    elif lo:
        detail = f"LibreOffice ({lo})"
    else:
        detail = "none found"
    results.append({
        "name": "Document converter", "ok": bool(word_capable or lo),
        "detail": detail,
        "fix": ("Install Microsoft Word (Windows/macOS, best for equations) or "
                "LibreOffice. Only needed for .docx/.doc inputs."),
        "required": False,
    })

    rname, _, rfix = _renderer_hint()
    ok_render = True
    try:
        import webview  # noqa: F401
    except Exception:
        ok_render = False
    results.append({
        "name": f"Desktop renderer ({rname})", "ok": ok_render,
        "detail": "pywebview import ok" if ok_render else "pywebview unavailable",
        "fix": rfix + "  (Otherwise the app opens in your browser.)",
        "required": False,
    })
    return results


if __name__ == "__main__":
    import json
    print(json.dumps(check(), ensure_ascii=False, indent=2))
