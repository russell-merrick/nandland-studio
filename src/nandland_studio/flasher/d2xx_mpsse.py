"""Windows (and optional macOS) MPSSE session on the FTDI WHQL driver.

Channel A is opened by its serial number or " A" description. Channel B is never opened,
so it stays a normal COM port and Zadig is not required.
"""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from ctypes import byref, c_long, c_ulong, c_void_p

from nandland_studio.flasher.spi_flash import FlashError

FT_OPEN_BY_SERIAL_NUMBER = 1
FT_OPEN_BY_DESCRIPTION = 2
FT_PURGE_ALL = 0x0003
FT_BITMODE_RESET = 0x00
FT_BITMODE_MPSSE = 0x02
FT_DEVICE_2232H = 6
FT2232H_ID = 0x04036010

_D2XX_LOCK = threading.RLock()
_CACHED_LIB = None


class D2xxUnavailable(FlashError):
    """ftd2xx is not installed. On Windows that means the official CDM driver is missing."""


class _DeviceNode(ctypes.Structure):
    _fields_ = [
        ("Flags", c_ulong),
        ("Type", c_ulong),
        ("ID", c_ulong),
        ("LocId", c_ulong),
        ("SerialNumber", ctypes.c_char * 16),
        ("Description", ctypes.c_char * 64),
        ("ftHandle", c_void_p),
    ]


def load_d2xx():
    global _CACHED_LIB
    with _D2XX_LOCK:
        if _CACHED_LIB is not None:
            return _CACHED_LIB
        if sys.platform == "win32":
            try:
                lib = ctypes.WinDLL("ftd2xx.dll")
            except OSError as exc:
                raise D2xxUnavailable(
                    "ftd2xx.dll was not found. Install the official FTDI CDM driver. "
                    "Do not replace it with Zadig — Channel B has to stay a COM port."
                ) from exc
            _bind(lib)
            _CACHED_LIB = lib
            return lib
        names = ["libftd2xx.dylib", "/usr/local/lib/libftd2xx.dylib", "/opt/homebrew/lib/libftd2xx.dylib"]
        if sys.platform.startswith("linux"):
            names = ["libftd2xx.so", "libftd2xx.so.1"]
        for name in names:
            try:
                lib = ctypes.CDLL(name)
            except OSError:
                continue
            _bind(lib)
            _CACHED_LIB = lib
            return lib
        raise D2xxUnavailable("libftd2xx was not found. On macOS the pyftdi backend is used instead.")


def _bind(lib) -> None:
    ulong_p = ctypes.POINTER(c_ulong)
    lib.FT_CreateDeviceInfoList.argtypes = [ulong_p]
    lib.FT_CreateDeviceInfoList.restype = c_ulong
    lib.FT_GetDeviceInfoList.argtypes = [ctypes.POINTER(_DeviceNode), ulong_p]
    lib.FT_GetDeviceInfoList.restype = c_ulong
    lib.FT_OpenEx.argtypes = [ctypes.c_char_p, c_ulong, ctypes.POINTER(c_void_p)]
    lib.FT_OpenEx.restype = c_ulong
    lib.FT_Close.argtypes = [c_void_p]
    lib.FT_Close.restype = c_ulong
    lib.FT_SetBitMode.argtypes = [c_void_p, ctypes.c_ubyte, ctypes.c_ubyte]
    lib.FT_SetBitMode.restype = c_ulong
    lib.FT_SetLatencyTimer.argtypes = [c_void_p, ctypes.c_ubyte]
    lib.FT_SetLatencyTimer.restype = c_ulong
    lib.FT_SetTimeouts.argtypes = [c_void_p, c_ulong, c_ulong]
    lib.FT_SetTimeouts.restype = c_ulong
    lib.FT_SetUSBParameters.argtypes = [c_void_p, c_ulong, c_ulong]
    lib.FT_SetUSBParameters.restype = c_ulong
    lib.FT_Purge.argtypes = [c_void_p, c_ulong]
    lib.FT_Purge.restype = c_ulong
    lib.FT_SetFlowControl.argtypes = [c_void_p, ctypes.c_ushort, ctypes.c_ubyte, ctypes.c_ubyte]
    lib.FT_SetFlowControl.restype = c_ulong
    lib.FT_Write.argtypes = [c_void_p, ctypes.c_void_p, c_ulong, ulong_p]
    lib.FT_Write.restype = c_ulong
    lib.FT_Read.argtypes = [c_void_p, ctypes.c_void_p, c_ulong, ulong_p]
    lib.FT_Read.restype = c_ulong
    lib.FT_GetQueueStatus.argtypes = [c_void_p, ulong_p]
    lib.FT_GetQueueStatus.restype = c_ulong
    if hasattr(lib, "FT_GetComPortNumber"):
        lib.FT_GetComPortNumber.argtypes = [c_void_p, ctypes.POINTER(c_long)]
        lib.FT_GetComPortNumber.restype = c_ulong


