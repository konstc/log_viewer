""" Integration tests for opening files by MainWindow.open_path() """

import json

import pytest
from PyQt6.QtWidgets import QMessageBox

# modules under test
from main_window import MainWindow
from utils import get_user_settings_path

# canutils dump with ExampleMessageRx from SA 100 and SA 101
CANUTILS_DUMP = "\n".join([
    "(1600000000.000000) can0 0DF00064#0102",
    "(1600000000.010000) can0 0DF00065#0203",
    "(1600000000.020000) can0 0DF00064#0301",
]) + "\n"

@pytest.mark.parametrize("name", ["trace.log", "TRACE.LOG"])
def test_open_path_switch_mode(name, tmp_path, qtbot, message_boxes):
    """
    Integration test for opening a J1939 dump in Simple CSV reader mode

    Step 0: Instantiate a MainWindow in Simple CSV reader mode with a
        database configured
    Step 1: Open a canutils dump and answer Yes to the mode switch question
    Step 2: Check that the mode is switched and saved, and the dump is
        decoded by the import dialog
    Step 3: Check that only signals with a value table in the database have
        tooltips in the list
    """
    path = tmp_path / name
    path.write_text(CANUTILS_DUMP, encoding="utf-8")
    window = MainWindow()
    qtbot.addWidget(window)
    # pylint: disable=protected-access
    window._settings["j1939_dump"]["db"] = ["dbc/example_db.dbc"]
    message_boxes.answer = QMessageBox.StandardButton.Yes

    assert window.open_path(path), message_boxes.shown
    assert message_boxes.kinds() == ["question"]
    assert window._settings["mode"] == "j1939_dump"
    assert window._file == str(path)
    assert sorted(window._plotter.plot_vars) == [
        "can0.SA100.PDU2.GE0.ExampleMessageRx.RxSignal1",
        "can0.SA100.PDU2.GE0.ExampleMessageRx.RxSignal2",
        "can0.SA101.PDU2.GE0.ExampleMessageRx.RxSignal1",
        "can0.SA101.PDU2.GE0.ExampleMessageRx.RxSignal2",
    ]
    items = window._plot_items._items
    # pylint: enable=protected-access
    saved = json.loads(get_user_settings_path().read_text(encoding="utf-8"))
    assert saved["mode"] == "j1939_dump"

    prefix = "can0.SA100.PDU2.GE0.ExampleMessageRx."
    assert "Fault4" in items[prefix + "RxSignal2"].toolTip()
    assert items[prefix + "RxSignal1"].toolTip() == ""
