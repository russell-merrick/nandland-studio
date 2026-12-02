"""Check GitHub Releases for newer versions of Nandland Studio and apply updates."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from nandland_studio import __version__

REPO = "russell-merrick/nandland-studio"
LATEST_RELEASE_API = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
USER_AGENT = f"NandlandStudio/{__version__}"
_ALLOWED_DOWNLOAD_HOSTS = {
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
}
_CACHE_TTL_S = 1800.0
_cache: dict = {"checked_at": 0.0, "data": None}


def parse_version(raw: str) -> tuple[int, ...]:
    """Parse 'v0.1.2' or '0.1.2-beta' into a comparable integer tuple."""
    cleaned = (raw or "").strip().lstrip("vV")
    nums = re.findall(r"\d+", cleaned.split("-", 1)[0])
    if not nums:
        return (0,)
    return tuple(int(n) for n in nums)


def is_newer(latest: str, current: str) -> bool:
    a = parse_version(latest)
    b = parse_version(current)
    width = max(len(a), len(b))
    a_pad = a + (0,) * (width - len(a))
    b_pad = b + (0,) * (width - len(b))
    return a_pad > b_pad


def pick_release_asset(assets: list[dict], platform: str | None = None) -> dict | None:
    """Pick the best installer asset for the current OS."""
    plat = platform or sys.platform
    if plat == "win32":
        prefs = ("setup.exe", "windows-x64.zip", ".exe")
    elif plat == "darwin":
        prefs = (".dmg", "macos", ".zip")
    else:
        prefs = (".appimage", ".tar.gz", ".zip")

    for suffix in prefs:
        for asset in assets or []:
            name = str(asset.get("name") or "").lower()
            if suffix in name and asset.get("browser_download_url"):
                return asset
    return None


def _is_trusted_download_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme == "https" and (parsed.hostname or "").lower() in _ALLOWED_DOWNLOAD_HOSTS


def _fetch_latest_release() -> dict:
    req = urllib.request.Request(
        LATEST_RELEASE_API,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(req, timeout=6) as resp:
        return json.load(resp)


def check_for_update(*, force: bool = False) -> dict:
    """Return update metadata from GitHub Releases. Never raises on network failures."""
    now = time.monotonic()
    if not force and _cache["data"] is not None and (now - _cache["checked_at"]) < _CACHE_TTL_S:
        return dict(_cache["data"])

    base = {
        "ok": True,
        "current_version": __version__,
        "latest_version": __version__,
        "update_available": False,
        "release_url": RELEASES_PAGE,
        "asset_name": None,
        "asset_url": None,
        "asset_size": 0,
        "can_auto_install": False,
        "notes": "",
        "error": None,
    }
    try:
        release = _fetch_latest_release()
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        base["ok"] = False
        base["error"] = str(exc)
        return base

    tag = str(release.get("tag_name") or "").strip()
    latest = tag.lstrip("vV") or __version__
    available = is_newer(latest, __version__)
    asset = pick_release_asset(release.get("assets") or [])
    asset_name = asset.get("name") if asset else None
    asset_url = asset.get("browser_download_url") if asset else None
    asset_size = int(asset.get("size") or 0) if asset else 0
    frozen = bool(getattr(sys, "frozen", False))
    can_auto = bool(
        available
        and sys.platform == "win32"
        and frozen
        and asset_name
        and asset_name.lower().endswith(".exe")
        and asset_url
        and _is_trusted_download_url(asset_url)
    )

    result = {
        **base,
        "latest_version": latest,
        "update_available": available,
        "release_url": release.get("html_url") or RELEASES_PAGE,
        "asset_name": asset_name,
        "asset_url": asset_url,
        "asset_size": asset_size,
        "can_auto_install": can_auto,
        "notes": (release.get("body") or "").strip()[:1200],
    }
    _cache["checked_at"] = now
    _cache["data"] = result
    return dict(result)


def download_and_launch_installer(asset_url: str, asset_name: str) -> Path:
    """Download a verified GitHub Release installer and launch it cleanly on Windows."""
    if not _is_trusted_download_url(asset_url):
        raise ValueError("Refusing to download update from an untrusted host.")
    safe_name = re.sub(r"[^A-Za-z0-9._\-]", "_", Path(asset_name).name)
    if not safe_name.lower().endswith(".exe"):
        raise ValueError("Auto-install is only supported for Windows .exe installers.")

    dest = Path(tempfile.gettempdir()) / safe_name
    part = dest.with_suffix(".exe.part")
    req = urllib.request.Request(asset_url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=180) as resp, part.open("wb") as out:
        while True:
            chunk = resp.read(256 * 1024)
            if not chunk:
                break
            out.write(chunk)
    part.replace(dest)

    if sys.platform == "win32":
        subprocess.Popen(
            [
                str(dest),
                "/SILENT",
                "/CLOSEAPPLICATIONS",
                "/RESTARTAPPLICATIONS",
            ],
            creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
        )
    return dest
