""" Unit-tests for the Simple CSV reader settings of main_window.py MainWindow """

from types import SimpleNamespace

import pytest
from PyQt6.QtWidgets import QDialog

# modules under test
from main_window import MainWindow

from .test_main_window import SIGNALS, fake_plotter, write_csv

@pytest.fixture(name="window")
def fixture_window(qtbot):
    """
    MainWindow with no file opened
    """
    window = MainWindow()
    qtbot.addWidget(window)
    return window

def accept_settings(monkeypatch, change) -> None:
    """
    Replaces the settings dialog with one accepted at once with the settings
    changed by change(settings)
    """
    def dialog(settings):
        change(settings)
        return SimpleNamespace(exec=lambda: QDialog.DialogCode.Accepted,
                               get_settings=lambda: settings)
    monkeypatch.setattr("settings_dialog.SettingsDialog", dialog)

def count_refreshes(window: MainWindow, monkeypatch) -> list[None]:
    """
    Counts the calls of window.file_refresh(): returns the list getting an
    item for each call
    """
    calls = []
    refresh = window.file_refresh
    def counted():
        calls.append(None)
        refresh()
    monkeypatch.setattr(window, "file_refresh", counted)
    return calls

def timestamps(window: MainWindow, var: str) -> list[float]:
    """
    Gets the timestamps of 'var' of the file opened in 'window'
    """
    # pylint: disable-next=protected-access
    return list(window._plotter._get_series(var).iloc[:, 0])

def test_main_window_timestamp_unit(window, tmp_path, message_boxes):
    """
    Unit-test for the timestamp unit of the Simple CSV reader

    Check that MainWindow passes the unit of its settings to the plotter: the
    timestamps are converted into seconds
    """
    # pylint: disable=protected-access
    window._settings["simple_csv"]["timestamp_unit"] = "ms"
    assert window.open_path(write_csv(tmp_path / "signals.csv", ["speed"]))
    assert window._plotter.time_unit == "s"
    assert timestamps(window, "speed") == pytest.approx([0.0, 0.001, 0.002])
    assert not message_boxes.shown

@pytest.mark.parametrize("key, value", [
    ("delimiter", ","),
    ("timestamp", "speed"),
    ("timestamp_unit", "ms"),
    ("scales", {"speed": 2.0}),
])
# pylint: disable-next=too-many-arguments,too-many-positional-arguments
def test_main_window_csv_settings_reopen(key, value, window, tmp_path,
                                         monkeypatch, qtbot):
    """
    Unit-test for the changed Simple CSV reader settings of an opened file

    Step 0: Open a CSV file and plot all its signals
    Step 1: Change the setting 'key' in the settings dialog and check that
        the file is opened again with it, as by Refresh, while the plot
        window stays open
    """
    # pylint: disable=protected-access
    assert window.open_path(write_csv(tmp_path / "signals.csv",
                                      ["speed", "torque"]))
    window._plot_items.select_all()
    window.plot()
    plot_window = window._plot_windows["Plot: [['speed', 'torque']]"]
    qtbot.addWidget(plot_window)
    plotter = window._plotter
    refreshes = count_refreshes(window, monkeypatch)

    accept_settings(monkeypatch, lambda settings:
                    setattr(settings.simple_csv, key, value))
    window.settings_dialog_open()
    assert window._settings["simple_csv"][key] == value
    assert len(refreshes) == 1
    assert window._ready
    assert window._plotter is not plotter
    assert window._plotter.is_opened
    if key == "timestamp_unit":
        assert window._plotter.time_unit == "s"
    elif key == "scales":
        assert window._plotter._get_series("speed")["speed"].tolist() == \
               [0, 2, 4]
    assert list(window._plot_windows.values()) == [plot_window]
    assert plot_window.isVisible()

def test_main_window_csv_settings_unchanged(window, tmp_path, monkeypatch):
    """
    Unit-test for the settings dialog without changes of the Simple CSV
    reader settings

    Step 0: Accept the settings dialog without changes while a CSV file is
        opened and check that the file is not opened again
    Step 1: Change another setting and check that the file is not opened
        again
    Step 2: Close the file, change the timestamp unit and check that nothing
        is opened
    """
    # pylint: disable=protected-access
    assert window.open_path(write_csv(tmp_path / "signals.csv", ["speed"]))
    plotter = window._plotter
    refreshes = count_refreshes(window, monkeypatch)

    accept_settings(monkeypatch, lambda settings: None)
    window.settings_dialog_open()
    accept_settings(monkeypatch, lambda settings:
                    setattr(settings.appearance, "drawstyle", "steps"))
    window.settings_dialog_open()
    assert window._settings["plot"]["drawstyle"] == "steps"
    assert not refreshes
    assert window._plotter is plotter

    window.file_close()
    accept_settings(monkeypatch, lambda settings:
                    setattr(settings.simple_csv, "timestamp_unit", "s"))
    window.settings_dialog_open()
    assert window._settings["simple_csv"]["timestamp_unit"] == "s"
    assert not refreshes
    assert not window._ready

def test_main_window_csv_settings_j1939(window, monkeypatch):
    """
    Unit-test for the changed Simple CSV reader settings in the J1939 dump
    decoder mode

    Check that the opened dump is not opened again, while the settings are
    saved
    """
    # pylint: disable=protected-access
    window._settings["mode"] = "j1939_dump"
    window._ready = True
    window._plotter = fake_plotter(SIGNALS)
    window.file_refresh()
    plotter = window._plotter
    refreshes = count_refreshes(window, monkeypatch)

    accept_settings(monkeypatch, lambda settings:
                    setattr(settings.simple_csv, "timestamp_unit", "us"))
    window.settings_dialog_open()
    assert window._settings["simple_csv"]["timestamp_unit"] == "us"
    assert window._settings["mode"] == "j1939_dump"
    assert not refreshes
    assert window._plotter is plotter
