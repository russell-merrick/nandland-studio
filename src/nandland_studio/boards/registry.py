"""Declarative FPGA board profiles (pinout, chip limits, package layout, and virtual board mapping)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from nandland_studio.toolchain.paths import resource_root

DEFAULT_BOARD_ID = "goboard"


@dataclass(frozen=True)
class BoardProfile:
    id: str
    name: str
    short_name: str
    brand_mark: str
    family: str
    device: str
    part_number: str
    package: str
    package_type: str
    package_pins: int
    clock_port: str
    clock_pin: int
    clock_mhz: float
    has_pll: bool
    lut4_max: int
    dff_max: int
    bram_max: int
    io_max: int
    pcf_relpath: str
    board_svg: str
    pullup_prefixes: tuple[str, ...] = ()
    uart_info: str = "8N1 · Channel B"
    flash_info: str = "FT2232H Channel A"
    flash_driver: str = "ft2232h"
    openfpgaloader_board: str = ""
    badge: str = ""
    tagline: str = ""
    description: str = ""
    features: tuple[str, ...] = ()
    sim_widgets: dict = field(default_factory=dict)

    @property
    def limits(self) -> dict:
        return {
            "lut4_max": self.lut4_max,
            "dff_max": self.dff_max,
            "bram_max": self.bram_max,
            "io_max": self.io_max,
            "fmax_target_mhz": self.clock_mhz,
        }

    def pcf_path(self) -> Path:
        return resource_root() / self.pcf_relpath

    @property
    def specs(self) -> list[dict[str, str]]:
        pll_text = "Available (SB_PLL40)" if self.has_pll else "None on this package"
        return [
            {"label": "Board", "value": self.name},
            {"label": "FPGA", "value": self.part_number},
            {"label": "Clock", "value": f"{self.clock_mhz:g} MHz · {self.clock_port} pin {self.clock_pin}"},
            {"label": "PLL", "value": pll_text},
            {"label": "Logic", "value": f"{self.lut4_max} LUT4 · {self.bram_max} BRAM"},
            {"label": "UART", "value": self.uart_info},
            {"label": "Flash", "value": self.flash_info},
        ]

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "short_name": self.short_name,
            "brand_mark": self.brand_mark,
            "family": self.family,
            "device": self.device,
            "part_number": self.part_number,
            "package": self.package,
            "package_type": self.package_type,
            "package_pins": self.package_pins,
            "clock_port": self.clock_port,
            "clock_pin": self.clock_pin,
            "clock_mhz": self.clock_mhz,
            "has_pll": self.has_pll,
            "limits": self.limits,
            "board_svg": self.board_svg,
            "flash_driver": self.flash_driver,
            "openfpgaloader_board": self.openfpgaloader_board,
            "badge": self.badge,
            "tagline": self.tagline,
            "description": self.description,
            "features": list(self.features),
            "specs": self.specs,
            "sim_widgets": self.sim_widgets,
        }


BOARDS: dict[str, BoardProfile] = {
    "goboard": BoardProfile(
        id="goboard",
        name="Nandland Go Board",
        short_name="Go Board",
        brand_mark="GB",
        family="ice40",
        device="hx1k",
        part_number="iCE40HX1K-VQ100",
        package="vq100",
        package_type="QFP",
        package_pins=100,
        clock_port="i_Clk",
        clock_pin=15,
        clock_mhz=25.0,
        has_pll=False,
        lut4_max=1280,
        dff_max=1280,
        bram_max=16,
        io_max=72,
        pcf_relpath="Go_Board_Master.pcf",
        board_svg="goboard",
        pullup_prefixes=("i_switch_", "io_pmod_", "i_uart_rx"),
        uart_info="8N1 · FT2232H Channel B",
        flash_info="Built-in FT2232H SPI",
        flash_driver="ft2232h",
        openfpgaloader_board="ice40_generic",
        badge="Beginner Favorite",
        tagline="All-in-one FPGA learning board with built-in I/O & VGA",
        description="Compact Lattice iCE40HX1K board designed for hands-on Verilog & VHDL projects without needing a breadboard.",
        features=(
            "4 LEDs, 4 tactile switches & dual 7-segment displays",
            "512-color VGA port + 12-pin PMOD expansion header",
            "25 MHz onboard clock + Micro-USB flasher & UART",
        ),
        sim_widgets={
            "leds": [
                {"port": "o_LED_1", "active_low": False},
                {"port": "o_LED_2", "active_low": False},
                {"port": "o_LED_3", "active_low": False},
                {"port": "o_LED_4", "active_low": False},
            ],
            "segments": [
                {"port": f"o_Segment{d}_{s}", "active_low": True}
                for d in (1, 2)
                for s in ("A", "B", "C", "D", "E", "F", "G")
            ],
            "switches": [
                {"port": f"i_Switch_{i}", "active_low": False}
                for i in (1, 2, 3, 4)
            ],
        },
    ),
    "icestick": BoardProfile(
        id="icestick",
        name="Lattice iCEstick",
        short_name="iCEstick",
        brand_mark="IS",
        family="ice40",
        device="hx1k",
        part_number="iCE40HX1K-TQ144",
        package="tq144",
        package_type="QFP",
        package_pins=144,
        clock_port="i_Clk",
        clock_pin=21,
        clock_mhz=12.0,
        has_pll=True,
        lut4_max=1280,
        dff_max=1280,
        bram_max=16,
        io_max=95,
        pcf_relpath="boards/iCEstick_Master.pcf",
        board_svg="icestick",
        pullup_prefixes=("io_pmod_", "io_j1_", "io_j3_", "i_uart_rx"),
        uart_info="8N1 · FT2232H Channel B",
        flash_info="Built-in FT2232H SPI",
        flash_driver="ft2232h",
        openfpgaloader_board="ice40_generic",
        badge="USB Stick",
        tagline="USB thumb-drive FPGA stick with hardware PLL & 16 raw GPIOs",
        description="Official Lattice evaluation kit in a plug-in USB-A form factor with hardware PLL support and generous expansion headers.",
        features=(
            "5-LED compass cross (4 red + 1 green) & IrDA transceiver",
            "12 MHz clock with hardware SB_PLL40 support",
            "12-pin PMOD + 16 through-hole 3.3V GPIOs (J1 & J3)",
        ),
        sim_widgets={
            "leds": [
                {"port": f"o_LED_{i}", "active_low": False}
                for i in (1, 2, 3, 4, 5)
            ],
            "segments": [],
            "switches": [],
        },
    ),
    "icebreaker": BoardProfile(
        id="icebreaker",
        name="1BitSquared iCEBreaker",
        short_name="iCEBreaker",
        brand_mark="IB",
        family="ice40",
        device="up5k",
        part_number="iCE40UP5K-SG48",
        package="sg48",
        package_type="QFN",
        package_pins=48,
        clock_port="i_Clk",
        clock_pin=35,
        clock_mhz=12.0,
        has_pll=True,
        lut4_max=5280,
        dff_max=5280,
        bram_max=30,
        io_max=39,
        pcf_relpath="boards/iCEBreaker_Master.pcf",
        board_svg="icebreaker",
        pullup_prefixes=("i_switch_", "io_pmod", "i_uart_rx"),
        uart_info="8N1 · FT2232H Channel B",
        flash_info="Built-in FT2232H SPI",
        flash_driver="ft2232h",
        openfpgaloader_board="ice40_generic",
        badge="5K Logic + DSP",
        tagline="Open-hardware UP5K board with 5,280 LUTs, 128 KB SPRAM & snap-off PMOD",
        description="Popular open-source Lattice UP5K board with big logic capacity for RISC-V soft cores, audio/video projects, and 3 PMOD ports.",
        features=(
            "5,280 LUT4, 30 BRAM, 128 KB SPRAM & 8 DSP MAC blocks",
            "2 onboard LEDs + snap-off 5-LED & 3-button PMOD",
            "USB-C power with built-in FT2232H flasher & UART",
        ),
        sim_widgets={
            "leds": [
                {"port": "o_LED_1", "active_low": True},
                {"port": "o_LED_2", "active_low": True},
                {"port": "o_LED_3", "active_low": False},
                {"port": "o_LED_4", "active_low": False},
                {"port": "o_LED_5", "active_low": False},
                {"port": "o_LED_6", "active_low": False},
                {"port": "o_LED_7", "active_low": False},
            ],
            "segments": [],
            "switches": [
                {"port": "i_Switch_1", "active_low": True},
                {"port": "i_Switch_2", "active_low": False},
                {"port": "i_Switch_3", "active_low": False},
                {"port": "i_Switch_4", "active_low": False},
            ],
        },
    ),
    "upduino3": BoardProfile(
        id="upduino3",
        name="tinyVision UPduino v3.1",
        short_name="UPduino v3.1",
        brand_mark="UP",
        family="ice40",
        device="up5k",
        part_number="iCE40UP5K-SG48",
        package="sg48",
        package_type="QFN",
        package_pins=48,
        clock_port="i_Clk",
        clock_pin=20,
        clock_mhz=12.0,
        has_pll=True,
        lut4_max=5280,
        dff_max=5280,
        bram_max=30,
        io_max=39,
        pcf_relpath="boards/UPduino_v3_Master.pcf",
        board_svg="upduino3",
        pullup_prefixes=("io_gpio_",),
        uart_info="External / GPIO",
        flash_info="openFPGALoader (FT232H)",
        flash_driver="openfpgaloader",
        openfpgaloader_board="upduino3",
        badge="Breadboard Friendly",
        tagline="Ultra-compact breadboard UP5K FPGA board with onboard RGB LED",
        description="Low-cost open-source iCE40UP5K DIP module that plugs straight into a breadboard with 31 GPIOs and a bright RGB LED.",
        features=(
            "5,280 LUT4, 30 BRAM, 128 KB SPRAM & hardware PLL",
            "Onboard RGB LED (high-current open-drain drivers)",
            "31 breadboard-friendly 3.3V GPIO pins + Micro-USB",
        ),
        sim_widgets={
            "leds": [
                {"port": "o_LED_1", "active_low": True},
                {"port": "o_LED_2", "active_low": True},
                {"port": "o_LED_3", "active_low": True},
            ],
            "segments": [],
            "switches": [],
        },
    ),
}


def get_board(board_id: str | None = None) -> BoardProfile:
    key = (board_id or DEFAULT_BOARD_ID).strip().lower()
    if key not in BOARDS:
        raise ValueError(f"Unknown board profile: {board_id!r}. Available: {', '.join(BOARDS)}")
    return BOARDS[key]


def list_boards() -> list[BoardProfile]:
    return list(BOARDS.values())
