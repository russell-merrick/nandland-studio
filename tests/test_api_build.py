"""Build API, simulation API, security middleware, studio socket, log parser, and packaging gates."""

import ast
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from nandland_studio.server import app
from nandland_studio.toolchain.parser import parse_errors, parse_stats
from nandland_studio.toolchain.paths import (
    build_dir,
    host_target,
    missing_tools,
    tool_env,
    tool_path,
    toolchain_root,
)

ROOT = Path(__file__).resolve().parents[1]


def _source(name: str) -> str:
    return (ROOT / "resources" / "templates" / name).read_text(encoding="utf-8")


def _require_tools(*, vhdl: bool = False) -> None:
    needed = ("yosys", "nextpnr-ice40", "icepack", "icetime")
    missing = missing_tools(needed)
    if missing:
        pytest.fail(
            f"Toolchain is not bundled. Missing {', '.join(missing)}. "
            f"Run: python scripts/bundle_toolchain.py --target {host_target()}"
        )
    if vhdl and missing_tools(("ghdl",)):
        pytest.skip(f"ghdl is not bundled on {host_target()}")


def test_index_static_and_websocket():
    with TestClient(app) as client:
        page = client.get("/")
        assert page.status_code == 200
        assert "Nandland Studio" in page.text
        assert "Synthesize" in page.text
        assert f'content="{app.state.token}"' in page.text
        for path in (
            "/static/app.js",
            "/static/styles.css",
            "/static/vendor/codemirror.min.js",
            "/static/manifest.webmanifest",
            "/static/icon-192.png",
            "/static/icon-512.png",
            "/favicon.ico",
        ):
            asset = client.get(path)
            assert asset.status_code == 200, path
        pinout = client.get("/api/pinout")
        assert pinout.status_code == 200
        pins = [pin for group in pinout.json()["groups"] for pin in group["pins"]]
        clock = next(pin for pin in pins if pin["port"] == "i_Clk")
        assert clock["pin"] == 15
        with client.websocket_connect(f"/ws/stream?token={app.state.token}") as socket:
            seen = {}
            for _ in range(8):
                message = socket.receive_json()
                seen[message.get("type")] = message
                if {"hello", "uart_status", "board"}.issubset(seen):
                    break
            assert seen["hello"] == {"type": "hello", "baud": 115200}
            assert "open" in seen["uart_status"]
            assert "detected" in seen["board"]
            socket.send_json({"type": "ping"})
            pong = None
            for _ in range(6):
                message = socket.receive_json()
                if message.get("type") == "pong":
                    pong = message
                    break
            assert pong == {"type": "pong"}


def test_localhost_security_blocks_missing_token_and_cross_origin(auth_headers):
    with TestClient(app) as client:
        # Missing token rejected on POST (including shutdown)
        no_tok = client.post("/api/project/files", json={"action": "list"})
        assert no_tok.status_code == 403
        no_tok_sd = client.post("/api/shutdown")
        assert no_tok_sd.status_code == 403
        # Cross-origin rejected even with token
        bad_origin = client.post(
            "/api/project/files",
            headers={**auth_headers, "Origin": "https://evil.example"},
            json={"action": "list"},
        )
        assert bad_origin.status_code == 403
        # Non-localhost Host rejected
        bad_host = client.get("/api/pinout", headers={"Host": "evil.example"})
        assert bad_host.status_code == 403
        # WebSocket without valid token rejected
        with pytest.raises(Exception):
            with client.websocket_connect("/ws/stream?token=wrong"):
                pass


