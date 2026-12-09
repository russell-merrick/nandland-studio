"""Turn Yosys, nextpnr, GHDL, and icetime logs into stats, diagnostics, and timing data."""

from __future__ import annotations

import re
from pathlib import Path

LIMITS = {
    "lut4_max": 1280,
    "dff_max": 1280,
    "bram_max": 16,
    "io_max": 72,
    "fmax_target_mhz": 25.0,
}

_DIAG = re.compile(
    r"^(?P<file>.+?\.(?:vhd|vhdl|v|sv)):(?P<line>\d+):(?:(?P<col>\d+):)?\s*(?P<level>error|warning)\s*:\s*(?P<msg>.*)$",
    re.IGNORECASE,
)
_BARE_ERROR = re.compile(r"^(?:ERROR|Error):\s*(?P<msg>.+)$")
_BARE_WARN = re.compile(r"^(?:WARNING|Warning):\s*(?P<msg>.+)$")
_WARN_SUMMARY = re.compile(r"^Warnings:\s*\d+\s+unique", re.IGNORECASE)
_GHDL_SRC_COMMENT = re.compile(r"/\*#\s*(?P<file>.+?\.(?:vhd|vhdl)):(?P<line>\d+)(?::(?P<col>\d+))?\s*\*/", re.IGNORECASE)

_LC = re.compile(r"(?:ICESTORM_LC|TRELLIS_COMB|LUT4):\s*(\d+)\s*/\s*(\d+)")
_RAM = re.compile(r"(?:ICESTORM_RAM|DP16KD|BSRAM):\s*(\d+)\s*/\s*(\d+)")
_IO = re.compile(r"(?:SB_IO|TRELLIS_IO|IOB):\s*(\d+)\s*/\s*(\d+)")
_FF_NEXTPNR = re.compile(r"(?:TRELLIS_FF|DFF):\s*(\d+)\s*/\s*(\d+)")
_DFF_COUNT_FIRST = re.compile(r"(?m)^\s*(\d+)\s+(SB_DFF\w*|TRELLIS_FF|DFF\w*)\s*$")
_DFF_NAME_FIRST = re.compile(r"(?m)^\s*(SB_DFF\w*|TRELLIS_FF|DFF\w*)\s+(\d+)\s*$")
_ICETIME = re.compile(r"Total path delay:\s*([\d.]+)\s*ns\s*\((\d+(?:\.\d+)?)\s*MHz\)", re.IGNORECASE)
_ICETIME_LEVELS = re.compile(r"Total number of logic levels:\s*(\d+)", re.IGNORECASE)
_ICETIME_NET = re.compile(r"^\s*([\d.]+)\s*ns\s*\.\.\s*([\d.]+)\s*ns\s+(.+?)\s*$")
_ICETIME_END_NET = re.compile(r"^\s*lcout\s*->\s*(.+?)\s*$")
_NEXTPNR_FMAX = re.compile(r"Max frequency for clock\s+'[^']*':\s*(\d+(?:\.\d+)?)\s*MHz", re.IGNORECASE)


def empty_stats(limits: dict | None = None) -> dict:
    return {
        "lut4_used": None,
        "dff_used": None,
        "bram_used": None,
        "io_used": None,
        "fmax_mhz": None,
        **(limits or LIMITS),
    }


def build_vhdl_source_map(verilog_text: str) -> dict[int, tuple[str, int]]:
    """Map 1-based line numbers in GHDL's synthesized_vhdl.v back to (vhdl_filename, vhdl_line)."""
    mapping: dict[int, tuple[str, int]] = {}
    current: tuple[str, int] | None = None
    for lineno, line in enumerate(verilog_text.splitlines(), start=1):
        match = _GHDL_SRC_COMMENT.search(line)
        if match:
            current = (Path(match.group("file")).name, int(match.group("line")))
        if current is not None:
            mapping[lineno] = current
    return mapping


def parse_diagnostics(
    log: str,
    source_map: dict[int, tuple[str, int]] | None = None,
) -> dict[str, list[dict]]:
    """Extract deduplicated errors and warnings from toolchain output."""
    errors: list[dict] = []
    warnings: list[dict] = []
    seen: set[tuple] = set()

    for raw in log.splitlines():
        line = raw.strip()
        if not line or _WARN_SUMMARY.match(line):
            continue
        match = _DIAG.match(line)
        if match:
            level = match.group("level").lower()
            filename = Path(match.group("file")).name
            lineno = int(match.group("line"))
            col = int(match.group("col") or 1)
            path_str = match.group("file")
            if filename == "synthesized_vhdl.v" and source_map and lineno in source_map:
                mapped_file, mapped_line = source_map[lineno]
                filename = mapped_file
                lineno = mapped_line
                col = 1
            item = {
                "severity": level,
                "file": filename,
                "path": path_str,
                "line": lineno,
                "column": col,
                "message": match.group("msg").strip(),
            }
        else:
            bare_err = _BARE_ERROR.match(line)
            bare_warn = _BARE_WARN.match(line) if not bare_err else None
            if bare_err:
                level = "error"
                msg = bare_err.group("msg").strip()
            elif bare_warn:
                level = "warning"
                msg = bare_warn.group("msg").strip()
            else:
                continue
            item = {
                "severity": level,
                "file": None,
                "path": None,
                "line": None,
                "column": None,
                "message": msg,
            }

        key = (item["severity"], item["file"], item["line"], item["message"])
        if key in seen:
            continue
        seen.add(key)
        if item["severity"] == "error":
            errors.append(item)
        else:
            warnings.append(item)

    return {"errors": errors, "warnings": warnings}