def _text(raw: bytes) -> str:
    return raw.split(b"\0", 1)[0].decode("ascii", "replace").strip()


def _is_channel_a(node: _DeviceNode) -> bool:
    serial = _text(node.SerialNumber)
    desc = _text(node.Description)
    if node.ID not in (0, FT2232H_ID) and (node.ID & 0xFFFF) not in (0, 0x6010):
        return False
    if node.Type not in (0, FT_DEVICE_2232H):
        return False
    if serial.endswith("B") or desc.endswith(" B"):
        return False
    if serial.endswith("A") or desc.endswith(" A"):
        return True
    return desc.endswith("A") and not desc.endswith("B")


def _is_channel_b(node: _DeviceNode) -> bool:
    serial = _text(node.SerialNumber)
    desc = _text(node.Description)
    if node.ID not in (0, FT2232H_ID) and (node.ID & 0xFFFF) not in (0, 0x6010):
        return False
    if node.Type not in (0, FT_DEVICE_2232H):
        return False
    if serial.endswith("A") or desc.endswith(" A"):
        return False
    return serial.endswith("B") or desc.endswith(" B") or desc.endswith("B")


def find_channel_b_com_port() -> str | None:
    """Return the Windows COM port (e.g. 'COM3') for FT2232H Channel B via ftd2xx."""
    with _D2XX_LOCK:
        try:
            lib = load_d2xx()
        except D2xxUnavailable:
            return None
        if not hasattr(lib, "FT_GetComPortNumber"):
            return None
        count = c_ulong()
        if lib.FT_CreateDeviceInfoList(byref(count)) != 0 or count.value == 0:
            return None
        nodes = (_DeviceNode * count.value)()
        if lib.FT_GetDeviceInfoList(nodes, byref(count)) != 0:
            return None
        chosen = next((node for node in nodes if _is_channel_b(node)), None)
        if chosen is None:
            return None
        handle = c_void_p()
        serial = _text(chosen.SerialNumber).encode("ascii", "ignore")
        desc = _text(chosen.Description).encode("ascii", "ignore")
        status = lib.FT_OpenEx(serial, FT_OPEN_BY_SERIAL_NUMBER, byref(handle)) if serial else 1
        if status != 0:
            status = lib.FT_OpenEx(desc, FT_OPEN_BY_DESCRIPTION, byref(handle))
        if status != 0 or not handle.value:
            return None
        try:
            com_num = c_long(-1)
            if lib.FT_GetComPortNumber(handle, byref(com_num)) == 0 and com_num.value > 0:
                return f"COM{com_num.value}"
            return None
        finally:
            lib.FT_Close(handle)


def describe_channel_a() -> str | None:
    with _D2XX_LOCK:
        try:
            lib = load_d2xx()
        except D2xxUnavailable:
            return None
        count = c_ulong()
        if lib.FT_CreateDeviceInfoList(byref(count)) != 0 or count.value == 0:
            return None
        nodes = (_DeviceNode * count.value)()
        if lib.FT_GetDeviceInfoList(nodes, byref(count)) != 0:
            return None
        for node in nodes:
            if _is_channel_a(node):
                return _text(node.Description) or _text(node.SerialNumber)
        return None


