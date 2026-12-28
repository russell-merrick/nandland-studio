"""Build Linux distribution packages from dist/NandlandStudio.

Every format repackages the same PyInstaller bundle. Host tools needed per format:

    deb       dpkg-deb
    tar.gz    (none)
    rpm       rpmbuild
    appimage  (none; a pinned appimagetool is downloaded)
    flatpak   flatpak (no runtime, SDK, or flatpak-builder needed)

    python scripts/build_linux_packages.py --out-dir .
    python scripts/build_linux_packages.py --out-dir . --format rpm --format appimage
"""

from __future__ import annotations

import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINUX_ASSETS = ROOT / "installer" / "linux"
ICON = ROOT / "resources" / "icons" / "nandland_studio.png"
FORMATS = ("deb", "tar.gz", "rpm", "appimage", "flatpak")

# Read by nandland_studio.updater to pick the matching release asset and install method.
FORMAT_MARKER = "package-format"

# RPM, AppImage, and Flatpak all use the kernel's architecture names.
KERNEL_ARCH = {"amd64": "x86_64", "arm64": "aarch64"}

FLATPAK_ID = "com.nandland.studio"
FLATPAK_RUNTIME_VERSION = "26.08"
FLATPAK_RUNTIME_REPO = "https://dl.flathub.org/repo/flathub.flatpakrepo"

APPIMAGETOOL_URL = "https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-{arch}.AppImage"
APPIMAGETOOL_SHA256 = {
    "x86_64": "ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0",
    "aarch64": "f0837e7448a0c1e4e650a93bb3e85802546e60654ef287576f46c71c126a9158",
}
APPIMAGE_RUNTIME_URL = "https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-{arch}"
APPIMAGE_RUNTIME_SHA256 = {
    "x86_64": "2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d",
    "aarch64": "00cbdfcf917cc6c0ff6d3347d59e0ca1f7f45a6df1a428a0d6d8a78664d87444",
}


def _default_arch() -> str:
    machine = platform.machine().lower()
    if machine in {"arm64", "aarch64"}:
        return "arm64"
    return "amd64"


def _asset_suffix(arch: str) -> str:
    return "arm64" if arch == "arm64" else "x64"


def _write_exec(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8", newline="\n")
    os.chmod(path, 0o755)


def _fresh_dir(path: Path) -> Path:
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)
    return path


def _install(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)


def _stage_bundle(bundle_dir: Path, app_dir: Path, package_format: str) -> None:
    """Copy the PyInstaller bundle to app_dir and record which package format it ships in."""
    app_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(bundle_dir, app_dir, symlinks=True)
    os.chmod(app_dir / "NandlandStudio", 0o755)
    (app_dir / FORMAT_MARKER).write_text(package_format + "\n", encoding="utf-8", newline="\n")


def _stage_system_tree(pkg_root: Path, bundle_dir: Path, package_format: str, udev_dir: str) -> None:
    """Lay out the /opt install shared by .deb and .rpm: app, CLI symlink, menu entry, icon, udev rules."""
    _stage_bundle(bundle_dir, pkg_root / "opt" / "nandland-studio", package_format)
    bin_dir = pkg_root / "usr" / "bin"
    bin_dir.mkdir(parents=True)
    os.symlink("/opt/nandland-studio/NandlandStudio", bin_dir / "nandland-studio")
    share = pkg_root / "usr" / "share"
    _install(LINUX_ASSETS / "nandland-studio.desktop", share / "applications" / "nandland-studio.desktop")
    _install(ICON, share / "icons" / "hicolor" / "512x512" / "apps" / "nandland-studio.png")
    _install(LINUX_ASSETS / "99-nandland-studio.rules", pkg_root / udev_dir / "99-nandland-studio.rules")


def _fetch_pinned(url: str, sha256: str, dest: Path) -> Path:
    with urllib.request.urlopen(url, timeout=120) as resp:
        data = resp.read()
    got = hashlib.sha256(data).hexdigest()
    if got != sha256:
        raise SystemExit(f"sha256 mismatch for {url}: {got} != {sha256}")
    dest.write_bytes(data)
    os.chmod(dest, 0o755)
    return dest


