"""Unit tests for Linux target detection, toolchain classification, and tarball packaging."""

from __future__ import annotations

import importlib.util
import tarfile
from pathlib import Path

import pytest

from nandland_studio.toolchain import paths

ROOT = Path(__file__).resolve().parents[1]


def _load_script(name: str):
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_host_target_linux(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths.platform, "system", lambda: "Linux")
    monkeypatch.setattr(paths.platform, "machine", lambda: "x86_64")
    assert paths.host_target() == "linux-x64"

    monkeypatch.setattr(paths.platform, "machine", lambda: "aarch64")
    assert paths.host_target() == "linux-arm64"


def test_bundle_toolchain_linux_classify() -> None:
    bundler = _load_script("bundle_toolchain")
    assert "linux-x64" in bundler.TARGETS
    assert "linux-arm64" in bundler.TARGETS

    assert bundler.classify("oss-cad-suite/bin/yosys", "linux-x64") == "bin/yosys"
    assert bundler.classify("oss-cad-suite/libexec/yosys", "linux-x64") == "libexec/yosys"
    assert bundler.classify("oss-cad-suite/lib/yosys-abc", "linux-x64") == "lib/yosys-abc"
    assert bundler.classify("oss-cad-suite/libexec/ghdl1-llvm", "linux-x64") == "libexec/ghdl1-llvm"
    assert bundler.classify("oss-cad-suite/lib/libpython3.11.so.1.0", "linux-x64") == "lib/libpython3.11.so.1.0"
    assert bundler.classify("oss-cad-suite/lib/ghdl/v08/ieee/std_logic_1164.o", "linux-x64") == "lib/ghdl/v08/ieee/std_logic_1164.o"
    assert bundler.classify("oss-cad-suite/share/yosys/ice40/cells_sim.v", "linux-x64") == "share/yosys/ice40/cells_sim.v"


def test_build_linux_tarball(tmp_path: Path) -> None:
    pkg = _load_script("build_linux_packages")
    bundle = tmp_path / "NandlandStudio"
    bundle.mkdir()
    (bundle / "NandlandStudio").write_bytes(b"#!/bin/sh\n")

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    tar_path = pkg.build_tarball(bundle, "amd64", out_dir)
    assert tar_path.name == "Nandland-Studio-Linux-x64.tar.gz"
    assert tar_path.is_file()

    with tarfile.open(tar_path, "r:gz") as tar:
        names = set(tar.getnames())
    assert "Nandland-Studio-Linux-x64/NandlandStudio/NandlandStudio" in names
    assert "Nandland-Studio-Linux-x64/install.sh" in names
    assert "Nandland-Studio-Linux-x64/nandland-studio.desktop" in names
    assert "Nandland-Studio-Linux-x64/99-nandland-studio.rules" in names
    assert "Nandland-Studio-Linux-x64/nandland-studio.png" in names
