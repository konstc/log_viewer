""" Unit-tests for signal_panel.py entities in plot windows """

import math

from matplotlib.lines import STEP_LOOKUP_MAP
import pandas as pd
import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFontDatabase, QPalette
from PyQt6.QtWidgets import QLabel, QSizePolicy

# modules under test
from plotter import SignalInfo, SignalPanel, range_stats
from plotter.plot_window import HIGHLIGHT_WIDTH
from plotter.signal_panel import NO_VALUE, STATS_ALL, STATS_COLUMNS, \
                                 STATS_CURSORS, STATS_VIEW, SignalTree, \
                                 line_pixmap

SPEED_SA0 = "CAN0.SA0.PDU2.GE0.EEC1.EngineSpeed"
SPEED_SA3 = "CAN0.SA3.PDU2.GE0.EEC1.EngineSpeed"
COOLANT = "CAN0.SA0.PDU2.GE0.ET1.CoolantTemp"
STATE = "CAN0.SA0.PDU2.GE0.DM1.LampState"

INFO = {
    SPEED_SA0: SignalInfo(unit="rpm", comment="Engine speed"),
    SPEED_SA3: SignalInfo(unit="rpm"),
    COOLANT: SignalInfo(unit="degC"),
    STATE: SignalInfo(choices={0: "Off", 1: "On", 2: "Error"}),
}

def two_axes_set() -> list[list[pd.DataFrame]]:
    """
    Gets a plot set of J1939 signals: two engine speeds of different SAs on
    the 1st axes, the coolant temperature and the lamp state on the 2nd one
    """
    return [
        [pd.DataFrame({"timestamp": [0, 10, 20, 30],
                       SPEED_SA0: [800, 900, 1000, 950]}),
         pd.DataFrame({"timestamp": [5, 15, 25],
                       SPEED_SA3: [700, 750, 800]})],
        [pd.DataFrame({"timestamp": [2, 12, 22, 32],
                       COOLANT: [80.5, 85, 90, 88]}),
         pd.DataFrame({"timestamp": [0, 20],
                       STATE: [1, 2]})],
    ]

def tree_rows(panel: SignalPanel) -> list[tuple[int, str, str]]:
    """
    Gets the rows of the list of 'panel' in the shown order: depth, name and
    value
    """
    rows = []
    def collect(item, depth):
        for idx in range(item.childCount()):
            child = item.child(idx)
            rows.append((depth, child.text(0), child.text(1)))
            collect(child, depth + 1)
    collect(panel.tree.invisibleRootItem(), 0)
    return rows

def selected_names(panel: SignalPanel) -> list[str]:
    """
    Gets the names of the selected items of the list of 'panel'
    """
    return [item.text(0) for item in panel.tree.selectedItems()]

def stats_column(panel: SignalPanel, column: int) -> dict[str, str]:
    """
    Gets the texts of the shown rows of 'column' of the statistics by the
    titles of the metrics
    """
    table = panel.stats_table
    return {table.verticalHeaderItem(row).text(): table.item(row, column).text()
            for row in range(table.rowCount()) if not table.isRowHidden(row)}

def c1_texts(panel: SignalPanel) -> tuple[str, str]:
    """
    Gets the texts of X and Y of the C1 row of the cursor readings
    """
    row = panel.cursor_rows["c1"]
    return row.x.text(), row.y.text()

