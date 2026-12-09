"""Start the local studio, or build, simulate, and flash from the command line."""

from __future__ import annotations

import argparse
import asyncio
import os
import shutil
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

from nandland_studio import __version__
from nandland_studio.toolchain.paths import build_dir, data_root
from nandland_studio.toolchain.runner import build_project, simulate_project


def choose_port(preferred: int) -> int:
    import socket

    for port in range(preferred, preferred + 30):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise SystemExit(f"No free localhost port from {preferred} to {preferred + 29}")


def _load_cli_files(files: list[str]) -> list[tuple[str, str]] | None:
    payload = []
    for item in files:
        path = Path(item)
        if not path.is_file():
            print(f"File not found: {path}", file=sys.stderr)
            return None
        payload.append((path.name, path.read_text(encoding="utf-8")))
    return payload


def cli_build(files: list[str], top: str | None, board: str | None = None) -> int:
    payload = _load_cli_files(files)
    if payload is None:
        return 2
    result = asyncio.run(build_project(payload, top, build_dir(), on_line=print, board_id=board))
    print(result.message)
    return 0 if result.ok else 1


def cli_simulate(files: list[str], top: str | None, stop_time_ns: int) -> int:
    payload = _load_cli_files(files)
    if payload is None:
        return 2
    result = asyncio.run(simulate_project(payload, top, build_dir(), stop_time_ns=stop_time_ns, on_line=print))
    print(result.message)
    return 0 if result.ok else 1


def cli_flash(bin_path: str | None) -> int:
    from nandland_studio.flasher import open_transport
    from nandland_studio.flasher.spi_flash import FlashProgrammer

    path = Path(bin_path) if bin_path else build_dir() / "top.bin"
    if not path.is_file():
        print(f"Bitstream not found: {path}", file=sys.stderr)
        return 2
    transport = open_transport()
    try:
        info = FlashProgrammer(
            transport,
            progress=lambda percent, note="": print(f"{percent:3d}% {note}"),
        ).program_and_verify(path.read_bytes())
    finally:
        transport.close()
    print(f"Verified {info['bytes']} bytes on {info['jedec_name']} ({info['jedec']}), CDONE high.")
    return 0


def _ensure_stdio() -> None:
    """Windowless PyInstaller builds on Windows set sys.stdout/stderr to None; uvicorn needs streams."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    stream = None
    try:
        log_dir = data_root()
        log_dir.mkdir(parents=True, exist_ok=True)
        stream = open(log_dir / "nandland-studio.log", "a", encoding="utf-8", errors="replace")
    except OSError:
        stream = open(os.devnull, "w", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


def _browser_profile_dir() -> Path:
    """Return an isolated app-only Chromium profile dir so user extensions never interfere."""
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return base / "NandlandStudio" / "browser-profile"
    return data_root() / "browser-profile"


def _should_start_maximized(profile: Path) -> bool:
    """Start maximized on first launch, or whenever the previous window was closed maximized."""
    prefs_path = profile / "Default" / "Preferences"
    if not prefs_path.is_file():
        return True
    try:
        import json

        prefs = json.loads(prefs_path.read_text(encoding="utf-8", errors="replace"))
        browser = prefs.get("browser")
        if isinstance(browser, dict):
            # Chromium stores --app= window placement under app_window_placement (keyed by app/host)
            # or window_placement_<app> rather than browser.window_placement.
            app_wp = browser.get("app_window_placement")
            if isinstance(app_wp, dict):
                for key, val in app_wp.items():
                    if ("127.0.0.1" in key or "localhost" in key) and isinstance(val, dict) and "maximized" in val:
                        return bool(val["maximized"])
                for val in app_wp.values():
                    if isinstance(val, dict) and "maximized" in val:
                        return bool(val["maximized"])
            for key, val in browser.items():
                if key.startswith("window_placement_") and isinstance(val, dict) and "maximized" in val:
                    return bool(val["maximized"])
            wp = browser.get("window_placement")
            if isinstance(wp, dict) and "maximized" in wp:
                return bool(wp["maximized"])
    except Exception:
        pass
    return True


def _studio_browser_args(exe: str, url: str, *, start_max: bool | None = None) -> list[str]:
    profile = _browser_profile_dir()
    if start_max is None:
        start_max = _should_start_maximized(profile)
    profile.mkdir(parents=True, exist_ok=True)
    args = [
        exe,
        f"--user-data-dir={profile}",
        f"--app={url}",
        "--disable-extensions",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    if start_max:
        args.append("--start-maximized")
    return args


def _maximize_browser_window_win32(pid: int, timeout_s: float = 5.0) -> None:
    """Force-maximize a newly launched Windows Chromium --app= window via Win32.

    Edge/Chrome frequently ignore --start-maximized for --app= windows on Windows,
    so once the main browser window appears we send SW_MAXIMIZE directly.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes
        import time

        user32 = ctypes.windll.user32
        SW_MAXIMIZE = 3
        GW_OWNER = 4

        class RECT(ctypes.Structure):
            _fields_ = [
                ("left", ctypes.c_long),
                ("top", ctypes.c_long),
                ("right", ctypes.c_long),
                ("bottom", ctypes.c_long),
            ]

        enum_proc_type = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

        def find_window() -> int | None:
            found: list[int] = []

            def cb(hwnd: int, _lparam: int) -> bool:
                if not user32.IsWindowVisible(hwnd):
                    return True
                if user32.GetWindow(hwnd, GW_OWNER):
                    return True
                proc_id = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(proc_id))
                if proc_id.value != pid:
                    return True
                rect = RECT()
                if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                    if (rect.right - rect.left) > 100 and (rect.bottom - rect.top) > 100:
                        found.append(hwnd)
                        return False
                return True

            user32.EnumWindows(enum_proc_type(cb), 0)
            return found[0] if found else None

        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            hwnd = find_window()
            if hwnd is not None:
                if not user32.IsZoomed(hwnd):
                    user32.ShowWindow(hwnd, SW_MAXIMIZE)
                user32.SetForegroundWindow(hwnd)
                return
            time.sleep(0.1)
    except Exception:
        pass


