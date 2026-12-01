"""Shared pytest fixtures: isolate projects/build storage from the live workspace."""

from __future__ import annotations

import pytest

from nandland_studio.server import app


@pytest.fixture(autouse=True)
def isolated_data_root(tmp_path, monkeypatch):
    """Redirect project_dir() and build_dir() into tmp_path for every test."""
    monkeypatch.setenv("NANDLAND_STUDIO_DATA", str(tmp_path))
    monkeypatch.delenv("GOBOARD_STUDIO_DATA", raising=False)
    return tmp_path


@pytest.fixture
def auth_headers() -> dict[str, str]:
    return {"X-Studio-Token": app.state.token}
