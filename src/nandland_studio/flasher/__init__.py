"""FT2232H Channel A MPSSE programmers."""

from __future__ import annotations

import sys

from nandland_studio.flasher.openfpgaloader import (
    erase_with_openfpgaloader,
    find_dfu_util,
    find_openfpgaloader,
    program_with_dfu_util,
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


# USB VID:PIDs for non-FT2232H FPGA programmers / DFU bootloaders.
USB_FPGA_VID_PIDS: dict[tuple[int, int], str] = {
    (0x1209, 0x5AF0): "OrangeCrab (DFU)",
    (0x1D50, 0x602B): "iCELink (CMSIS-DAP)",
}


def detect_usb_fpga() -> tuple[bool, str]:
    """Detect supported non-FT2232H USB FPGA devices without opening USB handles when possible."""
    if sys.platform == "win32":
        try:
            import ctypes

            cfg = ctypes.windll.cfgmgr32
            flags = 0x100 | 0x1  # CM_GETIDLIST_FILTER_PRESENT | CM_GETIDLIST_FILTER_ENUMERATOR
            size = ctypes.c_ulong(0)
            if cfg.CM_Get_Device_ID_List_SizeW(ctypes.byref(size), "USB", flags) == 0 and size.value > 0:
                buf = ctypes.create_unicode_buffer(size.value)
                if cfg.CM_Get_Device_ID_ListW("USB", buf, size.value, flags) == 0:
                    upper_blob = buf[: size.value].upper()
                    for (vid, pid), label in USB_FPGA_VID_PIDS.items():
                        if f"VID_{vid:04X}&PID_{pid:04X}" in upper_blob:
                            return True, label
            return False, ""
        except Exception:
            return False, ""

    if sys.platform.startswith("linux"):
        try:
            from pathlib import Path

            usb_root = Path("/sys/bus/usb/devices")
            if usb_root.is_dir():
                for dev in usb_root.iterdir():
                    vfile = dev / "idVendor"
                    pfile = dev / "idProduct"
                    if not (vfile.is_file() and pfile.is_file()):
                        continue
                    try:
                        vid = int(vfile.read_text(encoding="ascii").strip(), 16)
                        pid = int(pfile.read_text(encoding="ascii").strip(), 16)
                    except ValueError:
                        continue
                    if (vid, pid) in USB_FPGA_VID_PIDS:
                        return True, USB_FPGA_VID_PIDS[(vid, pid)]
            return False, ""
        except Exception:
            return False, ""

    try:
        import usb.core

        for (vid, pid), label in USB_FPGA_VID_PIDS.items():
            if usb.core.find(idVendor=vid, idProduct=pid) is not None:
                return True, label
    except Exception:
        pass
    return False, ""


__all__ = [
    "FlashError",
    "detect_channel_a",
    "detect_usb_fpga",
    "erase_with_openfpgaloader",
    "find_dfu_util",
    "find_openfpgaloader",
    "open_transport",
    "program_with_dfu_util",
    "program_with_openfpgaloader",
]
