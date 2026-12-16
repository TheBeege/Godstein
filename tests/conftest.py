import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


import pytest


@pytest.fixture(autouse=True)
def _isolated_config(tmp_path, monkeypatch):
    """Never read or write the real user's default settings during tests."""
    monkeypatch.setenv("HEXMAP_CONFIG_DIR", str(tmp_path / "config"))


@pytest.fixture
def window(qtbot, monkeypatch):
    """A shown main window. Closing it never asks about unsaved changes."""
    from hexmap.ui.main_window import MainWindow

    w = MainWindow()
    monkeypatch.setattr(w, "_maybe_save", lambda: True)
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    return w
