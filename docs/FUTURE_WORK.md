# Future Work & Planned Improvements

> **Status: All 10 items below have been implemented and verified by automated tests.** (Note: `scripts/bundle_toolchain.py` now includes `iverilog`/`vvp` for Verilog simulation; run `python scripts/bundle_toolchain.py --target <host> --force` to add them to an existing local toolchain directory—GHDL VHDL simulation works out of the box.)

---

## 1. [x] Fix Silent `icetime` Crash & Upgrade Timing Closure Display
**Scope:** Under the Hood + Visual

### Current state
- `src/goboard_studio/toolchain/pcf_filter.py` emits `set_io -nowarn <port> <pin>` for unused pins in `active_constraints.pcf`. `nextpnr-ice40` supports `-nowarn`, but `icetime` does not and aborts on every build with `Assertion failed: args.size() == 2, file icetime.cc, line 242`.
- `src/goboard_studio/toolchain/runner.py` ignores non-zero `icetime` exit codes, and `src/goboard_studio/toolchain/parser.py` falls back to `nextpnr` Fmax, masking the failure (`timing.rpt` is never generated).
- `parser.py` checks `if dff:` before setting `dff_used`, so purely combinational designs with `0` flip-flops display `—/1280` instead of `0/1280`.
- `styles.css` renders 5 resource cards in a 2-column grid, leaving **Fmax MHz** half-width alone on row 3.

### Planned changes
- Emit a separate `icetime.pcf` containing only active `set_io <port> <pin>` bindings (without `-nowarn`) and pass it to `icetime`.
- Treat unexpected `icetime` failures as real warnings/errors rather than silently swallowing them.
- Fix `dff_used` parsing so `0` flip-flops reports `0`, not `None`.
- Parse `timing.rpt` (path delay, Fmax, slack against 25 MHz / 40 ns period, logic levels, and critical-path endpoints).
- Turn the **Fmax MHz** card into a full-width Timing Closure card (`grid-column: 1 / -1`) with a PASS/FAIL badge, slack in ns, logic-level count, and an expandable critical-path breakdown.

### Verification
- Real Verilog and VHDL-2008 builds exit `icetime` with code `0` and write `timing.rpt`.
- Unit tests verify `0` flip-flops returns `dff_used == 0` and critical-path fields parse cleanly.

---

## 2. [x] Live Build/Flash Progress, "Flash Only", and Build Cancellation
**Scope:** Visual + Under the Hood

### Current state
- `src/goboard_studio/server.py` broadcasts `{"type": "flash", "percent": ..., "note": ...}` over `/ws/stream`, but `src/goboard_studio/web/app.js` ignores `"flash"` messages.
- During synthesis, P&R, and flashing, buttons only disable with `cursor: wait` and no stage/progress feedback.
- Users cannot flash an already-built `top.bin` without re-running the full build, and cannot cancel a running build.

### Planned changes
- Emit structured build-stage events (`ghdl`, `yosys`, `nextpnr`, `icetime`, `icepack`, `flash`) from `runner.py` / `server.py`.
- Render a compact pipeline stepper and animated progress bar wired to build-stage and `"flash"` WebSocket messages.
- Add a **Flash Bitstream** button (enabled when a valid `top.bin` exists) alongside **Synthesize & Check Timing** and **Build & Flash**; leave room for volatile CRAM programming.
- Add a **Cancel** endpoint/button that cleanly terminates the active toolchain subprocess in `runner.py`.

### Verification
- Mock flash progress updates advance the progress bar from 0% to 100% with stage labels.
- Cancelling an active build terminates the child process promptly and releases `build_lock`.

---

## 3. [x] Multi-File Project Workflow & User-Writable Frozen Storage
**Scope:** Visual + Under the Hood

