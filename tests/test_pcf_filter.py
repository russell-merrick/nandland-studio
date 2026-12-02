"""Dynamic PCF filtering, module/port analysis, and the VQ100 PLL guard."""

from pathlib import Path

import pytest

from nandland_studio.toolchain.pcf_filter import (
    PllNotSupported,
    design_ports,
    detect_top,
    guard_pll,
    list_modules,
    master_pins,
    render_constraints,
    render_icetime_constraints,
    strip_comments,
    unmapped_ports,
    vhdl_ports,
)

ROOT = Path(__file__).resolve().parents[1]
MASTER = (ROOT / "resources" / "Go_Board_Master.pcf").read_text(encoding="utf-8")


def test_unused_pins_are_silenced_with_nowarn():
    source = (ROOT / "resources" / "templates" / "blinky_verilog.v").read_text(encoding="utf-8")
    used = design_ports([("blinky_verilog.v", source)])
    assert used == {"i_Clk", "o_LED_1"}
    text = render_constraints(used, MASTER)
    assert "set_io i_Clk 15" in text.splitlines()
    assert "set_io o_LED_1 56" in text.splitlines()
    assert "set_io -nowarn o_LED_2 57" in text.splitlines()
    assert "set_io -nowarn i_Switch_1 53" in text.splitlines()
    assert "set_io -nowarn o_VGA_HSync 26" in text.splitlines()
    for name, pin in master_pins(MASTER):
        if name in used:
            assert f"set_io -nowarn {name} {pin}" not in text
            assert f"set_io {name} {pin}" in text.splitlines()
        else:
            assert f"set_io -nowarn {name} {pin}" in text.splitlines()


def test_icetime_constraints_omit_flags_and_unused_pins():
    text = render_icetime_constraints({"i_Clk", "o_LED_1"}, MASTER)
    lines = [line for line in text.splitlines() if line.strip() and not line.startswith("#")]
    assert lines == ["set_io i_Clk 15", "set_io o_LED_1 56"]
    assert "-nowarn" not in text
    assert "-pullup" not in text


def test_pullups_render_only_for_active_pins_in_nextpnr_pcf():
    text = render_constraints({"i_Clk", "i_Switch_1", "o_LED_1"}, MASTER, pullups={"i_Switch_1", "i_Switch_2"})
    assert "set_io -pullup yes i_Switch_1 53" in text.splitlines()
    assert "set_io -nowarn i_Switch_2 51" in text.splitlines()
    assert "set_io i_Clk 15" in text.splitlines()


def test_vhdl_port_spelling_follows_the_design():
    source = (ROOT / "resources" / "templates" / "blinky_vhdl.vhd").read_text(encoding="utf-8")
    assert vhdl_ports(source) == {"i_Clk", "o_LED_1"}
    text = render_constraints({"i_clk", "o_led_1"}, MASTER)
    assert "set_io i_clk 15" in text.splitlines()
    assert "set_io o_led_1 56" in text.splitlines()
    assert "set_io -nowarn o_LED_1 56" not in text


def test_pll_primitive_is_rejected_and_comments_are_not():
    live = "module top(input i_Clk);\n  SB_PLL40_CORE pll(.REFERENCECLK(i_Clk));\nendmodule\n"
    with pytest.raises(PllNotSupported, match="VQ100"):
        guard_pll([("top.v", live)])
    guard_pll([("top.v", "module top(input i_Clk); // SB_PLL40_CORE stays in a comment\nendmodule\n")])
    guard_pll([("top.v", "module top(input i_Clk); /* SB_PLL40_PAD */ endmodule\n")])
    guard_pll([("top.vhd", "entity top is port (i_Clk : in std_logic); end;\n-- SB_PLL40_CORE\n")])


def test_strip_comments_preserves_string_literals():
    assert '"a // b"' in strip_comments('wire s = "a // b"; // real comment', "verilog")
    assert '"x -- y"' in strip_comments('constant s : string := "x -- y"; -- real comment', "vhdl")


def test_unmapped_ports_detects_typos_only():
    src = "module top(input i_Clk, output o_LED_1, output o_Led_99); endmodule\n"
    assert unmapped_ports([("top.v", src)], MASTER, top="top") == ["o_Led_99"]


def test_detect_top_infers_hierarchy_root():
    v_top = "module my_top(input i_Clk, output o_LED_1); child u0(.a(i_Clk), .y(o_LED_1)); endmodule\n"
    v_sub = "module child(input a, output y); assign y = a; endmodule\n"
    assert list_modules([("a.v", v_sub), ("b.v", v_top)], "verilog") == ["child", "my_top"]
    assert detect_top([("a.v", v_sub), ("b.v", v_top)], "verilog") == "my_top"

    vhdl_top = (
        "entity my_top is port (i_Clk : in std_logic; o_LED_1 : out std_logic); end;\n"
        "architecture rtl of my_top is begin u0: entity work.helper port map(a => i_Clk, y => o_LED_1); end;\n"
    )
    vhdl_sub = "entity helper is port (a : in std_logic; y : out std_logic); end;\n"
    assert detect_top([("top.vhd", vhdl_top), ("helper.vhd", vhdl_sub)], "vhdl") == "my_top"


def test_master_pcf_matches_the_go_board():
    pins = dict(master_pins(MASTER))
    assert pins["i_Clk"] == "15"
    assert pins["o_LED_4"] == "60"
    assert pins["i_Switch_4"] == "52"
    assert pins["o_Segment1_A"] == "3"
    assert pins["o_Segment2_G"] == "96"
    assert pins["i_UART_RX"] == "73"
    assert pins["o_UART_TX"] == "74"
    assert pins["o_VGA_Blu_2"] == "42"
    assert pins["io_PMOD_1"] == "65"
    assert pins["io_PMOD_10"] == "81"
    assert len(pins) == 44


def test_custom_pcf_preserves_pullups_comments_and_directives():
    custom = (
        "# Custom board pins\n"
        "set_io my_clk 15 # 25 MHz\n"
        "set_io -pullup yes my_btn 53\n"
        "set_io my_led 56\n"
        "set_frequency my_clk 25\n"
    )
    assert dict(master_pins(custom)) == {"my_clk": "15", "my_btn": "53", "my_led": "56"}
    rendered = render_constraints({"my_clk", "my_btn"}, custom)
    lines = rendered.splitlines()
    assert "set_io my_clk 15" in lines
    assert "set_io -pullup yes my_btn 53" in lines
    assert "set_io -nowarn my_led 56" in lines
    assert "set_frequency my_clk 25" in lines

    icetime = render_icetime_constraints({"my_clk", "my_btn"}, custom)
    icetime_lines = [l for l in icetime.splitlines() if l.strip() and not l.startswith("#")]
    assert icetime_lines == ["set_io my_clk 15", "set_io my_btn 53"]
