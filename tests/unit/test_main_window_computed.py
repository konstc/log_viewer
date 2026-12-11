""" Unit-tests for the computed channels of main_window.py MainWindow """

import json
import re
from types import SimpleNamespace

import pytest
from PyQt6.QtWidgets import QAbstractItemView, QDialog, QListWidget

from plotter import ComputedChannel, computed_channels
from toolbar import PlotMode
from utils import get_user_settings_path

# modules under test
from main_window import SKIPPED_MESSAGE_MS, MainWindow, PlotItemList
from plot_items import COMPUTED_PREFIX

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

def test_plot_item_list_computed(qtbot): # pylint: disable=unused-argument
    """
    Unit-test for computed channels in PlotItemList

    Step 0: Add signals and computed channels and check that the computed
        channels come first in italics with "ƒ ", then the signals by names
    Step 1: Check that the filter matches the names without the prefix
    Step 2: Assign a computed channel to a plot and clear the assignment and
        check that it keeps its look
    Step 3: Clear the list and check that the added items are not computed
    """
    listw = QListWidget()
    listw.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
    pil = PlotItemList([], listw)
    pil.add_items(["speed", "Power", "Accel", "torque"],
                  computed=["Power", "Accel", "unknown"])
    texts = [listw.item(row).text() for row in range(listw.count())]
    assert [re.sub("<[^>]+>", "", text.split("</td>")[0])
            for text in texts] == \
           ["ƒ Accel", "ƒ Power", "speed", "torque"]
    assert "<i>ƒ Accel</i>" in texts[0]
    assert "<i>" not in texts[2].split("</td>")[0]
    assert pil.is_computed("Power")
    assert not pil.is_computed("speed")
    assert not pil.is_computed("unknown")

    pil.set_filter("ƒ")
    assert pil.shown_count == 0
    pil.set_filter("po")
    assert pil.shown_count == 1
    pil.set_filter("")

    listw.item(1).setSelected(True)
    pil.assign_selected()
    assert pil.selected_plots(PlotMode.PLOTMODE_MANUAL) == [["Power"]]
    assert "<i>ƒ Power</i>" in listw.item(1).text()
    assert "[PLOT0]" in listw.item(1).text()
    pil.clear_plot_assignment()
    assert "<i>ƒ Power</i>" in listw.item(1).text()
    assert "[PLOT0]" not in listw.item(1).text()

    pil.clear()
    pil.add_items(["Power"])
    assert not pil.is_computed("Power")
    assert COMPUTED_PREFIX not in listw.item(0).text()

def test_main_window_computed_list(window, tmp_path, message_boxes, qtbot):
    """
    Unit-test for the computed channels in the list of MainWindow

    Step 0: Open a CSV file and check that the available computed channel is
        the first item in italics with "ƒ " and the tooltip of its unit,
        expression and description
    Step 1: Check that the filter, the selection and the counter work with
        it as with the signals
    """
    # pylint: disable=protected-access
    assert window.open_path(write_csv(tmp_path / "signals.csv",
                                      ["speed", "torque"]))
    listw = window._ui.listWidget
    first = listw.item(0)
    assert "<i>ƒ Power</i>" in first.text()
    assert first is window._plot_items._items["Power"]
    tooltip = first.toolTip()
    assert "<b>Power</b>" in tooltip
    assert "Unit: W" in tooltip
    assert "= {speed} * {torque}<br>Mechanical power" in tooltip

    window._ui.filterEdit.setText("pow")
    assert opened_names(window) == ["Power"]
    window.select_all()
    qtbot.waitUntil(lambda: window._ui.countLabel.text() ==
                    "Shown 1 of 3 · selected 1")
    window._ui.filterEdit.setText("ƒ")
    assert opened_names(window) == []
    window._ui.filterEdit.clear()
    assert window._plot_items.selected_plots(PlotMode.PLOTMODE_MERGED) == \
           [["Power"]]
    assert not message_boxes.shown

def test_main_window_computed_action(window):
    """
    Unit-test for the menu item of the computed channels

    Check that Plot → "Computed channels…" is enabled without an opened file
    """
    # pylint: disable=protected-access
    action = window._ui.actionComputed
    assert action.text() == "Computed channels…"
    assert action in window._ui.menuPlot.actions()
    assert action.isEnabled()

def fake_computed_dialog(monkeypatch,
                         channels: list[ComputedChannel] | None,
                         accepted: bool = True) -> list[tuple]:
    """
    Replaces the dialog of the computed channels with one accepted (or
    cancelled) at once with 'channels'. Returns the list of the arguments of
    the created dialogs
    """
    calls = []
    def dialog(*args):
        calls.append(args)
        return SimpleNamespace(
            exec=lambda: QDialog.DialogCode.Accepted if accepted else
                         QDialog.DialogCode.Rejected,
            channels=lambda: list(channels)
        )
    monkeypatch.setattr("computed_dialog.ComputedChannelsDialog", dialog)
    return calls

NEW_CHANNELS = [
    ComputedChannel("Power", "{speed} * {torque}", "W", "Mechanical power"),
    ComputedChannel("Ratio", "{torque} / {speed}"),
]

