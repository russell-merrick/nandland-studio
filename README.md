# Nandland Studio

Getting your first FPGA project to blink an LED shouldn't take an afternoon of installing gigabyte vendor tools, chasing license files, and fighting USB drivers.

Nandland Studio is a free, open-source browser IDE for learning and building with FPGAs. It runs locally on your computer with the open-source toolchain bundled inside, so you can write Verilog or VHDL, simulate your design, see what your code turns into on the chip, and program your board from one window.

![Nandland Studio showing Verilog code alongside the interactive Go Board view](docs/screenshot.png)

## Getting Started

1. **Download the latest release** from [GitHub Releases](https://github.com/russell-merrick/nandland-studio/releases):
   - **Windows:** Run **`Nandland-Studio-Setup.exe`**. No admin rights and no Zadig driver swap required — plug in your board and go.
   - **macOS (Apple Silicon):** Open **`Nandland-Studio-macOS-arm64.dmg`** and drag **Nandland Studio** into Applications. (Right-click → **Open** the first time since the app isn't notarized yet.)
   - **Linux (x64):**
     - **Debian / Ubuntu / Mint / Pop!_OS:** Download **`Nandland-Studio-Linux-x64.deb`** and run `sudo apt install ./Nandland-Studio-Linux-x64.deb` (or double-click it). Includes the app menu entry and USB udev rules so your board works out of the box.
     - **Other distros / portable:** Download **`Nandland-Studio-Linux-x64.tar.gz`**, extract it, and run `./install.sh` (or launch `./NandlandStudio/NandlandStudio` directly).
2. **Pick a project.** Open **Tutorials…** in the left sidebar to load one of 10 guided Verilog and VHDL projects, or create your own file.
3. **Simulate, Build, and Program.** Click **Simulate** to check your testbench waveforms, **Build** to synthesize and inspect the hardware views, and **Program** to flash your board over USB.

Your projects are saved in `Documents/NandlandStudio` (`~/.local/share/nandland-studio` on Linux), so updating to a newer version won't touch your code.

## Features

- **Verilog and VHDL-2008 editor** with syntax highlighting, multi-file projects, clickable build errors, and editable pin constraints (`.pcf`).
- **One-click Build and Program.** Synthesize your design, check *Fmax* (the fastest clock speed your design can safely run at), and program your FPGA over USB without extra setup.
- **Four hardware views.** Inspect your design on the **Board PCB**, **Chip Package**, **Die Floorplan** (showing where logic lands on the chip and highlighting the slowest path), and **RTL Schematic** (turning your code into readable blocks like adders, muxes, and flip-flops).
- **Simulation with waveforms and a virtual board.** Run a testbench, measure signals in the waveform viewer, and watch the virtual board's LEDs and 7-segment displays respond in real time.
- **Built-in UART console.** Send and receive serial data (ASCII or hex) right inside the IDE.
- **Automatic updates.** Studio checks GitHub Releases quietly in the background and lets you upgrade with one click.

## Supported Boards

| Board | Chip | Clock | LUTs |
|---|---|---|---|
| [Nandland Go Board](https://nandland.com/the-go-board/) | iCE40HX1K-VQ100 | 25 MHz | 1,280 |
| Lattice iCEstick | iCE40HX1K-TQ144 | 12 MHz | 1,280 |
| 1BitSquared iCEBreaker | iCE40UP5K-SG48 | 12 MHz | 5,280 |
| tinyVision UPduino v3.1 | iCE40UP5K-SG48 | 12 MHz | 5,280 |

*Currently supports Lattice iCE40 FPGAs, with more boards and families planned.*

## Guiding Principles

- **Accessible for beginners, powerful for experts.** Simple to start, with real engineering tools when you need them.
- **Teaches as much as it enables.** Shows you what your code actually builds instead of hiding it behind a black box.
- **Open source.** Free and open end to end, powered by Yosys, nextpnr, Project IceStorm, GHDL, and Icarus Verilog.
- **Multi-board.** Designed so adding new FPGA boards is straightforward.

## Learn More

- **[Getting Started with FPGAs](https://nandland.com/book-getting-started-with-fpga/)** — Russell Merrick's beginner book walking through Verilog, VHDL, and hands-on projects.
- **[Nandland FPGA 101](https://nandland.com/fpga-101/)** — Free articles on LUTs, flip-flops, timing, testbenches, block RAM, and UART.
- **[The Nandland Go Board](https://nandland.com/the-go-board/)** — Hardware specs, projects, and where to pick up a board.

## License

MIT — see [LICENSE](LICENSE). Bundled open-source tools keep their respective licenses (ISC for Yosys, nextpnr, and IceStorm; GPL for GHDL and Icarus Verilog).
