"""Unit tests for VCD parsing, diagnostics/timing parser, frozen paths, and UART thread safety."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from nandland_studio.serial_bridge.uart_ws import UartBridge
from nandland_studio.toolchain.parser import (
    build_vhdl_source_map,
    parse_diagnostics,
    parse_stats,
    parse_timing_report,
)
from nandland_studio.toolchain.paths import data_root, project_dir, validate_project_name
from nandland_studio.toolchain.vcd import parse_vcd


def test_vcd_parser_handles_scalars_buses_scopes_and_timescale():
    vcd_text = """
$timescale
  1 fs
$end
$scope module standard $end
$upscope $end
$scope module tb $end
$var reg 1 ! clk $end
$var reg 4 " cnt[3:0] $end
$upscope $end
$enddefinitions $end
#0
0!
b0000 "
#20000000
1!
b0001 "
#40000000
0!
#60000000
1!
b0010 "
"""
    parsed = parse_vcd(vcd_text)
    assert parsed["timescale"] == "1 fs"
    assert parsed["display_unit"] == "ns"
    assert parsed["end_time"] == 60_000_000
    assert len(parsed["signals"]) == 2
    clk, cnt = parsed["signals"]
    assert clk["name"] == "tb.clk"
    assert clk["width"] == 1
    assert clk["changes"] == [[0, "0"], [20_000_000, "1"], [40_000_000, "0"], [60_000_000, "1"]]
    assert cnt["name"] == "tb.cnt[3:0]"
    assert cnt["width"] == 4
    assert cnt["changes"][-1] == [60_000_000, "0010"]


def test_parser_reports_zero_flip_flops_for_combinational_design():
    log = """
2.50. Printing statistics.
=== top ===
        2 wires
        1 SB_LUT4
     ICESTORM_LC:     1/  1280     0%
     ICESTORM_RAM:    0/    16     0%
     SB_IO:           2/    96     2%
"""
    stats = parse_stats(log)
    assert stats["lut4_used"] == 1
    assert stats["dff_used"] == 0


def test_parser_captures_warnings_and_remaps_synthesized_vhdl():
    vhdl_v = """module top(input i_Clk, output o_LED_1);
  /*# C:/proj/blinky_vhdl.vhd:15:10 */
  assign o_LED_1 = missing_sig;
endmodule
"""
    source_map = build_vhdl_source_map(vhdl_v)
    log = """
C:/proj/synthesized_vhdl.v:3: Warning: Identifier `\\missing_sig' is implicitly declared.
Warning: Wire top.\\foo is used but has no driver.
Warnings: 2 unique messages, 2 total
C:/proj/top.v:7:12: error: syntax error
"""
    diags = parse_diagnostics(log, source_map=source_map)
    assert len(diags["errors"]) == 1
    assert diags["errors"][0]["file"] == "top.v"
    assert diags["errors"][0]["line"] == 7
    assert len(diags["warnings"]) == 2
    assert diags["warnings"][0]["file"] == "blinky_vhdl.vhd"
    assert diags["warnings"][0]["line"] == 15
    assert diags["warnings"][1]["file"] is None
    assert "no driver" in diags["warnings"][1]["message"]


def test_parse_timing_report_extracts_slack_levels_and_path():
    report = """
icetime topological timing analysis report
==========================================

Resolvable net names on path:
     0.640 ns ..  1.229 ns counter[0]
     1.615 ns ..  1.615 ns counter_mid
                  lcout -> counter[23]

Total number of logic levels: 24
Total path delay: 5.14 ns (194.72 MHz)
"""
    timing = parse_timing_report(report, target_mhz=25.0)
    assert timing is not None
    assert timing["delay_ns"] == 5.14
    assert timing["fmax_mhz"] == 194.72
    assert timing["slack_ns"] == pytest.approx(34.86, abs=0.01)
    assert timing["meets_timing"] is True
    assert timing["logic_levels"] == 24
    assert timing["start_net"] == "counter[0]"
    assert timing["end_net"] == "counter[23]"
    assert len(timing["path_nets"]) == 2


def test_frozen_data_root_avoids_executable_directory(monkeypatch, tmp_path):
    monkeypatch.delenv("NANDLAND_STUDIO_DATA", raising=False)
    monkeypatch.delenv("GOBOARD_STUDIO_DATA", raising=False)
    monkeypatch.setattr("sys.frozen", True, raising=False)
    fake_exe = tmp_path / "ProgramFiles" / "NandlandStudio" / "NandlandStudio.exe"
    monkeypatch.setattr("sys.executable", str(fake_exe))
    resolved = data_root()
    assert resolved != fake_exe.parent


def test_project_name_validation_rejects_traversal():
    assert validate_project_name("my_proj-1") == "my_proj-1"
    for bad in ("", "../escape", "a/b", ".hidden", "has space"):
        with pytest.raises(ValueError):
            validate_project_name(bad)
    assert project_dir("lab1").is_dir()


def test_uart_bridge_handles_write_errors_and_pause_cleanly():
    class FakeHub:
        def __init__(self) -> None:
            self.messages: list[dict] = []

        async def broadcast(self, message: dict) -> None:
            self.messages.append(message)

    class BrokenSerial:
        def write(self, _data: bytes) -> None:
            raise OSError("device unplugged")

        def close(self) -> None:
            return None

    hub = FakeHub()
    bridge = UartBridge(hub)
    bridge.serial = BrokenSerial()
    bridge.port = "COM9"

    async def scenario():
        await bridge.write_text("hi\n")
        assert bridge.serial is None
        assert any(m.get("type") == "uart_status" and m.get("open") is False for m in hub.messages)
        assert any(m.get("type") == "log" and "UART write failed" in m.get("line", "") for m in hub.messages)
        await bridge.set_paused(True)
        assert bridge.status_message()["paused"] is True
        await bridge.set_paused(False)
        assert bridge.status_message()["paused"] is False

    asyncio.run(scenario())
