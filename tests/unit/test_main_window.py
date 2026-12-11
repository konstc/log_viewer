""" Unit-tests for main_window.py module entities """

import json
from types import SimpleNamespace

import pandas as pd
import pytest
from PyQt6.QtCore import Qt, QMimeData, QPoint, QPointF, QUrl
from PyQt6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent, \
                        QKeySequence
from PyQt6.QtWidgets import QAbstractItemView, QApplication, QDialog, \
                            QFileDialog, QListWidget, QMessageBox

from plotter import PlotterPlotError, PlotWindow, SignalInfo

# modules under test
from main_window import MainWindow, PlotItemList, path_from_mime
from toolbar import PlotMode
from utils import get_default_settings_path, get_user_settings_path, \
                  save_settings

SIGNALS = ["CAN0.SA0.PDU2.GE0.EEC1.EngineSpeed",
           "CAN0.SA0.PDU2.GE0.EEC1.EngineTorque",
           "CAN0.SA0.PDU2.GE0.ET1.CoolantTemp",
           "CAN0.SA3.PDU2.GE0.EEC1.EngineSpeed",
           "CAN0.SA3.PDU1.DA0.TSC1.RequestedSpeed"]
EEC1 = [name for name in SIGNALS if ".EEC1." in name]
ET1 = [name for name in SIGNALS if ".ET1." in name]
TSC1 = [name for name in SIGNALS if ".TSC1." in name]

def make_plot_item_list(items: list[str]) -> PlotItemList:
    """
    Instantiates a PlotItemList with 'items' in a new multi selection list
    """
    listw = QListWidget()
    listw.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
    return PlotItemList(items, listw)

def shown_items(pil: PlotItemList) -> list[str]:
    """
    Gets the names of items shown in the list widget of 'pil'
    """
    # pylint: disable-next=protected-access
    return [name for name, item in pil._items.items() if not item.isHidden()]

def fake_plotter(plot_vars: list[str],
                 infos: dict[str, SignalInfo] | None = None) -> SimpleNamespace:
    """
    Gets a plotter replacement with 'plot_vars' and their metadata 'infos'
    """
    infos = infos or {}
    return SimpleNamespace(plot_vars=plot_vars,
                           signal_info=lambda var: infos.get(var, SignalInfo()),
                           is_computed=lambda var: False, skipped=[])

# pylint: disable-next=unused-argument
def test_plot_item_list(setup_plot_item_list, qtbot):
    """
    Unit-tests for PlotItemList methods

    Step 0: Prepare QListWidget parent object
    Step 1: Instantiate a PlotItemList with setup_plot_item_list fixture
    Step 2: Check that selected_plots() method returns [[]] for all modes
    Step 3: Call select_all() method
    Step 4: Check that selected_plots() method returns lists corresponding to
        setup_plot_item_list fixture
    Step 5: Call assign_selected() method
    Step 6: Check that selected_plots(PlotMode.PLOTMODE_MANUAL) method returns
        returns list corresponding to setup_plot_item_list fixture
    Step 7: Call clear_plot_assignment() method
    Step 8: Check that selected_plots(PlotMode.PLOTMODE_MANUAL) method returns
        [[]]
    Step 9: Call select_clear() method
    Step 10: Check that selected_plots() method returns [[]] for all modes
    Step 11: Add test item by calling add_items() method
    Step 12: Call select_all() method
    Step 13: Check that selected_plots() method returns lists corresponding to
        setup_plot_item_list fixture with an added test item
    Step 14: Call clear() method
    Step 15: Check that selected_plots() method returns [[]] for all modes
    """
    listw = QListWidget()
    listw.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)

    pil = PlotItemList(setup_plot_item_list, listw)

    assert pil.selected_plots(PlotMode.PLOTMODE_MERGED) == [[]]
    assert pil.selected_plots(PlotMode.PLOTMODE_SEPARATED) == [[]]
    assert pil.selected_plots(PlotMode.PLOTMODE_MANUAL) == [[]]

    merged_all = [setup_plot_item_list]
    separated_all = [[plot] for plot in setup_plot_item_list]

    pil.select_all()
    assert pil.selected_plots(PlotMode.PLOTMODE_MERGED) == merged_all
    assert pil.selected_plots(PlotMode.PLOTMODE_SEPARATED) == separated_all
    assert pil.selected_plots(PlotMode.PLOTMODE_MANUAL) == [[]]

    pil.assign_selected()
    assert pil.selected_plots(PlotMode.PLOTMODE_MANUAL) == merged_all

    pil.clear_plot_assignment()
    assert pil.selected_plots(PlotMode.PLOTMODE_MANUAL) == [[]]

    pil.select_clear()
    assert pil.selected_plots(PlotMode.PLOTMODE_MERGED) == [[]]
    assert pil.selected_plots(PlotMode.PLOTMODE_SEPARATED) == [[]]
    assert pil.selected_plots(PlotMode.PLOTMODE_MANUAL) == [[]]

    pil.add_items(["added_sig"])
    merged_all = [setup_plot_item_list + ["added_sig"]]
    separated_all = [[plot] for plot in setup_plot_item_list + ["added_sig"]]
    pil.select_all()
    assert pil.selected_plots(PlotMode.PLOTMODE_MERGED) == merged_all
    assert pil.selected_plots(PlotMode.PLOTMODE_SEPARATED) == separated_all
    assert pil.selected_plots(PlotMode.PLOTMODE_MANUAL) == [[]]

    pil.clear()
    assert pil.selected_plots(PlotMode.PLOTMODE_MERGED) == [[]]
    assert pil.selected_plots(PlotMode.PLOTMODE_SEPARATED) == [[]]
    assert pil.selected_plots(PlotMode.PLOTMODE_MANUAL) == [[]]

