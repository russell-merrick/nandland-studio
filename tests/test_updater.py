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
