"""Mock the FTDI byte pipe and check the Go Board SPI flash sequence and safety guarantees."""

import pytest

from nandland_studio.flasher.spi_flash import DIR_MASK, FlashError, FlashProgrammer, clock_setup

HOLD = bytes.fromhex("801093")
RUN = bytes.fromhex("809093")
RELEASE = bytes.fromhex("809000")
WREN = bytes.fromhex("11000006")
WAKE = bytes.fromhex("110000ab")
JEDEC = bytes.fromhex("3103009f000000")
ERASE = bytes.fromhex("110300d8000000")
PAGE0 = bytes.fromhex("11030102000000")


class FakeTransport:
    """Byte pipe that understands the MPSSE opcodes this programmer sends."""

    def __init__(
        self,
        *,
        cdone: bool = True,
        jedec: tuple[int, int, int] = (0xEF, 0x30, 0x11),
        res_id: int = 0xFF,
    ) -> None:
        self.written = bytearray()
        self.gpio = 0x10
        self.direction = DIR_MASK
        self.mosi = bytearray()
        self.miso_q = bytearray()
        self.flash = bytearray(128 * 1024)
        self.awake = False
        self.wel = False
        self.cdone = cdone
        self.jedec = jedec
        self.res_id = res_id
        self.sleeps: list[float] = []

    def write(self, data: bytes) -> None:
        self.written.extend(data)
        index = 0
        while index < len(data):
            op = data[index]
            if op in (0x8A, 0x97, 0x8D, 0x85, 0x87):
                index += 1
                continue
            if op == 0x86:
                index += 3
                continue
            if op == 0x80:
                self.direction = data[index + 2]
                self._gpio(data[index + 1])
                index += 3
                continue
            if op == 0x81:
                level = 0x40 if self.cdone and (self.gpio & 0x80) else 0x00
                self.miso_q.append(level)
                index += 1
                continue
            if op in (0x11, 0x31):
                length = data[index + 1] | (data[index + 2] << 8)
                count = length + 1
                payload = data[index + 3:index + 3 + count]
                if len(payload) != count:
                    raise AssertionError(f"short MPSSE payload at {index}")
                miso = self._clock(payload)
                if op == 0x31:
                    self.miso_q.extend(miso)
                index += 3 + count
                continue
            raise AssertionError(f"unexpected MPSSE opcode {op:#04x}")

    def read(self, count: int) -> bytes:
        if len(self.miso_q) < count:
            raise AssertionError(f"wanted {count} MISO bytes, have {len(self.miso_q)}")
        out = bytes(self.miso_q[:count])
        del self.miso_q[:count]
        return out

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)

    def close(self) -> None:
        return None

    def _gpio(self, value: int) -> None:
        was_low = (self.gpio & 0x10) == 0
        now_low = (value & 0x10) == 0
        self.gpio = value
        if not was_low and now_low:
            self.mosi.clear()
        elif was_low and not now_low:
            self._commit()
            self.mosi.clear()

    def _clock(self, payload: bytes) -> bytes:
        miso = bytearray()
        for byte in payload:
            self.mosi.append(byte)
            miso.append(self._miso(len(self.mosi) - 1))
        return bytes(miso)

    def _miso(self, index: int) -> int:
        op = self.mosi[0]
        if not self.awake and op != 0xAB:
            return 0xFF
        if op == 0x9F and 1 <= index <= 3:
            return self.jedec[index - 1]
        if op == 0xAB and index == 4:
            return self.res_id
        if op == 0x05 and index == 1:
            return 0x02 if self.wel else 0x00
        if op == 0x03 and index >= 4:
            address = (self.mosi[1] << 16) | (self.mosi[2] << 8) | self.mosi[3]
            return self.flash[address + (index - 4)]
        return 0x00

    def _commit(self) -> None:
        if not self.mosi:
            return
        op = self.mosi[0]
        if op == 0xAB:
            self.awake = True
            return
        if op == 0x06:
            self.wel = True
            return
        address = 0
        if len(self.mosi) >= 4:
            address = (self.mosi[1] << 16) | (self.mosi[2] << 8) | self.mosi[3]
        if op == 0xD8:
            if not self.wel:
                raise AssertionError("sector erase without WREN")
            start = address & ~0xFFFF
            self.flash[start:start + 0x10000] = b"\xff" * 0x10000
            self.wel = False
            return
        if op == 0x02:
            if not self.wel:
                raise AssertionError("page program without WREN")
            for offset, value in enumerate(self.mosi[4:]):
                self.flash[address + offset] &= value
            self.wel = False


