"""Project files, named workspaces, pinout metadata, and UART bridge checks."""

import asyncio
import re
from pathlib import Path

from fastapi.testclient import TestClient

from nandland_studio.server import app
from nandland_studio.toolchain.paths import project_dir


def test_delete_rename_and_projects_crud(auth_headers):
    path = project_dir() / "zz_api_delete.v"
    path.write_text("module zz_api_delete;\nendmodule\n", encoding="utf-8")
    with TestClient(app) as client:
        # New file + rename + delete
        created = client.post(
            "/api/project/files",
            headers=auth_headers,
            json={"action": "new", "name": "fresh.v"},
        )
        assert created.status_code == 200
        assert created.json()["ok"] is True

        renamed = client.post(
            "/api/project/files",
            headers=auth_headers,
            json={"action": "rename", "name": "fresh.v", "new_name": "renamed.v"},
        )
        assert renamed.status_code == 200
        assert (project_dir() / "renamed.v").is_file()

        removed = client.post(
            "/api/project/files",
            headers=auth_headers,
            json={"action": "delete", "name": path.name},
        )
        assert removed.status_code == 200
        assert removed.json()["ok"] is True
        assert not path.exists()

        missing = client.post(
            "/api/project/files",
            headers=auth_headers,
            json={"action": "delete", "name": path.name},
        )
        assert missing.status_code == 404

        escaped = client.post(
            "/api/project/files",
            headers=auth_headers,
            json={"action": "delete", "name": "../secret.v"},
        )
        assert escaped.status_code == 400

        # Named project create & delete
        p_new = client.post(
            "/api/project/files",
            headers=auth_headers,
            json={"action": "create_project", "name": "uart_lab"},
        )
        assert p_new.status_code == 200
        assert "uart_lab" in p_new.json()["projects"]

        p_meta = client.post(
            "/api/project/files",
            headers=auth_headers,
            json={"action": "meta", "project": "uart_lab", "top": "my_top", "pullups": ["i_Switch_1"], "board": "icestick"},
        )
        assert p_meta.status_code == 200
        assert p_meta.json()["meta"] == {"top": "my_top", "pullups": ["i_Switch_1"], "board": "icestick"}

        p_del = client.post(
            "/api/project/files",
            headers=auth_headers,
            json={"action": "delete_project", "name": "uart_lab"},
        )
        assert p_del.status_code == 200
        assert "uart_lab" not in p_del.json()["projects"]


def test_pinout_greys_out_unused_and_flags_unmapped_ports(auth_headers):
    source = "module top(input wire i_clk, output reg o_LED_1, output wire o_Typo_Pin); endmodule\n"
    with TestClient(app) as client:
        response = client.post(
            "/api/pinout",
            headers=auth_headers,
            json={"files": [{"name": "top.v", "content": source}]},
        )
    assert response.status_code == 200
    body = response.json()
    pins = [pin for group in body["groups"] for pin in group["pins"]]
    by_name = {pin["port"]: pin["used"] for pin in pins}
    assert by_name["i_Clk"] is True
    assert by_name["o_LED_1"] is True
    assert by_name["o_LED_2"] is False
    assert by_name["i_UART_RX"] is False
    assert body["modules"] == ["top"]
    assert body["detected_top"] == "top"
    assert body["unmapped"] == ["o_Typo_Pin"]


def test_board_figure_marks_every_master_pin():
    root = Path(__file__).resolve().parents[1]
    pcf = (root / "resources" / "Go_Board_Master.pcf").read_text(encoding="utf-8")
    html = (root / "src" / "nandland_studio" / "web" / "index.html").read_text(encoding="utf-8")
    names = re.findall(r"^set_io\s+(\w+)\s+\d+", pcf, flags=re.M)
    missing = [name for name in names if f'data-port="{name}"' not in html]
    assert names
    assert missing == []


def test_uart_rate_can_change_and_rejects_unknown_rates():
    from nandland_studio.serial_bridge.uart_ws import UartBridge

    class Hub:
        def __init__(self):
            self.messages = []

        async def broadcast(self, message):
            self.messages.append(message)

    hub = Hub()
    bridge = UartBridge(hub)
    asyncio.run(bridge.set_baud(9600))
    assert bridge.baud == 9600
    assert hub.messages[-1]["type"] == "uart_status"
    assert hub.messages[-1]["open"] is False
    assert hub.messages[-1]["baud"] == 9600
    try:
        asyncio.run(bridge.set_baud(12345))
    except ValueError:
        pass
    else:
        raise AssertionError("unknown rate was accepted")
    assert bridge.baud == 9600


def test_nandland_tutorial_packs_load_build_and_simulate(auth_headers):
    with TestClient(app) as client:
        tpl_resp = client.post("/api/project/files", headers=auth_headers, json={"action": "templates"})
        assert tpl_resp.status_code == 200
        templates = tpl_resp.json()["templates"]
        tutorials = [t for t in templates if t.get("category") == "tutorial"]
        assert len(tutorials) == 24
        assert sum(1 for t in tutorials if t["language"] == "verilog") == 12
        assert sum(1 for t in tutorials if t["language"] == "vhdl") == 12

        # Load multi-file VHDL Debounce tutorial (design + testbench together)
        load_resp = client.post(
            "/api/project/files",
            headers=auth_headers,
            json={"action": "template", "template": "tut_04_debounce_vhd", "replace": True},
        )
        assert load_resp.status_code == 200
        loaded = load_resp.json()
        assert loaded["name"] == "Debounce_Project_Top.vhd"
        assert len(loaded["files"]) == 4

        # Pinout ignores *_TB.vhd and maps the real design cleanly
        pin_resp = client.post(
            "/api/pinout",
            headers=auth_headers,
            json={"files": loaded["files"], "board": "goboard"},
        )
        assert pin_resp.status_code == 200
        pin_body = pin_resp.json()
        assert pin_body["detected_top"] == "Debounce_Project_Top"
        assert pin_body["unmapped"] == []

        # Synthesize & simulate VHDL tutorial when ghdl is bundled on this platform
        from nandland_studio.toolchain.paths import missing_tools

        if not missing_tools(("ghdl",)):
            build_resp = client.post(
                "/api/build",
                headers=auth_headers,
                json={"files": loaded["files"], "board": "goboard"},
            )
            assert build_resp.status_code == 200
            build_body = build_resp.json()
            assert build_body["ok"] is True, build_body.get("message")
            assert build_body["top"] == "Debounce_Project_Top"

            # Simulate auto-selects Debounce_Filter_TB and captures signals
            sim_resp = client.post(
                "/api/simulate",
                headers=auth_headers,
                json={"files": loaded["files"], "stop_time_ns": 500},
            )
            assert sim_resp.status_code == 200
            sim_body = sim_resp.json()
            assert sim_body["ok"] is True, sim_body.get("message")
            assert sim_body["top"] == "Debounce_Filter_TB"
            assert len(sim_body["vcd"]["signals"]) >= 4
