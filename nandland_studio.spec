# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller onedir bundle. onedir avoids unpacking Yosys into %TEMP% on every launch."""

import platform
import sys
from pathlib import Path

try:
    ROOT = Path(SPECPATH)
except NameError:
    ROOT = Path.cwd()


def target_name() -> str:
    system = platform.system().lower()
    machine = platform.machine().lower()
    if system == "windows":
        return "windows-x64"
    if system == "darwin":
        if machine in {"arm64", "aarch64"}:
            return "darwin-arm64"
        return "darwin-x64"
    if machine in {"arm64", "aarch64"}:
        return "linux-arm64"
    return "linux-x64"


TARGET = target_name()
toolchain = ROOT / "toolchain" / TARGET
if not toolchain.exists():
    raise SystemExit(f"Missing {toolchain}. Run: python scripts/bundle_toolchain.py --target {TARGET}")

datas = [
    (str(ROOT / "src" / "nandland_studio" / "web"), "nandland_studio/web"),
    (str(ROOT / "resources"), "resources"),
    (str(toolchain), f"toolchain/{TARGET}"),
]
hidden = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "serial.tools.list_ports",
    "websockets",
    "pyftdi",
    "pyftdi.ftdi",
]

a = Analysis(
    [str(ROOT / "src" / "nandland_studio" / "main.py")],
    pathex=[str(ROOT / "src")],
    binaries=[],
    datas=datas,
    hiddenimports=hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)
icon_path = ROOT / "resources" / "icons" / "nandland_studio.ico"
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="NandlandStudio",
    icon=str(icon_path) if sys.platform == "win32" and icon_path.is_file() else None,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False if sys.platform == "win32" else True,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="NandlandStudio",
)
if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="NandlandStudio.app",
        bundle_identifier="com.nandland.studio",
        info_plist={"CFBundleName": "Nandland Studio", "NSHighResolutionCapable": True},
    )
