"""Unit tests for GitHub Releases update checking and installer asset selection."""

from __future__ import annotations

import urllib.error

import pytest

from nandland_studio import updater


def test_parse_version_and_is_newer() -> None:
    assert updater.parse_version("v0.1.0") == (0, 1, 0)
    assert updater.parse_version("0.2.1-beta") == (0, 2, 1)
    assert updater.is_newer("v0.2.0", "0.1.0") is True
    assert updater.is_newer("0.1.1", "0.1.0") is True
    assert updater.is_newer("0.1.0", "0.1.0") is False
    assert updater.is_newer("0.0.9", "0.1.0") is False
    assert updater.is_newer("1.0", "0.9.9") is True


def test_pick_release_asset_prefers_os_installer() -> None:
    assets = [
        {
            "name": "Nandland-Studio-windows-x64.zip",
            "browser_download_url": "https://github.com/russell-merrick/nandland-studio/releases/download/v0.2.0/Nandland-Studio-windows-x64.zip",
        },
        {
            "name": "Nandland-Studio-Setup.exe",
            "browser_download_url": "https://github.com/russell-merrick/nandland-studio/releases/download/v0.2.0/Nandland-Studio-Setup.exe",
        },
        {
            "name": "Nandland-Studio-macos-arm64.dmg",
            "browser_download_url": "https://github.com/russell-merrick/nandland-studio/releases/download/v0.2.0/Nandland-Studio-macos-arm64.dmg",
        },
        {
            "name": "Nandland-Studio-Linux-x64.tar.gz",
            "browser_download_url": "https://github.com/russell-merrick/nandland-studio/releases/download/v0.2.0/Nandland-Studio-Linux-x64.tar.gz",
        },
        {
            "name": "Nandland-Studio-Linux-x64.deb",
            "browser_download_url": "https://github.com/russell-merrick/nandland-studio/releases/download/v0.2.0/Nandland-Studio-Linux-x64.deb",
        },
    ]
    win = updater.pick_release_asset(assets, platform="win32")
    assert win is not None
    assert win["name"] == "Nandland-Studio-Setup.exe"

    mac = updater.pick_release_asset(assets, platform="darwin")
    assert mac is not None
    assert mac["name"] == "Nandland-Studio-macos-arm64.dmg"

    linux = updater.pick_release_asset(assets, platform="linux")
    assert linux is not None
    assert linux["name"] == "Nandland-Studio-Linux-x64.deb"


def test_trusted_download_url_checks() -> None:
    assert updater._is_trusted_download_url(
        "https://github.com/russell-merrick/nandland-studio/releases/download/v0.2.0/Nandland-Studio-Setup.exe"
    )
    assert updater._is_trusted_download_url(
        "https://objects.githubusercontent.com/github-production-release-asset-123/Setup.exe"
    )
    assert not updater._is_trusted_download_url("http://github.com/foo/Setup.exe")
    assert not updater._is_trusted_download_url("https://evil.example.com/Setup.exe")


def test_check_for_update_detects_newer_release(monkeypatch: pytest.MonkeyPatch) -> None:
    updater._cache["checked_at"] = 0.0
    updater._cache["data"] = None
    monkeypatch.setattr(updater, "__version__", "0.1.0")
    monkeypatch.setattr(updater.sys, "platform", "win32")
    monkeypatch.setattr(updater.sys, "frozen", True, raising=False)
    monkeypatch.setattr(
        updater,
        "_fetch_latest_release",
        lambda: {
            "tag_name": "v0.2.0",
            "html_url": "https://github.com/russell-merrick/nandland-studio/releases/tag/v0.2.0",
            "body": "Bug fixes and improvements.",
            "assets": [
                {
                    "name": "Nandland-Studio-Setup.exe",
                    "size": 42_000_000,
                    "browser_download_url": "https://github.com/russell-merrick/nandland-studio/releases/download/v0.2.0/Nandland-Studio-Setup.exe",
                }
            ],
        },
    )
    info = updater.check_for_update(force=True)
    assert info["ok"] is True
    assert info["update_available"] is True
    assert info["latest_version"] == "0.2.0"
    assert info["can_auto_install"] is True
    assert info["asset_name"] == "Nandland-Studio-Setup.exe"