class D2xxTransport:
    def __init__(self, lib, handle) -> None:
        self.lib = lib
        self.handle = handle

    @classmethod
    def open(cls) -> "D2xxTransport":
        with _D2XX_LOCK:
            lib = load_d2xx()
            count = c_ulong()
            status = lib.FT_CreateDeviceInfoList(byref(count))
            if status != 0:
                raise FlashError(f"FT_CreateDeviceInfoList failed ({status})")
            if count.value == 0:
                raise FlashError("No FTDI device is connected.")
            nodes = (_DeviceNode * count.value)()
            status = lib.FT_GetDeviceInfoList(nodes, byref(count))
            if status != 0:
                raise FlashError(f"FT_GetDeviceInfoList failed ({status})")
            chosen = next((node for node in nodes if _is_channel_a(node)), None)
            if chosen is None:
                raise FlashError("FT2232H Channel A was not found. Plug in the Go Board and leave the FTDI driver installed.")
            handle = c_void_p()
            serial = _text(chosen.SerialNumber).encode("ascii", "ignore")
            desc = _text(chosen.Description).encode("ascii", "ignore")
            status = lib.FT_OpenEx(serial, FT_OPEN_BY_SERIAL_NUMBER, byref(handle)) if serial else 1
            if status != 0:
                status = lib.FT_OpenEx(desc, FT_OPEN_BY_DESCRIPTION, byref(handle))
            if status != 0 or not handle.value:
                raise FlashError(f"FT_OpenEx failed for Channel A ({status}). Close any program using that port.")
            transport = cls(lib, handle)
            try:
                transport._enter_mpsse()
            except Exception:
                transport.close()
                raise
            return transport

    def _check(self, status: int, what: str) -> None:
        if status != 0:
            raise FlashError(f"{what} failed ({status})")

    def _enter_mpsse(self) -> None:
        lib = self.lib
        handle = self.handle
        self._check(lib.FT_SetUSBParameters(handle, 65536, 65536), "FT_SetUSBParameters")
        self._check(lib.FT_SetTimeouts(handle, 1000, 1000), "FT_SetTimeouts")
        self._check(lib.FT_SetLatencyTimer(handle, 1), "FT_SetLatencyTimer")
        self._check(lib.FT_SetFlowControl(handle, 0, 0, 0), "FT_SetFlowControl")
        self._check(lib.FT_Purge(handle, FT_PURGE_ALL), "FT_Purge")
        # Reset, then MPSSE. The mask is applied by the 0x80 GPIO commands that follow.
        self._check(lib.FT_SetBitMode(handle, 0x00, FT_BITMODE_RESET), "FT_SetBitMode reset")
        time.sleep(0.05)
        self._check(lib.FT_SetBitMode(handle, 0x00, FT_BITMODE_MPSSE), "FT_SetBitMode MPSSE")
        time.sleep(0.05)
        self._check(lib.FT_Purge(handle, FT_PURGE_ALL), "FT_Purge")
        self._sync()

    def _sync(self) -> None:
        self.lib.FT_Purge(self.handle, FT_PURGE_ALL)
        for _ in range(4):
            self.write(bytes((0xAA,)))
            try:
                resp = self.read(2)
            except FlashError:
                continue
            if resp == bytes((0xFA, 0xAA)):
                return
        raise FlashError("Channel A did not enter MPSSE mode (bad-command sync failed).")

    def write(self, data: bytes) -> None:
        written = c_ulong()
        buffer = ctypes.create_string_buffer(data)
        status = self.lib.FT_Write(self.handle, buffer, len(data), byref(written))
        self._check(status, "FT_Write")
        if written.value != len(data):
            raise FlashError(f"FT_Write short: {written.value}/{len(data)}")

    def read(self, n: int) -> bytes:
        out = bytearray()
        deadline = time.monotonic() + 2.0
        while len(out) < n:
            if time.monotonic() > deadline:
                raise FlashError(f"Timed out reading MPSSE response ({len(out)}/{n})")
            waiting = c_ulong()
            self._check(self.lib.FT_GetQueueStatus(self.handle, byref(waiting)), "FT_GetQueueStatus")
            take = min(waiting.value, n - len(out))
            if take == 0:
                time.sleep(0.001)
                continue
            buffer = ctypes.create_string_buffer(take)
            got = c_ulong()
            self._check(self.lib.FT_Read(self.handle, buffer, take, byref(got)), "FT_Read")
            out += buffer.raw[: got.value]
        return bytes(out)

    def sleep(self, seconds: float) -> None:
        if seconds > 0:
            time.sleep(seconds)

    def close(self) -> None:
        if self.handle:
            self.lib.FT_Close(self.handle)
            self.handle = None


def open_d2xx() -> D2xxTransport:
    return D2xxTransport.open()