def build_deb(bundle_dir: Path, version: str, arch: str, out_dir: Path) -> Path:
    """Build a Debian/Ubuntu .deb package with desktop entry, icon, CLI symlink, and udev rules."""
    pkg_root = _fresh_dir(out_dir / "_deb_stage")
    debian_dir = pkg_root / "DEBIAN"
    debian_dir.mkdir()
    _stage_system_tree(pkg_root, bundle_dir, "deb", "etc/udev/rules.d")

    control = (
        "Package: nandland-studio\n"
        f"Version: {version}\n"
        f"Architecture: {arch}\n"
        "Maintainer: Nandland <support@nandland.com>\n"
        "Depends: libusb-1.0-0\n"
        "Section: electronics\n"
        "Priority: optional\n"
        "Homepage: https://nandland.com\n"
        "Description: Local beginner-friendly IDE for open-source FPGAs\n"
        " Nandland Studio bundles Yosys, nextpnr, Project IceStorm, Project Trellis,\n"
        " Apicula, GHDL, Icarus Verilog, and openFPGALoader so you can write, simulate,\n"
        " build, and program Lattice iCE40, Lattice ECP5, and Gowin FPGA boards from\n"
        " one window.\n"
    )
    (debian_dir / "control").write_text(control, encoding="utf-8", newline="\n")

    postinst = (
        "#!/bin/sh\n"
        "set -e\n"
        "if command -v udevadm >/dev/null 2>&1; then\n"
        "    udevadm control --reload-rules >/dev/null 2>&1 || true\n"
        "    udevadm trigger >/dev/null 2>&1 || true\n"
        "fi\n"
        "if command -v update-desktop-database >/dev/null 2>&1; then\n"
        "    update-desktop-database /usr/share/applications >/dev/null 2>&1 || true\n"
        "fi\n"
        "if command -v gtk-update-icon-cache >/dev/null 2>&1; then\n"
        "    gtk-update-icon-cache -q /usr/share/icons/hicolor >/dev/null 2>&1 || true\n"
        "fi\n"
    )
    _write_exec(debian_dir / "postinst", postinst)

    postrm = (
        "#!/bin/sh\n"
        "set -e\n"
        "if command -v udevadm >/dev/null 2>&1; then\n"
        "    udevadm control --reload-rules >/dev/null 2>&1 || true\n"
        "fi\n"
        "if command -v update-desktop-database >/dev/null 2>&1; then\n"
        "    update-desktop-database /usr/share/applications >/dev/null 2>&1 || true\n"
        "fi\n"
    )
    _write_exec(debian_dir / "postrm", postrm)

    deb_name = f"Nandland-Studio-Linux-{_asset_suffix(arch)}.deb"
    deb_path = out_dir / deb_name
    subprocess.run(
        ["dpkg-deb", "--build", "--root-owner-group", str(pkg_root), str(deb_path)],
        check=True,
    )
    shutil.rmtree(pkg_root)
    return deb_path


def build_tarball(bundle_dir: Path, arch: str, out_dir: Path) -> Path:
    """Build a portable .tar.gz with an optional user-local install.sh helper."""
    suffix = _asset_suffix(arch)
    folder_name = f"Nandland-Studio-Linux-{suffix}"
    stage = out_dir / "_tar_stage" / folder_name
    if stage.parent.exists():
        shutil.rmtree(stage.parent)
    stage.mkdir(parents=True, exist_ok=True)

    shutil.copytree(bundle_dir, stage / "NandlandStudio", symlinks=True)
    os.chmod(stage / "NandlandStudio" / "NandlandStudio", 0o755)
    shutil.copy2(LINUX_ASSETS / "install.sh", stage / "install.sh")
    os.chmod(stage / "install.sh", 0o755)
    shutil.copy2(LINUX_ASSETS / "nandland-studio.desktop", stage / "nandland-studio.desktop")
    shutil.copy2(LINUX_ASSETS / "99-nandland-studio.rules", stage / "99-nandland-studio.rules")
    shutil.copy2(ROOT / "resources" / "icons" / "nandland_studio.png", stage / "nandland-studio.png")

    readme_txt = (
        "Nandland Studio (Portable Linux Build)\n"
        "======================================\n\n"
        "Install for the current user (app menu entry + ~/.local/bin/nandland-studio):\n"
        "  ./install.sh\n\n"
        "Or run directly without installing:\n"
        "  ./NandlandStudio/NandlandStudio\n\n"
        "To program FPGA boards over USB without root, install the udev rules:\n"
        "  sudo cp 99-nandland-studio.rules /etc/udev/rules.d/99-nandland-studio.rules\n"
        "  sudo udevadm control --reload-rules && sudo udevadm trigger\n"
    )
    (stage / "README.txt").write_text(readme_txt, encoding="utf-8", newline="\n")

    tar_path = out_dir / f"{folder_name}.tar.gz"
    with tarfile.open(tar_path, "w:gz") as tar:
        tar.add(stage, arcname=folder_name)
    shutil.rmtree(stage.parent)
    return tar_path


