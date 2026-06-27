#!/usr/bin/env bash
# Build a Debian/Ubuntu/Mint .deb for TestGrader.
#
# Mirrors the Windows build: it bundles the PyInstaller one-folder app into
# /opt/testgrader, adds a /usr/bin/testgrader launcher, a .desktop entry and an
# icon, and declares the WebKitGTK runtime as dependencies (the app falls back to
# the default browser if the native renderer is unavailable). The /grade-tests
# skill is registered per-user automatically on first launch by run.py, so no
# root-time, wrong-home skill install is attempted here.
#
# Run on a Debian-based Linux box (PyInstaller is not a cross-compiler):
#     installer/build_deb.sh
#
# Output: installer/Output/testgrader_<version>_<arch>.deb
# Install: sudo apt install ./installer/Output/testgrader_<version>_<arch>.deb
set -euo pipefail

INSTALLER_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$INSTALLER_DIR")"      # the TestGrader/ dir

# Version comes from app/version.py (single source of truth); --version overrides.
VERSION="$(sed -n 's/^__version__ *= *"\(.*\)".*/\1/p' "$ROOT/app/version.py")"
[ -z "$VERSION" ] && VERSION="1.0.0"
SKIP_BUILD=0
for arg in "$@"; do
    case "$arg" in
        --skip-build) SKIP_BUILD=1 ;;
        --version=*)  VERSION="${arg#*=}" ;;
        *) echo "Unknown option: $arg" >&2; exit 2 ;;
    esac
done
VENV="$ROOT/.venv"
VENV_PY="$VENV/bin/python"
DIST="$ROOT/dist/TestGrader"
ARCH="$(dpkg --print-architecture)"
PKG="$ROOT/build/deb/testgrader_${VERSION}_${ARCH}"
OUTDIR="$INSTALLER_DIR/Output"

info() { printf '==> %s\n' "$*"; }

# --- 1+2. venv + dependencies + PyInstaller build ----------------------------
if [ "$SKIP_BUILD" -eq 1 ] && [ -d "$DIST" ]; then
    info "Skipping build (reusing $DIST)"
else
    if [ ! -x "$VENV_PY" ]; then
        info "Creating virtual environment (.venv)"
        python3 -m venv "$VENV"
    fi
    info "Installing Python dependencies"
    "$VENV_PY" -m pip install --upgrade pip >/dev/null
    "$VENV_PY" -m pip install -r "$ROOT/requirements.txt" >/dev/null
    info "Building app with PyInstaller"
    rm -rf "$ROOT/build/pyi" "$DIST"
    "$VENV_PY" -m PyInstaller "$ROOT/testgrader.spec" --noconfirm \
        --distpath "$ROOT/dist" --workpath "$ROOT/build/pyi"
fi
[ -x "$DIST/TestGrader" ] || { echo "PyInstaller output missing at $DIST/TestGrader" >&2; exit 1; }

# --- 3. Lay out the package tree --------------------------------------------
info "Staging package tree"
rm -rf "$PKG"
mkdir -p "$PKG/DEBIAN" \
         "$PKG/opt/testgrader" \
         "$PKG/usr/bin" \
         "$PKG/usr/share/applications" \
         "$PKG/usr/share/icons/hicolor/256x256/apps"

cp -a "$DIST/." "$PKG/opt/testgrader/"
install -m 0644 "$INSTALLER_DIR/testgrader.png" \
    "$PKG/usr/share/icons/hicolor/256x256/apps/testgrader.png"
install -m 0644 "$INSTALLER_DIR/testgrader.desktop" \
    "$PKG/usr/share/applications/testgrader.desktop"

# Launcher: run the frozen app from /opt with the user's cwd preserved.
cat > "$PKG/usr/bin/testgrader" <<'EOF'
#!/bin/sh
exec /opt/testgrader/TestGrader "$@"
EOF
chmod 0755 "$PKG/usr/bin/testgrader"

# Installed-Size (KiB) for the control file.
INSTALLED_SIZE="$(du -sk "$PKG" | cut -f1)"

# Compute the real shared-library dependencies of the frozen binary + its bundled
# .so files with dpkg-shlibdeps (the proper Debian way). PyInstaller bundles most
# libs, so this resolves to a small set (libc6, etc.). xdg-utils is added because
# the app opens your browser to its localhost UI (a frozen build can't drive the
# system GTK, so there is no native window on Linux). Falls back to a sane minimum
# if dpkg-shlibdeps is unavailable.
SHLIB_DEPS=""
if command -v dpkg-shlibdeps >/dev/null 2>&1; then
    ELVES="$PKG/opt/testgrader/TestGrader"
    while IFS= read -r so; do ELVES="$ELVES $so"; done < <(find "$PKG/opt/testgrader" -name '*.so*' -type f)
    ( cd "$PKG" && mkdir -p debian && : > debian/control && \
      LD_LIBRARY_PATH="$PKG/opt/testgrader/_internal:${LD_LIBRARY_PATH:-}" \
      dpkg-shlibdeps -O --ignore-missing-info $ELVES 2>/dev/null ) \
      > "$PKG/.deps" || true
    SHLIB_DEPS="$(sed -n 's/^shlibs:Depends=//p' "$PKG/.deps")"
    rm -rf "$PKG/debian" "$PKG/.deps"