def test_main_window_computed_accept(window, tmp_path, monkeypatch):
    """
    Unit-test for the computed channels accepted in the dialog

    Step 0: Open a CSV file, filter the list, select all and assign them to
        a plot
    Step 1: Open the dialog of the computed channels and check that it gets
        the channels of the mode, the plotter, the hold of the drawstyle and
        the name of the mode
    Step 2: Accept other channels and check that they are saved in the
        settings of the mode only, the opened file gets them, the list is
        updated with the kept filter, the selection and the assignment are
        reset
    """
    # pylint: disable=protected-access
    assert window.open_path(write_csv(tmp_path / "signals.csv",
                                      ["speed", "torque", "RxSignal1"]))
    window._ui.filterEdit.setText("e")
    window.select_all()
    window._ui.toolBar.plot_mode_box.setCurrentIndex(
        PlotMode.PLOTMODE_MANUAL.value
    )
    window.assign_plot()
    assert window._plot_items.selected_plots(PlotMode.PLOTMODE_MANUAL) != \
           [[]]
    plotter = window._plotter

    calls = fake_computed_dialog(monkeypatch, NEW_CHANNELS)
    window._ui.actionComputed.trigger()
    assert calls == [(computed_channels(CSV_CHANNELS), plotter, False,
                      "Simple CSV reader", window)]

    saved = json.loads(get_user_settings_path().read_text(encoding="utf-8"))
    assert saved["simple_csv"]["computed"] == [
        channel.to_dict() for channel in NEW_CHANNELS
    ]
    assert saved["j1939_dump"]["computed"] == J1939_CHANNELS
    assert window._settings["simple_csv"]["computed"] == \
           saved["simple_csv"]["computed"]
    assert window._plotter is plotter
    assert plotter.plot_vars == ["speed", "torque", "RxSignal1", "Power",
                                 "Ratio"]
    assert window._ui.filterEdit.text() == "e"
    assert opened_names(window) == ["speed", "torque", "Power"]
    assert window._plot_items.selected_count == 0
    assert window._plot_items.selected_plots(PlotMode.PLOTMODE_MANUAL) == \
           [[]]
    assert "<i>ƒ Ratio</i>" in window._ui.listWidget.item(1).text()

def test_main_window_computed_hold(window, tmp_path, monkeypatch):
    """
    Unit-test for the hold passed to the dialog of the computed channels

    Check that the values are held for the checks of the dialog with
    "steps" drawstyle
    """
    # pylint: disable=protected-access
    assert window.open_path(write_csv(tmp_path / "signals.csv", ["speed"]))
    window._settings["plot"]["drawstyle"] = "steps"
    calls = fake_computed_dialog(monkeypatch, [], accepted=False)
    window.computed_dialog_open()
    assert calls[0][2] is True

def test_main_window_computed_cancel(window, tmp_path, monkeypatch):
    """
    Unit-test for the dialog of the computed channels cancelled

    Check that the settings, the channels of the opened file and the list
    with its selection are not changed
    """
    # pylint: disable=protected-access
    assert window.open_path(write_csv(tmp_path / "signals.csv",
                                      ["speed", "torque"]))
    window.select_all()
    fake_computed_dialog(monkeypatch, NEW_CHANNELS, accepted=False)
    window.computed_dialog_open()
    assert window._settings["simple_csv"]["computed"] == CSV_CHANNELS
    assert not get_user_settings_path().exists()
    assert window._plotter.plot_vars == ["speed", "torque", "Power"]
    assert window._plot_items.selected_count == 3

def test_main_window_computed_without_file(window, monkeypatch):
    """
    Unit-test for the dialog of the computed channels without an opened file

    Check that the dialog gets no plotter and the accepted channels are
    saved in the settings of the current mode
    """
    # pylint: disable=protected-access
    window._settings["mode"] = "j1939_dump"
    calls = fake_computed_dialog(monkeypatch, NEW_CHANNELS[:1])
    window.computed_dialog_open()
    assert calls == [(computed_channels(J1939_CHANNELS), None, False,
                      "J1939 dump decoder", window)]
    saved = json.loads(get_user_settings_path().read_text(encoding="utf-8"))
    assert saved["j1939_dump"]["computed"] == [NEW_CHANNELS[0].to_dict()]
    assert saved["simple_csv"]["computed"] == CSV_CHANNELS
    assert opened_names(window) == []

def test_main_window_skipped_message(window, tmp_path, monkeypatch, qtbot):
    """
    Unit-test for the message about the skipped signals of a plot

    Step 0: Plot a signal and a computed channel which cannot be computed and
        check that the status bar shows the skipped channel with the reason
        for SKIPPED_MESSAGE_MS
    Step 1: Plot only the skipped channel and check that the message is shown
        while no window is opened
    Step 2: Plot a signal and check that no message is shown
    """
    # pylint: disable=protected-access
    window._settings["simple_csv"]["computed"] = [
        {"name": "Far", "expression": "{speed} + shift({speed}, 100)"},
    ]
    assert window.open_path(write_csv(tmp_path / "signals.csv", ["speed"]))
    messages = []
    monkeypatch.setattr(window._ui.statusbar, "showMessage",
                        lambda text, timeout: messages.append((text, timeout)))
    window.select_all()
    window.plot()
    for pwin in window._plot_windows.values():
        qtbot.addWidget(pwin)
    assert messages == [("Skipped: Far (no common time range)",
                         SKIPPED_MESSAGE_MS)]
    assert SKIPPED_MESSAGE_MS == 10000
    assert len(window._plot_windows) == 1

    window.select_clear()
    window._plot_items._items["Far"].setSelected(True)
    window.plot()
    assert len(messages) == 2
    assert len(window._plot_windows) == 1

    window.select_clear()
    window._plot_items._items["speed"].setSelected(True)
    window.plot()
    for pwin in window._plot_windows.values():
        qtbot.addWidget(pwin)
    assert len(messages) == 2