def build_rpm(bundle_dir: Path, version: str, arch: str, out_dir: Path) -> Path:
    """Build an .rpm for Fedora, openSUSE, and RHEL-family distros with the same contents as the .deb."""
    top = _fresh_dir(out_dir.resolve() / "_rpm_stage")
    tree = top / "tree"
    _stage_system_tree(tree, bundle_dir, "rpm", "usr/lib/udev/rules.d")

    subprocess.run(
        [
            "rpmbuild",
            "-bb",
            "--target",
            KERNEL_ARCH[arch],
            "--define",
            f"_topdir {top}",
            "--define",
            # "-" separates version from release in RPM; "~" sorts pre-releases before the final version.
            f"app_version {version.replace('-', '~')}",
            "--define",
            f"app_tree {tree}",
            str(LINUX_ASSETS / "nandland-studio.spec"),
        ],
        check=True,
    )
    built = list((top / "RPMS").rglob("*.rpm"))
    if len(built) != 1:
        raise SystemExit(f"Expected one .rpm from rpmbuild, got {built}")
    rpm_path = out_dir / f"Nandland-Studio-Linux-{_asset_suffix(arch)}.rpm"
    shutil.move(built[0], rpm_path)
    shutil.rmtree(top)
    return rpm_path


def stage_appdir(bundle_dir: Path, app_dir: Path) -> None:
    """Lay out an AppDir: AppRun, desktop entry, and icon at the root, bundle under usr/lib."""
    _stage_bundle(bundle_dir, app_dir / "usr" / "lib" / "nandland-studio", "appimage")
    os.symlink("usr/lib/nandland-studio/NandlandStudio", app_dir / "AppRun")
    _install(LINUX_ASSETS / "nandland-studio.desktop", app_dir / "nandland-studio.desktop")
    _install(ICON, app_dir / "nandland-studio.png")
    os.symlink("nandland-studio.png", app_dir / ".DirIcon")
    # Not used by the app itself; lets users run --appimage-extract to get the rules file.
    _install(LINUX_ASSETS / "99-nandland-studio.rules", app_dir / "99-nandland-studio.rules")


def build_appimage(bundle_dir: Path, version: str, arch: str, out_dir: Path) -> Path:
    """Build a single-file AppImage. The static type-2 runtime means users don't need libfuse2."""
    kernel_arch = KERNEL_ARCH[arch]
    stage = _fresh_dir(out_dir.resolve() / "_appimage_stage")
    app_dir = stage / "AppDir"
    stage_appdir(bundle_dir, app_dir)

    tool = _fetch_pinned(
        APPIMAGETOOL_URL.format(arch=kernel_arch), APPIMAGETOOL_SHA256[kernel_arch], stage / "appimagetool"
    )
    runtime = _fetch_pinned(
        APPIMAGE_RUNTIME_URL.format(arch=kernel_arch), APPIMAGE_RUNTIME_SHA256[kernel_arch], stage / "runtime"
    )
    appimage_path = out_dir / f"Nandland-Studio-Linux-{_asset_suffix(arch)}.AppImage"
    subprocess.run(
        [str(tool), "--no-appstream", "--runtime-file", str(runtime), str(app_dir), str(appimage_path)],
        check=True,
        # CI runners and containers have no FUSE, so the tool must unpack itself instead of mounting.
        env={**os.environ, "APPIMAGE_EXTRACT_AND_RUN": "1", "ARCH": kernel_arch, "VERSION": version},
    )
    shutil.rmtree(stage)
    return appimage_path