def test_signal_panel_layout(make_plot_window):
    """
    Unit-test for the layout of the panel

    Step 0: Instantiate a PlotWindow with signals on two axes
    Step 1: Check the sections in the vertical splitter: only the list is
        stretched, the others have the height of their contents
    Step 2: Check the section titles and that the numbers of the readings
        and the statistics use the fixed font, aligned to the right and the
        readings can be selected
    Step 3: Check that only C1 row of the readings and All and View columns
        of the statistics are shown
    Step 4: Check the list: two columns without the header and one selection
    """
    pwin = make_plot_window(two_axes_set(), signal_info=INFO,
                            time_unit="s")
    panel = pwin.panel

    splitter = panel.splitter
    assert splitter.orientation() == Qt.Orientation.Vertical
    assert splitter.count() == 3
    assert not splitter.childrenCollapsible()
    assert splitter.widget(0).isAncestorOf(panel.tree)
    assert splitter.widget(1).isAncestorOf(panel.cursor_header)
    assert splitter.widget(2).isAncestorOf(panel.stats_table)
    for idx in (1, 2):
        assert splitter.widget(idx).sizePolicy().verticalPolicy() == \
               QSizePolicy.Policy.Fixed

    assert panel.cursor_header.title.text() == "Cursor"
    assert panel.stats_header.title.text() == "Statistics"
    for header in (panel.cursor_header, panel.stats_header):
        assert header.title.foregroundRole() == QPalette.ColorRole.PlaceholderText

    fixed = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    c1_row = panel.cursor_rows["c1"]
    for label in (c1_row.x, c1_row.y):
        assert label.font().family() == fixed.family()
        assert label.alignment() & Qt.AlignmentFlag.AlignRight
        assert label.textInteractionFlags() & \
               Qt.TextInteractionFlag.TextSelectableByMouse
    assert c1_row.name.text() == "C1"
    assert not c1_row.sample.pixmap().isNull()
    for key in ("c2", "delta", "rate"):
        assert all(widget.isHidden()
                   for widget in panel.cursor_rows[key].widgets())

    table = panel.stats_table
    assert [table.horizontalHeaderItem(col).text()
            for col in range(table.columnCount())] == list(STATS_COLUMNS)
    assert not table.isColumnHidden(STATS_ALL)
    assert not table.isColumnHidden(STATS_VIEW)
    assert table.isColumnHidden(STATS_CURSORS)
    assert not table.showGrid() and table.alternatingRowColors()
    assert table.item(0, STATS_ALL).font().family() == fixed.family()
    assert table.item(0, STATS_ALL).textAlignment() & \
           Qt.AlignmentFlag.AlignRight
    assert not table.item(0, STATS_ALL).flags() & Qt.ItemFlag.ItemIsEditable

    assert isinstance(panel.tree, SignalTree)
    assert panel.tree.isHeaderHidden()
    assert panel.tree.columnCount() == 2
    assert panel.tree.selectionMode() == \
           panel.tree.SelectionMode.SingleSelection
    assert panel.tree.textElideMode() == Qt.TextElideMode.ElideMiddle

def test_signal_panel_stats_height(make_plot_window, qtbot):
    """
    Unit-test for the height of the statistics

    Check that it fits the header and the shown rows without scrolling
    """
    pwin = make_plot_window(two_axes_set())
    qtbot.waitExposed(pwin)
    table = pwin.panel.stats_table
    rows = sum(table.rowHeight(row) for row in range(table.rowCount()))
    assert table.height() == table.horizontalHeader().height() + rows
    assert table.viewport().height() >= rows
    assert table.verticalScrollBarPolicy() == \
           Qt.ScrollBarPolicy.ScrollBarAlwaysOff

def test_signal_panel_groups(make_plot_window):
    """
    Unit-test for the list of signals on several axes

    Step 0: Instantiate a PlotWindow with signals on two axes
    Step 1: Check that the signals are grouped under expanded "Plot N" items
        which can not be selected, with short names: the speeds of
        different SAs get the components up to the SA
    Step 2: Check that the first signal is selected
    """
    pwin = make_plot_window(two_axes_set(), signal_info=INFO)
    panel = pwin.panel

    assert [(depth, name) for depth, name, _ in tree_rows(panel)] == [
        (0, "Plot 1"),
        (1, "SA0.PDU2.GE0.EEC1.EngineSpeed"),
        (1, "SA3.PDU2.GE0.EEC1.EngineSpeed"),
        (0, "Plot 2"),
        (1, "ET1.CoolantTemp"),
        (1, "DM1.LampState"),
    ]
    tree = panel.tree
    for idx in range(tree.topLevelItemCount()):
        group = tree.topLevelItem(idx)
        assert group.isExpanded()
        assert group.isFirstColumnSpanned()
        assert not group.flags() & Qt.ItemFlag.ItemIsSelectable
    assert panel.selected == 0
    assert selected_names(panel) == ["SA0.PDU2.GE0.EEC1.EngineSpeed"]

