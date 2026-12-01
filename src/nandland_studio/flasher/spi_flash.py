"""JEDEC SPI flash protocol for the Go Board configuration flash.

ADBUS wiring matches the Go Board FT2232H Channel A wiring:
SCK=AD0, MOSI=AD1, MISO=AD2, CS_B=AD4, CDONE=AD6 (input), CRESET_B=AD7.
Direction mask 0x93. SPI mode 0 at 6 MHz.
"""

from __future__ import annotations

import time
from typing import Callable, Protocol

# AD0 SCK, AD1 MOSI, AD4 CS, AD7 CRESET are outputs. MISO and CDONE stay inputs.
DIR_MASK = 0x93
DIR_RELEASE = 0x00
PIN_CS = 0x10
PIN_CDONE = 0x40
PIN_CRESET = 0x80
HOLD_RESET = 0x10  # CS high, CRESET low
RUN_FPGA = 0x90  # CS high, CRESET high
PAGE_SIZE = 256
VERIFY_CHUNK = 4096
SECTOR_SIZE = 64 * 1024
PAGE_POLL_S = 0.002
ERASE_POLL_S = 0.015

JEDEC_NAMES = {
    bytes.fromhex("ef3011"): "W25X10CL",
    bytes.fromhex("ef3012"): "W25X20CL",
    bytes.fromhex("ef4011"): "W25Q10",
    bytes.fromhex("202011"): "M25P10",
    bytes.fromhex("202012"): "M25P20",
    bytes.fromhex("c22011"): "MX25L1006",
}

Progress = Callable[[int, str], None]


class FlashError(Exception):
    """The SPI programming sequence did not finish."""


class ByteTransport(Protocol):
    def write(self, data: bytes) -> None: ...

    def read(self, n: int) -> bytes: ...

    def sleep(self, seconds: float) -> None: ...

    def close(self) -> None: ...


def clock_setup(mhz: float = 6.0) -> bytes:
    """MPSSE clock for `mhz` using the 60 MHz base (divide-by-5 disabled).

    TCK = 60 / ((1 + divisor) * 2) MHz. 6 MHz needs divisor 4.
    """
    if mhz <= 0:
        raise FlashError(f"SPI clock must be positive, got {mhz}")
    divisor = int(round(60.0 / (mhz * 2) - 1))
    divisor = max(0, min(divisor, 0xFFFF))
    return bytes((
        0x8A,  # disable /5 so the master clock is 60 MHz
        0x86, divisor & 0xFF, (divisor >> 8) & 0xFF,
        0x97,  # disable adaptive clocking
        0x8D,  # disable 3-phase clocking
        0x85,  # disable loopback
    ))


def set_bits(value: int, direction: int = DIR_MASK) -> bytes:
    return bytes((0x80, value & 0xFF, direction & 0xFF))


def read_bits() -> bytes:
    # 0x87 flushes the MPSSE response so a one-byte GPIO read is not held for the latency timer.
    return bytes((0x81, 0x87))


def clock_out(data: bytes) -> bytes:
    if not data:
        return b""
    length = len(data) - 1
    # 0x11: MSB first, write on the falling edge, SPI mode 0.
    return bytes((0x11, length & 0xFF, (length >> 8) & 0xFF)) + data


def clock_both(data: bytes) -> bytes:
    if not data:
        return b""
    length = len(data) - 1
    # 0x31: write on the falling edge, sample on the rising edge. 0x87 sends the read data now.
    return bytes((0x31, length & 0xFF, (length >> 8) & 0xFF)) + data + bytes((0x87,))


