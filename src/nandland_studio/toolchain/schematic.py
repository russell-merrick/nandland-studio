"""Convert Yosys high-level RTL JSON (`write_json`) into a beginner-friendly schematic graph."""

from __future__ import annotations

import json
from collections import defaultdict

_CELL_CATALOG: dict[str, tuple[str, str, str, str]] = {
    # type -> (kind, title, badge, summary)
    "$dff": ("reg", "Register", "D-FF", "Saves a value on every rising clock edge."),
    "$dffe": ("reg", "Register", "D-FFE", "Saves a value on clock edges when enable is high."),
    "$sdff": ("reg", "Register", "SD-FF", "Register with synchronous reset on the clock edge."),
    "$sdffe": ("reg", "Register", "SD-FFE", "Register with synchronous reset and clock enable."),
    "$adff": ("reg", "Register", "AD-FF", "Register with asynchronous reset."),
    "$adffe": ("reg", "Register", "AD-FFE", "Register with asynchronous reset and enable."),
    "$dffsr": ("reg", "Register", "DFF-SR", "Register with set and reset controls."),
    "$dlatch": ("reg", "Latch", "LATCH", "Level-sensitive latch. Usually a bug in FPGA code — check for missing else/default branches."),
    "$add": ("arith", "Adder", "+", "Adds two binary values together."),
    "$sub": ("arith", "Subtractor", "−", "Subtracts B from A."),
    "$mul": ("arith", "Multiplier", "×", "Multiplies two binary values."),
    "$div": ("arith", "Divider", "÷", "Divides A by B."),
    "$mod": ("arith", "Modulo", "%", "Computes the remainder of A divided by B."),
    "$neg": ("arith", "Negate", "−x", "Flips the sign (two's complement)."),
    "$mux": ("mux", "Mux", "MUX", "Picks between A and B based on select signal S (from an if/else or ternary)."),
    "$pmux": ("mux", "Priority Mux", "PMUX", "Picks among several branches (from a case or if/else chain)."),
    "$eq": ("cmp", "Equal", "==", "Outputs 1 when A equals B."),
    "$ne": ("cmp", "Not Equal", "!=", "Outputs 1 when A does not equal B."),
    "$eqx": ("cmp", "Case Equal", "===", "Bitwise equality including X/Z states."),
    "$nex": ("cmp", "Case Not Equal", "!==", "Bitwise inequality including X/Z states."),
    "$lt": ("cmp", "Less Than", "<", "Outputs 1 when A is less than B."),
    "$le": ("cmp", "Less or Equal", "<=", "Outputs 1 when A is less than or equal to B."),
    "$gt": ("cmp", "Greater Than", ">", "Outputs 1 when A is greater than B."),
    "$ge": ("cmp", "Greater or Equal", ">=", "Outputs 1 when A is greater than or equal to B."),
    "$and": ("gate", "AND", "&", "Bitwise AND."),
    "$or": ("gate", "OR", "|", "Bitwise OR."),
    "$xor": ("gate", "XOR", "^", "Bitwise exclusive-OR."),
    "$xnor": ("gate", "XNOR", "~^", "Bitwise exclusive-NOR."),
    "$not": ("gate", "Invert", "~", "Flips every bit (0 becomes 1, 1 becomes 0)."),
    "$logic_and": ("gate", "Logical AND", "&&", "Outputs 1 when both inputs are non-zero."),
    "$logic_or": ("gate", "Logical OR", "||", "Outputs 1 when either input is non-zero."),
    "$logic_not": ("gate", "Logical NOT", "!", "Outputs 1 when the input is zero."),
    "$reduce_and": ("gate", "Reduce AND", "&A", "Outputs 1 only if every bit in the bus is 1."),
    "$reduce_or": ("gate", "Reduce OR", "|A", "Outputs 1 if any bit in the bus is 1."),
    "$reduce_bool": ("gate", "Non-Zero", "!=0", "Outputs 1 if any bit in the bus is 1."),
    "$reduce_xor": ("gate", "Parity XOR", "^A", "XORs every bit in the bus into 1 parity bit."),
    "$reduce_xnor": ("gate", "Parity XNOR", "~^A", "XNORs every bit in the bus."),
    "$shl": ("shift", "Shift Left", "<<", "Shifts bits left by B positions."),
    "$shr": ("shift", "Shift Right", ">>", "Shifts bits right, filling with zeros."),
    "$sshl": ("shift", "Signed Shift L", "<<<", "Arithmetic shift left."),
    "$sshr": ("shift", "Signed Shift R", ">>>", "Signed shift right (keeps the sign bit)."),
    "$shift": ("shift", "Barrel Shift", "SHF", "Shifts a bus by a variable amount."),
    "$shiftx": ("shift", "Indexed Slice", "SLICE", "Picks a bit slice from a vector at a variable index."),
    "$mem": ("mem", "Memory", "RAM", "Memory block or register array."),
    "$mem_v2": ("mem", "Memory", "RAM", "Memory block or register array."),
    "$memrd": ("mem", "RAM Read", "RD", "Memory read port."),
    "$memwr": ("mem", "RAM Write", "WR", "Memory write port."),
}

