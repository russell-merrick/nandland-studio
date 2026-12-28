"""Check GitHub Releases for newer versions of Nandland Studio and apply updates."""

from __future__ import annotations

import json
import os
import platform as _platform
import re
import shlex
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from nandland_studio import __version__
from nandland_studio.toolchain.paths import clean_subprocess_env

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
_LINUX_ASSET_SUFFIXES = {
    "deb": ".deb",
    "tar.gz": ".tar.gz",
    "rpm": ".rpm",
    "appimage": ".appimage",
    "flatpak": ".flatpak",
}
_LINUX_CA_BUNDLES = (
    "/etc/ssl/certs/ca-certificates.crt",  # Debian, Ubuntu, Arch, Flatpak runtime
    "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",  # Fedora, RHEL
    "/etc/ssl/ca-bundle.pem",  # openSUSE
)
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


def _linux_arch_tag(machine: str | None = None) -> str:
    m = (machine or _platform.machine() or "").lower()
    return "arm64" if m in {"arm64", "aarch64"} else "x64"


def _linux_package_format() -> str:
    """Return how this Linux build was installed: deb, rpm, appimage, flatpak, or tar.gz."""
    try:
        exe = Path(sys.executable).resolve()
    except OSError:
        exe = Path(sys.executable)
    # Written by scripts/build_linux_packages.py.
    try:
        marker = (exe.parent / "package-format").read_text(encoding="utf-8").strip()
    except OSError:
        marker = ""
    if marker in _LINUX_ASSET_SUFFIXES:
        return marker
    if str(exe).startswith("/opt/nandland-studio"):
        return "deb"
    if "nandland-studio-app" in str(exe):
        return "tar.gz"
    return "deb" if shutil.which("apt-get") or shutil.which("dpkg") else "tar.gz"


def pick_release_asset(
    assets: list[dict],
    platform: str | None = None,
    *,
    machine: str | None = None,
    package_format: str | None = None,
) -> dict | None:
    """Pick the best installer asset for the current OS and CPU architecture."""
    plat = platform or sys.platform
    if plat == "win32":
        prefs = ("setup.exe", "windows-x64.zip", ".exe")
    elif plat == "darwin":
        prefs = (".dmg", "macos", ".zip")
    else:
        arch = _linux_arch_tag(machine)
        fmt = package_format or _linux_package_format()
        if fmt == "deb":
            prefs = (f"linux-{arch}.deb", f"linux-{arch}.tar.gz", ".deb", ".tar.gz", ".zip")
        elif fmt == "tar.gz":
            prefs = (f"linux-{arch}.tar.gz", f"linux-{arch}.deb", ".tar.gz", ".deb", ".zip")
        else:
            # Never cross-install another format over an rpm, AppImage, or Flatpak.
            prefs = (f"linux-{arch}{_LINUX_ASSET_SUFFIXES[fmt]}",)

    for suffix in prefs:
        for asset in assets or []:
            name = str(asset.get("name") or "").lower()
            if suffix in name and asset.get("browser_download_url"):
                return asset
    return None


def _appimage_path() -> Path | None:
    """Path of the running .AppImage file, if it can be replaced in place."""
    raw = os.environ.get("APPIMAGE")
    if not raw:
        return None
    path = Path(raw)
    if path.is_file() and os.access(path, os.W_OK) and os.access(path.parent, os.W_OK):
        return path
    return None


def _rpm_install_command(rpm_path: str) -> str | None:
    """Shell command that installs a local .rpm as root, or None if this system can't do it live."""
    if not shutil.which("pkexec") or Path("/run/ostree-booted").exists():
        return None
    q_rpm = shlex.quote(rpm_path)
    if shutil.which("dnf"):
        return f"pkexec dnf install -y {q_rpm}"
    if shutil.which("zypper"):
        return f"pkexec zypper --non-interactive install --allow-unsigned-rpm {q_rpm}"
    return None