### Current state
- The Project sidebar (`index.html`) has no visible **New**, **Upload/Add**, **Save**, **Rename**, or **Delete** buttons (add/delete are hidden in a right-click menu; creating a blank HDL file is impossible) and no dirty indicator (`●`) or `beforeunload` warning.
- **Use template** (`app.js`) adds the template file alongside existing files, so choosing a Verilog template while a `.vhd` file is open causes the next build to fail with *"Build Verilog or VHDL, not both in the same run."*
- `app.js` never sends `top` to `POST /api/build`, causing multi-module designs to fail in `detect_top()`.
- Multi-file VHDL runs `ghdl -a` in arbitrary file order (`runner.py`), failing when entities/packages depend on files listed later.
- `_clean()` (`runner.py`) only deletes 8 fixed filenames, leaving stale `.v`/`.vhd` copies behind in `build/`.
- `data_root()` (`paths.py`) writes `projects/default` beside `sys.executable` when frozen, which breaks signed macOS `.app` bundles and read-only Windows `Program Files` installs.

### Planned changes
- Add explicit Project sidebar actions (**+ New file**, **Upload**, **Rename**, **Delete**), dirty-file markers (`●`), and an unsaved-changes `beforeunload` prompt.
- Add a **Top Module** selector populated from detected modules/entities and sent with `/api/build` (plus smarter root-module inference in `detect_top()`).
- Prompt or isolate when loading a template (replace workspace / create new project) so mixed-language collisions cannot happen accidentally.
- Support named projects stored in a user-writable directory (e.g., OS documents/app-data folder, configurable via CLI/env) rather than beside the frozen binary.
- Use GHDL import/dependency resolution (`ghdl -i` + `--synth` / `--elab-order`) for multi-file VHDL, and clean stale copied sources in `build/` before each build.

### Verification
- Multi-file Verilog and out-of-order multi-file VHDL projects build cleanly with an explicit top module.
- Frozen path resolution targets a writable user directory on Windows and macOS.

---

## 4. [x] Inline Diagnostics, Warnings Support, & Structured Console
**Scope:** Visual + Under the Hood

### Current state
- `parser.py` drops all `warning` diagnostics (`if level != "error": continue`), hiding Yosys implicit wires, undriven nets, inferred latches, and width mismatches inside 35+ KB of raw log output.
- `showErrors()` (`app.js`) only tints the line background without displaying the diagnostic text, and ignores errors in non-active files.
- `appendLog()` (`app.js`) uses `view.textContent += ...` on every line and never clears between builds, causing O(N²) DOM thrashing and unreadable log walls.

### Planned changes
- Parse and return both `errors` and `warnings` (including Yosys `Warning:` and GHDL/nextpnr diagnostics).
- Add CodeMirror gutter markers and inline line widgets (`addLineWidget`) showing diagnostic text under the offending line.
- Add a clickable **Problems** tab/strip listing errors and warnings with counts; clicking an item switches to the target file and jumps to `line:column`.
- Upgrade `#log` to auto-clear at the start of each build (with optional keep-history toggle), batch DOM appends via `DocumentFragment` / `requestAnimationFrame`, colorize commands/errors/warnings/status lines, and provide **Copy**, **Clear**, and **Filter** buttons.

### Verification
- Yosys warnings (e.g., implicit wire declaration) appear in the Problems list and highlight inline in the editor.
- Clicking a diagnostic in a secondary file opens that file and focuses the line.

---

## 5. [x] CodeMirror Theme Contrast, Editor Ergonomics, & Resizable Panes
**Scope:** Visual & UX

### Current state
- In `styles.css`, the **Light** theme overrides only 7 CodeMirror token classes, leaving `.cm-operator` (`#89ddff`), `.cm-builtin` (`#ffcb6b`), `.cm-type`/`.cm-qualifier` (`#decb6b`), and `.CodeMirror-matchingbracket` (`#fff !important`) from `material-darker.min.css` nearly invisible against `#f7f8fb`.
- In **Dark** theme, CodeMirror's `#212121` warm gray clashes with the `#101318`/`#181c24` slate palette and `#545454` comments have low contrast.
- All layout tracks (`main`, `.left`, `.right`) are fixed with no user-resizable splitters.