def test_check_for_update_handles_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    updater._cache["checked_at"] = 0.0
    updater._cache["data"] = None

    def fail() -> dict:
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(updater, "_fetch_latest_release", fail)
    info = updater.check_for_update(force=True)
    assert info["ok"] is False
    assert info["update_available"] is False
    assert info["can_auto_install"] is False


def test_download_rejects_untrusted_host() -> None:
    with pytest.raises(ValueError, match="untrusted host"):
        updater.download_and_launch_installer("https://example.com/Setup.exe", "Setup.exe")


def test_should_start_maximized_reads_chromium_app_window_placement(tmp_path) -> None:
    import json

    from nandland_studio import main as studio_main

    # First launch (no Preferences file) -> maximized
    assert studio_main._should_start_maximized(tmp_path) is True

    prefs_path = tmp_path / "Default" / "Preferences"
    prefs_path.parent.mkdir(parents=True)

    # app_window_placement takes precedence over window_placement
    prefs_path.write_text(
        json.dumps(
            {
                "browser": {
                    "window_placement": {"maximized": False},
                    "app_window_placement": {"127.0.0.1_/": {"maximized": True}},
                }
            }
        ),
        encoding="utf-8",
    )
    assert studio_main._should_start_maximized(tmp_path) is True

    # Respects user explicitly un-maximizing the app window
    prefs_path.write_text(
        json.dumps(
            {
                "browser": {
                    "app_window_placement": {"127.0.0.1_/": {"maximized": False}},
                }
            }
        ),
        encoding="utf-8",
    )
    assert studio_main._should_start_maximized(tmp_path) is False

    # Falls back to window_placement_popup / window_placement
    prefs_path.write_text(
        json.dumps({"browser": {"window_placement_popup": {"maximized": True}}}),
        encoding="utf-8",
    )
    assert studio_main._should_start_maximized(tmp_path) is True

    prefs_path.write_text(
        json.dumps({"browser": {"window_placement": {"maximized": False}}}),
        encoding="utf-8",
    )
    assert studio_main._should_start_maximized(tmp_path) is False