def test_pll_build_aborts_before_the_toolchain(auth_headers):
    source = "module top(input i_Clk, output o_LED_1);\n  SB_PLL40_CORE pll(.REFERENCECLK(i_Clk));\nendmodule\n"
    with TestClient(app) as client:
        response = client.post(
            "/api/build",
            headers=auth_headers,
            json={"files": [{"name": "pll.v", "content": source}], "top": "top"},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert "VQ100" in body["message"]
    assert body["bin_size"] == 0


def test_parser_reads_nextpnr_and_icetime():
    log = """
blinky.v:4:10: error: syntax error
     ICESTORM_LC:     8/  1280     0%
     ICESTORM_RAM:     0/    16     0%
     SB_IO:     2/    96     2%
     SB_DFF                         24
     SB_DFFE                         1
Info: Max frequency for clock 'i_Clk': 80.00 MHz (PASS at 25.00 MHz)
Total path delay: 10.00 ns (100.50 MHz)
"""
    stats = parse_stats(log)
    assert stats["lut4_used"] == 8
    assert stats["bram_used"] == 0
    assert stats["io_used"] == 2
    assert stats["dff_used"] == 25
    assert stats["fmax_mhz"] == 100.50
    repeated = """
2.50. Printing statistics.
=== top ===
       99   SB_DFF
3. Printing statistics.
=== top ===
       25   SB_DFF
=== design hierarchy ===
       25   SB_DFF
"""
    assert parse_stats(repeated)["dff_used"] == 25
    errors = parse_errors(log)
    assert errors[0]["file"] == "blinky.v"
    assert errors[0]["line"] == 4
    assert errors[0]["column"] == 10


def test_spec_and_release_workflow_are_valid():
    spec_path = ROOT / "nandland_studio.spec"
    spec = spec_path.read_text(encoding="utf-8")
    ast.parse(spec)
    assert "exclude_binaries=True" in spec
    assert "COLLECT(" in spec
    assert 'f"toolchain/{TARGET}"' in spec or "toolchain/" in spec
    workflow = (ROOT / ".github" / "workflows" / "build_release.yml").read_text(encoding="utf-8")
    for token in (
        "windows-latest",
        "macos-latest",
        "windows-x64",
        "darwin-arm64",
        "bundle_toolchain.py",
        "codesign",
        "Nandland-Studio-Setup.exe",
        "Nandland-Studio-Windows-x64.zip",
        "Nandland-Studio-macOS-AppleSilicon.zip",
        "Nandland-Studio-macOS-arm64.dmg",
    ):
        assert token in workflow, token
    assert (ROOT / "installer" / "nandland_studio.iss").is_file()


def test_windows_toolchain_binaries_run():
    _require_tools()
    root = toolchain_root()
    env = tool_env()
    checks = [
        (tool_path("yosys"), ["-V"], {0}),
        (tool_path("nextpnr-ice40"), ["--version"], {0}),
        (tool_path("icepack"), [], {0, 1}),
        (tool_path("icetime"), ["-h"], {0, 1}),
    ]
    if not missing_tools(("ghdl",)):
        checks.insert(1, (tool_path("ghdl"), ["--version"], {0}))
    for path, args, codes in checks:
        completed = subprocess.run(
            [str(path), *args],
            cwd=root,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=60,
        )
        output = (completed.stdout or "") + (completed.stderr or "")
        assert completed.returncode in codes, f"{path.name} exit {completed.returncode}: {output[:400]}"
        assert output.strip(), path.name


def _build(files: list[dict], auth_headers: dict[str, str], top: str | None = "top") -> dict:
    _require_tools()
    with TestClient(app) as client:
        response = client.post(
            "/api/build",
            headers=auth_headers,
            json={"files": files, "top": top},
        )
    assert response.status_code == 200, response.text
    body = response.json()
    if not body["ok"]:
        tail = "\n".join(body.get("logs") or [])[-4000:]
        pytest.fail(f"{body['message']}\n{tail}")
    return body


def test_verilog_bitstream_and_icetime_timing(auth_headers):
    body = _build([{"name": "blinky_verilog.v", "content": _source("blinky_verilog.v")}], auth_headers)
    assert body["bin_size"] == 32220
    assert (build_dir() / "top.bin").stat().st_size == 32220
    assert (build_dir() / "timing.rpt").is_file()
    assert isinstance(body["stats"]["lut4_used"], int)
    assert 1 <= body["stats"]["lut4_used"] <= 1280
    assert isinstance(body["stats"]["fmax_mhz"], float)
    assert body["stats"]["fmax_mhz"] > 25.0
    assert body["timing"]["source"] == "icetime"
    assert body["timing"]["meets_timing"] is True
    assert body["timing"]["slack_ns"] > 0


def test_uart_loopback_with_pullup_and_sevenseg_templates_build(auth_headers):
    _require_tools()
    with TestClient(app) as client:
        uart_resp = client.post(
            "/api/build",
            headers=auth_headers,
            json={
                "files": [{"name": "uart_loopback.v", "content": _source("uart_loopback.v")}],
                "top": "top",
                "pullups": ["i_UART_RX"],
            },
        )
        assert uart_resp.status_code == 200
        uart_body = uart_resp.json()
        assert uart_body["ok"] is True, uart_body.get("message")
        assert uart_body["bin_size"] == 32220
        assert uart_body["timing"]["source"] == "icetime"
        assert "set_io -pullup yes i_UART_RX 73" in (build_dir() / "active_constraints.pcf").read_text(encoding="utf-8")

        if not missing_tools(("ghdl",)):
            seg_resp = client.post(
                "/api/build",
                headers=auth_headers,
                json={
                    "files": [{"name": "sevenseg_vhdl.vhd", "content": _source("sevenseg_vhdl.vhd")}],
                    "top": "top",
                },
            )
            assert seg_resp.status_code == 200
            seg_body = seg_resp.json()
            assert seg_body["ok"] is True, seg_body.get("message")
            assert seg_body["bin_size"] == 32220
            assert seg_body["timing"]["source"] == "icetime"


def test_vhdl_bitstream_and_icetime_timing(auth_headers):
    _require_tools(vhdl=True)
    body = _build([{"name": "blinky_vhdl.vhd", "content": _source("blinky_vhdl.vhd")}], auth_headers)
    assert body["bin_size"] == 32220
    assert (build_dir() / "timing.rpt").is_file()
    assert body["timing"]["source"] == "icetime"
    assert body["timing"]["meets_timing"] is True


def test_vhdl_multifile_out_of_order_build(auth_headers):
    _require_tools(vhdl=True)
    top_vhd = (
        "library ieee;\nuse ieee.std_logic_1164.all;\n"
        "entity top is port (i_Clk : in std_logic; o_LED_1 : out std_logic); end entity;\n"
        "architecture rtl of top is begin u_inv : entity work.inv port map (a => i_Clk, y => o_LED_1); end;\n"
    )
    sub_vhd = (
        "library ieee;\nuse ieee.std_logic_1164.all;\n"
        "entity inv is port (a : in std_logic; y : out std_logic); end entity;\n"
        "architecture rtl of inv is begin y <= not a; end;\n"
    )
    body = _build(
        [{"name": "top.vhd", "content": top_vhd}, {"name": "inv.vhd", "content": sub_vhd}],
        auth_headers,
        top=None,
    )
    assert body["bin_size"] == 32220
    assert body["top"] == "top"
    assert body["stats"]["dff_used"] == 0


def test_vhdl_simulation_generates_vcd(auth_headers):
    _require_tools(vhdl=True)
    with TestClient(app) as client:
        response = client.post(
            "/api/simulate",
            headers=auth_headers,
            json={
                "files": [{"name": "blinky_vhdl_tb.vhd", "content": _source("blinky_vhdl_tb.vhd")}],
                "stop_time_ns": 800,
            },
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True, body.get("message")
    assert body["simulator"] == "ghdl"
    names = [sig["short"] for sig in body["vcd"]["signals"]]
    assert "i_clk" in [n.lower() for n in names]
    assert body["vcd"]["end_time"] > 0


def test_build_returns_409_when_another_operation_holds_lock(auth_headers):
    import asyncio
    from nandland_studio import server

    async def run_check():
        async with server.build_lock:
            from httpx import ASGITransport, AsyncClient

            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
                resp = await client.post(
                    "/api/build",
                    headers=auth_headers,
                    json={"files": [{"name": "top.v", "content": _source("blinky_verilog.v")}]},
                )
                assert resp.status_code == 409

    asyncio.run(run_check())


def test_build_cancel_event_aborts_build():
    import asyncio
    from nandland_studio.toolchain.runner import build_project

    async def run_check():
        cancel = asyncio.Event()
        cancel.set()
        res = await build_project(
            [("blinky_verilog.v", _source("blinky_verilog.v"))],
            "top",
            build_dir(),
            cancel_event=cancel,
        )
        assert res.ok is False
        assert res.cancelled is True

    asyncio.run(run_check())