_OUTPUT_PIN_HINTS = {"Y", "Q", "O", "OUT", "CO", "COUT", "DATA", "RD_DATA", "PLLOUTCORE", "PLLOUTGLOBAL"}
_CLOCK_PIN_NAMES = {"CLK", "C", "CLOCK", "WR_CLK", "RD_CLK"}


def _clean_name(raw: str) -> str:
    name = raw.lstrip("\\")
    if name.startswith("$"):
        return ""
    return name


def _format_const_bits(bits: list) -> str:
    """Format an all-constant Yosys bit vector (LSB first) concisely."""
    if not bits:
        return ""
    msb_first = "".join(str(b) for b in reversed(bits))
    if all(ch in {"0", "1"} for ch in msb_first):
        val = int(msb_first, 2)
        if len(bits) == 1:
            return str(val)
        if val <= 9999:
            return str(val)
        hex_w = (len(bits) + 3) // 4
        return f"0x{val:0{hex_w}X}"
    if len(msb_first) <= 8:
        return f"{len(bits)}'b{msb_first}"
    return f"{len(bits)}-bit const"


def _classify_cell(cell_type: str) -> tuple[str, str, str, str]:
    if cell_type in _CELL_CATALOG:
        return _CELL_CATALOG[cell_type]
    if cell_type.startswith("$_DFF") or cell_type.startswith("SB_DFF"):
        return ("reg", "Register", "D-FF", "Flip-flop storing state across clock edges.")
    if cell_type.startswith("$_"):
        op = cell_type.strip("$_")
        return ("gate", op, op[:4], f"Logic gate ({op}).")
    if cell_type.startswith("SB_LUT"):
        return ("gate", "LUT4", "LUT", "4-input Look-Up Table implementing combinational logic.")
    if cell_type.startswith("SB_RAM"):
        return ("mem", "Block RAM", "BRAM", "Dedicated 4 Kbit iCE40 Block RAM tile.")
    if cell_type.startswith("SB_PLL"):
        return ("submod", "PLL", "PLL", "Phase-Locked Loop clock generator.")
    if cell_type.startswith("$"):
        short = cell_type.lstrip("$").upper()
        return ("gate", short, short[:5], f"RTL primitive ({cell_type}).")
    clean = cell_type.lstrip("\\")
    return ("submod", clean, "MOD", f"Instantiated submodule '{clean}'.")


def _select_module(modules: dict, top: str | None) -> tuple[str | None, dict | None]:
    if not modules:
        return None, None
    if top:
        if top in modules:
            return top, modules[top]
        for name, mod in modules.items():
            if name.lower() == top.lower():
                return name, mod
    for name, mod in modules.items():
        attrs = (mod or {}).get("attributes") or {}
        top_attr = str(attrs.get("top", ""))
        if top_attr.endswith("1") or top_attr == "1":
            return name, mod
    first = next(iter(modules.items()))
    return first[0], first[1]


