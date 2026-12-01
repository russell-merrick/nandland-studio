# Nandland Studio

Beginner-friendly local browser IDE for Lattice iCE40 FPGAs, built around the [Nandland Go Board](https://nandland.com/the-go-board/) alongside Lattice iCEstick, 1BitSquared iCEBreaker, and tinyVision UPduino v3.1. The app binds to `127.0.0.1`, opens in a clean standalone window, and builds Verilog or VHDL-2008 with bundled Yosys, nextpnr-ice40, IceStorm, and GHDL.

Windows FT2232H flashing uses the inbox `ftd2xx.dll` on Channel A, so Zadig is not required while Channel B stays a COM port at 115200 8N1. macOS uses `libftd2xx` when present, otherwise `pyftdi` on interface 1 only. Boards without FT2232H (such as UPduino v3.1) flash through a pluggable `openFPGALoader` backend.

## Windows setup

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python scripts\bundle_toolchain.py --target windows-x64
.\.venv\Scripts\python -m nandland_studio.main
```

Create a Desktop shortcut:

```powershell
.\.venv\Scripts\python scripts\install_shortcut.py
```

The studio listens on `http://127.0.0.1:8420` (or the next free port) and opens a browser. `--no-browser` skips that. Frozen builds store projects under a user-writable folder (`~/Documents/NandlandStudio`, overridable via `NANDLAND_STUDIO_DATA`). CLI equivalents:

```powershell
.\.venv\Scripts\python -m nandland_studio.main build resources\templates\blinky_verilog.v --top top --board goboard
.\.venv\Scripts\python -m nandland_studio.main build resources\templates\blinky_verilog.v --top top --board icebreaker
.\.venv\Scripts\python -m nandland_studio.main simulate resources\templates\blinky_vhdl_tb.vhd --stop-ns 2000
.\.venv\Scripts\python -m nandland_studio.main flash
```

## Multi-FPGA board profiles

Board definitions live in `src/nandland_studio/boards/registry.py` (`BoardProfile`), keeping pinouts, chip limits, clock frequency, PLL capability, package pin count, flasher driver, and virtual simulation widget mappings declarative rather than hardcoded:

- **`goboard`** — Nandland Go Board (`iCE40HX1K-VQ100`, 25 MHz, no PLL, `resources/Go_Board_Master.pcf`)
- **`icestick`** — Lattice iCEstick (`iCE40HX1K-TQ144`, 12 MHz, PLL enabled, `resources/boards/iCEstick_Master.pcf`)
- **`icebreaker`** — 1BitSquared iCEBreaker (`iCE40UP5K-SG48`, 12 MHz, PLL enabled, `resources/boards/iCEBreaker_Master.pcf`)
- **`upduino3`** — tinyVision UPduino v3.1 (`iCE40UP5K-SG48`, 12 MHz, PLL enabled, `openFPGALoader`, `resources/boards/UPduino_v3_Master.pcf`)

To add another FPGA board, add its master `.pcf` under `resources/boards/` and register a `BoardProfile` entry in `src/nandland_studio/boards/registry.py`—the board selector, hardware specs, resource gauges, procedural QFP Package View, Die Floorplan heatmap, and RTL Schematic adapt automatically.

`oss-cad-suite` for Windows does not ship GHDL. The bundler takes Yosys, nextpnr, and IceStorm from that archive and GHDL mcode UCRT64 from the GHDL releases, in its own `toolchain/windows-x64/ghdl` prefix.

## Tests

```powershell
.\.venv\Scripts\python -m pytest
```

Gate 1 runs real Verilog and VHDL-2008 builds on HX1K (`32220`-byte `top.bin`) and UP5K (`104090`-byte `top.bin`).

## Release builds

Pushing `main` or a `v*` tag runs `.github/workflows/build_release.yml` on `windows-latest` and `macos-latest`. A Windows machine cannot link the macOS app. The Mac runner bundles `darwin-arm64`, applies an ad-hoc signature, and uploads:

- `Nandland-Studio-Windows-x64.zip`
- `Nandland-Studio-macOS-AppleSilicon.zip`
- `Nandland-Studio-macOS-arm64.dmg`

The ad-hoc signature is not notarized. On macOS, right-click the app and choose Open the first time.

## Recent improvements

All 10 studio improvements tracked in [docs/FUTURE_WORK.md](docs/FUTURE_WORK.md) are implemented:

1. **Clean `icetime` timing closure.** Emits a 2-arg `icetime.pcf` (no `-nowarn`), fixes `0`-DFF reporting, and renders a full-width PASS/FAIL Timing Closure card with slack, logic levels, and expandable critical path.
2. **Live build/flash progress, flash-only, and cancel.** Streams build-stage and `"flash"` progress events into a pipeline stepper + progress bar, adds **Flash Bitstream** and **Erase SPI Flash**, and supports cancelling running builds/simulations.
3. **Multi-file projects & user-writable storage.** Adds named workspaces, explicit New/Upload/Save/Rename/Delete file controls, dirty indicators, a Top Module selector, dependency-ordered VHDL builds (`ghdl -i`/`-m`), and user-writable storage for frozen builds.
4. **Inline diagnostics, warnings, & structured logs.** Captures errors and warnings (remapping `synthesized_vhdl.v` back to `.vhd`), displays gutter icons + inline CodeMirror widgets, adds a clickable **Problems** tab, and batches color-coded filterable logs.
5. **CodeMirror contrast, editor ergonomics, & resizable panes.** Completes syntax palettes for all 5 themes, adds active-line highlight, bracket matching, Find/Replace (`Ctrl+F`/`Ctrl+H`), global zoom controls, status bar, and draggable pane splitters.
6. **Interactive Board PCB, Package, Die Floorplan, & RTL Schematic views.** Persistently highlights active design pins, flags unmapped ports, renders per-board SVGs + pinch-to-zoom/pan across all 4 hardware views, and turns Yosys pre-techmap `rtl.json` into a clean beginner-readable schematic.
7. **Thread-safe UART & full serial console.** Locks `UartBridge` serial I/O, sends initial `uart_status` on connect, adds Connect/Disconnect, TX/RX coloring, timestamps, selectable line endings, and hex-byte send.
8. **Flasher safety, faster verify, & contention-free board monitor.** Releases `CRESET_B` and tri-states ADBUS in `finally`, batches 4 KB verify reads with faster page WIP polling, pauses D2XX polling while flashing, wires `pyftdi` detection on macOS, and adds pluggable `openFPGALoader` support.
9. **Localhost security, `409` guards, & isolated tests.** Enforces localhost `Host`/`Origin` + per-launch session token checks, returns `409` on busy operations, uses `host_target()` in error hints, and isolates `pytest` via `NANDLAND_STUDIO_DATA`.
10. **Built-in simulation & VCD waveform viewer.** Runs GHDL (and optional Icarus Verilog) testbenches into an interactive Canvas **Waveform** tab with live virtual-board playback, a Signal Manager modal, zoom/pan/cursor/radix controls, plus a 2-FF RX synchronizer in `uart_loopback.v`.

## Licenses

This application is MIT. See `LICENSE`.

Yosys, nextpnr, and IceStorm are ISC and are invoked as bundled programs. GHDL is GPL-2.0-or-later and runs as its own process. CodeMirror 5.65.18 (MIT) is vendored under `src/nandland_studio/web/vendor/`.