# pylint: disable-next=unused-argument
def test_main_window(qtbot):
    """
    Unit-tests for MainWindow methods

    Step 0: Instantiate a MainWindow object
    Step 1: Check that there is no opened plot windows
    Step 2: Check that there is no instantiated plotter
    """
    window = MainWindow()

    # pylint: disable=protected-access
    assert window._ready is False
    assert window._file == ""
    assert not window._plot_windows
    assert not window._plot_windows_actions
    assert window._plotter is None

# pylint: disable-next=unused-argument
def test_plot_item_list_filter(qtbot):
    """
    Unit-tests for hiding and showing items by PlotItemList.set_filter()

    Step 0: Instantiate a PlotItemList with J1939 signal names
    Step 1: Check that all items are shown
    Step 2: Set filters: substring, several words, glob, nothing matching
    Step 3: Check that only the matching items are shown, while all items are
        still in the list
    Step 4: Reset the filter and check that all items are shown again
    """
    pil = make_plot_item_list(SIGNALS)
    assert shown_items(pil) == SIGNALS
    assert (pil.shown_count, pil.total_count) == (5, 5)

    for query, expected in [("eec1", EEC1),
                            ("EEC1 speed", [SIGNALS[0], SIGNALS[3]]),
                            ("*.SA3.*", SIGNALS[3:]),
                            ("SA3.*", []),
                            ("not_found", [])]:
        pil.set_filter(query)
        assert shown_items(pil) == expected, query
        assert (pil.shown_count, pil.total_count) == (len(expected), 5)
        # pylint: disable-next=protected-access
        assert pil._lw.count() == 5

    pil.set_filter("")
    assert shown_items(pil) == SIGNALS
    assert (pil.shown_count, pil.total_count) == (5, 5)

# pylint: disable-next=unused-argument
def test_plot_item_list_filter_selection(qtbot):
    """
    Unit-tests for the selection of PlotItemList with an active filter

    Step 0: Instantiate a PlotItemList with J1939 signal names
    Step 1: Filter, call select_all() and check that only the shown items
        are selected
    Step 2: Change the filter, call select_all() again and check that the
        selection of the hidden items is kept and is returned by
        selected_plots()
    Step 3: Call select_clear() and check that the hidden items are
        deselected too
    """
    pil = make_plot_item_list(SIGNALS)

    pil.set_filter("eec1")
    pil.select_all()
    assert pil.selected_plots(PlotMode.PLOTMODE_MERGED) == [EEC1]
    assert pil.selected_count == 3

    pil.set_filter("et1")
    assert pil.selected_plots(PlotMode.PLOTMODE_MERGED) == [EEC1]
    pil.select_all()
    selected = [name for name in SIGNALS if name in EEC1 + ET1]
    assert pil.selected_plots(PlotMode.PLOTMODE_MERGED) == [selected]
    assert pil.selected_plots(PlotMode.PLOTMODE_SEPARATED) == \
                                                [[name] for name in selected]
    assert pil.selected_plots(PlotMode.PLOTMODE_MANUAL) == [[]]
    assert (pil.shown_count, pil.selected_count) == (1, 4)

    pil.select_clear()
    assert pil.selected_plots(PlotMode.PLOTMODE_MERGED) == [[]]
    assert pil.selected_count == 0
    pil.set_filter("")
    assert pil.selected_plots(PlotMode.PLOTMODE_MERGED) == [[]]

