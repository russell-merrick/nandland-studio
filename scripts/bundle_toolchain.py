"""Download and strip a Go Board toolchain for Windows, macOS, or Linux.

Yosys, nextpnr, and IceStorm come from YosysHQ/oss-cad-suite-build.
That Windows archive does not ship GHDL, so windows-x64 also downloads the
standalone ghdl-mcode UCRT64 (or MinGW64) zip from ghdl/ghdl and keeps it in
its own prefix. Sharing a bin directory would mix UCRT and MinGW runtime DLLs.

    python scripts/bundle_toolchain.py --target windows-x64
    python scripts/bundle_toolchain.py --target darwin-arm64
    python scripts/bundle_toolchain.py --target darwin-x64
    python scripts/bundle_toolchain.py --target linux-x64
    python scripts/bundle_toolchain.py --target linux-arm64
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ("windows-x64", "darwin-arm64", "darwin-x64", "linux-x64", "linux-arm64")
BIN_TOOLS = {
    "yosys",
    "yosys-abc",
    "nextpnr-ice40",
    "nextpnr-ecp5",
    "nextpnr-himbaechel",
    "icepack",
    "icetime",
    "ecppack",
    "gowin_pack",
    "openfpgaloader",
    "dfu-util",
    "ghdl",
    "iverilog",
    "vvp",
}
DARWIN_LIBEXEC_EXTRA = {"realpath", "ivl", "ivlpp", "ghdl1-llvm", "ghdl1-mcode", "ghdl1-gcc"}
USER_AGENT = "nandland-studio-bundler"
GHDL_UCRT_FALLBACK = "https://github.com/ghdl/ghdl/releases/download/v6.0.0/ghdl-mcode-6.0.0-ucrt64.zip"
GHDL_MINGW_FALLBACK = "https://github.com/ghdl/ghdl/releases/download/v6.0.0/ghdl-mcode-6.0.0-mingw64.zip"
DROP_CHIP = ("384", "u4k", "lm4k")
SYSTEM_DLLS = {
    "kernel32.dll", "user32.dll", "advapi32.dll", "shell32.dll", "ole32.dll", "oleaut32.dll",
    "ws2_32.dll", "ntdll.dll", "msvcrt.dll", "ucrtbase.dll", "vcruntime140.dll", "vcruntime140_1.dll",
    "comctl32.dll", "gdi32.dll", "comdlg32.dll", "shlwapi.dll", "setupapi.dll", "cfgmgr32.dll",
    "bcrypt.dll", "crypt32.dll", "iphlpapi.dll", "winmm.dll", "version.dll", "imm32.dll",
    "dwmapi.dll", "uxtheme.dll", "normaliz.dll", "psapi.dll", "dbghelp.dll", "imagehlp.dll",
}


def log(message: str) -> None:
    print(message, flush=True)


def request_json(url: str) -> object:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as response:
        return json.load(response)


def download(url: str, dest: Path, expected: int | None = None, digest: str | None = None) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and expected and dest.stat().st_size == expected:
        log(f"cache hit {dest.name}")
    elif dest.exists() and expected is None and dest.stat().st_size > 0 and digest is None:
        log(f"cache hit {dest.name}")
    else:
        partial = dest.with_suffix(dest.suffix + ".part")
        if dest.exists() and (expected is None or dest.stat().st_size != expected):
            dest.unlink()
        existing = partial.stat().st_size if partial.exists() else 0
        headers = {"User-Agent": USER_AGENT}
        if existing:
            headers["Range"] = f"bytes={existing}-"
        req = urllib.request.Request(url, headers=headers)
        log(f"download {url}")
        with urllib.request.urlopen(req, timeout=120) as response, partial.open("ab" if existing else "wb") as handle:
            total = response.headers.get("Content-Length")
            total_n = int(total) + existing if total else expected
            written = existing
            last = time.monotonic()
            while True:
                chunk = response.read(1024 * 256)
                if not chunk:
                    break
                handle.write(chunk)
                written += len(chunk)
                now = time.monotonic()
                if now - last > 2:
                    if total_n:
                        log(f"  {dest.name} {written / 1e6:.0f}/{total_n / 1e6:.0f} MB")
                    else:
                        log(f"  {dest.name} {written / 1e6:.0f} MB")
                    last = now
        partial.replace(dest)
    if expected and dest.stat().st_size != expected:
        raise SystemExit(f"{dest.name} is {dest.stat().st_size} bytes, expected {expected}")
    if digest and digest.startswith("sha256:"):
        want = digest.split(":", 1)[1]
        digest_file(dest, want)


def digest_file(path: Path, want: str) -> None:
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            hasher.update(chunk)
    got = hasher.hexdigest()
    if got != want:
        raise SystemExit(f"sha256 mismatch for {path.name}: {got} != {want}")
    log(f"sha256 ok {path.name}")


def github_asset(repo: str, predicate) -> dict:
    releases = request_json(f"https://api.github.com/repos/{repo}/releases?per_page=8")
    stable = [item for item in releases if not item.get("prerelease") and not item.get("draft")]
    pools = stable or list(releases)
    for release in pools:
        for asset in release.get("assets") or []:
            if predicate(asset):
                return asset
    raise SystemExit(f"No matching asset in {repo}")


def oss_asset(target: str) -> dict:
    def predicate(asset: dict) -> bool:
        return asset.get("name", "").startswith(f"oss-cad-suite-{target}-") and asset["name"].endswith(".tgz")

    try:
        return github_asset("YosysHQ/oss-cad-suite-build", predicate)
    except Exception as exc:
        log(f"GitHub API failed ({exc}); trying recent daily tags")
    today = time.gmtime()
    for delta in range(10):
        stamp = time.gmtime(time.time() - delta * 86400)
        tag = time.strftime("%Y-%m-%d", stamp)
        name = time.strftime(f"oss-cad-suite-{target}-%Y%m%d.tgz", stamp)
        url = f"https://github.com/YosysHQ/oss-cad-suite-build/releases/download/{tag}/{name}"
        if url_exists(url):
            return {"name": name, "browser_download_url": url, "size": None, "digest": None}
    raise SystemExit(f"Could not find an oss-cad-suite archive for {target}") from None


def ghdl_asset() -> dict:
    def predicate(asset: dict) -> bool:
        name = asset.get("name", "").lower()
        if not (name.startswith("ghdl-mcode-") and name.endswith("-ucrt64.zip")):
            return False
        # v6.0.0-rc2 is published as a non-prerelease and sorts above the final v6.0.0 zip.
        return not any(token in name for token in ("-rc", "-dev", "nightly"))

    try:
        return github_asset("ghdl/ghdl", predicate)
    except Exception as exc:
        log(f"UCRT64 asset lookup failed ({exc}); using the v6.0.0 UCRT64 zip")
    if url_exists(GHDL_UCRT_FALLBACK):
        return {"name": "ghdl-mcode-6.0.0-ucrt64.zip", "browser_download_url": GHDL_UCRT_FALLBACK, "size": None, "digest": None}
    return {"name": "ghdl-mcode-6.0.0-mingw64.zip", "browser_download_url": GHDL_MINGW_FALLBACK, "size": None, "digest": None}


def url_exists(url: str) -> bool:
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            return response.status < 400
    except Exception:
        return False


def _is_shared_lib(lower: str) -> bool:
    return lower.endswith(".so") or ".so." in lower


def classify(name: str, target: str) -> str | None:
    parts = [part for part in name.replace("\\", "/").split("/") if part not in ("", ".")]
    filename = parts[-1] if parts else ""
    lower = filename.lower()
    if "bin" in parts and parts.index("bin") == len(parts) - 2:
        stem = Path(filename).stem.lower()
        if lower.endswith(".dll"):
            return f"bin/{filename}"
        if target.startswith("darwin") and (lower.endswith(".dylib") or stem.startswith("ghdl")):
            return f"bin/{filename}"
        if target.startswith("linux") and (_is_shared_lib(lower) or stem.startswith("ghdl")):
            return f"bin/{filename}"
        if stem in BIN_TOOLS or (stem.endswith("-script") and stem[:-7] in BIN_TOOLS):
            return f"bin/{filename}"
        return None
    if target.startswith(("darwin", "linux")) and "libexec" in parts and parts.index("libexec") == len(parts) - 2:
        stem = Path(filename).stem.lower()
        if (
            lower.endswith(".dylib")
            or (target.startswith("linux") and _is_shared_lib(lower))
            or stem in BIN_TOOLS
            or stem in DARWIN_LIBEXEC_EXTRA
            or lower in DARWIN_LIBEXEC_EXTRA
            or stem.startswith("ghdl")
        ):
            return f"libexec/{filename}"
        return None
    if target.startswith("darwin") and "Frameworks" in parts:
        index = parts.index("Frameworks")
        rel = parts[index:]
        skip = {"headers", "privateheaders", "_codesignature"}
        if any(part.lower() in skip for part in rel):
            return None
        if lower.endswith((".h", ".hpp", ".prl", ".a")):
            return None
        return "/".join(rel)
    if target.startswith("darwin") and "lib" in parts and lower.endswith(".dylib"):
        index = parts.index("lib")
        return "/".join(parts[index:])
    if target.startswith("linux") and "lib" in parts:
        index = parts.index("lib")
        if _is_shared_lib(lower):
            return "/".join(parts[index:])
        if index == len(parts) - 2:
            stem = Path(filename).stem.lower()
            if (
                stem in BIN_TOOLS
                or stem in DARWIN_LIBEXEC_EXTRA
                or lower in DARWIN_LIBEXEC_EXTRA
                or stem.startswith("ghdl")
            ):
                return f"lib/{filename}"
    if "lib" in parts and "ghdl" in parts:
        index = parts.index("lib")
        if index + 1 < len(parts) and parts[index + 1] == "ghdl":
            return "/".join(parts[index:])
    if "lib" in parts and "ivl" in parts:
        index = parts.index("lib")
        if index + 1 < len(parts) and parts[index + 1] == "ivl":
            return "/".join(parts[index:])
    if "lib" in parts:
        index = parts.index("lib")
        rel = parts[index:]
        # nextpnr embeds CPython and looks up lib/python3.* from PYTHONHOME; gowin_pack needs apycula.
        if len(rel) >= 2 and rel[1].lower().startswith("python3"):
            if "site-packages" in [part.lower() for part in rel]:
                sp_idx = [part.lower() for part in rel].index("site-packages")
                if sp_idx + 1 < len(rel) and rel[sp_idx + 1].lower().startswith(
                    ("apycula", "crc", "fastcrc", "msgpack", "msgspec", "cattrs", "attr", "typing_extensions")
                ):
                    if lower.endswith(".pyc") or "__pycache__" in [p.lower() for p in rel]:
                        return None
                    return "/".join(rel)
                return None
            skip = {"test", "tests", "turtledemo", "idlelib", "ensurepip", "__pycache__"}
            if any(part.lower() in skip for part in rel):
                return None
            if lower.endswith(".pyc"):
                return None
            return "/".join(rel)
    if "share" in parts:
        index = parts.index("share")
        rel = parts[index:]
        if len(rel) >= 3 and rel[1] == "yosys" and (len(rel) == 3 or rel[2] in {"ice40", "ecp5", "lattice", "gowin"}):
            return "/".join(rel)
        if len(rel) >= 3 and rel[1] == "icebox":
            if any(token in lower for token in DROP_CHIP):
                return None
            if "1k" in lower or "5k" in lower or "8k" in lower or lower.endswith(".py"):
                return "/".join(rel)
        if len(rel) >= 2 and rel[1] in {"trellis", "nextpnr", "openFPGALoader", "openfpgaloader"}:
            return "/".join(rel)
    if target == "windows-x64" and "lib" in parts and lower.endswith(".dll") and parts.index("lib") == len(parts) - 2:
        return f"bin/{filename}"
    return None


def safe_dest(root: Path, relative: str) -> Path:
    dest = (root / relative).resolve()
    if not dest.is_relative_to(root.resolve()):
        raise SystemExit(f"Refusing to write outside the toolchain: {relative}")
    return dest


def _apply_mode(path: Path, member: tarfile.TarInfo, relative: str) -> None:
    if sys.platform == "win32":
        return
    mode = (member.mode & 0o777) or 0o644
    mode |= 0o200  # keep owner-writable so macOS codesign can sign bundled Mach-O files
    if (
        relative.startswith(("bin/", "libexec/"))
        or (relative.startswith("lib/") and relative.count("/") == 1)
    ) and (
        not relative.lower().endswith((".dll", ".dylib", ".txt", ".conf"))
        and not _is_shared_lib(relative.lower())
    ) or relative in {"lib/ivl/ivl", "lib/ivl/ivlpp"}:
        mode |= 0o755
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def extract_tgz(archive: Path, dest: Path, target: str) -> None:
    log(f"extract {archive.name}")
    dest.mkdir(parents=True, exist_ok=True)
    symlinks: list[tuple[str, str, str, bool]] = []
    written = 0
    last = time.monotonic()
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            relative = classify(member.name, target)
            if relative is None:
                continue
            if member.issym() or member.islnk():
                symlinks.append((relative, member.linkname, member.name, member.issym()))
                continue
            if not member.isfile():
                continue
            handle = tar.extractfile(member)
            if handle is None:
                continue
            target_path = safe_dest(dest, relative)
            # Prefer bin/ copies over a later lib/ DLL of the same name.
            if target_path.exists() and "/lib/" in member.name.replace("\\", "/"):
                continue
            target_path.parent.mkdir(parents=True, exist_ok=True)
            with target_path.open("wb") as out:
                shutil.copyfileobj(handle, out)
            _apply_mode(target_path, member, relative)
            written += 1
            now = time.monotonic()
            if now - last > 2:
                log(f"  kept {written} files (last {relative})")
                last = now
        _materialize_symlinks(tar, dest, symlinks, target)
    log(f"kept {written} files from {archive.name}")


def _norm_tar_path(name: str) -> str:
    return os.path.normpath(name.replace("\\", "/")).replace("\\", "/")


def _materialize_symlinks(
    tar: tarfile.TarFile, dest: Path, symlinks: list[tuple[str, str, str, bool]], target: str
) -> None:
    if not symlinks:
        return
    by_name = {_norm_tar_path(member.name): member for member in tar.getmembers()}
    dest_resolved = dest.resolve()
    for relative, linkname, member_name, is_sym in symlinks:
        # Preserve native relative symlinks inside macOS .framework bundles and Linux lib/ .so chains.
        if (
            is_sym
            and sys.platform != "win32"
            and not linkname.startswith("/")
            and (
                (target.startswith("darwin") and relative.startswith("Frameworks/"))
                or (target.startswith("linux") and relative.startswith("lib/"))
            )
        ):
            link_path = dest_resolved / relative
            resolved_target = (link_path.parent / linkname).resolve()
            if link_path.parent.resolve().is_relative_to(dest_resolved) and resolved_target.is_relative_to(dest_resolved):
                link_path.parent.mkdir(parents=True, exist_ok=True)
                if link_path.exists() or link_path.is_symlink():
                    link_path.unlink()
                os.symlink(linkname, link_path)
                continue
        cur_name = member_name
        cur_link = linkname
        cur_is_sym = is_sym
        resolved: tarfile.TarInfo | None = None
        for _ in range(8):
            if not cur_is_sym or cur_link.startswith("/"):
                target_name = cur_link
            else:
                parent = cur_name.rsplit("/", 1)[0] if "/" in cur_name else ""
                target_name = f"{parent}/{cur_link}"
            target_norm = _norm_tar_path(target_name)
            local = classify(target_norm, target)
            if local and (dest / local).exists():
                _copy_local(dest / local, safe_dest(dest, relative))
                resolved = None
                break
            candidate = by_name.get(target_norm)
            if candidate is None:
                break
            if candidate.isfile():
                resolved = candidate
                break
            if candidate.issym() or candidate.islnk():
                cur_name = candidate.name
                cur_link = candidate.linkname
                cur_is_sym = candidate.issym()
                continue
            break
        if resolved is None:
            continue
        handle = tar.extractfile(resolved)
        if handle is None:
            continue
        path = safe_dest(dest, relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as out:
            shutil.copyfileobj(handle, out)
        _apply_mode(path, resolved, relative)


def _copy_local(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if src.resolve() != dest.resolve():
        shutil.copy2(src, dest)


def _ghdl_prefix(exe_name: str) -> str:
    folder = exe_name.rsplit("/", 1)[0] if "/" in exe_name else ""
    if folder.endswith("/bin"):
        return folder[: -len("/bin")]
    if folder == "bin":
        return ""
    return folder


def install_windows_ghdl(archive: Path, dest: Path) -> None:
    """Copy ghdl.exe, its DLLs, and lib/ghdl into toolchain/windows-x64/ghdl/."""
    log(f"install GHDL from {archive.name}")
    with zipfile.ZipFile(archive) as bundle:
        names = [name.replace("\\", "/") for name in bundle.namelist() if not name.endswith("/")]
        exe_name = next((name for name in names if name.lower().endswith("/ghdl.exe") or name.lower() == "ghdl.exe"), None)
        if exe_name is None:
            raise SystemExit("GHDL zip has no ghdl.exe")
        prefix = _ghdl_prefix(exe_name)
        ghdl_root = dest / "ghdl"
        bin_dir = ghdl_root / "bin"
        bin_dir.mkdir(parents=True, exist_ok=True)
        exe_dir = exe_name.rsplit("/", 1)[0] if "/" in exe_name else ""
        for name in names:
            relative = name[len(prefix):].lstrip("/") if prefix and name.startswith(prefix) else name
            lowered = relative.lower()
            same_dir = name.rsplit("/", 1)[0] == exe_dir if "/" in name else exe_dir == ""
            if lowered in {"bin/ghdl.exe", "ghdl.exe"}:
                _write_zip(bundle, name, bin_dir / "ghdl.exe")
            elif lowered.endswith(".dll") and (lowered.startswith("bin/") or same_dir):
                _write_zip(bundle, name, bin_dir / Path(relative).name)
            elif "lib/ghdl/" in lowered:
                rest = relative[lowered.index("lib/ghdl/") + len("lib/ghdl/"):]
                _write_zip(bundle, name, ghdl_root / "lib" / "ghdl" / rest)
    if not (dest / "ghdl" / "bin" / "ghdl.exe").exists():
        raise SystemExit("Failed to copy ghdl.exe")
    if not (dest / "ghdl" / "lib" / "ghdl").exists():
        raise SystemExit("GHDL zip has no lib/ghdl runtime (IEEE libraries)")
    log(f"GHDL prefix {dest / 'ghdl'}")


def _write_zip(bundle: zipfile.ZipFile, name: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with bundle.open(name) as src, dest.open("wb") as out:
        shutil.copyfileobj(src, out)


def clear_quarantine(path: Path) -> None:
    """Drop com.apple.quarantine so Gatekeeper does not block the extracted tools. No-op off macOS."""
    if sys.platform != "darwin":
        return
    subprocess.run(["xattr", "-cr", str(path)], check=False)


def pe_imports(path: Path) -> set[str]:
    data = path.read_bytes()
    if data[:2] != b"MZ":
        return set()
    e_lfanew = struct.unpack_from("<I", data, 0x3C)[0]
    if data[e_lfanew:e_lfanew + 4] != b"PE\0\0":
        return set()
    coff = e_lfanew + 4
    nsections = struct.unpack_from("<H", data, coff + 2)[0]
    size_opt = struct.unpack_from("<H", data, coff + 16)[0]
    opt = coff + 20
    magic = struct.unpack_from("<H", data, opt)[0]
    if magic == 0x20B:
        data_dir = opt + 112
    elif magic == 0x10B:
        data_dir = opt + 96
    else:
        return set()
    import_rva = struct.unpack_from("<I", data, data_dir + 8)[0]
    sections = []
    sec_off = opt + size_opt
    for index in range(nsections):
        off = sec_off + index * 40
        _vsize, va, rawsize, rawptr = struct.unpack_from("<IIII", data, off + 8)
        sections.append((va, max(rawsize, _vsize), rawptr))

    def rva_to_off(rva: int) -> int | None:
        for va, span, rawptr in sections:
            if va <= rva < va + span:
                return rawptr + (rva - va)
        return None

    if not import_rva:
        return set()
    off = rva_to_off(import_rva)
    if off is None:
        return set()
    found: set[str] = set()
    while off + 20 <= len(data):
        _orig, _time, _fwd, name_rva, iat = struct.unpack_from("<IIIII", data, off)
        if name_rva == 0 and iat == 0:
            break
        name_off = rva_to_off(name_rva)
        if name_off is not None:
            end = data.find(b"\0", name_off)
            found.add(data[name_off:end].decode("ascii", "replace").lower())
        off += 20
    return found


def _is_system_dll(name: str) -> bool:
    lowered = name.lower()
    return lowered in SYSTEM_DLLS or lowered.startswith("api-ms-") or lowered.startswith("ext-ms-")


def prune_windows_dlls(bin_dir: Path) -> None:
    dlls = {path.name.lower(): path for path in bin_dir.glob("*.dll")}
    if not dlls:
        return
    exes = list(bin_dir.glob("*.exe"))
    ivl_dir = bin_dir.parent / "lib" / "ivl"
    if ivl_dir.is_dir():
        exes.extend(ivl_dir.glob("*.exe"))
        exes.extend(ivl_dir.glob("*.vpi"))
        exes.extend(ivl_dir.glob("*.tgt"))
    lib_dir = bin_dir.parent / "lib"
    if lib_dir.is_dir():
        exes.extend(lib_dir.glob("python*.exe"))
        exes.extend(lib_dir.glob("python3.*/lib-dynload/*.pyd"))
        exes.extend(lib_dir.glob("python3.*/lib-dynload/*.dll"))
    keep: set[str] = set()
    queue = []
    for exe in exes:
        for name in pe_imports(exe):
            if name in dlls:
                queue.append(name)
    if not queue:
        log("PE import parse was empty; keeping every DLL")
        return
    while queue:
        name = queue.pop()
        if name in keep:
            continue
        keep.add(name)
        path = dlls.get(name)
        if path is None:
            continue
        for child in pe_imports(path):
            if child in dlls and child not in keep:
                queue.append(child)
    quarantine = bin_dir.parent / "_dll_quarantine"
    if quarantine.exists():
        shutil.rmtree(quarantine)
    quarantine.mkdir()
    moved = 0
    for name, path in dlls.items():
        if name not in keep:
            shutil.move(str(path), str(quarantine / path.name))
            moved += 1
    log(f"quarantined {moved} unused DLLs, kept {len(keep)}")
    if not _versions_ok(bin_dir.parent):
        log("version check failed after DLL prune; restoring DLLs")
        for path in quarantine.glob("*.dll"):
            shutil.move(str(path), str(bin_dir / path.name))
    shutil.rmtree(quarantine, ignore_errors=True)


def tool_path(root: Path, name: str) -> Path | None:
    if name == "ghdl":
        for candidate in (root / "ghdl" / "bin" / "ghdl.exe", root / "ghdl" / "bin" / "ghdl"):
            if candidate.exists():
                return candidate
    for candidate in (root / "bin" / f"{name}.exe", root / "bin" / name):
        if candidate.exists():
            return candidate
    return None


def _run(cmd: list[str], cwd: Path) -> tuple[int, str]:
    env = os.environ.copy()
    bins = [cwd / "bin"]
    if (cwd / "ghdl" / "bin").is_dir():
        bins.insert(0, cwd / "ghdl" / "bin")
    env["PATH"] = os.pathsep.join(str(path) for path in bins) + os.pathsep + env.get("PATH", "")
    lib = cwd / "lib"
    if lib.is_dir() and any(lib.glob("python3.*")):
        env["PYTHONHOME"] = str(cwd)
        env["PYTHONNOUSERSITE"] = "1"
        env.pop("PYTHONPATH", None)
    try:
        completed = subprocess.run(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=120)
    except OSError as exc:
        return 127, str(exc)
    return completed.returncode, (completed.stdout or "") + (completed.stderr or "")


def _versions_ok(root: Path, *, require_ghdl: bool = True) -> bool:
    checks = [
        ("yosys", ["-V"], {0}),
        ("ghdl", ["--version"], {0}),
        ("nextpnr-ice40", ["--version"], {0}),
        ("icepack", [], {0, 1}),
        ("icetime", ["-h"], {0, 1}),
    ]
    ok = True
    for name, args, codes in checks:
        path = tool_path(root, name)
        if path is None:
            if name == "ghdl" and not require_ghdl:
                log("note: ghdl not bundled on this target (optional)")
                continue
            log(f"MISSING {name}")
            ok = False
            continue
        code, output = _run([str(path), *args], root)
        tail = " ".join(output.split())[:500]
        if code not in codes:
            log(f"FAIL {name} exit {code}: {tail}")
            if path.suffix == ".exe":
                missing = [item for item in pe_imports(path) if not _is_system_dll(item) and not (root / "bin" / item).exists() and not (root / "ghdl" / "bin" / item).exists()]
                if missing:
                    log(f"  missing imports: {', '.join(sorted(missing)[:12])}")
            ok = False
        else:
            log(f"ok {name}: {tail}")
    return ok


def already_ready(dest: Path) -> bool:
    needed = ("yosys", "ghdl", "nextpnr-ice40", "icepack", "icetime")
    return all(tool_path(dest, name) is not None for name in needed)


def bundle(target: str, cache: Path, dest: Path, force: bool) -> None:
    if target not in TARGETS:
        raise SystemExit(f"--target must be one of {', '.join(TARGETS)}")
    if not force and already_ready(dest) and _versions_ok(dest):
        clear_quarantine(dest)
        log(f"toolchain ready at {dest}")
        return
    if force and dest.exists():
        shutil.rmtree(dest)
    asset = oss_asset(target)
    archive = cache / asset["name"]
    download(asset["browser_download_url"], archive, asset.get("size"), asset.get("digest"))
    extract_tgz(archive, dest, target)
    if target == "windows-x64" and tool_path(dest, "ghdl") is None:
        ghdl = ghdl_asset()
        ghdl_zip = cache / ghdl["name"]
        download(ghdl["browser_download_url"], ghdl_zip, ghdl.get("size"), ghdl.get("digest"))
        install_windows_ghdl(ghdl_zip, dest)
    elif tool_path(dest, "ghdl") is None:
        if target == "linux-arm64":
            log("Note: linux-arm64 oss-cad-suite does not include ghdl; continuing with Verilog/SystemVerilog toolchain")
        else:
            raise SystemExit(f"{target} oss-cad-suite archive did not contain ghdl")
    clear_quarantine(dest)
    if not _versions_ok(dest, require_ghdl=(target != "linux-arm64")):
        raise SystemExit("Toolchain binaries did not run")
    if target == "windows-x64":
        prune_windows_dlls(dest / "bin")
        # Python 3.8+ on Windows ignores PATH when loading extension DLLs (e.g. _lzma -> liblzma-5.dll in bin/).
        for sp in (dest / "lib").glob("python3.*/site-packages"):
            (sp / "sitecustomize.py").write_text(
                "import os\nfrom pathlib import Path\n_bin = Path(__file__).resolve().parents[3] / 'bin'\nif _bin.is_dir():\n    os.add_dll_directory(str(_bin))\n",
                encoding="utf-8",
            )
        if not _versions_ok(dest):
            raise SystemExit("Toolchain broke after DLL pruning")
    log(f"toolchain ready at {dest}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bundle a stripped Go Board FPGA toolchain")
    parser.add_argument("--target", required=True, choices=TARGETS)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--cache-dir", type=Path, default=ROOT / "toolchain" / "_cache")
    parser.add_argument("--dest", type=Path, default=None)
    args = parser.parse_args(argv)
    dest = args.dest or (ROOT / "toolchain" / args.target)
    try:
        bundle(args.target, args.cache_dir, dest, args.force)
    except urllib.error.URLError as exc:
        raise SystemExit(f"Download failed: {exc}") from exc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
