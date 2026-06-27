"""Single source of truth for the app version.

The build scripts (installer/build_installer.ps1 and installer/build_deb.sh) read
this value so the installer, the .deb, and the in-app updater all agree on what
version is running. Bump this when you cut a release.
"""
__version__ = "1.1.3"