def test_clock_and_direction_match_the_go_board():
    assert DIR_MASK == 0x93
    assert clock_setup(6).startswith(bytes.fromhex("8a860400"))


def test_program_sequence_wakes_erases_pages_and_verifies():
    blob_source = (bytes.fromhex("a55a1234") * 1500)[:5000]
    transport = FakeTransport()
    progress: list[int] = []
    info = FlashProgrammer(
        transport,
        reset_delay=0,
        done_delay=0,
        progress=lambda percent, _note="": progress.append(percent),
    ).program_and_verify(blob_source)

    blob = bytes(transport.written)
    assert blob.find(HOLD) < blob.find(RUN)
    assert bytes.fromhex("8a860400") in blob
    assert WAKE in blob
    assert JEDEC in blob
    assert blob.find(WREN) < blob.find(ERASE)
    assert blob.find(ERASE) < blob.find(PAGE0)
    assert blob.find(WREN, blob.find(ERASE)) < blob.find(PAGE0)
    assert bytes.fromhex("02000100") in blob
    # 4096-byte verify chunk: length = (4 + 4096) - 1 = 4099 = 0x1003 -> 31 03 10 03
    assert bytes.fromhex("31031003") in blob
    assert blob.endswith(RELEASE)
    assert transport.direction == 0x00
    assert info["verified"] is True
    assert info["jedec"] == "ef3011"
    assert info["cdone"] is True
    assert progress[0] == 0
    assert progress[-1] == 100
    assert bytes(transport.flash[:5000]) == blob_source
    assert transport.flash[5000] == 0xFF


def test_reset_is_released_even_when_jedec_fails():
    transport = FakeTransport(jedec=(0xFF, 0xFF, 0xFF))
    with pytest.raises(FlashError, match="JEDEC"):
        FlashProgrammer(transport, reset_delay=0, done_delay=0).program_and_verify(b"\xa5" * 16)
    assert (transport.gpio & 0x80) != 0
    assert transport.direction == 0x00


def test_erase_flash_clears_sector_and_releases_bus():
    transport = FakeTransport()
    transport.flash[0:16] = b"\x00" * 16
    info = FlashProgrammer(transport, reset_delay=0, done_delay=0).erase_flash(sectors=1)
    assert info["sectors_erased"] == 1
    assert transport.flash[0:16] == b"\xff" * 16
    assert (transport.gpio & 0x80) != 0
    assert transport.direction == 0x00


def test_cdone_stuck_low_is_reported():
    transport = FakeTransport(cdone=False)
    with pytest.raises(FlashError, match="CDONE"):
        FlashProgrammer(transport, reset_delay=0, done_delay=0).program_and_verify(b"\xa5" * 16)
    assert transport.direction == 0x00


def test_empty_bitstream_is_rejected():
    with pytest.raises(FlashError, match="empty"):
        FlashProgrammer(FakeTransport(), reset_delay=0, done_delay=0).program_and_verify(b"")


def test_m25p10_electronic_signature_fallback_programs_and_verifies():
    blob = (bytes.fromhex("5aa51234") * 256)[:1024]
    transport = FakeTransport(jedec=(0xFF, 0xFF, 0xFF), res_id=0x10)
    info = FlashProgrammer(transport, reset_delay=0, done_delay=0).program_and_verify(blob)
    assert info["jedec"] == "10"
    assert info["jedec_name"] == "M25P10"
    assert info["verified"] is True
    assert info["cdone"] is True
    assert bytes(transport.flash[:1024]) == blob
