""" Unit-tests for the computed channels of main_window.py MainWindow """

import pytest

# modules under test
from main_window import MainWindow

from .test_main_window import opened_names, write_csv
from .test_main_window_csv import accept_settings

# canutils dump with ExampleMessageRx of dbc/example_db.dbc from SA 100
CANUTILS_DUMP = "\n".join([
    "(1600000000.000000) can0 0DF00064#0102",
    "(1600000000.010000) can0 0DF00064#0203",
    "(1600000000.020000) can0 0DF00064#0301",
]) + "\n"

CSV_CHANNELS = [
    {"name": "Power", "expression": "{speed} * {torque}", "unit": "W",
     "description": "Mechanical power"},
    {"name": "Broken", "expression": "{missing}"},
]

J1939_CHANNELS = [
    {"name": "Double", "expression": "{RxSignal1} * 2", "unit": "",
     "description": ""},
]

@pytest.fixture(name="window")
def fixture_window(qtbot):
    """
    MainWindow with no file opened and computed channels of both modes in
    the settings
    """
    window = MainWindow()
    qtbot.addWidget(window)
    # pylint: disable=protected-access
    window._settings["simple_csv"]["computed"] = CSV_CHANNELS
    window._settings["j1939_dump"]["computed"] = J1939_CHANNELS
    window._settings["j1939_dump"]["db"] = ["dbc/example_db.dbc"]
    return window

def test_main_window_computed_csv(window, tmp_path, message_boxes):
    """
    Unit-test for the computed channels of a CSV file

    Check that the opened file gets the computed channels of Simple CSV
    reader mode: the available ones are in the list, the channels of J1939
    dump decoder mode are not
    """
    # pylint: disable=protected-access
    assert window.open_path(write_csv(tmp_path / "signals.csv",
                                      ["speed", "torque", "RxSignal1"]))
    plotter = window._plotter
    assert plotter.plot_vars == ["speed", "torque", "RxSignal1", "Power"]
    assert plotter.is_computed("Power")
    assert plotter.signal_info("Power").unit == "W"
    assert "Power" in opened_names(window)
    assert "Double" not in opened_names(window)
    assert not message_boxes.shown

def test_main_window_computed_j1939(window, tmp_path, message_boxes):
    """
    Unit-test for the computed channels of a J1939 dump

    Check that the decoded dump gets the computed channels of J1939 dump
    decoder mode only
    """
    # pylint: disable=protected-access
    window._settings["mode"] = "j1939_dump"
    path = tmp_path / "trace.log"
    path.write_text(CANUTILS_DUMP, encoding="utf-8")
    assert window.open_path(path), message_boxes.shown
    plotter = window._plotter
    assert plotter.plot_vars[-1] == "Double"
    assert not plotter.is_computed("Power")
    assert "Double" in opened_names(window)

def test_main_window_computed_reopen(window, tmp_path, monkeypatch):
    """
    Unit-test for the computed channels of a CSV file opened again

    Step 0: Open a CSV file and check that the computed channel is available
    Step 1: Change the scale of a column in the settings dialog and check
        that the file opened again has the computed channel computed with
        the scaled column
    Step 2: Refresh the file and check that the channel is still available
    """
    # pylint: disable=protected-access
    assert window.open_path(write_csv(tmp_path / "signals.csv",
                                      ["speed", "torque"]))
    assert window._plotter.is_computed("Power")

    accept_settings(monkeypatch, lambda settings:
                    setattr(settings.simple_csv, "scales", {"speed": 2.0}))
    window.settings_dialog_open()
    assert window._plotter.is_computed("Power")
    assert window._plotter._series("Power", False)["Power"].tolist() == \
           [0, 2, 8]

    window.file_refresh()
    assert window._plotter.is_computed("Power")
    assert "Power" in opened_names(window)
