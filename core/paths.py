"""Unified path resolution for both source execution and PyInstaller frozen .exe builds.

Rules:
- User-facing data (output/, cache/manifest.json) ALWAYS resolves relative to the
  directory containing the .exe (when frozen) or the project root (when running from source).
  NEVER writes user data into PyInstaller's temporary extraction directory (_MEIPASS).
- Read-only bundled resources (e.g. bundled ffmpeg binary) resolve from _MEIPASS first
  when frozen, falling back to app dir / imageio-ffmpeg / system PATH.
"""

from __future__ import annotations

import os
import re
import shutil
import sys
from pathlib import Path


def get_app_dir() -> Path:
    """Return the persistent directory beside the .exe (frozen) or project root (source)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    # core/paths.py -> parent is core/ -> parent is project root
    return Path(__file__).resolve().parent.parent


def get_bundle_dir() -> Path:
    """Return the read-only resource directory (_MEIPASS when frozen, else project root)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return get_app_dir()


def get_output_dir() -> Path:
    """Return <app_dir>/output (creates it if absent)."""
    out = get_app_dir() / "output"
    out.mkdir(parents=True, exist_ok=True)
    return out


def get_cache_dir() -> Path:
    """Return <app_dir>/cache (creates it if absent)."""
    cache = get_app_dir() / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    return cache


def get_manifest_path() -> Path:
    """Return <app_dir>/cache/manifest.json."""
    return get_cache_dir() / "manifest.json"


def get_icon_path() -> Path | None:
    """Return the bundled app icon path if present."""
    for base in (get_bundle_dir(), get_app_dir()):
        candidate = base / "assets" / "app_icon.ico"
        if candidate.is_file():
            return candidate
    return None


def get_asset_icon_path(filename: str) -> Path | None:
    """Return a bundled profession/element icon path under assets/icons/ if present."""
    for base in (get_bundle_dir(), get_app_dir()):
        candidate = base / "assets" / "icons" / filename
        if candidate.is_file():
            return candidate
    return None


def get_contour_bg_path() -> Path | None:
    """Return the bundled 1920x1080 Endfield topographic contour background PNG."""
    for base in (get_bundle_dir(), get_app_dir()):
        candidate = base / "assets" / "endfield_contour_bg_1920x1080_300ppi.png"
        if candidate.is_file():
            return candidate
    return None


def resolve_ffmpeg_exe() -> str | None:
    """Locate an available ffmpeg executable in priority order:

    1. Bundled inside PyInstaller _MEIPASS/bin/ffmpeg.exe (or _MEIPASS/ffmpeg.exe)
    2. Beside the .exe in <app_dir>/bin/ffmpeg.exe (or <app_dir>/ffmpeg.exe)
    3. Provided by imageio-ffmpeg (works both in dev and when bundled in PyInstaller)
    4. System PATH (shutil.which("ffmpeg"))
    """
    candidates = [
        get_bundle_dir() / "bin" / "ffmpeg.exe",
        get_bundle_dir() / "ffmpeg.exe",
        get_app_dir() / "bin" / "ffmpeg.exe",
        get_app_dir() / "ffmpeg.exe",
    ]
    for path in candidates:
        if path.is_file():
            return str(path)

    # Also match versioned ffmpeg binaries bundled by imageio-ffmpeg (e.g. bin/ffmpeg-win-x86_64-*.exe)
    for bin_dir in (get_bundle_dir() / "bin", get_app_dir() / "bin"):
        if bin_dir.is_dir():
            for match in sorted(bin_dir.glob("ffmpeg*.exe")):
                if match.is_file():
                    return str(match)

    try:
        import imageio_ffmpeg  # type: ignore[import-untyped]

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.isfile(exe):
            return exe
    except Exception:
        pass

    return shutil.which("ffmpeg")


_INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def sanitize_filename(name: str) -> str:
    """Sanitize a string for safe Windows file/directory names."""
    cleaned = _INVALID_FILENAME_CHARS.sub("_", name.strip())
    cleaned = cleaned.rstrip(". ")
    return cleaned or "unnamed"
