"""Optional openFPGALoader backend for boards using FT232H, JTAG, or non-FT2232H programmers."""

from __future__ import annotations

import shutil
import subprocess
import sys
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


def program_with_openfpgaloader(
    bitstream_path: Path,
    *,
    board_arg: str,
    board_name: str,
    progress: Callable[[int, str], None] | None = None,
    on_line: Callable[[str], None] | None = None,
) -> dict:
    """Flash a bitstream using openFPGALoader -b <board_arg> -f <bitstream>."""
    exe = _require_openfpgaloader(board_name)
    if not bitstream_path.is_file():
        raise FlashError(f"Bitstream not found: {bitstream_path}")
    size = bitstream_path.stat().st_size
    if size <= 0:
        raise FlashError("Bitstream is empty.")

    cmd = [str(exe), "-b", board_arg, "-f", str(bitstream_path)]
    if progress:
        progress(10, f"Launching openFPGALoader ({board_arg})")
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
    progress: Callable[[int, str], None] | None = None,
    on_line: Callable[[str], None] | None = None,
) -> dict:
    """Erase external SPI flash via openFPGALoader."""
    exe = _require_openfpgaloader(board_name)
    cmd = [str(exe), "-b", board_arg, "--unprotect-flash", "--bulk-erase"]
    if progress:
        progress(20, f"Erasing via openFPGALoader ({board_arg})")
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