def _is_trusted_download_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme == "https" and (parsed.hostname or "").lower() in _ALLOWED_DOWNLOAD_HOSTS


def _can_auto_install_asset(asset_name: str | None, asset_url: str | None, *, plat: str | None = None) -> bool:
    if not asset_name or not asset_url or not _is_trusted_download_url(asset_url):
        return False
    if not getattr(sys, "frozen", False):
        return False
    p = plat or sys.platform
    lower = asset_name.lower()
    if p == "win32":
        return lower.endswith(".exe")
    if p == "darwin":
        return lower.endswith(".dmg")
    if p.startswith("linux"):
        if lower.endswith(".tar.gz"):
            return True
        if lower.endswith(".deb"):
            return bool(shutil.which("pkexec") and (shutil.which("apt-get") or shutil.which("dpkg")))
        if lower.endswith(".rpm"):
            return _rpm_install_command(asset_name) is not None
        if lower.endswith(".appimage"):
            return _appimage_path() is not None
        # .flatpak: the sandbox can't install packages on the host, so the UI offers a download instead.
    return False


def _ssl_context() -> ssl.SSLContext:
    """Default TLS verification, plus the host's CA bundle on Linux.

    The bundled OpenSSL has Ubuntu's certificate paths compiled in, which don't exist on
    Fedora, openSUSE, or in the Flatpak runtime.
    """
    ctx = ssl.create_default_context()
    if sys.platform.startswith("linux") and getattr(sys, "frozen", False):
        for bundle in _LINUX_CA_BUNDLES:
            if os.path.isfile(bundle):
                ctx.load_verify_locations(cafile=bundle)
                break
    return ctx