def test_signal_panel_flat(make_plot_window):
    """
    Unit-test for the list of signals on a single axes

    Check that the list is flat, the items have the line samples and the
    tooltips: the full name with the metadata or just the full name
    """
    plot_set = [[plot for plots in two_axes_set() for plot in plots]]
    pwin = make_plot_window(plot_set, signal_info=INFO)
    panel = pwin.panel

    assert [(depth, name) for depth, name, _ in tree_rows(panel)] == [
        (0, "SA0.PDU2.GE0.EEC1.EngineSpeed"),
        (0, "SA3.PDU2.GE0.EEC1.EngineSpeed"),
        (0, "ET1.CoolantTemp"),
        (0, "DM1.LampState"),
    ]
    item = panel.item(0)
    assert not item.icon(0).isNull()
    assert item.toolTip(0).startswith(f"<b>{SPEED_SA0}</b>")
    assert "Engine speed" in item.toolTip(0)
    no_info = make_plot_window([[pd.DataFrame({"t": [0, 1], "a.b.c": [0, 1]})]])
    assert no_info.panel.item(0).text(0) == "b.c"
    assert no_info.panel.item(0).toolTip(0) == "a.b.c"

def test_signal_panel_keyboard(make_plot_window, qtbot):
    """
    Unit-test for changing the selection by the keyboard

    Step 0: Instantiate a PlotWindow with signals on two axes
    Step 1: Press Down in the list and check that the next signal is
        selected and the group item is skipped
    Step 2: Press Up and check that the selection goes back
    Step 3: Press Up at the first signal and check that it stays selected
    Step 4: Click the group item and check that the selection is kept
    """
    pwin = make_plot_window(two_axes_set(), signal_info=INFO)
    panel = pwin.panel
    tree = panel.tree
    selections = []
    panel.selection_changed.connect(selections.append)

    tree.setFocus()
    for expected in (1, 2, 3, 3):
        qtbot.keyClick(tree, Qt.Key.Key_Down)
        assert panel.selected == expected
    for expected in (2, 1, 0, 0):
        qtbot.keyClick(tree, Qt.Key.Key_Up)
        assert panel.selected == expected
    assert selections == [1, 2, 3, 2, 1, 0]

    group = tree.topLevelItem(1)
    qtbot.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton,
                     pos=tree.visualItemRect(group).center())
    assert panel.selected == 0
    assert len(tree.selectedItems()) == 1
    qtbot.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.ControlModifier,
                     pos=tree.visualItemRect(panel.item(0)).center())
    assert selected_names(panel) == ["SA0.PDU2.GE0.EEC1.EngineSpeed"]

def test_signal_panel_selection(make_plot_window):
    """
    Unit-test for the selection of a signal

    Step 0: Instantiate a PlotWindow with signals on two axes and place the
        cursor
    Step 1: Select the coolant temperature and check the headers of the
        sections, Y of the cursor and the statistics
    Step 2: Select the lamp state and check that its values are shown with
        the names of the value table and without a unit
    """
    pwin = make_plot_window(two_axes_set(), signal_info=INFO, time_unit="s",
                            drawstyle="steps")
    panel = pwin.panel
    panel.set_cursor(12.0)
    assert panel.cursor_header.name.full_text() == \
           "SA0.PDU2.GE0.EEC1.EngineSpeed"
    assert c1_texts(panel) == ("12.000000 s", "900 rpm")

    panel.select(2)
    assert panel.selected == 2
    for header in (panel.cursor_header, panel.stats_header):
        assert header.name.full_text() == "ET1.CoolantTemp"
        assert header.name.toolTip().startswith(f"<b>{COOLANT}</b>")
        assert not header.sample.isHidden()
    assert panel.cursor_header.unit.isHidden()
    assert panel.stats_header.unit.text() == "[degC]"
    assert c1_texts(panel) == ("12.000000 s", "85 degC")
    assert stats_column(panel, STATS_ALL) == {"Min": "80.5", "Max": "90",
                                              "RMS": "85.9495"}

    panel.select(3)
    assert panel.stats_header.unit.isHidden()
    assert c1_texts(panel)[1] == "1 (On)"
    assert stats_column(panel, STATS_ALL) == {"Min": "1 (On)",
                                              "Max": "2 (Error)",
                                              "RMS": "1.58114"}