def _launch_studio_browser(exe: str, url: str, *, detached: bool = False) -> subprocess.Popen:
    profile = _browser_profile_dir()
    start_max = _should_start_maximized(profile)
    args = _studio_browser_args(exe, url, start_max=start_max)
    kwargs: dict = {}
    if detached:
        kwargs["stdin"] = subprocess.DEVNULL
        kwargs["stdout"] = subprocess.DEVNULL
        kwargs["stderr"] = subprocess.DEVNULL
    if sys.platform == "win32":
        if detached:
            kwargs["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
        if start_max:
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = 3  # SW_MAXIMIZE
            kwargs["startupinfo"] = startupinfo
    elif detached or sys.platform.startswith("linux"):
        kwargs["start_new_session"] = True
    proc = subprocess.Popen(args, **kwargs)
    if sys.platform == "win32" and start_max:
        threading.Thread(
            target=_maximize_browser_window_win32,
            args=(proc.pid,),
            daemon=not detached,
        ).start()
    return proc


def _open_studio_window(url: str) -> None:
    """Open Nandland Studio as an isolated app window in Chrome/Edge/Chromium, or fall back to default browser."""
    if sys.platform == "win32":
        candidates = [
            Path(os.environ.get("ProgramFiles(x86)", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(os.environ.get("ProgramFiles", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(os.environ.get("ProgramFiles", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(os.environ.get("ProgramFiles(x86)", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        ]
        for exe in candidates:
            if exe.is_file():
                try:
                    _launch_studio_browser(str(exe), url)
                    return
                except OSError:
                    pass
        for name in ("msedge", "chrome"):
            found = shutil.which(name)
            if found:
                try:
                    _launch_studio_browser(found, url)
                    return
                except OSError:
                    pass
    elif sys.platform.startswith("linux"):
        for name in ("google-chrome", "chromium", "chromium-browser", "chrome", "brave-browser", "microsoft-edge"):
            found = shutil.which(name)
            if found:
                try:
                    _launch_studio_browser(found, url)
                    return
                except OSError:
                    pass
    webbrowser.open(url)


def serve(port: int, open_browser: bool) -> None:
    _ensure_stdio()
    import uvicorn

    from nandland_studio.server import app

    chosen = choose_port(port)
    url = f"http://127.0.0.1:{chosen}"
    if sys.stdout is not None:
        print(f"Nandland Studio {__version__} at {url}", flush=True)
    if open_browser:
        threading.Timer(0.7, lambda: _open_studio_window(url)).start()
    use_colors = bool(sys.stdout is not None and hasattr(sys.stdout, "isatty") and sys.stdout.isatty())
    uvicorn.run(app, host="127.0.0.1", port=chosen, log_level="info", use_colors=use_colors)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nandland-studio", description="Nandland Studio")
    parser.add_argument("--port", type=int, default=8420)
    parser.add_argument("--no-browser", action="store_true")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("serve", help="Start the studio (this is the default)")
    build = sub.add_parser("build", help="Synthesize, place, route, and pack HDL files")
    build.add_argument("files", nargs="+")
    build.add_argument("--top", default=None)
    build.add_argument("--board", default="goboard", help="Target board profile (goboard, icestick, icebreaker, upduino3)")
    sim = sub.add_parser("simulate", help="Simulate HDL testbench files and generate a VCD")
    sim.add_argument("files", nargs="+")
    sim.add_argument("--top", default=None)
    sim.add_argument("--stop-ns", type=int, default=2000)
    flash = sub.add_parser("flash", help="Program build/top.bin onto the connected FPGA board")
    flash.add_argument("bin", nargs="?", default=None)
    args = parser.parse_args(argv)

    if args.command == "build":
        return cli_build(args.files, args.top, args.board)
    if args.command == "simulate":
        return cli_simulate(args.files, args.top, args.stop_ns)
    if args.command == "flash":
        return cli_flash(args.bin)
    serve(args.port, open_browser=not args.no_browser)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
