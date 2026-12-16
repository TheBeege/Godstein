import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


import pytest


@pytest.fixture(autouse=True)
def _isolated_config(tmp_path, monkeypatch):
    """Never read or write the real user's default settings during tests."""
    monkeypatch.setenv("HEXMAP_CONFIG_DIR", str(tmp_path / "config"))