def test_signal_panel_highlight(make_plot_window):
    """
    Unit-test for the highlight of the selected line

    Step 0: Instantiate a PlotWindow with the line width 2
    Step 1: Check that the line of the first signal is HIGHLIGHT_WIDTH times
        wider and over the other lines
    Step 2: Select another signal and check that the previous line gets its
        width and zorder back
    """
    pwin = make_plot_window(two_axes_set(), linewidth=2.0)
    lines = [signal.line for signal in pwin.signals]
    base_zorder = lines[1].get_zorder()

    assert HIGHLIGHT_WIDTH > 1
    assert lines[0].get_linewidth() == pytest.approx(2.0 * HIGHLIGHT_WIDTH)
    assert lines[0].get_zorder() > max(line.get_zorder()
                                       for line in lines[1:])

    pwin.panel.select(2)
    assert lines[2].get_linewidth() == pytest.approx(2.0 * HIGHLIGHT_WIDTH)
    assert lines[2].get_zorder() > base_zorder
    assert lines[0].get_linewidth() == pytest.approx(2.0)
    assert lines[0].get_zorder() == base_zorder

@pytest.mark.parametrize("drawstyle, pos, expected", [
    ("steps", 12.0, ["900 rpm", "700 rpm", "85 degC", "1 (On)"]),
    ("lines", 12.0, ["920 rpm", "735 rpm", "85 degC", "1.6"]),
    ("steps", 1.0, ["800 rpm", "N/A", "N/A", "1 (On)"]),
    ("steps", 40.0, ["950 rpm", "800 rpm", "88 degC", "2 (Error)"]),
    ("lines", 40.0, ["N/A", "N/A", "N/A", "N/A"]),
])
def test_signal_panel_values(drawstyle, pos, expected, make_plot_window):
    """
    Unit-test for the values of the list of signals

    Step 0: Instantiate a PlotWindow with signals with units and a value
        table
    Step 1: Check that without the cursor only units of the secondary color
        are shown
    Step 2: Place the cursor and check the values with their units: held or
        interpolated according to the drawstyle, N/A before the first sample
        and after the last one with "lines"
    Step 3: Remove the cursor and check that units are shown again
    """
    pwin = make_plot_window(two_axes_set(), signal_info=INFO,
                            drawstyle=drawstyle)
    panel = pwin.panel
    secondary = panel.palette().color(QPalette.ColorRole.PlaceholderText)
    units = ["rpm", "rpm", "degC", ""]

    assert [panel.item(idx).text(1) for idx in range(4)] == units
    assert all(panel.item(idx).foreground(1).color() == secondary
               for idx in range(4))
    assert c1_texts(panel) == (NO_VALUE, NO_VALUE)

    panel.set_cursor(pos)
    assert [panel.item(idx).text(1) for idx in range(4)] == expected
    assert all(panel.item(idx).data(1, Qt.ItemDataRole.ForegroundRole) is None
               for idx in range(4))
    assert all(panel.item(idx).textAlignment(1) & Qt.AlignmentFlag.AlignRight
               for idx in range(4))

    panel.set_cursor(math.nan)
    assert [panel.item(idx).text(1) for idx in range(4)] == units
    assert c1_texts(panel) == (NO_VALUE, NO_VALUE)