def _bit_label_map(module: dict) -> dict[int, tuple[str, int, int]]:
    """Map integer net bit IDs to (signal_name, bit_index, total_width), preferring public names."""
    best: dict[int, tuple[int, str, int, int]] = {}

    def register(name: str, bits: list, priority: int) -> None:
        width = len(bits)
        for idx, bit in enumerate(bits):
            if not isinstance(bit, int):
                continue
            prev = best.get(bit)
            if prev is None or priority > prev[0]:
                best[bit] = (priority, name, idx, width)

    for pname, pinfo in (module.get("ports") or {}).items():
        register(pname.lstrip("\\"), pinfo.get("bits") or [], 3)

    for wname, winfo in (module.get("netnames") or {}).items():
        hide = int(winfo.get("hide_name", 0))
        cleaned = _clean_name(wname)
        if not cleaned:
            continue
        register(cleaned, winfo.get("bits") or [], 2 if hide == 0 else 1)

    return {bit: (name, idx, width) for bit, (_prio, name, idx, width) in best.items()}


def _describe_bits(bits: list[int], bit_labels: dict[int, tuple[str, int, int]]) -> str:
    if not bits:
        return ""
    first = bit_labels.get(bits[0])
    if not first:
        return f"[{len(bits) - 1}:0]" if len(bits) > 1 else ""
    name, idx0, total_w = first
    all_same = all(
        bit in bit_labels and bit_labels[bit][0] == name
        for bit in bits
    )
    if all_same:
        if len(bits) == total_w:
            return f"{name}[{total_w - 1}:0]" if total_w > 1 else name
        indices = [bit_labels[b][1] for b in bits]
        if len(indices) == 1:
            return f"{name}[{indices[0]}]"
        lo, hi = min(indices), max(indices)
        if hi - lo + 1 == len(indices):
            return f"{name}[{hi}:{lo}]"
        return f"{name} ({len(bits)}b)"
    return f"{name} ({len(bits)}b)" if len(bits) > 1 else name


def _pin_direction(cell: dict, pin_name: str) -> str:
    dirs = cell.get("port_directions") or {}
    if pin_name in dirs:
        return str(dirs[pin_name]).lower()
    if pin_name.upper() in _OUTPUT_PIN_HINTS:
        return "output"
    return "input"