# pylint: disable-next=unused-argument
def test_plot_item_list_filter_manual(qtbot):
    """
    Unit-tests for the manual plot assignment of PlotItemList with an active
    filter

    Step 0: Instantiate a PlotItemList with J1939 signal names
    Step 1: Filter, select all and assign the selection to a plot
    Step 2: Filter again, so that an assigned item is shown, select all and
        assign the selection to the next plot
    Step 3: Check that the assigned items are not selected again and both
        plots are kept after resetting the filter
    Step 4: Clear the assignment and check that no items become selected
    """
    pil = make_plot_item_list(SIGNALS)

    pil.set_filter("eec1")
    pil.select_all()
    pil.assign_selected()
    assert pil.selected_plots(PlotMode.PLOTMODE_MANUAL) == [EEC1]
    assert pil.selected_count == 0

    pil.set_filter("sa3")
    assert shown_items(pil) == SIGNALS[3:]
    pil.select_all()
    assert pil.selected_plots(PlotMode.PLOTMODE_MERGED) == [TSC1]
    pil.assign_selected()
    assert pil.selected_plots(PlotMode.PLOTMODE_MANUAL) == [EEC1, TSC1]

    pil.set_filter("")
    assert pil.selected_plots(PlotMode.PLOTMODE_MANUAL) == [EEC1, TSC1]
    # pylint: disable=protected-access
    for name in EEC1:
        assert "[PLOT0]" in pil._items[name].text()
    assert "[PLOT1]" in pil._items[TSC1[0]].text()
    assert "[PLOT" not in pil._items[ET1[0]].text()
    # pylint: enable=protected-access

    pil.clear_plot_assignment()
    assert pil.selected_plots(PlotMode.PLOTMODE_MANUAL) == [[]]
    assert pil.selected_plots(PlotMode.PLOTMODE_MERGED) == [[]]
    pil.select_all()
    assert pil.selected_plots(PlotMode.PLOTMODE_MERGED) == [SIGNALS]

# pylint: disable-next=unused-argument
def test_plot_item_list_filter_add_items(qtbot):
    """
    Unit-tests for applying the filter of PlotItemList to added items

    Step 0: Instantiate a PlotItemList with J1939 signal names and filter it
    Step 1: Call clear() and check that the list is empty
    Step 2: Add the same items and check that the filter is applied again
    Step 3: Add items sorted before the present ones and check that the
        filter is applied to them and the shown items are still the same
    """
    pil = make_plot_item_list(SIGNALS)
    pil.set_filter("eec1")

    pil.clear()
    assert (pil.shown_count, pil.total_count, pil.selected_count) == (0, 0, 0)

    pil.add_items(SIGNALS)
    assert shown_items(pil) == EEC1
    assert (pil.shown_count, pil.total_count) == (3, 5)

    added = ["A0.SA0.PDU2.GE0.EEC1.ActualTorque", "A0.SA0.PDU2.GE0.ET1.FuelTemp"]
    pil.add_items(added)
    assert shown_items(pil) == EEC1 + added[:1]
    assert (pil.shown_count, pil.total_count) == (4, 7)

    pil.set_filter("")
    assert shown_items(pil) == SIGNALS + added

# pylint: disable-next=unused-argument
def test_plot_item_list_tooltips(qtbot):
    """
    Unit-tests for tooltips of PlotItemList items

    Step 0: Add items with tooltips for some of them
    Step 1: Check that only these items have the tooltips and texts of all
        items are not changed
    Step 2: Add items without tooltips and check that they have no tooltips
    Step 3: Assign the items to a plot, clear the assignment and check that
        the tooltips are kept
    """
    pil = make_plot_item_list([])
    pil.add_items(SIGNALS[:2], {SIGNALS[0]: "<b>tip</b>", "absent": "tip"})
    pil.add_items(SIGNALS[2:])
    assert pil.total_count == len(SIGNALS)

    # pylint: disable-next=protected-access
    items = pil._items
    for name in SIGNALS:
        assert items[name].text() == \
               PlotItemList.item_template.format(item=name, plot="")
    assert items[SIGNALS[0]].toolTip() == "<b>tip</b>"
    assert all(items[name].toolTip() == "" for name in SIGNALS[1:])

    pil.select_all()
    pil.assign_selected()
    assert items[SIGNALS[0]].toolTip() == "<b>tip</b>"
    pil.clear_plot_assignment()
    assert items[SIGNALS[0]].toolTip() == "<b>tip</b>"

# pylint: disable-next=unused-argument
def test_main_window_tooltips(qtbot):
    """
    Unit-test for tooltips of plot items of MainWindow

    Step 0: Open a file whose plotter has metadata for one signal
    Step 1: Check that only the item of this signal has a tooltip
    """
    window = MainWindow()
    qtbot.addWidget(window)
    # pylint: disable=protected-access
    window._ready = True
    window._plotter = fake_plotter(SIGNALS, {
        SIGNALS[0]: SignalInfo(unit="rpm", comment="Engine speed")
    })
    window.file_refresh()

    items = window._plot_items._items
    assert "Unit: rpm" in items[SIGNALS[0]].toolTip()
    assert "Engine speed" in items[SIGNALS[0]].toolTip()
    assert all(items[name].toolTip() == "" for name in SIGNALS[1:])

@pytest.fixture(name="opened_window")
def fixture_opened_window(qtbot):
    """
    MainWindow showing J1939 signal names as if a file was opened
    """
    window = MainWindow()
    qtbot.addWidget(window)
    # pylint: disable=protected-access
    window._ready = True
    window._plotter = fake_plotter(SIGNALS)
    window.file_refresh()
    return window

def count_text(window: MainWindow) -> str:
    """
    Gets the text of the counter of plot items
    """
    return window._ui.countLabel.text() # pylint: disable=protected-access

