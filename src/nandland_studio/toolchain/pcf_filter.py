"""Filter the Go Board master pinout, inspect modules/ports, and reject PLL primitives on VQ100."""

from __future__ import annotations

import re
from pathlib import Path

PLL_RE = re.compile(r"\bSB_PLL40(?:_\w+)?\b")
PLL_MESSAGE = (
    "The Go Board's iCE40HX1K-VQ100 package has no PLL tile, so "
    "SB_PLL40_CORE / SB_PLL40_PAD cannot be placed. "
    "Clock the design from i_Clk (pin 15, 25 MHz) and divide it in logic."
)

_VERILOG_STRIP_RE = re.compile(r'"(?:\\.|[^"\\])*"|/\*.*?\*/|//[^\n]*', re.S)
_VHDL_STRIP_RE = re.compile(r'"(?:""|[^"])*"|/\*.*?\*/|--[^\n]*', re.S)


class PllNotSupported(Exception):
    """Raised when a source instantiates an iCE40 PLL primitive."""


def strip_comments(source: str, kind: str) -> str:
    """Remove comments while preserving quoted string literals."""
    pattern = _VHDL_STRIP_RE if kind == "vhdl" else _VERILOG_STRIP_RE

    def _replace(match: re.Match) -> str:
        token = match.group(0)
        return token if token.startswith('"') else ""

    return pattern.sub(_replace, source)


def is_pcf_name(filename: str) -> bool:
    return filename.lower().endswith((".pcf", ".lpf", ".cst"))


def language_of(filename: str) -> str:
    lowered = filename.lower()
    if lowered.endswith((".vhd", ".vhdl")):
        return "vhdl"
    if lowered.endswith((".v", ".sv")):
        return "verilog"
    raise ValueError(f"{filename} is not a Verilog or VHDL source")


def guard_pll(
    sources: list[tuple[str, str]],
    *,
    has_pll: bool = False,
    board_label: str | None = None,
    clock_desc: str | None = None,
) -> None:
    if has_pll:
        return
    message = PLL_MESSAGE
    if board_label and clock_desc:
        message = (
            f"{board_label} has no PLL tile, so "
            "SB_PLL40_CORE / SB_PLL40_PAD cannot be placed. "
            f"Clock the design from {clock_desc} and divide it in logic."
        )
    for name, content in sources:
        kind = "vhdl" if name.lower().endswith((".vhd", ".vhdl")) else "verilog"
        match = PLL_RE.search(strip_comments(content, kind))
        if match:
            raise PllNotSupported(f"{name}: found {match.group(0)}. {message}")


def _extract_verilog_module_body(source: str, top: str) -> str | None:
    text = strip_comments(source, "verilog")
    pattern = re.compile(
        rf"\bmodule\s+{re.escape(top)}\b(.*?)\bendmodule\b",
        re.S,
    )
    match = pattern.search(text)
    return match.group(0) if match else None


def _extract_vhdl_entity_body(source: str, top: str) -> str | None:
    text = strip_comments(source, "vhdl")
    pattern = re.compile(
        rf"\bentity\s+{re.escape(top)}\s+is\b(.*?)\bend\b(?:\s+entity)?(?:\s+{re.escape(top)})?\s*;",
        re.I | re.S,
    )
    match = pattern.search(text)
    return match.group(0) if match else None


def verilog_ports(source: str) -> set[str]:
    text = strip_comments(source, "verilog")
    names: set[str] = set()
    # ANSI headers have no semicolon between ports, so stop at ')' as well as ';'.
    pattern = re.compile(
        r"\b(?:input|output|inout)\b\s*((?:(?!\b(?:input|output|inout)\b)[^;)])*)",
        re.I | re.S,
    )
    for match in pattern.finditer(text):
        decl = match.group(1)
        decl = re.sub(
            r"\b(?:wire|reg|logic|signed|unsigned|tri|supply0|supply1|integer|genvar)\b",
            " ",
            decl,
            flags=re.I,
        )
        decl = re.sub(r"\[[^\]]*\]", " ", decl)
        for part in decl.split(","):
            part = part.split("=")[0].strip()
            found = re.match(r"([A-Za-z_]\w*)\s*$", part)
            if found:
                names.add(found.group(1))
    return names


def vhdl_ports(source: str) -> set[str]:
    text = strip_comments(source, "vhdl")
    names: set[str] = set()
    for port in re.finditer(r"\bport\s*\((.*?)\)\s*;", text, flags=re.I | re.S):
        flat = re.sub(r"\([^)]*\)", "", port.group(1))
        for match in re.finditer(r"([\w\s,]+?)\s*:\s*(?:in|out|inout|buffer)\b", flat, flags=re.I):
            for raw in match.group(1).split(","):
                name = raw.strip()
                if re.fullmatch(r"[A-Za-z_]\w*", name):
                    names.add(name)
    return names


