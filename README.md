# Nandland Studio

Getting your first FPGA project to blink an LED shouldn't take an afternoon of installing gigabyte vendor IDEs, chasing license files, and fighting USB drivers.

Nandland Studio is a free, open-source browser IDE for Lattice iCE40 FPGAs. It runs locally on your machine, bundles the open toolchain (Yosys, nextpnr, Project IceStorm, and GHDL), and lets you write Verilog or VHDL-2008, simulate it, see what your code turns into on the chip, and program your board from one window.

## Guiding Principles

In no particular order:

- **Accessible for beginners, powerful for experts.** Simple to start, with deep tools when you need them.
- **Teaches as much as it enables.** Helps you understand the hardware, not just click buttons.
- **Open source.** Free and open end to end, built on open FPGA tools.
- **Supports as many FPGA boards as possible.** Easy to add boards so you can use whatever hardware you have.

## What's inside

Most FPGA tools treat synthesis and place-and-route like a black box. Nandland Studio shows you what your code actually builds:

- **One-click build and flash.** Synthesize Verilog or VHDL-2008, check static timing (*Fmax*, the fastest clock your design can safely run at), and program SPI flash straight from the browser.
- **Four hardware views.** Switch between an interactive **Board PCB** view, **Chip Package** pinout, **Die Floorplan** (showing where logic cells land and highlighting the slowest timing path), and an **RTL Schematic** that turns your code into readable blocks like adders, muxes, and flip-flops.
- **Simulation tied to the board.** Run a testbench, inspect waveforms, and play the simulation back on a virtual board so you can watch LEDs and 7-segment displays respond in real time.
- **Built-in UART console.** Talk to your FPGA over USB serial (ASCII or hex) without opening a separate terminal app.
- **No Zadig driver swaps on Windows.** FT2232H boards flash through Windows's built-in `ftd2xx.dll` on Channel A, so Channel B stays a normal COM port for UART. On macOS it uses `libftd2xx` if installed, falling back to `pyftdi`.

## Supported boards

| Board | Chip | Clock | LUTs | PLL | Flasher |
|---|---|---|---|---|---|
| [Nandland Go Board](https://nandland.com/the-go-board/) (`goboard`) | iCE40HX1K-VQ100 | 25 MHz | 1,280 | No | Built-in FT2232H |
| Lattice iCEstick (`icestick`) | iCE40HX1K-TQ144 | 12 MHz | 1,280 | Yes | Built-in FT2232H |
| 1BitSquared iCEBreaker (`icebreaker`) | iCE40UP5K-SG48 | 12 MHz | 5,280 | Yes | Built-in FT2232H |
| tinyVision UPduino v3.1 (`upduino3`) | iCE40UP5K-SG48 | 12 MHz | 5,280 | Yes | `openFPGALoader` |

Each board is defined in one place (`src/nandland_studio/boards/registry.py`) alongside its pin constraints file (`.pcf`) under `resources/`. Add a `.pcf` and a `BoardProfile` entry, and the board picker, resource gauges, package pinout, floorplan, and schematic adapt automatically.

> **Note on the Go Board clock:** The VQ100 package has no *Phase-Locked Loop* (PLL, a circuit that multiplies or divides clock frequencies). Designs on the Go Board clock from `i_Clk` (pin 15, 25 MHz), and the studio catches `SB_PLL40` blocks early so you get a clear message instead of a cryptic router error.

## Install

Download the latest release from [GitHub Releases](https://github.com/russell-merrick/nandland-studio/releases):

- **Windows:** Run **`Nandland-Studio-Setup.exe`**. It installs per-user (no Admin prompt), sets up Start Menu and Desktop shortcuts, and includes Python and the entire FPGA toolchain.
- **macOS (Apple Silicon):** Open **`Nandland-Studio-macOS-arm64.dmg`** and drag **Nandland Studio** to Applications (right-click → **Open** the first time since it's ad-hoc signed).

Your projects are saved in `~/Documents/NandlandStudio` (override with `NANDLAND_STUDIO_DATA`), so upgrading won't touch your code.

## Running from source (Windows)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python scripts\bundle_toolchain.py --target windows-x64
.\.venv\Scripts\python -m nandland_studio.main
```

Want a Desktop icon that opens Nandland Studio as its own app window?

```powershell
.\.venv\Scripts\python scripts\install_shortcut.py
```

The server binds to `http://127.0.0.1:8420` (or the next free port) and opens automatically. Pass `--no-browser` if you want to open it yourself. Packaged desktop builds save your projects under `~/Documents/NandlandStudio` (override with `NANDLAND_STUDIO_DATA`).

If you prefer the command line, the same build, simulation, and flash steps work there too:

```powershell
.\.venv\Scripts\python -m nandland_studio.main build resources\templates\blinky_verilog.v --top top --board goboard
.\.venv\Scripts\python -m nandland_studio.main build resources\templates\blinky_verilog.v --top top --board icebreaker
.\.venv\Scripts\python -m nandland_studio.main simulate resources\templates\blinky_vhdl_tb.vhd --stop-ns 2000
.\.venv\Scripts\python -m nandland_studio.main flash
```

## What this isn't yet

Being upfront about current limits saves everyone time:

- **iCE40 FPGAs only for now.** ECP5, Gowin, and Xilinx/AMD boards aren't wired up yet, though the `openFPGALoader` backend is already in place to make adding them easier.
- **UPduino v3.1 flashing needs `openFPGALoader`.** Because UPduino uses a single-channel FT232H instead of an FT2232H, install `openFPGALoader` (or OSS CAD Suite) on your `PATH` to program it. Everything else (simulation, synthesis, schematic, floorplan) works out of the box.
- **macOS builds are ad-hoc signed.** The first time you open the macOS release app, right-click it and choose **Open**.

## Running the tests

```powershell
.\.venv\Scripts\python -m pytest
```

The test suite runs real Verilog and VHDL-2008 builds against the bundled toolchain, checking HX1K bitstreams (`32,220` bytes), UP5K bitstreams (`104,090` bytes), timing reports, floorplans, RTL schematics, and VCD simulation. All tests run in isolated temp folders so your local projects stay untouched.

## Release builds

Pushing to `main` or tagging `v*` triggers `.github/workflows/build_release.yml` on Windows and macOS runners. Because `oss-cad-suite` for Windows doesn't ship GHDL, `scripts/bundle_toolchain.py` pulls Yosys, nextpnr, and IceStorm from `oss-cad-suite` and pairs them with GHDL in `toolchain/windows-x64/ghdl`. Releases publish:

- `Nandland-Studio-Setup.exe` (Windows installer)
- `Nandland-Studio-Windows-x64.zip` (portable Windows build)
- `Nandland-Studio-macOS-AppleSilicon.zip`
- `Nandland-Studio-macOS-arm64.dmg`

## Learn more

- **[Getting Started with FPGAs](https://nandland.com/book-getting-started-with-fpga/)** — Russell Merrick's beginner book walking through Verilog, VHDL, and the Go Board projects.
- **[Nandland FPGA 101](https://nandland.com/fpga-101/)** — Free articles on LUTs, flip-flops, timing, testbenches, block RAM, and UART.
- **[The Nandland Go Board](https://nandland.com/the-go-board/)** — Hardware specs, projects, and where to buy a board.

## Licenses

Nandland Studio is MIT-licensed. See [LICENSE](LICENSE).

Yosys, nextpnr, and Project IceStorm are ISC-licensed and run as bundled executables. GHDL is GPL-2.0-or-later and runs as its own process. CodeMirror 5.65.18 (MIT) is vendored under `src/nandland_studio/web/vendor/`.
