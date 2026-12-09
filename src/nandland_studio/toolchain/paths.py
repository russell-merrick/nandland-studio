"""Locate resources, project directories, and the host toolchain."""

from __future__ import annotations

import os
import platform
import re
import shutil
import sys
from pathlib import Path

_PROJECT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,63}$")


def host_target() -> str:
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


def install_root() -> Path:
    """Read-only bundle root: the repo in dev, PyInstaller _MEIPASS when frozen."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parents[3]


def _user_data_root() -> Path:
    """Default user-writable data folder for frozen desktop builds."""
    home = Path.home()
    if sys.platform == "win32":
        docs = home / "Documents"
        if docs.is_dir():
            return docs / "NandlandStudio"
        local = os.environ.get("LOCALAPPDATA")
        if local:
            return Path(local) / "NandlandStudio"
        return home / "NandlandStudio"
    if sys.platform == "darwin":
        docs = home / "Documents"
        if docs.is_dir():
            return docs / "NandlandStudio"
        return home / "Library" / "Application Support" / "NandlandStudio"
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / "nandland-studio"
    return home / ".local" / "share" / "nandland-studio"


def data_root() -> Path:
    """Writable root for projects and build outputs.

    Set NANDLAND_STUDIO_DATA (or legacy GOBOARD_STUDIO_DATA) to override. Frozen
    builds store projects in a user-writable directory instead of next to the
    executable (which breaks signed macOS .app bundles and read-only Program Files
    installs).
    """
    override = os.environ.get("NANDLAND_STUDIO_DATA") or os.environ.get("GOBOARD_STUDIO_DATA")
    if override:
        return Path(override).expanduser().resolve()
    if getattr(sys, "frozen", False):
        return _user_data_root()
    return install_root()


def resource_root() -> Path:
    return install_root() / "resources"


def master_pcf_path() -> Path:
    return resource_root() / "Go_Board_Master.pcf"


def toolchain_root() -> Path:
    return install_root() / "toolchain" / host_target()


def validate_project_name(name: str) -> str:
    cleaned = (name or "").strip()
    if not _PROJECT_NAME_RE.fullmatch(cleaned):
        raise ValueError("Project name must start with a letter or digit and use only letters, digits, '_' or '-'.")
    return cleaned


def projects_root() -> Path:
    path = data_root() / "projects"
    path.mkdir(parents=True, exist_ok=True)
    return path


def project_dir(project: str = "default") -> Path:
    valid = validate_project_name(project)
    root = projects_root().resolve()
    path = (root / valid).resolve()
    path.relative_to(root)
    path.mkdir(parents=True, exist_ok=True)
    return path


def build_dir(project: str = "default") -> Path:
    path = project_dir(project) / "build"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _exe(name: str) -> str:
    return f"{name}.exe" if sys.platform == "win32" else name


def tool_path(name: str) -> Path:
    """Path of a bundled tool. GHDL on Windows lives in its own prefix so its DLLs do not collide with Yosys."""
    root = toolchain_root()
    filename = _exe(name)
    if name == "ghdl":
        isolated = root / "ghdl" / "bin" / filename
        if isolated.exists():
            return isolated
    direct = root / "bin" / filename
    if direct.exists() or sys.platform == "win32":
        return direct
    plain = root / "bin" / name
    if plain.exists():
        return plain
    if name == "ghdl":
        sys_ghdl = shutil.which("ghdl")
        if sys_ghdl:
            return Path(sys_ghdl)
    return direct


def find_optional_tool(name: str) -> Path | None:
    """Locate an optional tool (such as iverilog or vvp) in the bundle or system PATH."""
    bundled = tool_path(name)
    if bundled.exists():
        return bundled
    found = shutil.which(name)
    return Path(found) if found else None


def clean_subprocess_env(base: dict[str, str] | None = None) -> dict[str, str]:
    """Return an environment stripped of PyInstaller's bundled library path on Linux.

    PyInstaller sets LD_LIBRARY_PATH to _MEIPASS (_internal) and saves the original
    value in LD_LIBRARY_PATH_ORIG. External binaries (oss-cad-suite tools, browsers)
    must not load PyInstaller's host-bundled shared libraries (e.g. libtinfo.so.6),
    which can require a newer GLIBC than the user's system provides.
    """
    env = dict(base) if base is not None else os.environ.copy()
    if getattr(sys, "frozen", False) and sys.platform.startswith("linux"):
        if "LD_LIBRARY_PATH_ORIG" in env:
            orig = env["LD_LIBRARY_PATH_ORIG"]
            if orig:
                env["LD_LIBRARY_PATH"] = orig
            else:
                env.pop("LD_LIBRARY_PATH", None)
        elif "LD_LIBRARY_PATH" in env:
            meipass = str(getattr(sys, "_MEIPASS", ""))
            kept = [p for p in env["LD_LIBRARY_PATH"].split(os.pathsep) if p and p != meipass]
            if kept:
                env["LD_LIBRARY_PATH"] = os.pathsep.join(kept)
            else:
                env.pop("LD_LIBRARY_PATH", None)
    return env


def tool_env() -> dict[str, str]:
    root = toolchain_root()
    bins = [root / "bin"]
    ghdl_bin = root / "ghdl" / "bin"
    if ghdl_bin.is_dir():
        bins.insert(0, ghdl_bin)
    env = clean_subprocess_env()
    env["PATH"] = os.pathsep.join(str(path) for path in bins) + os.pathsep + env.get("PATH", "")
    share = root / "share"
    env["YOSYS_DATDIR"] = str(share / "yosys")
    env["ICEBOX"] = str(share / "icebox")
    ivl = root / "lib" / "ivl"
    if ivl.is_dir():
        env["IVERILOG_DUMPER"] = "vcd"
    # nextpnr's embedded CPython was built with prefix /yosyshq. Point it at this tree.
    lib = root / "lib"
    if lib.is_dir() and any(lib.glob("python3.*")):
        env["PYTHONHOME"] = str(root)
        env["PYTHONNOUSERSITE"] = "1"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        sites = sorted(lib.glob("python3.*/site-packages"))
        if sites:
            env["PYTHONPATH"] = os.pathsep.join(str(path) for path in sites)
        else:
            env.pop("PYTHONPATH", None)
    return env


def missing_tools(names: tuple[str, ...] = ("yosys", "ghdl", "nextpnr-ice40", "icepack", "icetime")) -> list[str]:
    return [name for name in names if not tool_path(name).exists()]


def missing_tools_for_family(family: str, *, language: str = "verilog") -> list[str]:
    base = ["yosys"]
    if language == "vhdl":
        base.append("ghdl")
    fam = (family or "ice40").lower()
    if fam == "ecp5":
        base.extend(["nextpnr-ecp5", "ecppack"])
    elif fam == "gowin":
        base.extend(["nextpnr-himbaechel", "gowin_pack"])
    else:
        base.extend(["nextpnr-ice40", "icepack", "icetime"])
    return missing_tools(tuple(base))