def test_signal_panel_steps_values(make_plot_window):
    """
    Unit-test for the values under the cursor with "steps" drawstyle

    Place the cursor at each sample of each signal and between them and
    check that the value of each signal is the height of its drawn step at
    the cursor position, N/A before the first sample
    """
    plot_set = [
        [pd.DataFrame({"timestamp": [0, 10, 20], "state": [2, 3, 2]})],
        [pd.DataFrame({"timestamp": [5, 15, 25], "mode": [0, 1, 0]})]
    ]
    pwin = make_plot_window(plot_set, drawstyle="steps")
    for pos in [0, 5, 7, 10, 15, 20, 24, 25]:
        pwin.panel.set_cursor(float(pos))
        for idx, signal in enumerate(pwin.signals):
            line = signal.line
            xs, ys = STEP_LOOKUP_MAP[line.get_drawstyle()](line.get_xdata(),
                                                           line.get_ydata())
            drawn = ys[xs <= pos]
            text = pwin.panel.item(idx).text(1)
            if len(drawn):
                assert float(text) == drawn[-1], (pos, signal.name)
            else:
                assert text == "N/A"

def test_signal_panel_all_stats_once(make_plot_window, monkeypatch):
    """
    Unit-test for the statistics of the whole signals

    Step 0: Count the calls of range_stats() for the whole range
    Step 1: Instantiate a PlotWindow and select the signals one by one twice
    Step 2: Check that the statistics of each signal are computed once
    """
    calls = []
    def counted(t, y, x0, x1, metrics=None):
        if x0 == -math.inf:
            calls.append(id(t))
        return range_stats(t, y, x0, x1, metrics)
    monkeypatch.setattr("plotter.signal_panel.range_stats", counted)

    pwin = make_plot_window(two_axes_set())
    for _ in range(2):
        for idx in range(4):
            pwin.panel.select(idx)
    assert sorted(calls) == sorted(id(signal.t) for signal in pwin.signals)

def test_signal_panel_view_stats(make_plot_window, monkeypatch, qtbot):
    """
    Unit-test for the statistics of the visible range

    Step 0: Instantiate a PlotWindow and check that All and View are equal at
        the original view
    Step 1: Count the calls of range_stats() for the visible range
    Step 2: Zoom the X axis and check that View is updated for the selected
        signal only, after the delay, while All is kept
    Step 3: Zoom out of the samples and check that View is N/A
    """
    pwin = make_plot_window(two_axes_set())
    panel = pwin.panel
    assert stats_column(panel, STATS_VIEW) == stats_column(panel, STATS_ALL)
    all_stats = stats_column(panel, STATS_ALL)

    calls = []
    def counted(t, y, x0, x1, metrics=None):
        calls.append((id(t), x0, x1))
        return range_stats(t, y, x0, x1, metrics)
    monkeypatch.setattr("plotter.signal_panel.range_stats", counted)

    pwin.canvas.figure.axes[1].set_xlim(5, 25)
    assert not calls
    qtbot.waitUntil(lambda: stats_column(panel, STATS_VIEW)["Min"] == "900")
    assert stats_column(panel, STATS_VIEW) == {"Min": "900", "Max": "1000",
                                               "RMS": "951.315"}
    assert stats_column(panel, STATS_ALL) == all_stats
    assert calls == [(id(pwin.signals[0].t), 5, 25)]

    pwin.canvas.figure.axes[0].set_xlim(100, 200)
    qtbot.waitUntil(lambda: stats_column(panel, STATS_VIEW)["Min"] == "N/A")
    assert set(stats_column(panel, STATS_VIEW).values()) == {"N/A"}

def test_signal_panel_metrics_menu(make_plot_window):
    """
    Unit-test for the menu of the metrics of the statistics

    Step 0: Instantiate a PlotWindow with the metrics from the settings
        (unknown ids are ignored)
    Step 1: Check that the menu of the table and its headers has checkable
        actions of all metrics
    Step 2: Show RMS and check that its row is shown and computed and
        panel_settings_changed is emitted
    Step 3: Hide Min and Max and check the emitted settings
    """
    pwin = make_plot_window(two_axes_set(), metrics=["max", "mean", "min"])
    panel = pwin.panel
    table = panel.stats_table
    emitted = []
    pwin.panel_settings_changed.connect(emitted.append)

    assert list(stats_column(panel, STATS_ALL)) == ["Min", "Max"]
    actions = panel.metric_actions
    assert list(actions) == ["min", "max", "rms"]
    assert [action.isChecked() for action in actions.values()] == \
           [True, True, False]
    for widget in (table, table.horizontalHeader(), table.verticalHeader()):
        assert widget.contextMenuPolicy() == \
               Qt.ContextMenuPolicy.ActionsContextMenu
        assert widget.actions() == list(actions.values())

    height = table.height()
    actions["rms"].trigger()
    assert list(stats_column(panel, STATS_ALL)) == ["Min", "Max", "RMS"]
    assert stats_column(panel, STATS_ALL)["RMS"] == "915.492"
    assert table.height() > height
    assert emitted == [{"visible": True, "metrics": ["min", "max", "rms"]}]

    actions["min"].trigger()
    actions["max"].trigger()
    assert list(stats_column(panel, STATS_ALL)) == ["RMS"]
    assert emitted[-1] == {"visible": True, "metrics": ["rms"]}
    assert pwin.panel_settings == emitted[-1]