def test_main_window_filter(opened_window, qtbot):
    """
    Unit-tests for the signal filter of MainWindow

    Step 0: Instantiate a MainWindow and open a file in it
    Step 1: Type a filter and check the counter
    Step 2: Select all items and check that the counter is updated
    Step 3: Refresh the file and check that the filter is kept and applied
    Step 4: Press Escape and check that the filter is cleared
    Step 5: Close the file and check that the filter is cleared and disabled
    Step 6: Open the file again and check that all items are shown
    """
    window = opened_window
    filter_edit = window._ui.filterEdit # pylint: disable=protected-access
    assert filter_edit.isEnabled()
    assert filter_edit.isClearButtonEnabled()
    assert filter_edit.placeholderText() == "Filter signals…"
    assert count_text(window) == "Shown 5 of 5 · selected 0"

    qtbot.keyClicks(filter_edit, "eec1")
    assert count_text(window) == "Shown 3 of 5 · selected 0"

    window.select_all()
    qtbot.waitUntil(lambda: count_text(window) == "Shown 3 of 5 · selected 3")

    window.file_refresh()
    assert filter_edit.text() == "eec1"
    assert count_text(window) == "Shown 3 of 5 · selected 0"

    qtbot.keyClick(filter_edit, Qt.Key.Key_Escape)
    assert filter_edit.text() == ""
    assert count_text(window) == "Shown 5 of 5 · selected 0"

    qtbot.keyClicks(filter_edit, "sa3")
    window.file_close()
    assert filter_edit.text() == ""
    assert not filter_edit.isEnabled()
    assert count_text(window) == "Shown 0 of 0 · selected 0"

    # pylint: disable=protected-access
    window._ready = True
    window._plotter = fake_plotter(SIGNALS)
    window.file_refresh()
    assert filter_edit.isEnabled()
    assert count_text(window) == "Shown 5 of 5 · selected 0"

def test_main_window_filter_focus(opened_window, qtbot):
    """
    Unit-tests for moving the keyboard focus to and from the signal filter

    Step 0: Instantiate a MainWindow and open a file in it
    Step 1: Check that Ctrl+F shortcut moves the focus to the filter and
        selects its text
    Step 2: Press Down in the filter and check that the focus moves to the
        list and the first shown item becomes current without being selected
    """
    window = opened_window
    # pylint: disable=protected-access
    filter_edit = window._ui.filterEdit
    list_widget = window._ui.listWidget
    shortcut = window._filter_shortcut
    # pylint: enable=protected-access

    assert QKeySequence("Ctrl+F") in shortcut.keys()
    filter_edit.setText("sa3")
    shortcut.activated.emit()
    assert window.focusWidget() is filter_edit
    assert filter_edit.selectedText() == "sa3"

    qtbot.keyClick(filter_edit, Qt.Key.Key_Down)
    assert window.focusWidget() is list_widget
    current = list_widget.currentItem()
    assert current is not None and not current.isHidden()
    # the list is sorted by name: PDU1 goes before PDU2
    assert TSC1[0] in current.text()
    assert not list_widget.selectedItems()

DB_WARNING = "No database configured"
SWITCH_QUESTION = "This file requires J1939 dump decoder mode. Switch mode?"

def write_csv(path, columns: list[str]) -> str:
    """
    Writes a CSV file 'path' with ';' delimiter, timestamp and 'columns'.
    Returns the path as a string
    """
    rows = [";".join(["timestamp"] + columns)]
    rows += [";".join([str(idx)] * (len(columns) + 1)) for idx in range(3)]
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return str(path)

def mime_with_urls(*urls: QUrl) -> QMimeData:
    """
    Gets QMimeData with the dragged 'urls'
    """
    mime = QMimeData()
    mime.setUrls(list(urls))
    return mime

def local_mime(*paths) -> QMimeData:
    """
    Gets QMimeData with the dragged local files 'paths'
    """
    return mime_with_urls(*(QUrl.fromLocalFile(str(path)) for path in paths))

def text_mime(text: str) -> QMimeData:
    """
    Gets QMimeData with the dragged plain 'text'
    """
    mime = QMimeData()
    mime.setText(text)
    return mime

def local_path(path) -> str:
    """
    Gets 'path' in the form returned by QUrl.toLocalFile()
    """
    return QUrl.fromLocalFile(str(path)).toLocalFile()

@pytest.mark.parametrize("make_mime, expected", [
    (lambda tmp: local_mime(tmp / "trace.blf"), "trace.blf"),
    (lambda tmp: local_mime(tmp / "LOG.CSV"), "LOG.CSV"),
    (lambda tmp: local_mime(tmp / "a.csv", tmp / "b.csv"), None),
    (lambda tmp: mime_with_urls(QUrl("https://example.com/a.csv")), None),
    (lambda tmp: local_mime(tmp / "notes.txt"), None),
    (lambda tmp: local_mime(tmp / "csv"), None),
    (lambda tmp: text_mime(str(tmp / "a.csv")), None),
    (lambda tmp: QMimeData(), None),
    (lambda tmp: None, None),
], ids=["supported", "upper-case", "several", "not-local", "unsupported",
        "no-extension", "text", "empty", "none"])
