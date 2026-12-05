"""Windowless desktop launcher: starts or reuses the local studio server and opens a standalone browser app window."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

from nandland_studio.main import choose_port

DEFAULT_PORT = 8420


def _runtime_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        folder = base / "NandlandStudio"
    elif sys.platform == "darwin":
        folder = Path.home() / "Library" / "Application Support" / "NandlandStudio"
    else:
        folder = Path(os.environ.get("XDG_STATE_HOME") or (Path.home() / ".local" / "state")) / "nandland-studio"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _state_file() -> Path:
    return _runtime_dir() / "server.json"


def _log_file() -> Path:
    return _runtime_dir() / "studio.log"


def _is_studio_alive(port: int, timeout: float = 0.45) -> bool:
    url = f"http://127.0.0.1:{port}/api/boards"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            if resp.status != 200:
                return False
            data = json.loads(resp.read().decode("utf-8", "replace"))
            return isinstance(data, dict) and "boards" in data
    except Exception:
        return False


def _find_running_port(preferred: int = DEFAULT_PORT) -> int | None:
    candidates: list[int] = []
    state = _state_file()
    if state.is_file():
        try:
            saved = json.loads(state.read_text(encoding="utf-8"))
            port = int(saved.get("port", 0))
            if 1024 <= port <= 65535:
                candidates.append(port)
        except Exception:
            pass
    if preferred not in candidates:
        candidates.append(preferred)
    for port in candidates:
        if _is_studio_alive(port):
            return port
    return None


def _python_no_window() -> str:
    exe = Path(sys.executable)
    if sys.platform == "win32" and exe.name.lower() == "python.exe":
        pyw = exe.with_name("pythonw.exe")
        if pyw.is_file():
            return str(pyw)
    return str(exe)


def _start_background_server(port: int) -> subprocess.Popen:
    log_path = _log_file()
    log_handle = log_path.open("a", encoding="utf-8")
    cmd = [_python_no_window(), "-m", "nandland_studio.main", "--port", str(port), "--no-browser", "serve"]
    kwargs: dict = {
        "stdout": log_handle,
        "stderr": subprocess.STDOUT,
        "stdin": subprocess.DEVNULL,
        "close_fds": True,
    }
    if sys.platform == "win32":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) | getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
        kwargs["creationflags"] = flags
    else:
        kwargs["start_new_session"] = True
    try:
        proc = subprocess.Popen(cmd, **kwargs)
    finally:
        log_handle.close()
    try:
        _state_file().write_text(json.dumps({"pid": proc.pid, "port": port}), encoding="utf-8")
    except Exception:
        pass
    return proc


def _find_chromium_browser() -> str | None:
    if sys.platform == "win32":
        candidates = [
            Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
            Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
            Path.home() / r"AppData\Local\Google\Chrome\Application\chrome.exe",
            Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
            Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
        ]
        for path in candidates:
            if path.is_file():
                return str(path)
    for name in ("google-chrome", "chrome", "chromium", "chromium-browser", "brave-browser", "msedge", "microsoft-edge"):
        found = shutil.which(name)
        if found:
            return found
    return None


def open_studio_window(url: str, *, app_mode: bool = True) -> None:
    if app_mode:
        browser = _find_chromium_browser()
        if browser:
            from nandland_studio.main import _studio_browser_args

            args = _studio_browser_args(browser, url)
            kwargs: dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
            if sys.platform == "win32":
                kwargs["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
            else:
                kwargs["start_new_session"] = True
            subprocess.Popen(args, **kwargs)
            return
    webbrowser.open(url)


def launch(preferred_port: int = DEFAULT_PORT, *, app_mode: bool = True) -> int:
    port = _find_running_port(preferred_port)
    if port is None:
        port = choose_port(preferred_port)
        _start_background_server(port)
        deadline = time.monotonic() + 12.0
        while time.monotonic() < deadline:
            if _is_studio_alive(port, timeout=0.35):
                break
            time.sleep(0.12)
        else:
            # Server failed to come up; open log file or exit non-zero.
            return 1
    open_studio_window(f"http://127.0.0.1:{port}", app_mode=app_mode)
    return 0


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Launch Nandland Studio as a browser app")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--tab", action="store_true", help="Open in a normal browser tab instead of standalone app window")
    args = parser.parse_args(argv)
    return launch(args.port, app_mode=not args.tab)


if __name__ == "__main__":
    raise SystemExit(main())
