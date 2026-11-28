""" Common fixtures for all types of tests """

import os

import pytest
import pandas as pd
from PyQt6.QtWidgets import QMessageBox

from settings_dialog import AppearanceSettings, CursorSettings, SettingsData, \
                            SimpleCsvSettings, J1939DumpSettings

@pytest.fixture(autouse=True)
def isolate_user_settings(tmp_path, monkeypatch):
    """
    Redirect settings of the current user into a temporary directory, so that
    tests neither depend on nor change the real user settings
    """
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "appdata"))

class MessageBoxes:
    """
    Non-blocking replacement of the modal QMessageBox static functions. Keeps
    the shown messages and answers questions with 'answer'
    """

    def __init__(self) -> None:
        self.shown: list[tuple[str, str]] = []
        self.answer = QMessageBox.StandardButton.No

    def kinds(self) -> list[str]:
        """
        Gets the kinds of the shown messages ("warning", "question", ...)
        """
        return [kind for kind, _ in self.shown]

    def stub(self, kind: str):
        """
        Gets a replacement of QMessageBox.'kind'() static function
        """
        def show(_parent, _title, text, *_args, **_kwargs):
            self.shown.append((kind, text))
            if kind == "question":
                return self.answer
            return QMessageBox.StandardButton.Ok
        return show

@pytest.fixture
def message_boxes(monkeypatch):
    """
    Replace modal message boxes with non-blocking stubs, otherwise they block
    the test forever. Returns the MessageBoxes with the shown messages
    """
    boxes = MessageBoxes()
    for kind in ("information", "warning", "critical", "question"):
        monkeypatch.setattr(QMessageBox, kind, boxes.stub(kind))
    return boxes

@pytest.fixture
def setup_plot_item_list():
    """
    Generate list with some signal names
    """
    return ["sig1", "sig2", "sig3"]

@pytest.fixture
def setup_j1939_dump_file(tmp_path):
    """
    Generate temporary .csv file with some J1939 dump data
    """
    path = str(tmp_path / "test_j1939_dump.csv")
    pd.DataFrame({
        "timestamp":      list(range(0, 20000)),
        "arbitration_id": ["0xdf00064", "0x55064f9"] * 10000,
        "extended":       [1] * 20000,
        "remote":         [0] * 20000,
        "error":          [0] * 20000,
        "dlc":            [2] * 20000,
        "data":           ["AAAAAAAAAAA="] * 20000
    }).to_csv(path, index=False)
    yield path
    os.remove(path)

@pytest.fixture
def setup_settings_data():
    """
    Generate sample settings data
    """
    return SettingsData(
        "simple_csv",
        AppearanceSettings(
            CursorSettings(
                "dashed",
                0.75,
                "magenta"
            ),
            "default",
            "solid",
            1.0,
            False,
            False
        ),
        SimpleCsvSettings(
            ";",
            "timestamp",
            {}
        ),
        J1939DumpSettings(
            "hex",
            True,
            []
        )
    )