def test_launch_studio_browser_maximizes_on_windows(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    from nandland_studio import main as studio_main

    captured: dict = {}
    maximized_pids: list[int] = []

    class DummyProc:
        pid = 4242

    def fake_popen(args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return DummyProc()

    class DummyStartupInfo:
        dwFlags = 0
        wShowWindow = 0

    monkeypatch.setattr(studio_main, "_browser_profile_dir", lambda: tmp_path)
    monkeypatch.setattr(studio_main.sys, "platform", "win32")
    monkeypatch.setattr(studio_main.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(studio_main.subprocess, "STARTUPINFO", DummyStartupInfo, raising=False)
    monkeypatch.setattr(studio_main.subprocess, "STARTF_USESHOWWINDOW", 1, raising=False)
    monkeypatch.setattr(studio_main, "_maximize_browser_window_win32", lambda pid: maximized_pids.append(pid))

    class ImmediateThread:
        def __init__(self, target, args=(), daemon=True):
            self._target = target
            self._args = args
            self.daemon = daemon

        def start(self):
            self._target(*self._args)

    monkeypatch.setattr(studio_main.threading, "Thread", ImmediateThread)

    studio_main._launch_studio_browser("msedge.exe", "http://127.0.0.1:8420")
    assert "--start-maximized" in captured["args"]
    si = captured["kwargs"].get("startupinfo")
    assert si is not None
    assert si.wShowWindow == 3
    assert maximized_pids == [4242]


def test_auto_exit_watcher_lifecycle() -> None:
    import asyncio

    from nandland_studio.server import AutoExitWatcher, Hub

    async def scenario() -> None:
        hub = Hub()
        watcher = AutoExitWatcher(hub, grace_s=0.05)
        exited: list[bool] = []
        watcher._trigger_exit = lambda: exited.append(True)  # type: ignore[method-assign]
        watcher._is_busy = lambda: False  # type: ignore[method-assign]

        # Disabled -> never exits
        watcher.on_connect()
        watcher.on_disconnect()
        await asyncio.sleep(0.08)
        assert exited == []

        # Enabled, reconnect cancels shutdown (e.g. page refresh)
        watcher.enabled = True
        watcher.on_connect()
        watcher.on_disconnect()
        await asyncio.sleep(0.02)
        watcher.on_connect()
        await asyncio.sleep(0.08)
        assert exited == []

        # Enabled, disconnect with no reconnect triggers exit
        watcher.on_disconnect()
        await asyncio.sleep(0.08)
        assert exited == [True]

    asyncio.run(scenario())


def test_telemetry_opt_out_and_payload(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    from nandland_studio import telemetry

    sent: list[tuple[str, dict]] = []
    monkeypatch.setattr(telemetry, "data_root", lambda: tmp_path)
    monkeypatch.setattr(telemetry, "DEFAULT_POSTHOG_KEY", "phc_test_key_123")
    monkeypatch.setattr(telemetry, "DEFAULT_POSTHOG_HOST", "https://us.i.posthog.com")
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.delenv("NANDLAND_STUDIO_NO_TELEMETRY", raising=False)
    monkeypatch.delenv("DO_NOT_TRACK", raising=False)
    monkeypatch.setattr(telemetry, "_post_json", lambda url, payload: sent.append((url, payload)))

    class ImmediateThread:
        def __init__(self, target, args=(), daemon=True):
            self._target = target
            self._args = args

        def start(self):
            self._target(*self._args)

    monkeypatch.setattr(telemetry.threading, "Thread", ImmediateThread)

    assert telemetry.is_enabled() is True
    telemetry.track("build", board="icesugar_pro", family="ecp5", language="verilog", ok=True)
    assert len(sent) == 1
    url, payload = sent[0]
    assert url == "https://us.i.posthog.com/capture/"
    assert payload["api_key"] == "phc_test_key_123"
    assert payload["event"] == "build"
    assert payload["distinct_id"]
    props = payload["properties"]
    assert props["board"] == "icesugar_pro"
    assert props["family"] == "ecp5"
    assert props["language"] == "verilog"
    assert props["ok"] is True
    assert props["$process_person_profile"] is False

    # Opt out persists and blocks future pings
    telemetry.set_enabled(False)
    assert telemetry.is_enabled() is False
    telemetry.track("app_launch")
    assert len(sent) == 1


def test_pick_release_asset_linux_arch_and_auto_install(monkeypatch: pytest.MonkeyPatch) -> None:
    assets = [
        {"name": "Nandland-Studio-Setup.exe", "browser_download_url": "https://github.com/r/Nandland-Studio-Setup.exe"},
        {"name": "Nandland-Studio-macOS-arm64.dmg", "browser_download_url": "https://github.com/r/Nandland-Studio-macOS-arm64.dmg"},
        {"name": "Nandland-Studio-Linux-x64.deb", "browser_download_url": "https://github.com/r/Nandland-Studio-Linux-x64.deb"},
        {"name": "Nandland-Studio-Linux-x64.tar.gz", "browser_download_url": "https://github.com/r/Nandland-Studio-Linux-x64.tar.gz"},
        {"name": "Nandland-Studio-Linux-arm64.deb", "browser_download_url": "https://github.com/r/Nandland-Studio-Linux-arm64.deb"},
        {"name": "Nandland-Studio-Linux-arm64.tar.gz", "browser_download_url": "https://github.com/r/Nandland-Studio-Linux-arm64.tar.gz"},
    ]
    assert updater.pick_release_asset(assets, platform="linux", machine="x86_64", package_format="deb")["name"] == "Nandland-Studio-Linux-x64.deb"
    assert updater.pick_release_asset(assets, platform="linux", machine="x86_64", package_format="tar.gz")["name"] == "Nandland-Studio-Linux-x64.tar.gz"
    assert updater.pick_release_asset(assets, platform="linux", machine="aarch64", package_format="deb")["name"] == "Nandland-Studio-Linux-arm64.deb"
    assert updater.pick_release_asset(assets, platform="linux", machine="aarch64", package_format="tar.gz")["name"] == "Nandland-Studio-Linux-arm64.tar.gz"

    monkeypatch.setattr(updater.sys, "frozen", True, raising=False)
    assert updater._can_auto_install_asset(
        "Nandland-Studio-macOS-arm64.dmg",
        "https://github.com/r/Nandland-Studio-macOS-arm64.dmg",
        plat="darwin",
    ) is True
    assert updater._can_auto_install_asset(
        "Nandland-Studio-Linux-x64.tar.gz",
        "https://github.com/r/Nandland-Studio-Linux-x64.tar.gz",
        plat="linux",
    ) is True
    monkeypatch.setattr(updater.shutil, "which", lambda cmd: f"/usr/bin/{cmd}" if cmd in {"pkexec", "apt-get"} else None)
    assert updater._can_auto_install_asset(
        "Nandland-Studio-Linux-x64.deb",
        "https://github.com/r/Nandland-Studio-Linux-x64.deb",
        plat="linux",
    ) is True


def test_pick_release_asset_rpm_appimage_flatpak_never_cross_install() -> None:
    def asset(name: str) -> dict:
        return {"name": name, "browser_download_url": f"https://github.com/r/{name}"}

    exts = ("deb", "tar.gz", "rpm", "AppImage", "flatpak")
    assets = [asset(f"Nandland-Studio-Linux-{arch}.{ext}") for arch in ("arm64", "x64") for ext in exts]
    for fmt, ext in (("rpm", "rpm"), ("appimage", "AppImage"), ("flatpak", "flatpak")):
        for machine, arch in (("x86_64", "x64"), ("aarch64", "arm64")):
            picked = updater.pick_release_asset(assets, platform="linux", machine=machine, package_format=fmt)
            assert picked is not None and picked["name"] == f"Nandland-Studio-Linux-{arch}.{ext}"
        # A release without this format must not fall back to a .deb or .tar.gz.
        others = [a for a in assets if not a["name"].endswith(ext)]
        assert updater.pick_release_asset(others, platform="linux", machine="x86_64", package_format=fmt) is None


def test_linux_package_format_reads_marker(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setattr(updater.sys, "executable", str(tmp_path / "NandlandStudio"))
    for fmt in ("deb", "rpm", "appimage", "flatpak"):
        (tmp_path / "package-format").write_text(fmt + "\n", encoding="utf-8")
        assert updater._linux_package_format() == fmt


def test_auto_install_support_per_linux_format(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    def can(name: str) -> bool:
        return updater._can_auto_install_asset(name, f"https://github.com/r/{name}", plat="linux")

    monkeypatch.setattr(updater.sys, "frozen", True, raising=False)
    monkeypatch.setattr(updater, "_rpm_install_command", lambda _path: "pkexec dnf install -y x")
    assert can("Nandland-Studio-Linux-x64.rpm") is True
    monkeypatch.setattr(updater, "_rpm_install_command", lambda _path: None)
    assert can("Nandland-Studio-Linux-x64.rpm") is False

    monkeypatch.delenv("APPIMAGE", raising=False)
    assert can("Nandland-Studio-Linux-x64.AppImage") is False
    image = tmp_path / "Studio.AppImage"
    image.write_bytes(b"")
    monkeypatch.setenv("APPIMAGE", str(image))
    assert can("Nandland-Studio-Linux-x64.AppImage") is True

    assert can("Nandland-Studio-Linux-x64.flatpak") is False
