"""Optional openFPGALoader backend for boards using FT232H, JTAG, or non-FT2232H programmers."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable

from nandland_studio.flasher.spi_flash import FlashError
from nandland_studio.toolchain.paths import find_optional_tool, tool_env


def find_openfpgaloader() -> Path | None:
    """Locate bundled or system-installed openFPGALoader binary."""
    found = find_optional_tool("openFPGALoader")
    if found is not None:
        return found
    sys_path = shutil.which("openFPGALoader") or shutil.which("openfpgaloader")
    return Path(sys_path) if sys_path else None


def _require_openfpgaloader(board_name: str) -> Path:
    exe = find_openfpgaloader()
    if exe is None:
        raise FlashError(
            f"Flashing {board_name} needs openFPGALoader, which isn't on your PATH yet. "
            "You can still simulate, synthesize, and inspect the schematic and floorplan — install openFPGALoader (or OSS CAD Suite) when you're ready to program the board."
        )
    return exe


def _base_openfpgaloader_args(board_arg: str, extra_args: tuple[str, ...] | list[str] = (), *, for_erase: bool = False) -> list[str]:
    if extra_args:
        if not for_erase:
            return list(extra_args)
        filtered: list[str] = []
        skip_next = False
        for arg in extra_args:
            if skip_next:
                skip_next = False
                continue
            if arg == "--file-type":
                skip_next = True
                continue
            if arg == "--verify":
                continue
            filtered.append(arg)
        return filtered
    return ["-b", board_arg]


_PROGRESS_PATTERNS: tuple[tuple[re.Pattern[str], int, float, str], ...] = (
    (re.compile(r"\bErasing:.*?(\d+(?:\.\d+)?)%", re.IGNORECASE), 10, 0.20, "Erasing flash"),
    (re.compile(r"\bWriting:.*?(\d+(?:\.\d+)?)%", re.IGNORECASE), 30, 0.45, "Writing flash"),
    (re.compile(r"\bReading:.*?(\d+(?:\.\d+)?)%", re.IGNORECASE), 75, 0.23, "Verifying flash"),
    (re.compile(r"\bDownload\b.*?(\d+(?:\.\d+)?)%", re.IGNORECASE), 15, 0.80, "Downloading"),
)


def _parse_flash_progress(line: str) -> tuple[int, str] | None:
    """Map an openFPGALoader / dfu-util status line to (percent, note)."""
    for pattern, base, scale, label in _PROGRESS_PATTERNS:
        m = pattern.search(line)
        if m:
            sub = max(0.0, min(100.0, float(m.group(1))))
            pct = max(base, min(98, base + int(round(sub * scale))))
            return pct, f"{label} ({int(round(sub))}%)"
    low = line.lower()
    if "sram erase: done" in low or "enable configuration: done" in low:
        return 12, "Connecting to flash"
    if "verifying write" in low:
        return 75, "Verifying flash"
    if "refresh: done" in low:
        return 98, "Rebooting FPGA"
    return None


def _run_streaming_flash(
    cmd: list[str],
    *,
    timeout: float = 120.0,
    progress: Callable[[int, str], None] | None = None,
    on_line: Callable[[str], None] | None = None,
) -> tuple[int, list[str]]:
    """Run a flasher subprocess, streaming stdout/stderr lines and progress updates live."""
    popen_kwargs: dict = {
        "env": tool_env(),
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "bufsize": 0,
    }
    if sys.platform == "win32":
        popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

    proc = subprocess.Popen(cmd, **popen_kwargs)
    assert proc.stdout is not None
    lines: list[str] = []
    buf = ""
    last_pct = -1
    deadline = time.monotonic() + timeout

    def handle_line(raw: str) -> None:
        nonlocal last_pct
        text = raw.strip()
        if not text:
            return
        lines.append(text)
        if on_line:
            on_line(text)
        if progress:
            parsed = _parse_flash_progress(text)
            if parsed is not None:
                pct, note = parsed
                if pct > last_pct:
                    last_pct = pct
                    progress(pct, note)

    fd = proc.stdout.fileno()
    try:
        while True:
            if time.monotonic() > deadline:
                proc.kill()
                proc.wait(timeout=5)
                raise FlashError("Flash command timed out after 120s.")
            chunk = os.read(fd, 512)
            if not chunk:
                break
            buf += chunk.decode("utf-8", errors="replace")
            while True:
                idx_r = buf.find("\r")
                idx_n = buf.find("\n")
                if idx_r == -1 and idx_n == -1:
                    break
                if idx_r != -1 and (idx_n == -1 or idx_r < idx_n):
                    split_at = idx_r
                else:
                    split_at = idx_n
                handle_line(buf[:split_at])
                buf = buf[split_at + 1 :]
        if buf:
            handle_line(buf)
        rc = proc.wait(timeout=10)
    finally:
        try:
            proc.stdout.close()
        except Exception:
            pass
    return rc, lines


def program_with_openfpgaloader(
    bitstream_path: Path,
    *,
    board_arg: str,
    board_name: str,
    extra_args: tuple[str, ...] | list[str] = (),
    progress: Callable[[int, str], None] | None = None,
    on_line: Callable[[str], None] | None = None,
) -> dict:
    """Flash a bitstream using openFPGALoader."""
    exe = _require_openfpgaloader(board_name)
    if not bitstream_path.is_file():
        raise FlashError(f"Bitstream not found: {bitstream_path}")
    size = bitstream_path.stat().st_size
    if size <= 0:
        raise FlashError("Bitstream is empty.")

    target_label = board_arg or board_name
    cmd = [
        str(exe),
        "--force-terminal-mode",
        *_base_openfpgaloader_args(board_arg, extra_args),
        "-f",
        str(bitstream_path),
    ]
    if progress:
        progress(5, f"Launching openFPGALoader ({target_label})")
    if on_line:
        on_line("$ " + " ".join(cmd))

    rc, lines = _run_streaming_flash(cmd, timeout=120.0, progress=progress, on_line=on_line)
    if rc != 0:
        summary = next((ln for ln in reversed(lines) if ln), f"exit code {rc}")
        raise FlashError(f"openFPGALoader failed ({board_arg}): {summary}")

    if progress:
        progress(100, "Verified")
    return {
        "bytes": size,
        "jedec_name": f"openFPGALoader ({board_arg})",
        "driver": "openfpgaloader",
    }


def erase_with_openfpgaloader(
    *,
    board_arg: str,
    board_name: str,
    extra_args: tuple[str, ...] | list[str] = (),
    progress: Callable[[int, str], None] | None = None,
    on_line: Callable[[str], None] | None = None,
) -> dict:
    """Erase external SPI flash via openFPGALoader."""
    exe = _require_openfpgaloader(board_name)
    target_label = board_arg or board_name
    cmd = [str(exe), *_base_openfpgaloader_args(board_arg, extra_args, for_erase=True), "--unprotect-flash", "--bulk-erase"]
    if progress:
        progress(20, f"Erasing via openFPGALoader ({target_label})")
    if on_line:
        on_line("$ " + " ".join(cmd))
    run_kwargs: dict = {
        "env": tool_env(),
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "timeout": 120,
    }
    if sys.platform == "win32":
        run_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    proc = subprocess.run(cmd, **run_kwargs)
    output = (proc.stdout or "") + (proc.stderr or "")
    if on_line:
        for line in output.splitlines():
            on_line(line)
    if proc.returncode != 0:
        summary = next((ln.strip() for ln in reversed(output.splitlines()) if ln.strip()), f"exit code {proc.returncode}")
        raise FlashError(f"openFPGALoader erase failed ({board_arg}): {summary}")
    if progress:
        progress(100, "Erased")
    return {
        "sectors_erased": 1,
        "jedec_name": f"openFPGALoader ({board_arg})",
        "driver": "openfpgaloader",
    }


def find_dfu_util() -> Path | None:
    """Locate bundled or system-installed dfu-util binary."""
    found = find_optional_tool("dfu-util")
    if found is not None:
        return found
    sys_path = shutil.which("dfu-util")
    return Path(sys_path) if sys_path else None


def program_with_dfu_util(
    bitstream_path: Path,
    *,
    vid_pid: str,
    board_name: str,
    alt_setting: int = 0,
    progress: Callable[[int, str], None] | None = None,
    on_line: Callable[[str], None] | None = None,
) -> dict:
    """Flash a bitstream over USB DFU using dfu-util -d <vid:pid> -a <alt> -D <bitstream>."""
    exe = find_dfu_util()
    if exe is None:
        raise FlashError(
            f"Flashing {board_name} requires dfu-util, which wasn't found. "
            "Install dfu-util (or OSS CAD Suite) and make sure the board is in DFU bootloader mode."
        )
    if not bitstream_path.is_file():
        raise FlashError(f"Bitstream not found: {bitstream_path}")
    size = bitstream_path.stat().st_size
    if size <= 0:
        raise FlashError("Bitstream is empty.")

    cmd = [str(exe), "-d", vid_pid, "-a", str(alt_setting), "-D", str(bitstream_path)]
    if progress:
        progress(15, f"Flashing via dfu-util ({vid_pid})")
    if on_line:
        on_line("$ " + " ".join(cmd))

    rc, lines = _run_streaming_flash(cmd, timeout=120.0, progress=progress, on_line=on_line)
    output = "\n".join(lines)
    # dfu-util exits 0 on success (sometimes 74 after reset/detach on some bootloaders if download completed 100%)
    if rc != 0 and "File downloaded successfully" not in output:
        summary = next((ln for ln in reversed(lines) if ln), f"exit code {rc}")
        raise FlashError(f"dfu-util failed ({board_name}): {summary}")

    if progress:
        progress(100, "Verified")
    return {
        "bytes": size,
        "jedec_name": f"USB DFU ({vid_pid})",
        "driver": "dfu",
    }