def test_signal_panel_toggle(make_plot_window):
    """
    Unit-test for the "Signals" button of the toolbar

    Step 0: Instantiate a PlotWindow with the hidden panel and check that the
        button is not checked
    Step 1: Press the button and check that the panel is shown and the
        settings are emitted
    Step 2: Press it again and check that the panel is hidden
    """
    pwin = make_plot_window(two_axes_set(), panel_visible=False)
    # pylint: disable-next=protected-access
    button = pwin.toolbar._actions["_panel"]
    emitted = []
    pwin.panel_settings_changed.connect(emitted.append)
    assert pwin.panel.isHidden()
    assert not button.isChecked()

    button.trigger()
    assert not pwin.panel.isHidden()
    assert emitted == [{"visible": True, "metrics": ["min", "max", "rms"]}]

    button.trigger()
    assert pwin.panel.isHidden()
    assert emitted[-1] == {"visible": False, "metrics": ["min", "max", "rms"]}

def test_signal_panel_spectrum(make_plot_window):
    """
    Unit-test for the panel of spectra

    Step 0: Instantiate a PlotWindow of spectra with all metrics
    Step 1: Check that X of the cursor is "f" without a unit of time
    Step 2: Check that only Min and Max are shown and offered in the menu,
        while RMS stays in the settings
    """
    plot_set = [[pd.DataFrame({"freqs": [0.0, 0.125, 0.25],
                               "sig": [4.0, 2.5, 1.0]})]]
    pwin = make_plot_window(plot_set, spectrum=True, time_unit=None)
    panel = pwin.panel

    labels = [label.text() for label in panel.findChildren(QLabel)]
    assert "f" in labels and "t" not in labels
    panel.set_cursor(0.125)
    assert c1_texts(panel) == ("0.125", "2.5")

    assert list(stats_column(panel, STATS_ALL)) == ["Min", "Max"]
    assert list(panel.metric_actions) == ["min", "max"]
    panel.metric_actions["min"].trigger()
    assert pwin.panel_settings["metrics"] == ["max", "rms"]

def test_signal_panel_no_signals(qtbot):
    """
    Unit-test for the panel without signals

    Check that nothing is selected and "—" is shown
    """
    panel = SignalPanel([])
    qtbot.addWidget(panel)
    assert panel.selected is None
    assert panel.tree.topLevelItemCount() == 0
    panel.set_cursor(1.0)
    panel.set_view_range(0.0, 1.0)
    assert c1_texts(panel) == ("1", NO_VALUE)
    assert set(stats_column(panel, STATS_ALL).values()) == {NO_VALUE}

def test_line_pixmap(qtbot):  # pylint: disable=unused-argument
    """
    Unit-test for line_pixmap() function

    Check that the sample is drawn in the middle with the color of the line
    for the device pixel ratio
    """
    pixmap = line_pixmap("#ff0000", "-", 1.0, ratio=2.0)
    assert pixmap.devicePixelRatio() == 2.0
    assert (pixmap.width(), pixmap.height()) == (40, 20)
    image = pixmap.toImage()
    assert image.pixelColor(20, 10).red() == 255
    assert image.pixelColor(20, 10).green() == 0
    assert image.pixelColor(20, 0).alpha() == 0
