"""Parse IceStorm .asc bitstreams and icetime reports into a die floorplan heatmap."""

from __future__ import annotations

import re

_TILE_HEADER_RE = re.compile(r"^\.(logic_tile|io_tile|ramb_tile|ramt_tile)\s+(\d+)\s+(\d+)\s*$")
_CRIT_LC_RE = re.compile(r"\blc40_(\d+)_(\d+)_(\d+)\b")
_CRIT_IO_RE = re.compile(r"\bio_(\d+)_(\d+)_(\d+)\b")


def parse_asc_floorplan(asc_text: str, timing_report: str = "") -> dict | None:
    """Extract placed logic/IO/BRAM tile occupancy and critical-path tile coordinates."""
    if not asc_text:
        return None

    tiles: list[dict] = []
    max_x = 0
    max_y = 0
    current_kind: str | None = None
    current_x = 0
    current_y = 0
    current_rows: list[str] = []

    def _flush() -> None:
        nonlocal current_kind, current_rows
        if current_kind is None:
            return
        if current_kind == "logic_tile":
            lcs_used = 0
            route_bits = 0
            if len(current_rows) >= 16:
                for lc in range(8):
                    pair = current_rows[2 * lc][36:] + current_rows[2 * lc + 1][36:]
                    if "1" in pair:
                        lcs_used += 1
                route_bits = sum(row[:36].count("1") for row in current_rows[:16])
            tiles.append({
                "x": current_x,
                "y": current_y,
                "kind": "logic",
                "lcs": lcs_used,
                "routed": route_bits > 0,
                "active": lcs_used > 0 or route_bits > 0,
            })
        elif current_kind == "io_tile":
            ones = sum(row.count("1") for row in current_rows)
            tiles.append({
                "x": current_x,
                "y": current_y,
                "kind": "io",
                "lcs": 0,
                "routed": ones > 0,
                "active": ones > 0,
            })
        else:
            ones = sum(row.count("1") for row in current_rows)
            tiles.append({
                "x": current_x,
                "y": current_y,
                "kind": "ram",
                "lcs": 0,
                "routed": ones > 0,
                "active": ones > 0,
            })
        current_kind = None
        current_rows = []

    for raw in asc_text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("."):
            _flush()
            match = _TILE_HEADER_RE.match(line)
            if match:
                current_kind = match.group(1)
                current_x = int(match.group(2))
                current_y = int(match.group(3))
                if current_x > max_x:
                    max_x = current_x
                if current_y > max_y:
                    max_y = current_y
            continue
        if current_kind is not None and set(line) <= {"0", "1"}:
            current_rows.append(line)
    _flush()

    if not tiles:
        return None

    # Extract ordered unique (x, y) tile coordinates along icetime's critical path
    crit_path: list[list[int]] = []
    if timing_report:
        in_crit = False
        for line in timing_report.splitlines():
            stripped = line.strip()
            if stripped.startswith("Report for critical path:"):
                in_crit = True
                continue
            if stripped.startswith("Resolvable net names"):
                break
            if not in_crit:
                continue
            m = _CRIT_LC_RE.search(stripped) or _CRIT_IO_RE.search(stripped)
            if m:
                pt = [int(m.group(1)), int(m.group(2))]
                if not crit_path or crit_path[-1] != pt:
                    crit_path.append(pt)

    logic_tiles_used = sum(1 for t in tiles if t["kind"] == "logic" and t["lcs"] > 0)
    total_lcs = sum(t["lcs"] for t in tiles if t["kind"] == "logic")
    return {
        "cols": max_x + 1,
        "rows": max_y + 1,
        "tiles": tiles,
        "critical_path": crit_path,
        "summary": {
            "logic_tiles_used": logic_tiles_used,
            "total_lcs": total_lcs,
        },
    }