def parse_errors(log: str, source_map: dict[int, tuple[str, int]] | None = None) -> list[dict]:
    return parse_diagnostics(log, source_map=source_map)["errors"]


def parse_warnings(log: str, source_map: dict[int, tuple[str, int]] | None = None) -> list[dict]:
    return parse_diagnostics(log, source_map=source_map)["warnings"]


def _flip_flops(log: str) -> int | None:
    """Count SB_DFF* cells in the final Yosys statistics block (returns 0 for combinational designs)."""
    marker = "Printing statistics."
    start = log.rfind(marker)
    if start != -1:
        section = log[start:]
        top = re.search(r"===\s+\S+\s+===", section)
        block = section
        if top:
            rest = section[top.end():]
            end = re.search(r"\n===\s+", rest)
            block = rest[: end.start()] if end else rest
        found = _DFF_COUNT_FIRST.findall(block)
        if found:
            return sum(int(count) for count, _name in found)
        old_found = _DFF_NAME_FIRST.findall(block)
        if old_found:
            return sum(int(count) for _name, count in old_found)
        return 0
    legacy = _DFF_NAME_FIRST.findall(log)
    if legacy:
        return sum(int(count) for _name, count in legacy)
    if _LC.search(log):
        return 0
    return None


def parse_timing_report(report: str, target_mhz: float = LIMITS["fmax_target_mhz"]) -> dict | None:
    """Parse an icetime topological timing report into structured timing closure data."""
    if not report:
        return None
    delay_match = _ICETIME.search(report)
    if not delay_match:
        return None
    delay_ns = float(delay_match.group(1))
    fmax_mhz = float(delay_match.group(2))
    target_period_ns = 1000.0 / target_mhz
    slack_ns = round(target_period_ns - delay_ns, 3)
    levels_match = _ICETIME_LEVELS.search(report)
    logic_levels = int(levels_match.group(1)) if levels_match else None

    path_nets: list[dict] = []
    in_nets = False
    end_net: str | None = None
    for line in report.splitlines():
        if line.strip().startswith("Resolvable net names on path:"):
            in_nets = True
            continue
        if in_nets:
            if not line.strip() or line.strip().startswith("Total "):
                in_nets = False
                continue
            net_match = _ICETIME_NET.match(line)
            if net_match:
                path_nets.append({
                    "start_ns": float(net_match.group(1)),
                    "end_ns": float(net_match.group(2)),
                    "net": net_match.group(3),
                })
                continue
            end_match = _ICETIME_END_NET.match(line)
            if end_match:
                end_net = end_match.group(1)

    start_net = path_nets[0]["net"] if path_nets else None
    if end_net is None and path_nets:
        end_net = path_nets[-1]["net"]

    return {
        "delay_ns": delay_ns,
        "fmax_mhz": fmax_mhz,
        "target_mhz": target_mhz,
        "target_period_ns": round(target_period_ns, 3),
        "slack_ns": slack_ns,
        "meets_timing": fmax_mhz >= target_mhz and delay_ns <= target_period_ns,
        "logic_levels": logic_levels,
        "start_net": start_net,
        "end_net": end_net,
        "path_nets": path_nets[:40],
        "source": "icetime",
    }


def parse_stats(log: str, limits: dict | None = None) -> dict:
    stats = empty_stats(limits)
    lc = _LC.search(log)
    if lc:
        stats["lut4_used"] = int(lc.group(1))
    ram = _RAM.search(log)
    if ram:
        stats["bram_used"] = int(ram.group(1))
    io = _IO.search(log)
    if io:
        stats["io_used"] = int(io.group(1))
    ff_m = _FF_NEXTPNR.search(log)
    if ff_m:
        stats["dff_used"] = int(ff_m.group(1))
    else:
        dff = _flip_flops(log)
        if dff is not None:
            stats["dff_used"] = dff
    icetime = [float(value) for _delay, value in _ICETIME.findall(log)]
    nextpnr = [float(value) for value in _NEXTPNR_FMAX.findall(log)]
    chosen = icetime or nextpnr
    if chosen:
        stats["fmax_mhz"] = min(chosen)
    return stats
