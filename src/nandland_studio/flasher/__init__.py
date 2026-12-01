"""FT2232H Channel A MPSSE programmers."""

from __future__ import annotations

import sys

from nandland_studio.flasher.openfpgaloader import (
    erase_with_openfpgaloader,
    find_openfpgaloader,
    program_with_openfpgaloader,
)
from nandland_studio.flasher.spi_flash import FlashError


def open_transport():
    """Windows uses the inbox ftd2xx.dll. macOS prefers libftd2xx, then pyftdi on interface 1 only."""
    from nandland_studio.flasher.d2xx_mpsse import D2xxUnavailable, open_d2xx

    try:
        return open_d2xx()
    except D2xxUnavailable:
        if sys.platform == "win32":
            raise
    from nandland_studio.flasher.pyftdi_mpsse import open_pyftdi

    return open_pyftdi()


def detect_channel_a() -> tuple[bool, str]:
    """Detect whether FT2232H Channel A is available without opening a session."""
    from nandland_studio.flasher.d2xx_mpsse import describe_channel_a

    try:
        description = describe_channel_a()
    except Exception:
        description = None
    if description:
        return True, description
    if sys.platform != "win32":
        from nandland_studio.flasher.pyftdi_mpsse import pyftdi_channel_a_present

        try:
            if pyftdi_channel_a_present():
                return True, "FT2232H Channel A (pyftdi)"
        except Exception:
            pass
    return False, ""


__all__ = [
    "FlashError",
    "detect_channel_a",
    "erase_with_openfpgaloader",
    "find_openfpgaloader",
    "open_transport",
    "program_with_openfpgaloader",
]