class FlashProgrammer:
    def __init__(
        self,
        transport: ByteTransport,
        *,
        reset_delay: float = 0.2,
        done_delay: float = 0.1,
        progress: Progress | None = None,
    ) -> None:
        self.transport = transport
        self.reset_delay = reset_delay
        self.done_delay = done_delay
        self._progress = progress or (lambda _percent, _note="": None)
        self.gpio = HOLD_RESET

    def _wake_and_read_jedec(self) -> bytes:
        self._write_only(bytes((0xAB,)))
        self.transport.sleep(0.001 if self.reset_delay else 0.0)
        jedec_raw = self._xfer(bytes((0x9F, 0x00, 0x00, 0x00)))
        jedec = bytes(jedec_raw[1:4])
        if len(jedec) != 3 or jedec in (b"\xff\xff\xff", b"\x00\x00\x00"):
            raise FlashError(
                "SPI flash did not answer a JEDEC ID. CRESET was held low, then 0xAB and 0x9F were sent."
            )
        return jedec

    def _safe_release_bus(self, *, release_reset: bool) -> None:
        """Ensure CRESET_B is released and SPI lines return to high-Z so the FPGA can boot cleanly."""
        try:
            if release_reset:
                self._drive(RUN_FPGA)
            self.transport.write(set_bits(RUN_FPGA, DIR_RELEASE))
        except Exception:
            pass

    def program_and_verify(self, bitstream: bytes) -> dict:
        if not bitstream:
            raise FlashError("Bitstream is empty")
        reset_held = False
        try:
            self._report(0, "Reset FPGA")
            self.transport.write(clock_setup(6.0))
            self._drive(HOLD_RESET)
            reset_held = True
            self.transport.sleep(self.reset_delay)

            jedec = self._wake_and_read_jedec()
            self._report(2, f"JEDEC {jedec.hex()} {JEDEC_NAMES.get(jedec, 'unknown')}")

            size = len(bitstream)
            sectors = list(range(0, size, SECTOR_SIZE)) or [0]
            for index, addr in enumerate(sectors):
                self._wren()
                self._write_only(bytes((0xD8, (addr >> 16) & 0xFF, (addr >> 8) & 0xFF, addr & 0xFF)))
                self._wait_ready(ERASE_POLL_S)
                self._report(2 + int(8 * (index + 1) / len(sectors)), "Erasing")

            pages = (size + PAGE_SIZE - 1) // PAGE_SIZE
            for page in range(pages):
                start = page * PAGE_SIZE
                chunk = bitstream[start:start + PAGE_SIZE]
                self._wren()
                self._write_only(bytes((
                    0x02,
                    (start >> 16) & 0xFF,
                    (start >> 8) & 0xFF,
                    start & 0xFF,
                )) + chunk)
                self._wait_ready(PAGE_POLL_S)
                self._report(10 + int(75 * (page + 1) / pages), "Programming")

            offset = 0
            while offset < size:
                count = min(VERIFY_CHUNK, size - offset)
                payload = bytes((
                    0x03,
                    (offset >> 16) & 0xFF,
                    (offset >> 8) & 0xFF,
                    offset & 0xFF,
                )) + bytes(count)
                got = self._xfer(payload)[4:4 + count]
                expected = bitstream[offset:offset + count]
                if got != expected:
                    bad = next((i for i, (a, b) in enumerate(zip(got, expected)) if a != b), 0)
                    raise FlashError(f"Verify mismatch at byte {offset + bad}")
                offset += count
                self._report(85 + int(14 * offset / size), "Verifying")

            self._drive(RUN_FPGA)
            reset_held = False
            self.transport.sleep(self.done_delay)
            self.transport.write(read_bits())
            level = self.transport.read(1)[0]
            if (level & PIN_CDONE) == 0:
                raise FlashError(
                    "CRESET was released (ADBUS 0x10 -> 0x90) but CDONE (AD6) stayed low. "
                    "The FPGA did not configure from SPI flash."
                )
            self._report(100, "Done")
            return {
                "jedec": jedec.hex(),
                "jedec_name": JEDEC_NAMES.get(jedec, "unknown"),
                "bytes": size,
                "verified": True,
                "cdone": True,
            }
        finally:
            self._safe_release_bus(release_reset=reset_held)

    def erase_flash(self, sectors: int = 1) -> dict:
        """Erase the first N 64 KB sectors of SPI flash and release reset."""
        count = max(1, min(int(sectors), 4))
        reset_held = False
        try:
            self._report(0, "Reset FPGA")
            self.transport.write(clock_setup(6.0))
            self._drive(HOLD_RESET)
            reset_held = True
            self.transport.sleep(self.reset_delay)

            jedec = self._wake_and_read_jedec()
            self._report(10, f"JEDEC {jedec.hex()} {JEDEC_NAMES.get(jedec, 'unknown')}")
            for idx in range(count):
                addr = idx * SECTOR_SIZE
                self._wren()
                self._write_only(bytes((0xD8, (addr >> 16) & 0xFF, (addr >> 8) & 0xFF, addr & 0xFF)))
                self._wait_ready(ERASE_POLL_S)
                self._report(10 + int(85 * (idx + 1) / count), f"Erasing sector {idx + 1}/{count}")
            self._drive(RUN_FPGA)
            reset_held = False
            self._report(100, "Flash erased")
            return {
                "jedec": jedec.hex(),
                "jedec_name": JEDEC_NAMES.get(jedec, "unknown"),
                "sectors_erased": count,
            }
        finally:
            self._safe_release_bus(release_reset=reset_held)

    def _report(self, percent: int, note: str) -> None:
        self._progress(percent, note)

    def _drive(self, value: int) -> None:
        self.gpio = value & 0xFF
        self.transport.write(set_bits(self.gpio))

    def _select(self, selected: bool) -> None:
        if selected:
            self._drive(self.gpio & ~PIN_CS)
        else:
            self._drive(self.gpio | PIN_CS)

    def _write_only(self, payload: bytes) -> None:
        self._select(True)
        self.transport.write(clock_out(payload))
        self._select(False)

    def _xfer(self, payload: bytes) -> bytes:
        self._select(True)
        self.transport.write(clock_both(payload))
        data = self.transport.read(len(payload))
        self._select(False)
        return data

    def _wren(self) -> None:
        self._write_only(bytes((0x06,)))

    def _wait_ready(self, poll_interval: float = PAGE_POLL_S) -> None:
        deadline = time.monotonic() + 15.0
        while True:
            status = self._xfer(bytes((0x05, 0x00)))
            if len(status) < 2:
                raise FlashError("Status read was short")
            if (status[1] & 0x01) == 0:
                return
            if time.monotonic() > deadline:
                raise FlashError("Timed out waiting for the SPI flash WIP bit to clear")
            self.transport.sleep(poll_interval if self.reset_delay else 0.0)