def stage_flatpak(bundle_dir: Path, files_dir: Path) -> None:
    """Fill a Flatpak build's files/ directory (mounted at /app). Exported names must match the app ID."""
    _stage_bundle(bundle_dir, files_dir / "lib" / "nandland-studio", "flatpak")
    launcher = files_dir / "bin" / "nandland-studio"
    _install(LINUX_ASSETS / "flatpak-launcher.sh", launcher)
    os.chmod(launcher, 0o755)

    desktop = (LINUX_ASSETS / "nandland-studio.desktop").read_text(encoding="utf-8")
    apps_dir = files_dir / "share" / "applications"
    apps_dir.mkdir(parents=True)
    (apps_dir / f"{FLATPAK_ID}.desktop").write_text(
        desktop.replace("Icon=nandland-studio", f"Icon={FLATPAK_ID}"), encoding="utf-8", newline="\n"
    )
    _install(ICON, files_dir / "share" / "icons" / "hicolor" / "512x512" / "apps" / f"{FLATPAK_ID}.png")


def build_flatpak(bundle_dir: Path, arch: str, out_dir: Path) -> Path:
    """Build a single-file .flatpak bundle. The runtime is fetched from Flathub at install time."""
    kernel_arch = KERNEL_ARCH[arch]
    stage = _fresh_dir(out_dir.resolve() / "_flatpak_stage")
    build_dir = stage / "build"
    repo = stage / "repo"
    stage_flatpak(bundle_dir, build_dir / "files")
    # Same result as `flatpak build-init`, which would require installing the multi-GB SDK first.
    (build_dir / "var").mkdir()
    # The Sdk doubles as the runtime because GHDL links VHDL designs with cc and -lz, which the Platform lacks.
    sdk = f"org.freedesktop.Sdk/{kernel_arch}/{FLATPAK_RUNTIME_VERSION}"
    (build_dir / "metadata").write_text(
        f"[Application]\nname={FLATPAK_ID}\nruntime={sdk}\nsdk={sdk}\n", encoding="utf-8", newline="\n"
    )
    subprocess.run(
        [
            "flatpak",
            "build-finish",
            "--command=nandland-studio",
            # The UI is served on localhost and opened in the host's browser.
            "--share=network",
            # USB programmers and /dev/ttyUSB* serial ports; Flatpak has no narrower serial permission.
            "--device=all",
            # Same project folder as the other Linux packages, and it survives uninstall --delete-data.
            "--filesystem=xdg-data/nandland-studio:create",
            str(build_dir),
        ],
        check=True,
    )
    # --disable-sandbox only affects icon validation, which otherwise needs user namespaces.
    subprocess.run(
        [
            "flatpak",
            "build-export",
            "--disable-sandbox",
            f"--arch={kernel_arch}",
            str(repo),
            str(build_dir),
            "stable",
        ],
        check=True,
    )
    flatpak_path = out_dir / f"Nandland-Studio-Linux-{_asset_suffix(arch)}.flatpak"
    subprocess.run(
        [
            "flatpak",
            "build-bundle",
            f"--arch={kernel_arch}",
            f"--runtime-repo={FLATPAK_RUNTIME_REPO}",
            str(repo),
            str(flatpak_path),
            FLATPAK_ID,
            "stable",
        ],
        check=True,
    )
    shutil.rmtree(stage)
    return flatpak_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build Linux packages")
    parser.add_argument("--bundle", type=Path, default=ROOT / "dist" / "NandlandStudio")
    parser.add_argument("--out-dir", type=Path, default=ROOT)
    parser.add_argument("--arch", default=_default_arch(), choices=("amd64", "arm64"))
    parser.add_argument("--version", default=None)
    parser.add_argument(
        "--format",
        dest="formats",
        action="append",
        choices=FORMATS,
        help="Package format to build; repeat for several (default: all)",
    )
    args = parser.parse_args(argv)

    if not args.bundle.is_dir():
        raise SystemExit(f"Bundle directory not found: {args.bundle}")

    version = args.version
    if not version:
        from nandland_studio import __version__

        version = __version__

    args.out_dir.mkdir(parents=True, exist_ok=True)
    builders = {
        "deb": lambda: build_deb(args.bundle, version, args.arch, args.out_dir),
        "tar.gz": lambda: build_tarball(args.bundle, args.arch, args.out_dir),
        "rpm": lambda: build_rpm(args.bundle, version, args.arch, args.out_dir),
        "appimage": lambda: build_appimage(args.bundle, version, args.arch, args.out_dir),
        "flatpak": lambda: build_flatpak(args.bundle, args.arch, args.out_dir),
    }
    for fmt in args.formats or FORMATS:
        print(f"Built {builders[fmt]()}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