# pylint: disable-next=unused-argument
def test_path_from_mime(make_mime, expected, tmp_path, qtbot):
    """
    Unit-test for path_from_mime(): a path is returned only for a single local
    file with an extension supported in any mode
    """
    path = path_from_mime(make_mime(tmp_path))
    if expected is None:
        assert path is None
    else:
        assert path == local_path(tmp_path / expected)

@pytest.fixture(name="window")
def fixture_window(qtbot):
    """
    MainWindow with no file opened
    """
    window = MainWindow()
    qtbot.addWidget(window)
    return window

def opened_names(window: MainWindow) -> list[str]:
    """
    Gets the names of plot items of the file opened in 'window'
    """
    return shown_items(window._plot_items) # pylint: disable=protected-access

def opened_file(window: MainWindow) -> str | None:
    """
    Gets the path of the file opened in 'window', None if no file is opened
    """
    # pylint: disable-next=protected-access
    return window._file if window._ready else None

def test_open_path_csv(window, tmp_path, monkeypatch, message_boxes):
    """
    Unit-test for opening a CSV file in Simple CSV reader mode by open_path()

    Step 0: Write a CSV file with ';' delimiter
    Step 1: Open it by a path relative to the current directory
    Step 2: Check that the absolute path is opened, the list of signals is
        filled and no messages are shown
    """
    path = write_csv(tmp_path / "signals.csv", ["speed", "torque"])
    monkeypatch.chdir(tmp_path)

    assert window.open_path("signals.csv")
    assert opened_file(window) == path
    assert opened_names(window) == ["speed", "torque"]
    assert count_text(window) == "Shown 2 of 2 · selected 0"
    assert window._ui.actionClose.isEnabled() # pylint: disable=protected-access
    assert not message_boxes.shown

def test_open_path_replaces_opened(window, tmp_path, message_boxes):
    """
    Unit-test for open_path() when a file is already opened

    Step 0: Open a CSV file and type a filter
    Step 1: Open another CSV file
    Step 2: Check that it replaces the first one and the filter is cleared
    """
    first = write_csv(tmp_path / "first.csv", ["speed", "torque"])
    second = write_csv(tmp_path / "second.csv", ["current"])
    assert window.open_path(first)
    window._ui.filterEdit.setText("speed") # pylint: disable=protected-access

    assert window.open_path(second)
    assert opened_file(window) == second
    assert opened_names(window) == ["current"]
    assert window._ui.filterEdit.text() == "" # pylint: disable=protected-access
    assert not message_boxes.shown

def test_open_path_not_found(window, tmp_path, message_boxes):
    """
    Unit-test for open_path() with a file which does not exist

    Step 0: Open a not existing file and check that a warning is shown and
        nothing is opened
    Step 1: Open a CSV file, then a not existing file again
    Step 2: Check that the CSV file stays opened
    """
    missing = str(tmp_path / "missing.csv")
    assert not window.open_path(missing)
    assert message_boxes.kinds() == ["warning"]
    assert missing in message_boxes.shown[0][1]
    assert opened_file(window) is None
    assert window._file == "" # pylint: disable=protected-access

    path = write_csv(tmp_path / "signals.csv", ["speed"])
    assert window.open_path(path)
    assert not window.open_path(missing)
    assert message_boxes.kinds() == ["warning", "warning"]
    assert opened_file(window) == path
    assert opened_names(window) == ["speed"]

@pytest.mark.parametrize("name, content, kind", [
    ("empty.csv", b"", "critical"),
    ("notes.txt", b"text", "warning"),
    ("folder.csv", None, "warning"),
], ids=["empty-csv", "unsupported", "folder"])
# pylint: disable-next=too-many-arguments,too-many-positional-arguments
def test_open_path_failed(window, tmp_path, message_boxes, name, content, kind):
    """
    Unit-test for open_path() with files which cannot be opened in any mode:
    an empty CSV, an unsupported extension, a folder

    Step 0: Try to open the file
    Step 1: Check that an error is shown, no mode switch is offered, nothing
        is opened and the application does not crash
    """
    path = tmp_path / name
    if content is None:
        path.mkdir()
    else:
        path.write_bytes(content)

    assert not window.open_path(path)
    assert message_boxes.kinds() == [kind]
    assert opened_file(window) is None