def design_ports(sources: list[tuple[str, str]], top: str | None = None) -> set[str]:
    names: set[str] = set()
    if top:
        for name, content in sources:
            if name.lower().endswith((".vhd", ".vhdl")):
                body = _extract_vhdl_entity_body(content, top)
                if body is not None:
                    names.update(vhdl_ports(body))
            else:
                body = _extract_verilog_module_body(content, top)
                if body is not None:
                    names.update(verilog_ports(body))
        if names:
            return names
    for name, content in sources:
        if name.lower().endswith((".vhd", ".vhdl")):
            names.update(vhdl_ports(content))
        else:
            names.update(verilog_ports(content))
    return names


_SET_IO_RE = re.compile(
    r"^\s*set_io\s+((?:-\S+(?:\s+(?:yes|no|1|0))?\s+)*)([A-Za-z_][\w\[\]]*)\s+([A-Za-z0-9]+)\s*(?:#.*)?$"
)


def _parse_set_io_entries(pcf_text: str) -> list[tuple[str, str, bool]]:
    """Return (port_name, pin, has_pullup) tuples from set_io lines in a PCF."""
    entries: list[tuple[str, str, bool]] = []
    for line in pcf_text.splitlines():
        match = _SET_IO_RE.match(line)
        if match:
            flags = (match.group(1) or "").lower()
            has_pullup = bool(re.search(r"-pullup\s+(?:yes|1)\b", flags))
            entries.append((match.group(2), match.group(3), has_pullup))
    return entries


def master_pins(pcf_text: str) -> list[tuple[str, str]]:
    return [(name, pin) for name, pin, _pullup in _parse_set_io_entries(pcf_text)]


def _extra_directives(pcf_text: str) -> list[str]:
    """Preserve non-set_io directives (e.g. set_frequency) from a custom PCF."""
    extras: list[str] = []
    for line in pcf_text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("set_io"):
            continue
        extras.append(stripped)
    return extras


def unmapped_ports(sources: list[tuple[str, str]], pcf_text: str, top: str | None = None) -> list[str]:
    """Return top-level design ports that do not match any master/custom PCF pin."""
    known = {name.lower() for name, _pin in master_pins(pcf_text)}
    declared = design_ports(sources, top=top)
    return sorted(port for port in declared if port.lower() not in known)


def render_constraints(
    used: set[str],
    pcf_text: str,
    *,
    include_unused: bool = True,
    pullups: set[str] | None = None,
) -> str:
    """Emit pin constraints for nextpnr-ice40 or icetime.

    When include_unused is True (for nextpnr-ice40), unused pins get -nowarn,
    optional -pullup yes flags are emitted, and non-set_io directives (such as
    set_frequency) are preserved. When False (for icetime), only active
    2-argument ``set_io <port> <pin>`` lines are emitted because icetime asserts
    ``args.size() == 2``.
    """
    spelling: dict[str, str] = {}
    for name in used:
        spelling.setdefault(name.lower(), name)
    pullup_set = {name.lower() for name in (pullups or set())}

    if include_unused:
        lines = [
            "# Active pin constraints for nextpnr-ice40.",
            "# Pins that are not ports of this design are kept with -nowarn so nextpnr stays quiet.",
        ]
    else:
        lines = [
            "# Active pin constraints for icetime (strictly 2-argument set_io lines).",
        ]

    for master_name, pin, pcf_pullup in _parse_set_io_entries(pcf_text):
        lower = master_name.lower()
        user = spelling.get(lower)
        if user is None:
            if include_unused:
                lines.append(f"set_io -nowarn {master_name} {pin}")
        else:
            if include_unused and (pcf_pullup or lower in pullup_set):
                lines.append(f"set_io -pullup yes {user} {pin}")
            else:
                lines.append(f"set_io {user} {pin}")

    if include_unused:
        extras = _extra_directives(pcf_text)
        if extras:
            lines.append("# Additional PCF directives")
            lines.extend(extras)

    lines.append("")
    return "\n".join(lines)


def render_icetime_constraints(used: set[str], pcf_text: str) -> str:
    """Emit a clean PCF accepted by icetime (no -nowarn or -pullup flags)."""
    return render_constraints(used, pcf_text, include_unused=False)


def render_lpf_constraints(
    used: set[str],
    constraint_text: str,
    *,
    pullups: set[str] | None = None,
    clock_port: str | None = None,
    clock_mhz: float | None = None,
) -> str:
    """Emit Lattice ECP5 .lpf constraints from a master PCF (or pass through a native .lpf)."""
    if re.search(r"(?mi)^\s*LOCATE\s+COMP\b", constraint_text):
        return constraint_text
    spelling: dict[str, str] = {}
    for name in used:
        spelling.setdefault(name.lower(), name)
    pullup_set = {name.lower() for name in (pullups or set())}
    lines = ["# Active pin constraints for nextpnr-ecp5 (generated from board pinout)."]
    clk_lower = (clock_port or "").lower()
    for master_name, pin, pcf_pullup in _parse_set_io_entries(constraint_text):
        lower = master_name.lower()
        user = spelling.get(lower)
        if user is None:
            continue
        pull = "UP" if (pcf_pullup or lower in pullup_set) else "NONE"
        lines.append(f'LOCATE COMP "{user}" SITE "{pin}";')
        lines.append(f'IOBUF PORT "{user}" PULLMODE={pull} IO_TYPE=LVCMOS33;')
        if clk_lower and lower == clk_lower and clock_mhz:
            lines.append(f'FREQUENCY PORT "{user}" {clock_mhz:g} MHZ;')
    lines.append("")
    return "\n".join(lines)