### Planned changes
- Define complete, high-contrast CodeMirror token palettes for every theme (`dark`, `light`, `neon`, `rainbow`, `pink2`) and harmonize dark editor chrome with the app surface colors.
- Enable bracket matching, active-line highlighting, search/replace (`Ctrl+F` / `Ctrl+H`), font-size preference in Settings, and a slim editor status bar (`Ln`, `Col`, language, top module).
- Add draggable splitters between the file list, editor, right pane, and console, persisted in `localStorage`.

### Verification
- All Verilog/VHDL token types and matching brackets are legible in Light and Dark themes.
- Resizing panes refreshes CodeMirror cleanly without clipping or overflow.

---

## 6. [x] Two-Way Interactive Go Board SVG & Live Port Validation
**Scope:** Visual + Under the Hood

### Current state
- Hovering pin pills highlights the Go Board SVG (`index.html` / `app.js`), but hovering or clicking components on the SVG itself does nothing.
- Pins used by the current design are not persistently indicated on the SVG diagram.
- `.board-fig` hardcodes a `#16121f` background even in Light theme, and the VGA ring overlays (`index.html` lines 111–119) are misaligned with the DE-15 pin circles.
- Typos in top-level port names (e.g., `o_Led_1` or unmapped ports) aren't flagged until `nextpnr-ice40` runs, and `-pullup yes` cannot be configured from the UI.

### Planned changes
- Persistently highlight active design pins on the SVG (distinct from hover highlight), wire two-way SVG hover/click (hover for tooltip + pill sync; click to copy or insert port name into editor), and align the VGA connector overlays.
- Theme the board figure frame cleanly for Light and Dark modes.
- Display unrecognized/unmapped top-level design ports in the pinout panel before synthesis, and allow toggling iCE40 `-pullup yes` for applicable pins (e.g., PMOD/switches) written into `active_constraints.pcf`.

### Verification
- Hovering any peripheral on the SVG highlights its matching pin pill and shows its port name and VQ100 pin number.
- Declaring an unmapped port displays an immediate warning in the pinout view.

---

## 7. [x] UART Thread Safety & Full-Featured Serial Console
**Scope:** Under the Hood + Visual

### Current state
- `UartBridge` (`src/goboard_studio/serial_bridge/uart_ws.py`) accesses `self.serial` concurrently from worker threads (`_read_some`, `_write`) and the event loop (`set_baud` → `close()`) with no lock.
- `write_text()` calls `self._write()` without error handling, so a write timeout or USB disconnect terminates the client WebSocket in `server.py`.
- New `/ws/stream` connections receive `hello` (baud rate) without current `uart_status` (`open`, `port`), leaving the UART panel showing `"Channel B idle"` if the board was already connected.
- `.tx` / `.rx` CSS rules in `styles.css` are dead code because `app.js` flattens all traffic into one plain-text buffer and always appends `"\n"` when sending.

### Planned changes
- Synchronize `UartBridge` serial operations with a lock and catch serial write/disconnect exceptions gracefully without dropping the WebSocket.
- Send current `uart_status` immediately on WebSocket connect alongside `hello`.
- Preserve TX vs RX chunks in the UI so `.tx` and `.rx` styling works, and add line-ending selection (`None`, `LF`, `CR`, `CRLF`), hex-byte transmit mode, optional timestamps, autoscroll lock, and manual Connect/Disconnect.

### Verification
- Unit tests cover concurrent `set_baud` / `write_text` / disconnect handling and verify `uart_status` is sent on initial WebSocket connect.

---

## 8. [x] Flasher Reset Safety, Faster Verify/Poll, & Contention-Free Board Detection
**Scope:** Under the Hood

### Current state
- `FlashProgrammer.program_and_verify()` (`src/goboard_studio/flasher/spi_flash.py`) does not release `CRESET_B` in a `finally:` block on failure, leaving the FPGA held in reset with FT2232H driving SPI lines.
- Verification reads only 256 bytes per USB transaction (126 round-trips for a 32 KB bitstream), and `_wait_ready()` sleeps a fixed 20 ms per poll even though page programming completes in ~1–2 ms.
- `GET /api/board` (`server.py`) polls `FT_CreateDeviceInfoList` every 2s even during active flashing (risking D2XX contention), re-binds ctypes prototypes on every call (`d2xx_mpsse.py`), and never calls `pyftdi_channel_a_present()` (`pyftdi_mpsse.py`, currently dead code) on macOS.