fi
[ -z "$SHLIB_DEPS" ] && SHLIB_DEPS="libc6"
DEPENDS="${SHLIB_DEPS}, xdg-utils"

cat > "$PKG/DEBIAN/control" <<EOF
Package: testgrader
Version: ${VERSION}
Section: education
Priority: optional
Architecture: ${ARCH}
Maintainer: TestGrader <noreply@testgrader.local>
Installed-Size: ${INSTALLED_SIZE}
Depends: ${DEPENDS}
Recommends: libreoffice-writer
Description: Grade scanned/handwritten exams with Claude Code
 TestGrader is a desktop app that drives your own installed Claude Code to grade
 scanned or handwritten exams. Create a project (questions + official solution +
 one PDF per student), click Grade, and Claude burns short per-question comments
 and an overall score box into each student's PDF.
 .
 Claude Code must be installed and authenticated separately; TestGrader stores no
 API key. On Linux the app runs as a local web app and opens in your default
 browser.
EOF

# preinst: prerequisite gate — abort the install if Claude Code or a document
# converter (Word/LibreOffice) is absent. dpkg aborts when this exits non-zero.
cat > "$PKG/DEBIAN/preinst" <<'EOF'
#!/bin/sh
set -e
# dpkg runs maintainer scripts as root, but Claude Code (and sometimes the
# converter) are installed per-user. So check the INVOKING user's environment,
# not root's, before deciding a prerequisite is missing.
# Identify the human invoking us. `sudo` sets SUDO_USER; the in-app updater
# installs via `pkexec`, which sets neither SUDO_USER nor a tty (so `logname`
# fails) but does export PKEXEC_UID. Try each in turn, else fall back to logname.
REAL_USER="${SUDO_USER:-}"
if [ -z "$REAL_USER" ] && [ -n "${PKEXEC_UID:-}" ]; then
    REAL_USER="$(getent passwd "$PKEXEC_UID" 2>/dev/null | cut -d: -f1)"
fi
[ -z "$REAL_USER" ] && REAL_USER="$(logname 2>/dev/null || true)"
REAL_HOME=""
[ -n "$REAL_USER" ] && REAL_HOME="$(getent passwd "$REAL_USER" 2>/dev/null | cut -d: -f6)"

as_user() {  # run a test as the invoking user with their login PATH (nvm, etc.)
    [ -n "$REAL_USER" ] && command -v runuser >/dev/null 2>&1 \
        && runuser -l "$REAL_USER" -c "$1" >/dev/null 2>&1
}

claude_ok=0
command -v claude >/dev/null 2>&1 && claude_ok=1
[ "$claude_ok" -eq 0 ] && as_user 'command -v claude' && claude_ok=1
if [ "$claude_ok" -eq 0 ] && [ -n "$REAL_HOME" ]; then
    for p in "$REAL_HOME/.local/bin/claude" "$REAL_HOME/.npm-global/bin/claude" \
             "$REAL_HOME/node_modules/.bin/claude" "$REAL_HOME/.claude/local/claude"; do
        [ -x "$p" ] && { claude_ok=1; break; }
    done
fi
if [ "$claude_ok" -eq 0 ]; then
    echo "ERROR: Claude Code not found for user '${REAL_USER:-root}'. Install it and" >&2
    echo "       run 'claude' once to sign in, then reinstall TestGrader." >&2
    exit 1
fi

conv_ok=0
for c in soffice libreoffice lowriter; do command -v "$c" >/dev/null 2>&1 && conv_ok=1; done
[ "$conv_ok" -eq 0 ] && as_user 'command -v soffice || command -v libreoffice' && conv_ok=1
if [ "$conv_ok" -eq 0 ]; then
    echo "ERROR: No document converter found. Install LibreOffice (sudo apt install" >&2
    echo "       libreoffice-writer) for .docx exams, then reinstall TestGrader." >&2
    exit 1
fi
exit 0
EOF
chmod 0755 "$PKG/DEBIAN/preinst"

# postinst: refresh desktop/icon caches; remind about Claude Code.
cat > "$PKG/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
fi
echo "TestGrader installed. It requires Claude Code (install it and run 'claude'"
echo "once to sign in). The /grade-tests skill registers automatically on first"
echo "launch. Start it from your apps menu or by running: testgrader"
exit 0
EOF
chmod 0755 "$PKG/DEBIAN/postinst"

# postrm: refresh caches after removal.
cat > "$PKG/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
fi
exit 0
EOF
chmod 0755 "$PKG/DEBIAN/postrm"

# --- 4. Build the .deb -------------------------------------------------------
info "Building .deb"
mkdir -p "$OUTDIR"
DEB="$OUTDIR/testgrader_${VERSION}_${ARCH}.deb"
dpkg-deb --root-owner-group --build "$PKG" "$DEB" >/dev/null

info "Done. Package: $DEB"
dpkg-deb --info "$DEB"
echo
info "SHA-256 (for the linux asset in your update manifest):"
sha256sum "$DEB"