def test_open_path_switch_mode_declined(window, tmp_path, message_boxes):
    """
    Unit-test for open_path() with a J1939 dump in Simple CSV reader mode
    when the mode switch is declined

    Step 0: Open a CSV file
    Step 1: Open a .blf file and answer No to the mode switch question
    Step 2: Check that the mode and the settings are not changed and the CSV
        file stays opened
    """
    csv_path = write_csv(tmp_path / "signals.csv", ["speed"])
    blf_path = tmp_path / "trace.blf"
    blf_path.write_bytes(b"LOGG")
    assert window.open_path(csv_path)

    message_boxes.answer = QMessageBox.StandardButton.No
    assert not window.open_path(blf_path)
    assert message_boxes.shown == [("question", SWITCH_QUESTION)]
    # pylint: disable-next=protected-access
    assert window._settings["mode"] == "simple_csv"
    assert not get_user_settings_path().exists()
    assert opened_file(window) == csv_path

def test_open_path_switch_mode_accepted(window, tmp_path, message_boxes):
    """
    Unit-test for open_path() with a J1939 dump in Simple CSV reader mode
    when the mode switch is accepted, but no database is configured

    Step 0: Open a CSV file
    Step 1: Open a .blf file and answer Yes to the mode switch question
    Step 2: Check that the mode is switched and saved, the CSV file is closed
        and the database warning is shown
    """
    csv_path = write_csv(tmp_path / "signals.csv", ["speed"])
    blf_path = tmp_path / "trace.blf"
    blf_path.write_bytes(b"LOGG")
    assert window.open_path(csv_path)

    message_boxes.answer = QMessageBox.StandardButton.Yes
    assert not window.open_path(blf_path)
    assert message_boxes.kinds() == ["question", "warning"]
    assert DB_WARNING in message_boxes.shown[1][1]
    # pylint: disable=protected-access
    assert window._settings["mode"] == "j1939_dump"
    assert window._status_mode.text() == "Mode: J1939 dump decoder"
    # pylint: enable=protected-access
    saved = json.loads(get_user_settings_path().read_text(encoding="utf-8"))
    assert saved["mode"] == "j1939_dump"
    assert opened_file(window) is None
    assert not opened_names(window)

def test_open_path_csv_in_j1939_mode(window, tmp_path, message_boxes):
    """
    Unit-test for open_path() with a CSV file in J1939 dump decoder mode: it
    is opened in the current mode without the mode switch question

    Step 0: Switch to J1939 dump decoder mode without databases
    Step 1: Open a CSV file and check that only the database warning is shown
    """
    window._settings["mode"] = "j1939_dump" # pylint: disable=protected-access
    path = write_csv(tmp_path / "signals.csv", ["speed"])

    assert not window.open_path(path)
    assert message_boxes.kinds() == ["warning"]
    assert DB_WARNING in message_boxes.shown[0][1]

@pytest.fixture(name="file_dialog")
def fixture_file_dialog(monkeypatch):
    """
    Replaces the modal file dialog with a stub. Returns a namespace with the
    path to select ("" cancels the dialog) and the shown filters
    """
    dialog = SimpleNamespace(path="", filters=[])

    def get_open_file_name(_parent, _caption, _directory, file_filter):
        dialog.filters.append(file_filter)
        return dialog.path, file_filter

    monkeypatch.setattr(QFileDialog, "getOpenFileName", get_open_file_name)
    return dialog

def test_file_open_replaces_opened(window, tmp_path, file_dialog,
                                   message_boxes):
    """
    Unit-test for File->Open when a file is already opened

    Step 0: Check that File->Open is enabled with no file opened
    Step 1: Open a CSV file in the file dialog and check that File->Open stays
        enabled
    Step 2: Cancel the file dialog and check that the file stays opened
    Step 3: Open another CSV file in the file dialog and check that it
        replaces the first one
    """
    action_open = window._ui.actionOpen # pylint: disable=protected-access
    first = write_csv(tmp_path / "first.csv", ["speed"])
    second = write_csv(tmp_path / "second.csv", ["current"])
    assert action_open.isEnabled()

    file_dialog.path = first
    action_open.trigger()
    assert opened_file(window) == first
    assert action_open.isEnabled()

    file_dialog.path = ""
    action_open.trigger()
    assert opened_file(window) == first

    file_dialog.path = second
    action_open.trigger()
    assert opened_file(window) == second
    assert opened_names(window) == ["current"]
    assert action_open.isEnabled()
    assert file_dialog.filters == ["CSV (*.csv)"] * 3
    assert not message_boxes.shown

def test_file_open_filters(window, file_dialog, message_boxes):
    """
    Unit-test for the filters of the file dialog in both modes

    Step 0: Open the file dialog in Simple CSV reader mode
    Step 1: Open the file dialog in J1939 dump decoder mode without and with
        a database
    Step 2: Check the filters and that the dialog is not shown without a
        database
    """
    window.file_open()
    # pylint: disable=protected-access
    window._settings["mode"] = "j1939_dump"
    window.file_open()
    window._settings["j1939_dump"]["db"] = ["dbc/example_db.dbc"]
    # pylint: enable=protected-access
    window.file_open()

    assert file_dialog.filters == [
        "CSV (*.csv)",
        "J1939-CAN dump file (*.asc *.blf *.csv *.log)",
    ]
    assert message_boxes.kinds() == ["warning"]
    assert DB_WARNING in message_boxes.shown[0][1]