### Planned changes
- Wrap flash programming in `try/finally` so `CRESET_B` is always released and SPI pins are returned to a safe high-Z/idle state on exit or error.
- Read multi-KB chunks (e.g., 4–16 KB) during SPI verification and use adaptive WIP polling (1–2 ms for page writes, 15–20 ms for sector erases).
- Cache D2XX ctypes bindings once, wire `pyftdi_channel_a_present()` into board detection on macOS/Linux, and replace 2s browser HTTP polling with a single server-side presence monitor pushed over WebSocket and paused while `build_lock` is held for flashing.

### Verification
- Mock transport tests verify `CRESET_B` is released even when JEDEC or verify raises `FlashError`, and verify multi-KB read chunks match the full bitstream.

---

## 9. [x] Localhost Security Hardening, Concurrency Guards, & Isolated Tests
**Scope:** Under the Hood

### Current state
- `server.py` binds to `127.0.0.1` but does not validate `Host` or `Origin` headers (or a session token) on `/ws/stream` or `POST /api/*`, allowing cross-site WebSocket hijacking or CSRF from other browser tabs.
- `api_build()` writes uploaded source files to disk *before* acquiring `build_lock`, queues concurrent calls instead of rejecting with `409 Conflict`, and `stream()` does not catch malformed non-JSON WebSocket frames.
- `tests/test_api_build.py` writes test files (`pll.v`, `blinky_verilog.v`, `blinky_vhdl.vhd`) directly into the live `projects/default/` directory instead of an isolated temp directory.
- `runner.py` hardcodes `--target windows-x64` in its missing-tools message even on macOS/Linux.

### Planned changes
- Enforce strict `Host` and `Origin` checks (`127.0.0.1` / `localhost`) plus an ephemeral per-launch token for mutating HTTP endpoints and WebSocket upgrades.
- Move file writes inside `build_lock`, return `409 Conflict` when a build/flash is already running, and handle invalid WebSocket frames safely.
- Use `host_target()` in missing-toolchain hints (`runner.py`).
- Isolate `project_dir()` and `build_dir()` to pytest `tmp_path` fixtures in `tests/test_api_build.py` and `tests/test_project_files.py`.

### Verification
- Tests verify cross-origin WebSocket/API requests are rejected, overlapping build/flash calls return `409`, and running `pytest` leaves `projects/default/` untouched.

---

## 10. [x] Built-In HDL Simulation & In-Browser VCD Waveform Viewer
**Scope:** Visual + Under the Hood

### Current state
- `ghdl` is already bundled for VHDL (and `oss-cad-suite` also ships `iverilog`/`vvp` for Verilog), yet testing logic currently requires full synthesis, place-and-route, and physical Go Board hardware.
- Bonus template hygiene: `resources/templates/uart_loopback.v` samples asynchronous `i_UART_RX` directly on `posedge i_Clk` without a 2-flip-flop synchronizer.

### Planned changes
- Add a **Simulate** endpoint and UI button that runs a testbench with `ghdl -r --vcd=sim.vcd` (and optionally bundles `iverilog`/`vvp` from `oss-cad-suite` for Verilog testbenches), with a cycle/time limit to prevent runaway simulations.
- Add a lightweight Canvas/SVG **Waveform** tab in the console pane that parses VCD output and supports signal selection, zoom/pan, cursor measurement, and hex/binary/decimal radix display.
- Include starter testbench templates (25 MHz `i_Clk`, switch pulses, UART frames) and add a 2-FF input synchronizer on `i_UART_RX` in `resources/templates/uart_loopback.v`.

### Verification
- Running simulation on a starter VHDL/Verilog testbench produces a valid VCD and renders waveforms in the browser without requiring connected hardware.
