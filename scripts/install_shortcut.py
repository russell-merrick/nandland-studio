"""Create a Windows Desktop shortcut for Nandland Studio with its custom FPGA icon."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def desktop_dir() -> Path:
    if sys.platform == "win32":
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "[Environment]::GetFolderPath('Desktop')"],
            capture_output=True,
            text=True,
            check=False,
        )
        out = (completed.stdout or "").strip()
        if out:
            return Path(out)
    return Path.home() / "Desktop"


def install_windows_shortcut(*, tab_mode: bool = False, name: str = "Nandland Studio") -> Path:
    pyw = ROOT / ".venv" / "Scripts" / "pythonw.exe"
    if not pyw.is_file():
        pyw = Path(sys.executable)
        candidate = pyw.with_name("pythonw.exe")
        if candidate.is_file():
            pyw = candidate

    launcher = ROOT / "scripts" / "launch_studio.pyw"
    icon = ROOT / "resources" / "icons" / "nandland_studio.ico"
    lnk = desktop_dir() / f"{name}.lnk"
    args = f'"{launcher}"' + (" --tab" if tab_mode else "")

    def _ps(val: str) -> str:
        return val.replace("'", "''")

    script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$sc = $ws.CreateShortcut('{_ps(str(lnk))}'); "
        f"$sc.TargetPath = '{_ps(str(pyw))}'; "
        f"$sc.Arguments = '{_ps(args)}'; "
        f"$sc.WorkingDirectory = '{_ps(str(ROOT))}'; "
        f"$sc.IconLocation = '{_ps(str(icon))},0'; "
        "$sc.Description = 'Launch Nandland Studio (FPGA Browser IDE)'; "
        "$sc.Save()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)
    return lnk


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create a Desktop shortcut for Nandland Studio")
    parser.add_argument("--tab", action="store_true", help="Open in a regular browser tab instead of standalone app window")
    parser.add_argument("--name", default="Nandland Studio", help="Shortcut display name")
    args = parser.parse_args(argv)
    if sys.platform != "win32":
        raise SystemExit("Desktop .lnk shortcut creation is currently supported on Windows.")
    lnk = install_windows_shortcut(tab_mode=args.tab, name=args.name)
    print(f"Created shortcut: {lnk}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
