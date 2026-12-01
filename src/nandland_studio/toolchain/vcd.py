"""Lightweight Value Change Dump (VCD) parser for the in-browser waveform viewer."""

from __future__ import annotations

import re

_TIMESCALE_RE = re.compile(r"(\d+)\s*(fs|ps|ns|us|ms|s)", re.IGNORECASE)
_UNIT_FS = {
    "fs": 1,
    "ps": 1_000,
    "ns": 1_000_000,
    "us": 1_000_000_000,
    "ms": 1_000_000_000_000,
    "s": 1_000_000_000_000_000,
}


def _choose_display_unit(timescale_fs: int, end_time: int) -> tuple[str, float]:
    """Choose a human-readable display unit and divisor from raw VCD ticks."""
    total_fs = max(end_time, 1) * max(timescale_fs, 1)
    for unit, unit_fs in (("ms", 1_000_000_000_000), ("us", 1_000_000_000), ("ns", 1_000_000), ("ps", 1_000), ("fs", 1)):
        if total_fs >= unit_fs:
            return unit, unit_fs / max(timescale_fs, 1)
    return "ns", 1_000_000 / max(timescale_fs, 1)


def parse_vcd(
    text: str,
    *,
    max_signals: int = 64,
    max_transitions: int = 50_000,
) -> dict:
    """Parse VCD text into a compact JSON-serializable structure."""
    tokens = text.split()
    n = len(tokens)
    index = 0

    timescale = "1 ns"
    timescale_fs = _UNIT_FS["ns"]
    scope: list[str] = []
    # Map VCD symbol id -> signal dict index list (in case aliases share an id)
    id_to_indices: dict[str, list[int]] = {}
    signals: list[dict] = []
    truncated = False

    # 1. Header definitions
    while index < n:
        tok = tokens[index]
        index += 1
        if tok == "$enddefinitions":
            while index < n and tokens[index] != "$end":
                index += 1
            if index < n:
                index += 1
            break
        if tok == "$timescale":
            parts: list[str] = []
            while index < n and tokens[index] != "$end":
                parts.append(tokens[index])
                index += 1
            if index < n:
                index += 1
            raw_ts = " ".join(parts).strip()
            match = _TIMESCALE_RE.search(raw_ts)
            if match:
                timescale = f"{match.group(1)} {match.group(2).lower()}"
                timescale_fs = int(match.group(1)) * _UNIT_FS[match.group(2).lower()]
        elif tok == "$scope":
            parts = []
            while index < n and tokens[index] != "$end":
                parts.append(tokens[index])
                index += 1
            if index < n:
                index += 1
            if len(parts) >= 2:
                scope.append(parts[1])
        elif tok == "$upscope":
            while index < n and tokens[index] != "$end":
                index += 1
            if index < n:
                index += 1
            if scope:
                scope.pop()
        elif tok == "$var":
            parts = []
            while index < n and tokens[index] != "$end":
                parts.append(tokens[index])
                index += 1
            if index < n:
                index += 1
            if len(parts) >= 4 and len(signals) < max_signals:
                try:
                    width = int(parts[1])
                except ValueError:
                    width = 1
                sym_id = parts[2]
                ref = " ".join(parts[3:])
                full_name = ".".join([*scope, ref]) if scope else ref
                sig_idx = len(signals)
                signals.append({
                    "id": sym_id,
                    "name": full_name,
                    "short": ref,
                    "scope": ".".join(scope),
                    "width": width,
                    "changes": [],
                })
                id_to_indices.setdefault(sym_id, []).append(sig_idx)
            elif len(signals) >= max_signals:
                truncated = True
        elif tok.startswith("$"):
            while index < n and tokens[index] != "$end":
                index += 1
            if index < n:
                index += 1

    # 2. Value change section
    current_time = 0
    end_time = 0
    transitions = 0

    def _record(sym_id: str, value: str) -> None:
        nonlocal transitions, truncated
        targets = id_to_indices.get(sym_id)
        if not targets:
            return
        for sig_idx in targets:
            if transitions >= max_transitions:
                truncated = True
                return
            changes = signals[sig_idx]["changes"]
            if changes and changes[-1][0] == current_time:
                changes[-1][1] = value
            elif not changes or changes[-1][1] != value:
                changes.append([current_time, value])
                transitions += 1

    while index < n:
        tok = tokens[index]
        index += 1
        if tok.startswith("#"):
            try:
                current_time = int(tok[1:])
                if current_time > end_time:
                    end_time = current_time
            except ValueError:
                pass
            continue
        if tok in ("$dumpvars", "$dumpall", "$dumpon", "$dumpoff", "$end"):
            continue
        if tok.startswith("$comment"):
            while index < n and tokens[index] != "$end":
                index += 1
            if index < n:
                index += 1
            continue
        if tok.startswith("$"):
            continue
        first = tok[0]
        if first in ("b", "B", "r", "R"):
            if index < n:
                sym_id = tokens[index]
                index += 1
                _record(sym_id, tok[1:].lower())
        elif first in ("0", "1", "x", "X", "z", "Z", "u", "U", "w", "W", "l", "L", "h", "H", "-"):
            sym_id = tok[1:]
            if sym_id:
                _record(sym_id, first.lower())

    display_unit, unit_divisor = _choose_display_unit(timescale_fs, end_time)
    return {
        "timescale": timescale,
        "display_unit": display_unit,
        "unit_divisor": unit_divisor,
        "end_time": end_time,
        "signals": signals,
        "truncated": truncated,
    }