def drag_events(mime: QMimeData,
                actions=Qt.DropAction.CopyAction | Qt.DropAction.MoveAction):
    """
    Gets drag enter, drag move and drop events dragging 'mime' with Shift key
    held, so that the move action is proposed if it is possible. The events
    do not own 'mime': the caller must keep a reference to it
    """
    args = (actions, mime, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.ShiftModifier)
    return (QDragEnterEvent(QPoint(1, 1), *args),
            QDragMoveEvent(QPoint(1, 1), *args),
            QDropEvent(QPointF(1, 1), *args))

def send_drag(target, mime: QMimeData) -> tuple:
    """
    Drags and drops 'mime' over 'target' widget. QApplication passes the
    events ignored by 'target' to its parents. Returns the sent events
    """
    events = drag_events(mime)
    for event in events:
        QApplication.sendEvent(target, event)
    return events

@pytest.fixture(name="open_calls")
def fixture_open_calls(window, monkeypatch):
    """
    Replaces open_path() of the window with a stub. Returns the list of paths
    it was called with
    """
    calls = []
    monkeypatch.setattr(window, "open_path", calls.append)
    return calls

@pytest.mark.parametrize("widget", ["listWidget", "filterEdit", "statusbar"])
def test_drop_file(window, open_calls, tmp_path, qtbot, widget):
    """
    Unit-test for dropping a file over the window, its list of plot items and
    the signal filter

    Step 0: Enable the signal filter as if a file was opened
    Step 1: Drag and drop a CSV file over the widget with Shift key held, so
        that the move action is proposed. Like some file managers, the drag
        source provides the path as a text too, which the filter accepts
    Step 2: Check that the drop is accepted as a copy (a move would make the
        file manager delete the file) and the filter text is not changed
    Step 3: Check that the file is opened after the drop is finished
    """
    # pylint: disable=protected-access
    filter_edit = window._ui.filterEdit
    target = getattr(window._ui, widget)
    # pylint: enable=protected-access
    filter_edit.setEnabled(True)
    if widget == "listWidget":
        target = target.viewport()
    path = tmp_path / "signals.csv"

    mime = local_mime(path)
    mime.setText(str(path))
    events = send_drag(target, mime)
    assert events[0].proposedAction() == Qt.DropAction.MoveAction
    for event in events:
        assert event.isAccepted(), event
        assert event.dropAction() == Qt.DropAction.CopyAction
    assert not open_calls
    assert filter_edit.text() == ""
    qtbot.waitUntil(lambda: open_calls == [local_path(path)])

@pytest.mark.parametrize("make_mime", [
    lambda tmp: local_mime(tmp / "a.csv", tmp / "b.csv"),
    lambda tmp: local_mime(tmp / "notes.txt"),
    lambda tmp: mime_with_urls(QUrl("https://example.com/a.csv")),
    lambda tmp: QMimeData(),
], ids=["several", "unsupported", "not-local", "empty"])
def test_drop_rejected(window, open_calls, tmp_path, qtbot, make_mime):
    """
    Unit-test for dragging data which cannot be opened over the window

    Step 0: Drag the data over the list of plot items
    Step 1: Check that the drag enter, drag move and drop events are ignored
    Step 2: Check that nothing is opened
    """
    mime = make_mime(tmp_path)
    events = drag_events(mime)
    # pylint: disable-next=protected-access
    QApplication.sendEvent(window._ui.listWidget.viewport(), events[0])
    window.dragMoveEvent(events[1])
    window.dropEvent(events[2])
    for event in events:
        assert not event.isAccepted(), event
    qtbot.wait(10)
    assert not open_calls

def test_drop_move_only(window, open_calls, tmp_path, qtbot):
    """
    Unit-test for dragging a file which the drag source allows only to move:
    the drag is ignored, since the source would delete the file
    """
    mime = local_mime(tmp_path / "signals.csv")
    events = drag_events(mime, actions=Qt.DropAction.MoveAction)
    window.dragEnterEvent(events[0])
    window.dropEvent(events[2])
    assert not events[0].isAccepted()
    assert not events[2].isAccepted()
    qtbot.wait(10)
    assert not open_calls

def test_drop_text_into_filter(window, open_calls, qtbot):
    """
    Unit-test for dragging a text over the signal filter: the window does not
    handle it, so the filter accepts the text as before
    """
    filter_edit = window._ui.filterEdit # pylint: disable=protected-access
    filter_edit.setEnabled(True)
    mime = text_mime("speed")
    events = send_drag(filter_edit, mime)
    assert all(event.isAccepted() for event in events)
    assert filter_edit.text() == "speed"
    qtbot.wait(10)
    assert not open_calls