def _fetch_latest_release() -> dict:
    req = urllib.request.Request(
        LATEST_RELEASE_API,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(req, timeout=6, context=_ssl_context()) as resp:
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
    can_auto = bool(available and _can_auto_install_asset(asset_name, asset_url))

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


def _macos_app_bundle_path() -> Path:
    """Locate the currently running .app bundle on macOS, defaulting to /Applications/NandlandStudio.app."""
    try:
        cur = Path(sys.executable).resolve()
        for parent in cur.parents:
            if parent.suffix == ".app":
                return parent
    except OSError:
        pass
    return Path("/Applications/NandlandStudio.app")


def _launch_unix_updater_script(script: str) -> None:
    tmp = Path(tempfile.gettempdir()) / f"nandland_studio_update_{os.getpid()}.sh"
    tmp.write_text("#!/bin/sh\nset -e\n" + script + f'\nrm -f {shlex.quote(str(tmp))}\n', encoding="utf-8", newline="\n")
    os.chmod(tmp, 0o700)
    subprocess.Popen(
        ["/bin/sh", str(tmp)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        env=clean_subprocess_env(),
    )


def download_and_launch_installer(asset_url: str, asset_name: str) -> Path:
    """Download a verified GitHub Release asset and launch an in-place update on Windows, macOS, or Linux."""
    if not _is_trusted_download_url(asset_url):
        raise ValueError("Refusing to download update from an untrusted host.")
    safe_name = re.sub(r"[^A-Za-z0-9._\-]", "_", Path(asset_name).name)
    lower = safe_name.lower()
    if not lower.endswith((".exe", ".dmg", ".deb", ".tar.gz", ".rpm", ".appimage")):
        raise ValueError(f"Unsupported installer format: {safe_name}")

    dest = Path(tempfile.gettempdir()) / safe_name
    part = dest.with_name(safe_name + ".part")
    req = urllib.request.Request(asset_url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=180, context=_ssl_context()) as resp, part.open("wb") as out:
        while True:
            chunk = resp.read(256 * 1024)
            if not chunk:
                break
            out.write(chunk)
    part.replace(dest)

    if sys.platform == "win32":
        if not lower.endswith(".exe"):
            raise ValueError("Auto-install on Windows requires a .exe installer.")
        subprocess.Popen(
            [
                str(dest),
                "/SILENT",
                "/SUPPRESSMSGBOXES",
                "/NORESTART",
            ],
            creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
        )
    elif sys.platform == "darwin":
        if not lower.endswith(".dmg"):
            raise ValueError("Auto-install on macOS requires a .dmg disk image.")
        app_dest = _macos_app_bundle_path()
        mnt = Path(tempfile.gettempdir()) / f"nandland_studio_mnt_{os.getpid()}"
        q_dmg = shlex.quote(str(dest))
        q_mnt = shlex.quote(str(mnt))
        q_app = shlex.quote(str(app_dest))
        script = (
            "sleep 1.2\n"
            f"mkdir -p {q_mnt}\n"
            f"hdiutil attach {q_dmg} -nobrowse -quiet -mountpoint {q_mnt}\n"
            f'if [ -d "{mnt}/NandlandStudio.app" ]; then\n'
            f"  rm -rf {q_app}\n"
            f'  ditto "{mnt}/NandlandStudio.app" {q_app}\n'
            "fi\n"
            f"hdiutil detach {q_mnt} -force -quiet || true\n"
            f"rmdir {q_mnt} 2>/dev/null || true\n"
            f"rm -f {q_dmg}\n"
            f"open {q_app}\n"
        )
        _launch_unix_updater_script(script)
    elif sys.platform.startswith("linux"):
        q_dest = shlex.quote(str(dest))
        if lower.endswith(".deb"):
            install_cmd = (
                f"pkexec apt-get install -y {q_dest}"
                if shutil.which("apt-get")
                else f"pkexec dpkg -i {q_dest}"
            )
            script = (
                "sleep 1.0\n"
                f"{install_cmd}\n"
                f"rm -f {q_dest}\n"
                "nohup /opt/nandland-studio/NandlandStudio >/dev/null 2>&1 &\n"
            )
            _launch_unix_updater_script(script)
        elif lower.endswith(".rpm"):
            install_cmd = _rpm_install_command(str(dest))
            if install_cmd is None:
                raise ValueError("Auto-install of .rpm needs pkexec and dnf or zypper.")
            script = (
                "sleep 1.0\n"
                f"{install_cmd}\n"
                f"rm -f {q_dest}\n"
                "nohup /opt/nandland-studio/NandlandStudio >/dev/null 2>&1 &\n"
            )
            _launch_unix_updater_script(script)
        elif lower.endswith(".appimage"):
            target = _appimage_path()
            if target is None:
                raise ValueError("Could not find a writable AppImage file to update.")
            q_target = shlex.quote(str(target))
            q_new = shlex.quote(f"{target}.new")
            # Copy next to the target first so the final mv is an atomic rename.
            script = (
                "sleep 1.0\n"
                f"cp {q_dest} {q_new}\n"
                f"chmod 755 {q_new}\n"
                f"mv -f {q_new} {q_target}\n"
                f"rm -f {q_dest}\n"
                f"nohup {q_target} >/dev/null 2>&1 &\n"
            )
            _launch_unix_updater_script(script)
        elif lower.endswith(".tar.gz"):
            stage = Path(tempfile.gettempdir()) / f"nandland_studio_tar_{os.getpid()}"
            q_stage = shlex.quote(str(stage))
            script = (
                "sleep 1.0\n"
                f"rm -rf {q_stage} && mkdir -p {q_stage}\n"
                f"tar -xzf {q_dest} -C {q_stage}\n"
                f'sh "{stage}"/*/install.sh\n'
                f"rm -rf {q_stage} {q_dest}\n"
                'APP="${XDG_DATA_HOME:-$HOME/.local/share}/nandland-studio-app/NandlandStudio"\n'
                'nohup "$APP" >/dev/null 2>&1 &\n'
            )
            _launch_unix_updater_script(script)
        else:
            raise ValueError(f"Auto-install on Linux requires .deb, .rpm, .AppImage, or .tar.gz, got {safe_name}")
    return dest