def render_cst_constraints(
    used: set[str],
    constraint_text: str,
    *,
    pullups: set[str] | None = None,
) -> str:
    """Emit Gowin .cst constraints from a master PCF (or pass through a native .cst)."""
    if re.search(r"(?mi)^\s*IO_LOC\b", constraint_text):
        return constraint_text
    spelling: dict[str, str] = {}
    for name in used:
        spelling.setdefault(name.lower(), name)
    pullup_set = {name.lower() for name in (pullups or set())}
    lines = ["// Active pin constraints for nextpnr-himbaechel / Gowin (generated from board pinout)."]
    for master_name, pin, pcf_pullup in _parse_set_io_entries(constraint_text):
        lower = master_name.lower()
        user = spelling.get(lower)
        if user is None:
            continue
        pull = "UP" if (pcf_pullup or lower in pullup_set) else "NONE"
        lines.append(f'IO_LOC "{user}" {pin};')
        lines.append(f'IO_PORT "{user}" IO_TYPE=LVCMOS33 PULL_MODE={pull};')
    lines.append("")
    return "\n".join(lines)


def list_modules(sources: list[tuple[str, str]], language: str | None = None) -> list[str]:
    """List declared Verilog modules or VHDL entities across sources in order."""
    found: list[str] = []
    for name, content in sources:
        kind = language or ("vhdl" if name.lower().endswith((".vhd", ".vhdl")) else "verilog")
        text = strip_comments(content, kind)
        if kind == "vhdl":
            found.extend(re.findall(r"(?im)^\s*entity\s+([A-Za-z_]\w*)\s+is\b", text))
        else:
            found.extend(re.findall(r"(?m)^\s*module\s+([A-Za-z_]\w*)\b", text))
    unique: list[str] = []
    seen: set[str] = set()
    for mod in found:
        key = mod.lower() if language == "vhdl" else mod
        if key not in seen:
            seen.add(key)
            unique.append(mod)
    return unique


def _instantiated_names(sources: list[tuple[str, str]], candidates: list[str], language: str) -> set[str]:
    """Return candidate module/entity names that appear to be instantiated as children."""
    combined = "\n".join(strip_comments(content, language) for _name, content in sources)
    children: set[str] = set()
    for candidate in candidates:
        if language == "vhdl":
            direct = re.search(rf"\bentity\s+work\.{re.escape(candidate)}\b", combined, flags=re.I)
            comp = re.search(rf":\s*{re.escape(candidate)}\s+(?:generic|port)\s+map\b", combined, flags=re.I)
            if direct or comp:
                children.add(candidate.lower())
        else:
            # Match `<mod> <inst> (` or `<mod> #(...) <inst> (` while excluding `module <mod>`.
            inst = re.search(
                rf"(?<!module\s)\b{re.escape(candidate)}\s*(?:#\s*\([^;]*?\)\s*)?[A-Za-z_]\w*\s*\(",
                combined,
                flags=re.S,
            )
            if inst:
                children.add(candidate)
    return children


def is_testbench_name(name: str) -> bool:
    """Return True if a filename or module/entity name looks like a simulation testbench."""
    stem = Path(name).stem.strip().lower()
    return stem == "tb" or stem.endswith("_tb") or stem.startswith("tb_")


def detect_top(sources: list[tuple[str, str]], language: str, *, prefer_testbench: bool = False) -> str:
    unique = list_modules(sources, language)
    if len(unique) == 1:
        return unique[0]
    if not unique:
        raise ValueError("No Verilog module or VHDL entity was found")

    # Prefer the single root module/entity not instantiated by any other file.
    children = _instantiated_names(sources, unique, language)
    roots = [
        name for name in unique
        if (name.lower() if language == "vhdl" else name) not in children
    ]
    if prefer_testbench:
        tb_roots = [name for name in roots if is_testbench_name(name)]
        if len(tb_roots) == 1:
            return tb_roots[0]
        if tb_roots:
            roots = tb_roots
    else:
        design_roots = [name for name in roots if not is_testbench_name(name)]
        if len(design_roots) == 1:
            return design_roots[0]
        if design_roots:
            roots = design_roots

    if len(roots) == 1:
        return roots[0]
    for name in roots:
        if name.lower() == "top":
            return name
    raise ValueError(f"Multiple top-level designs: {', '.join(unique)}. Set the top name explicitly.")