def parse_rtl_schematic(rtl_json_text: str, top: str | None = None, *, max_cells: int = 100) -> dict | None:
    """Parse Yosys RTL JSON into a clean left-to-right schematic graph dict."""
    try:
        data = json.loads(rtl_json_text)
    except json.JSONDecodeError:
        return None
    modules = data.get("modules") or {}
    mod_name, module = _select_module(modules, top)
    if not module or not isinstance(module, dict):
        return None

    bit_labels = _bit_label_map(module)
    nodes: list[dict] = []
    node_by_id: dict[str, dict] = {}
    bit_driver: dict[int, tuple[str, str]] = {}

    # 1. Top-level ports (inputs on left, outputs on right)
    ports = module.get("ports") or {}
    input_ids: list[str] = []
    output_ids: list[str] = []
    for pname, pinfo in ports.items():
        clean_p = pname.lstrip("\\")
        direction = str(pinfo.get("direction", "input")).lower()
        bits = pinfo.get("bits") or []
        width = len(bits)
        nid = f"port:{clean_p}"
        kind = "input" if direction == "input" else ("inout" if direction == "inout" else "output")
        pin_list_in = [] if kind == "input" else [{"name": "IN", "width": width}]
        pin_list_out = [] if kind == "output" else [{"name": "OUT", "width": width}]
        node = {
            "id": nid,
            "kind": kind,
            "title": clean_p,
            "badge": "IN" if kind == "input" else ("IO" if kind == "inout" else "OUT"),
            "subtitle": f"{width}-bit" if width > 1 else "1-bit",
            "summary": f"Top-level {kind} port '{clean_p}' ({width} bit{'s' if width != 1 else ''}).",
            "inputs": pin_list_in,
            "outputs": pin_list_out,
            "col": 0,
            "_out_bits": bits if kind != "output" else [],
            "_in_bits": bits if kind != "input" else [],
        }
        nodes.append(node)
        node_by_id[nid] = node
        if kind == "input":
            input_ids.append(nid)
        else:
            output_ids.append(nid)
        if kind != "output":
            for b in bits:
                if isinstance(b, int):
                    bit_driver[b] = (nid, "OUT")

    # 2. High-level RTL cells
    raw_cells = list((module.get("cells") or {}).items())
    truncated = len(raw_cells) > max_cells
    cell_items = raw_cells[:max_cells]

    cell_connections: dict[str, list[tuple[str, list]]] = {}
    for idx, (cname, cinfo) in enumerate(cell_items):
        ctype = str(cinfo.get("type", ""))
        kind, title, badge, summary = _classify_cell(ctype)
        nid = f"cell:{idx}"
        conns = cinfo.get("connections") or {}

        in_pins: list[dict] = []
        out_pins: list[dict] = []
        primary_width = 1
        out_signal_name = ""

        # Sort pins cleanly: put CLK first on registers, S last on muxes
        def _pin_order(item: tuple[str, list]) -> tuple[int, str]:
            key = item[0].upper()
            if key in _CLOCK_PIN_NAMES:
                return (0, key)
            if key in {"D", "A", "EN", "ARST", "SRST"}:
                return (1, key)
            if key in {"B", "S"}:
                return (2, key)
            return (3, key)

        for pin_name, bits in sorted(conns.items(), key=_pin_order):
            direction = _pin_direction(cinfo, pin_name)
            width = len(bits)
            if direction == "output":
                out_pins.append({"name": pin_name, "width": width})
                primary_width = max(primary_width, width)
                int_bits = [b for b in bits if isinstance(b, int)]
                if int_bits:
                    lbl = bit_labels.get(int_bits[0])
                    if lbl and not out_signal_name:
                        out_signal_name = lbl[0]
                    for b in int_bits:
                        bit_driver[b] = (nid, pin_name)
            else:
                pin_entry: dict = {"name": pin_name, "width": width}
                if bits and all(isinstance(b, str) for b in bits):
                    pin_entry["const"] = _format_const_bits(bits)
                in_pins.append(pin_entry)
                if pin_name.upper() not in _CLOCK_PIN_NAMES:
                    primary_width = max(primary_width, width)
                cell_connections.setdefault(nid, []).append((pin_name, bits))

        # Friendly title & subtitle
        clean_inst = _clean_name(cname)
        display_title = title
        subtitle = f"{primary_width}-bit" if primary_width > 1 else "1-bit"
        if kind == "reg" and out_signal_name:
            display_title = out_signal_name
            subtitle = f"{primary_width}-bit D-FF" if primary_width > 1 else "1-bit D-FF"
            summary = f"Register ({subtitle}) holding signal '{out_signal_name}'."
        elif kind == "submod" and clean_inst:
            subtitle = clean_inst
        elif kind == "arith":
            const_b = next((p["const"] for p in in_pins if p.get("const") and p["name"].upper() == "B"), None)
            if const_b is not None:
                subtitle = f"{primary_width}-bit ({badge} {const_b})"
                summary = f"{primary_width}-bit {title.lower()} ({badge} {const_b})."

        node = {
            "id": nid,
            "kind": kind,
            "title": display_title,
            "badge": badge,
            "subtitle": subtitle,
            "summary": summary,
            "inputs": in_pins,
            "outputs": out_pins,
            "col": 1,
        }
        nodes.append(node)
        node_by_id[nid] = node

    # 3. Build bundled bus edges
    edges: list[dict] = []
    seen_edges: set[tuple[str, str, str, str]] = set()

    def connect_sink(dst_id: str, dst_pin: str, bits: list) -> None:
        if not bits or all(isinstance(b, str) for b in bits):
            return
        grouped: dict[tuple[str, str], list[int]] = defaultdict(list)
        for b in bits:
            if isinstance(b, int) and b in bit_driver:
                drv = bit_driver[b]
                grouped[drv].append(b)
        for (src_id, src_pin), bit_list in grouped.items():
            key = (src_id, src_pin, dst_id, dst_pin)
            if key in seen_edges:
                continue
            seen_edges.add(key)
            label = _describe_bits(bit_list, bit_labels)
            is_clk = dst_pin.upper() in _CLOCK_PIN_NAMES or (
                len(bit_list) == 1 and "clk" in label.lower() and dst_pin.upper() in _CLOCK_PIN_NAMES
            )
            edges.append({
                "id": f"e{len(edges)}",
                "from": src_id,
                "from_pin": src_pin,
                "to": dst_id,
                "to_pin": dst_pin,
                "width": len(bit_list),
                "label": label,
                "is_clock": is_clk,
            })

    for nid, sink_list in cell_connections.items():
        for pin_name, bits in sink_list:
            connect_sink(nid, pin_name, bits)

    for oid in output_ids:
        onode = node_by_id[oid]
        connect_sink(oid, "IN", onode.get("_in_bits") or [])

    # 4. Left-to-right column layering (break only true feedback cycles at registers)
    adj_all: dict[str, list[str]] = defaultdict(list)
    for e in edges:
        if e["is_clock"] or e["from"] == e["to"]:
            continue
        adj_all[e["from"]].append(e["to"])

    def _can_reach(start: str, target: str) -> bool:
        stack = [start]
        seen = {start}
        while stack:
            cur = stack.pop()
            if cur == target:
                return True
            for nxt in adj_all.get(cur, ()):
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        return False

    incoming: dict[str, list[str]] = defaultdict(list)
    for e in edges:
        if e["is_clock"]:
            e["feedback"] = False
            continue
        is_fb = e["from"] == e["to"] or (
            node_by_id[e["from"]]["kind"] == "reg" and _can_reach(e["to"], e["from"])
        )
        e["feedback"] = is_fb
        if not is_fb:
            incoming[e["to"]].append(e["from"])

    memo: dict[str, int] = {}
    visiting: set[str] = set()

    def depth(nid: str) -> int:
        if nid in memo:
            return memo[nid]
        kind = node_by_id[nid]["kind"]
        if kind == "input":
            memo[nid] = 0
            return 0
        if nid in visiting:
            return 1
        visiting.add(nid)
        preds = incoming.get(nid) or []
        d = 1
        for p in preds:
            d = max(d, depth(p) + 1)
        visiting.discard(nid)
        memo[nid] = d
        return d

    max_inner_col = 1
    for node in nodes:
        if node["kind"] == "input":
            node["col"] = 0
        elif node["kind"] in {"output", "inout"}:
            continue
        else:
            c = depth(node["id"])
            node["col"] = c
            max_inner_col = max(max_inner_col, c)

    out_col = max_inner_col + 1
    for oid in output_ids:
        node_by_id[oid]["col"] = out_col

    # Strip private helper keys
    clean_nodes = []
    for n in nodes:
        clean_nodes.append({
            "id": n["id"],
            "kind": n["kind"],
            "title": n["title"],
            "badge": n["badge"],
            "subtitle": n["subtitle"],
            "summary": n["summary"],
            "inputs": n["inputs"],
            "outputs": n["outputs"],
            "col": n["col"],
        })

    # Compute summary counts
    counts = defaultdict(int)
    for n in clean_nodes:
        counts[n["kind"]] += 1

    return {
        "module": mod_name,
        "nodes": clean_nodes,
        "edges": edges,
        "columns": out_col + 1,
        "truncated": truncated,
        "total_cells": len(raw_cells),
        "summary": {
            "inputs": counts["input"],
            "outputs": counts["output"] + counts["inout"],
            "registers": counts["reg"],
            "logic": counts["arith"] + counts["mux"] + counts["cmp"] + counts["gate"] + counts["shift"] + counts["mem"],
            "submodules": counts["submod"],
        },
    }
