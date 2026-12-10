""" Unit-tests for spectra plotted from main_window.py MainWindow """

import json
from types import SimpleNamespace

import pytest
from PyQt6.QtWidgets import QDialog

from plotter import PlotterPlotError, SpectrumOptions
from settings_dialog import SpectrumSettings
from utils import get_user_settings_path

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

def test_main_window_spectrum_settings(window, monkeypatch):
    """
    Unit-test for the spectrum settings of MainWindow

    Step 0: Plot all signals of a file and check that the default spectrum
        options are passed to the plotter
    Step 1: Open the settings dialog, check that it gets the current spectrum
        settings and accept it with other ones
    Step 2: Check that the spectrum settings are saved for the user
    Step 3: Plot again and check that the spectrum options of the settings
        are passed to the plotter
    """
    # pylint: disable=protected-access
    window._ready = True
    window._plotter = fake_plotter(SIGNALS)
    window.file_refresh()
    received = []
    def accepted_dialog(settings):
        received.append(settings.spectrum)
        settings.spectrum = SpectrumSettings("flattop", "db", False)
        return SimpleNamespace(exec=lambda: QDialog.DialogCode.Accepted,
                               get_settings=lambda: settings)
    monkeypatch.setattr("settings_dialog.SettingsDialog", accepted_dialog)

    plot_calls = []
    def plot(*_args, **kwargs):
        plot_calls.append(kwargs)
        raise PlotterPlotError
    window._plotter.plot = plot
    window._plot_items.select_all()
    window.plot()
    assert plot_calls[-1]["spectrum_options"] == SpectrumOptions()

    window.settings_dialog_open()
    assert received == [SpectrumSettings("hann", "linear", True)]
    expected = {"window": "flattop", "scale": "db", "detrend": False}
    assert window._settings["plot"]["spectrum"] == expected
    user_settings = json.loads(
        get_user_settings_path().read_text(encoding="utf-8")
    )
    assert user_settings["plot"]["spectrum"] == expected

    window.plot()
    assert plot_calls[-1]["spectrum_options"] == SpectrumOptions(
        window="flattop", scale="db", detrend=False
    )

def test_main_window_spectrum_with_plot(window, tmp_path, message_boxes,
                                        qtbot):
    """
    Unit-test for the windows of a plot and a spectrum of the same signals

    Step 0: Open a CSV file and plot all its signals
    Step 1: Plot the spectra of the same signals and check that both windows
        are open with their own titles and actions in the Window menu
    Step 2: Plot the spectra again and check that only the spectrum window is
        replaced
    """
    # pylint: disable=protected-access
    assert window.open_path(write_csv(tmp_path / "signals.csv",
                                      ["speed", "torque"]))
    window._plot_items.select_all()
    window.plot()
    window._ui.actionSpectrum.setChecked(True)
    window.plot()
    for pwin in window._plot_windows.values():
        qtbot.addWidget(pwin)

    titles = ["Plot: [['speed', 'torque']]", "Spectrum: [['speed', 'torque']]"]
    assert list(window._plot_windows) == titles
    assert all(pwin.isVisible() for pwin in window._plot_windows.values())
    assert [action.text() for action in window._ui.menuWindow.actions()
            if action.text() in titles] == titles

    plot_window = window._plot_windows[titles[0]]
    spectrum_window = window._plot_windows[titles[1]]
    window.plot()
    qtbot.addWidget(window._plot_windows[titles[1]])
    assert window._plot_windows[titles[0]] is plot_window
    assert plot_window.isVisible()
    assert window._plot_windows[titles[1]] is not spectrum_window
    assert not spectrum_window.isVisible()
    assert not message_boxes.shown