def test_main_window_drawstyle(opened_window, monkeypatch):
    """
    Unit-test for the draw style setting of MainWindow

    Step 0: Open the settings dialog, check that it gets the current draw
        style and accept it with "steps" draw style
    Step 1: Check that the draw style is saved for the user
    Step 2: Plot all signals and check that the draw style is passed to the
        plotter
    """
    # pylint: disable=protected-access
    received = []
    def accepted_dialog(settings):
        received.append(settings.appearance.drawstyle)
        settings.appearance.drawstyle = "steps"
        return SimpleNamespace(exec=lambda: QDialog.DialogCode.Accepted,
                               get_settings=lambda: settings)
    monkeypatch.setattr("settings_dialog.SettingsDialog", accepted_dialog)

    opened_window.settings_dialog_open()
    assert received == ["auto"]
    assert opened_window._settings["plot"]["drawstyle"] == "steps"
    user_settings = json.loads(
        get_user_settings_path().read_text(encoding="utf-8")
    )
    assert user_settings["plot"]["drawstyle"] == "steps"

    plot_calls = []
    def plot(*_args, **kwargs):
        plot_calls.append(kwargs)
        raise PlotterPlotError
    opened_window._plotter.plot = plot
    opened_window._plot_items.select_all()
    opened_window.plot()
    assert [call["drawstyle"] for call in plot_calls] == ["steps"]

def test_main_window_panel_settings(opened_window, qtbot):
    """
    Unit-test for saving the settings of the panel of plot windows

    Step 0: Plot all signals and check that the panel settings are passed to
        the plotter
    Step 1: Hide the panel by the "Signals" button of the plot window and check
        that it is saved for the user
    Step 2: Hide RMS by the context menu of the statistics and check that the
        metrics are saved for the user
    Step 3: Plot again and check that the saved settings are passed
    """
    # pylint: disable=protected-access
    plot_calls = []
    def plot(*_args, **kwargs):
        plot_calls.append(kwargs)
        pwin = PlotWindow([[pd.DataFrame({"timestamp": [0, 1],
                                          "sig": [0.0, 1.0]})]],
                          f"Plot {len(plot_calls)}",
                          panel_visible=kwargs["panel_visible"],
                          metrics=kwargs["metrics"])
        qtbot.addWidget(pwin)
        return pwin
    opened_window._plotter.plot = plot
    opened_window._plot_items.select_all()
    opened_window.plot()
    assert [(call["panel_visible"], call["metrics"]) for call in plot_calls] \
           == [(True, ["min", "max", "p2p", "mean", "rms"])]
    assert not get_user_settings_path().exists()

    pwin = opened_window._plot_windows["Plot 1"]
    pwin.toolbar._actions["_panel"].trigger()
    assert pwin.panel.isHidden()
    assert opened_window._settings["plot"]["panel"] == {
        "visible": False, "metrics": ["min", "max", "p2p", "mean", "rms"]
    }
    saved = json.loads(get_user_settings_path().read_text(encoding="utf-8"))
    assert saved["plot"]["panel"] == {"visible": False,
                                      "metrics": ["min", "max", "p2p", "mean",
                                                  "rms"]}

    pwin.panel.metric_actions["rms"].trigger()
    saved = json.loads(get_user_settings_path().read_text(encoding="utf-8"))
    assert saved["plot"]["panel"] == {"visible": False,
                                      "metrics": ["min", "max", "p2p",
                                                  "mean"]}

    opened_window.plot()
    assert (plot_calls[-1]["panel_visible"], plot_calls[-1]["metrics"]) == \
           (False, ["min", "max", "p2p", "mean"])
    assert opened_window._plot_windows["Plot 2"].panel.isHidden()

def test_main_window_settings_without_panel(qtbot):
    """
    Unit-test for the user settings saved by a version without the panel and
    with the removed matplotlib toolbar option

    Step 0: Save the shipped default settings without "plot"."panel", with
        "plot"."use_mpl_toolbar" and a changed line width as the user
        settings
    Step 1: Instantiate a MainWindow and check that the panel gets the
        default settings, while the line width of the user is kept
    Step 2: Plot and check that the removed option is not passed to the
        plotter
    """
    with open(get_default_settings_path(), "r",
              encoding="utf-8") as settings_file:
        old_settings = json.load(settings_file)
    del old_settings["plot"]["panel"]
    old_settings["plot"]["use_mpl_toolbar"] = True
    old_settings["plot"]["linewidth"] = 2.0
    save_settings(old_settings)

    window = MainWindow()
    qtbot.addWidget(window)
    # pylint: disable=protected-access
    assert window._settings["plot"]["panel"] == {
        "visible": True, "metrics": ["min", "max", "p2p", "mean", "rms"]
    }
    assert window._settings["plot"]["linewidth"] == 2.0

    plot_calls = []
    def plot(*args, **kwargs):
        plot_calls.append((args, kwargs))
        raise PlotterPlotError
    plotter = fake_plotter(SIGNALS)
    plotter.plot = plot
    window._ready = True
    window._plotter = plotter
    window.file_refresh()
    window._plot_items.select_all()
    window.plot()
    args, kwargs = plot_calls[0]
    assert len(args) == 2
    assert "use_mpl_toolbar" not in kwargs
    assert kwargs["linewidth"] == 2.0
