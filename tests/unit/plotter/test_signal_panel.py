""" Unit-tests for signal_panel.py entities in plot windows """

import math
import time

from matplotlib.lines import STEP_LOOKUP_MAP
import pandas as pd
import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFontDatabase, QGuiApplication, QPalette
from PyQt6.QtWidgets import QLabel, QSizePolicy

# modules under test
from plotter import DEFAULT_METRICS, METRICS, METRICS_BY_KEY, SignalInfo, \
                    SignalPanel, range_stats
from plotter.plot_window import HIGHLIGHT_WIDTH
from plotter.signal_panel import CURSOR_STATS_MS, NO_VALUE, PANEL_WIDTH, \
                                 STATS_ALL, STATS_COLUMNS, STATS_CURSORS, \
                                 STATS_VIEW, SignalTree, line_pixmap, \
                                 metric_text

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
    return row_texts(panel, "c1")

def row_texts(panel: SignalPanel, key: str) -> tuple[str, str]:
    """
    Gets the texts of X and Y of the row 'key' of the cursor readings
    """
    row = panel.cursor_rows[key]
    return row.x.text(), row.y.text()

def shown_rows(panel: SignalPanel) -> list[str]:
    """
    Gets the keys of the shown rows of the cursor readings
    """
    return [key for key, row in panel.cursor_rows.items()
            if not row.name.isHidden()]

def menu_texts(widget) -> list[str]:
    """
    Gets the texts of the actions of the context menu of 'widget', "-" for
    separators
    """
    return ["-" if action.isSeparator() else action.text()
            for action in widget.actions()]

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
    assert not panel.cursor_rows["c2"].sample.pixmap().isNull()
    assert panel.signals_header.title.text() == "Signals"
    assert panel.signals_header.note.isHidden()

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
    panel.set_cursors(12.0, math.nan)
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
    # Held values weighted by time: 80.5, 85 and 90 for 10 s each
    assert stats_column(panel, STATS_ALL) == {"Min": "80.5", "Max": "90",
                                              "P-P": "9.5", "Mean": "85.1667",
                                              "RMS": "85.255"}

    panel.select(3)
    assert panel.stats_header.unit.isHidden()
    assert c1_texts(panel)[1] == "1 (On)"
    # The last sample has no duration
    assert stats_column(panel, STATS_ALL) == {"Min": "1 (On)",
                                              "Max": "2 (Error)",
                                              "P-P": "1", "Mean": "1",
                                              "RMS": "1"}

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

    panel.set_cursors(pos, math.nan)
    assert [panel.item(idx).text(1) for idx in range(4)] == expected
    assert all(panel.item(idx).data(1, Qt.ItemDataRole.ForegroundRole) is None
               for idx in range(4))
    assert all(panel.item(idx).textAlignment(1) & Qt.AlignmentFlag.AlignRight
               for idx in range(4))

    panel.set_cursors(math.nan, math.nan)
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
        pwin.panel.set_cursors(float(pos), math.nan)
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
    # pylint: disable-next=too-many-arguments,too-many-positional-arguments
    def counted(t, y, x0, x1, metrics=None, hold=False):
        if x0 == -math.inf:
            calls.append(id(t))
        return range_stats(t, y, x0, x1, metrics, hold)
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
        signal only, after the delay, while All is kept. View includes the
        values interpolated at the edges of the view: Min is 850 at 5
    Step 3: Zoom out of the samples and check that View is N/A
    """
    pwin = make_plot_window(two_axes_set())
    panel = pwin.panel
    assert stats_column(panel, STATS_VIEW) == stats_column(panel, STATS_ALL)
    all_stats = stats_column(panel, STATS_ALL)

    calls = []
    # pylint: disable-next=too-many-arguments,too-many-positional-arguments
    def counted(t, y, x0, x1, metrics=None, hold=False):
        calls.append((id(t), x0, x1))
        return range_stats(t, y, x0, x1, metrics, hold)
    monkeypatch.setattr("plotter.signal_panel.range_stats", counted)

    pwin.canvas.figure.axes[1].set_xlim(5, 25)
    assert not calls
    qtbot.waitUntil(lambda: stats_column(panel, STATS_VIEW)["Min"] == "850")
    assert stats_column(panel, STATS_VIEW) == {"Min": "850", "Max": "1000",
                                               "P-P": "150", "Mean": "940.625",
                                               "RMS": "942.279"}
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
    Step 1: Check that the menu of the table and its headers has Copy and
        checkable actions of all metrics by groups separated
    Step 2: Check the tooltips of the rows with the definitions of metrics
    Step 3: Show RMS and check that its row is shown and computed and
        panel_settings_changed is emitted
    Step 4: Hide Min and Max and check the emitted settings
    """
    pwin = make_plot_window(two_axes_set(), metrics=["max", "mean", "min",
                                                     "unknown"])
    panel = pwin.panel
    table = panel.stats_table
    emitted = []
    pwin.panel_settings_changed.connect(emitted.append)

    assert list(stats_column(panel, STATS_ALL)) == ["Min", "Max", "Mean"]
    actions = panel.metric_actions
    assert list(actions) == list(METRICS_BY_KEY)
    assert [key for key, action in actions.items() if action.isChecked()] == \
           ["min", "max", "mean"]
    for widget in (table, table.horizontalHeader(), table.verticalHeader()):
        assert widget.contextMenuPolicy() == \
               Qt.ContextMenuPolicy.ActionsContextMenu
        assert menu_texts(widget) == [
            "Copy", "-", "Min", "Max", "P-P", "Mean", "RMS", "Std",
            "Integral", "-", "Median", "P5", "P95", "-", "t(Min)", "t(Max)",
            "-", "Changes", "Duty", "-", "N", "Period", "Period min",
            "Period max", "Jitter",
        ]
    for row, metric in enumerate(METRICS):
        assert table.verticalHeaderItem(row).toolTip() == metric.description

    height = table.height()
    actions["rms"].trigger()
    assert list(stats_column(panel, STATS_ALL)) == ["Min", "Max", "Mean",
                                                    "RMS"]
    assert stats_column(panel, STATS_ALL)["RMS"] == "927.586"
    assert table.height() > height
    assert emitted == [{"visible": True,
                        "metrics": ["min", "max", "mean", "rms"]}]

    actions["min"].trigger()
    actions["max"].trigger()
    assert list(stats_column(panel, STATS_ALL)) == ["Mean", "RMS"]
    assert emitted[-1] == {"visible": True, "metrics": ["mean", "rms"]}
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
    assert emitted == [{"visible": True, "metrics": list(DEFAULT_METRICS)}]

    button.trigger()
    assert pwin.panel.isHidden()
    assert emitted[-1] == {"visible": False, "metrics": list(DEFAULT_METRICS)}

def test_signal_panel_spectrum(make_plot_window):
    """
    Unit-test for the panel of spectra

    Step 0: Instantiate a PlotWindow of spectra of a CSV (unknown time unit)
        drawn with steps and the metrics making sense for spectra or not
    Step 1: Check that X of the cursor is "f" shown as a number without a
        unit
    Step 2: Place both cursors and check that Δ shows Δf by format_number()
        and the rate is hidden
    Step 3: Check that only the metrics of spectra are shown with f instead
        of t and offered in the menu, while RMS stays in the settings
    Step 4: Check that the values are interpolated: spectra are drawn with
        lines
    """
    plot_set = [[pd.DataFrame({"freqs": [0.0, 0.125, 0.25],
                               "sig": [4.0, 2.5, 1.0]})]]
    pwin = make_plot_window(plot_set, spectrum=True, time_unit=None,
                            drawstyle="steps",
                            metrics=["min", "max", "rms", "t_max"])
    panel = pwin.panel

    labels = [label.text() for label in panel.findChildren(QLabel)]
    assert "f" in labels and "t" not in labels
    panel.set_cursors(0.125, math.nan)
    assert c1_texts(panel) == ("0.125", "2.5")

    panel.set_cursors(0.125, 0.25, 2)
    assert row_texts(panel, "delta") == ("+0.125", "-1.5")
    assert panel.cursor_rows["rate"].name.isHidden()
    assert not panel.cursor_rows["delta"].name.isHidden()

    assert stats_column(panel, STATS_ALL) == {"Min": "1", "Max": "4",
                                              "f(Max)": "0"}
    assert stats_column(panel, STATS_CURSORS) == {"Min": "1", "Max": "2.5",
                                                  "f(Max)": "0.125"}
    assert menu_texts(panel.stats_table) == [
        "Copy", "-", "Min", "Max", "P-P", "-", "f(Min)", "f(Max)"
    ]
    assert list(panel.metric_actions) == ["min", "max", "p2p", "t_min",
                                          "t_max"]
    panel.metric_actions["min"].trigger()
    assert pwin.panel_settings["metrics"] == ["max", "rms", "t_max"]

    panel.set_cursors(0.0625, math.nan)
    assert c1_texts(panel) == ("0.0625", "3.25")

@pytest.mark.parametrize("time_unit, texts", [
    ("s", {"c1": "250 Hz", "c2": "1.25 kHz", "delta": "+1 kHz",
           "f_max": "500 Hz", "f_min": "1.5 kHz"}),
    (None, {"c1": "250", "c2": "1250", "delta": "+1000", "f_max": "500",
            "f_min": "1500"}),
])
def test_signal_panel_spectrum_units(time_unit, texts, make_plot_window):
    """
    Unit-test for the units of the panel of spectra

    Step 0: Instantiate a PlotWindow of spectra in dB of signals over seconds
        (J1939) or over an unknown time unit (CSV)
    Step 1: Check that the positions of the cursors and Δf are in Hz or kHz
        for seconds and numbers otherwise
    Step 2: Check that f(Min) and f(Max) of the statistics are in Hz for
        seconds and numbers otherwise
    Step 3: Check that the unit of the amplitude is shown in the list, the
        readings and the header of the statistics
    """
    plot_set = [[pd.DataFrame({"Frequency, Hz": [0.0, 500.0, 1000.0, 1500.0],
                               "sig": [-20.0, 6.0, -3.0, -40.0]})]]
    pwin = make_plot_window(plot_set, spectrum=True, time_unit=time_unit,
                            signal_info={"sig": SignalInfo(unit="dB")},
                            metrics=["max", "t_min", "t_max"])
    panel = pwin.panel

    assert panel.item(0).text(1) == "dB"
    assert panel.stats_header.unit.text() == "[dB]"
    panel.set_cursors(250.0, 1250.0, 1)
    assert row_texts(panel, "c1") == (texts["c1"], "-7 dB")
    assert row_texts(panel, "c2") == (texts["c2"], "-21.5 dB")
    assert row_texts(panel, "delta") == (texts["delta"], "-14.5 dB")
    assert panel.item(0).text(1) == "-7 dB"
    assert stats_column(panel, STATS_ALL) == {
        "Max": "6", "f(Min)": texts["f_min"], "f(Max)": texts["f_max"]
    }

def test_signal_panel_no_signals(qtbot):
    """
    Unit-test for the panel without signals

    Check that nothing is selected and "—" is shown
    """
    panel = SignalPanel([])
    qtbot.addWidget(panel)
    assert panel.selected is None
    assert panel.tree.topLevelItemCount() == 0
    panel.set_cursors(1.0, 2.0, 2)
    panel.set_view_range(0.0, 1.0)
    assert c1_texts(panel) == ("1", NO_VALUE)
    assert row_texts(panel, "delta") == ("+1", NO_VALUE)
    assert row_texts(panel, "rate") == ("1", NO_VALUE)
    assert set(stats_column(panel, STATS_ALL).values()) == {NO_VALUE}
    assert set(stats_column(panel, STATS_CURSORS).values()) == {NO_VALUE}
    assert panel.copy_text() == "C1\t1\t—\nC2\t2\t—\nΔ\t+1\t—\n" \
                                "Rate\t1\t—\n\tAll\tView\tC1–C2\n" + \
                                "".join(f"{title}\t—\t—\t—\n" for title in
                                        ("Min", "Max", "P-P", "Mean", "RMS"))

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

def test_signal_panel_cursor_rows(make_plot_window):
    """
    Unit-test for the rows of the cursor readings with two cursors

    Step 0: Instantiate a PlotWindow with signals with units over seconds
    Step 1: Place C1 only and check that only its row is shown, its name is
        bold
    Step 2: Place C2 only and check that C1 shows "—", C2 is shown and bold
    Step 3: Place both cursors and check that Δ and Rate are shown, the name
        of the active cursor is bold
    """
    pwin = make_plot_window(two_axes_set(), signal_info=INFO, time_unit="s")
    panel = pwin.panel
    rows = panel.cursor_rows

    panel.set_cursors(10.0, math.nan, 1)
    assert shown_rows(panel) == ["c1"]
    assert c1_texts(panel) == ("10.000000 s", "900 rpm")
    assert rows["c1"].name.font().bold()

    panel.set_cursors(math.nan, 20.0, 2)
    assert shown_rows(panel) == ["c1", "c2"]
    assert c1_texts(panel) == (NO_VALUE, NO_VALUE)
    assert row_texts(panel, "c2") == ("20.000000 s", "1000 rpm")
    assert not rows["c1"].name.font().bold()
    assert rows["c2"].name.font().bold()

    panel.set_cursors(10.0, 20.0, 1)
    assert shown_rows(panel) == ["c1", "c2", "delta", "rate"]
    assert rows["c1"].name.font().bold()
    assert not rows["c2"].name.font().bold()
    assert [rows[key].name.text() for key in shown_rows(panel)] == \
           ["C1", "C2", "Δ", "Rate"]

    panel.set_cursors(math.nan, math.nan, 1)
    assert shown_rows(panel) == ["c1"]
    assert not rows["c1"].name.font().bold()

@pytest.mark.parametrize("pos1, pos2, delta, rate", [
    (10.0, 10.0125, ("+12.500 ms", "+0.125 rpm"), ("80 Hz", "10 rpm/s")),
    (10.0, 10.0005, ("+500.000 µs", "+0.005 rpm"), ("2 kHz", "10 rpm/s")),
    (20.0, 10.0, ("-10.000000 s", "-100 rpm"), ("0.1 Hz", "10 rpm/s")),
    (30.0, 25.0, ("-5.000000 s", "+25 rpm"), ("0.2 Hz", "-5 rpm/s")),
    (10.0, 10.0, ("0.000000 s", "0 rpm"), (NO_VALUE, NO_VALUE)),
    (10.0, 40.0, ("+30.000000 s", "N/A"), ("0.0333333 Hz", "N/A")),
])
def test_signal_panel_delta_rows(pos1, pos2, delta, rate, make_plot_window):
    """
    Unit-test for the differences and the rates between the cursors

    Check the signed Δt in s/ms and Δy with the unit, the frequency 1/|Δt|
    in Hz/kHz and the rate Δy/Δt in rpm/s, "—" for Δt = 0 and N/A after the
    end of the signal drawn with lines
    """
    pwin = make_plot_window(two_axes_set(), signal_info=INFO, time_unit="s")
    pwin.panel.set_cursors(pos1, pos2, 2)
    assert row_texts(pwin.panel, "delta") == delta
    assert row_texts(pwin.panel, "rate") == rate

def test_signal_panel_rate_units(make_plot_window):
    """
    Unit-test for the units of the rates

    Step 0: Check that the rate of a value table is "—", while Δy is a
        number without the names of the values
    Step 1: Check that a signal without a unit gets "/s"
    Step 2: Check that the rates over an unknown unit of the X axis are
        numbers without units, while Δy keeps its unit
    """
    pwin = make_plot_window(two_axes_set(), signal_info=INFO, time_unit="s")
    pwin.panel.select(3)
    pwin.panel.set_cursors(0.0, 20.0, 1)
    assert row_texts(pwin.panel, "delta") == ("+20.000000 s", "+1")
    assert row_texts(pwin.panel, "rate") == ("0.05 Hz", NO_VALUE)

    plot_set = [[pd.DataFrame({"timestamp": [0, 10], "ratio": [0, 5]})]]
    pwin = make_plot_window(plot_set, time_unit="s")
    pwin.panel.set_cursors(0.0, 10.0, 1)
    assert row_texts(pwin.panel, "rate") == ("0.1 Hz", "0.5 /s")

    pwin = make_plot_window(two_axes_set(), signal_info=INFO, time_unit=None)
    pwin.panel.set_cursors(10.0, 20.0, 1)
    assert row_texts(pwin.panel, "delta") == ("+10", "+100 rpm")
    assert row_texts(pwin.panel, "rate") == ("0.1", "10")

def test_signal_panel_values_at_active(make_plot_window):
    """
    Unit-test for the values of the list at the active cursor

    Step 0: Place both cursors with C2 active and check the values at C2 and
        "at C2" in the header of the list
    Step 1: Make C1 active and check the values at C1 and "at C1"
    Step 2: Remove C2 and check that the note is hidden
    Step 3: Place C2 only and check the values at it without the note, also
        if C1 is called active
    """
    pwin = make_plot_window(two_axes_set(), signal_info=INFO,
                            drawstyle="steps")
    panel = pwin.panel
    note = panel.signals_header.note
    at_12 = ["900 rpm", "700 rpm", "85 degC", "1 (On)"]
    at_1 = ["800 rpm", "N/A", "N/A", "1 (On)"]

    def values() -> list[str]:
        return [panel.item(idx).text(1) for idx in range(4)]

    panel.set_cursors(1.0, 12.0, 2)
    assert values() == at_12
    assert not note.isHidden() and note.text() == "at C2"
    assert note.foregroundRole() == QPalette.ColorRole.PlaceholderText

    panel.set_cursors(1.0, 12.0, 1)
    assert values() == at_1
    assert note.text() == "at C1"

    panel.set_cursors(1.0, math.nan, 1)
    assert values() == at_1
    assert note.isHidden()

    for active in (2, 1):
        panel.set_cursors(math.nan, 12.0, active)
        assert values() == at_12
        assert note.isHidden()

def test_signal_panel_cursor_stats(make_plot_window, monkeypatch):
    """
    Unit-test for the statistics between the cursors

    Step 0: Check that C1–C2 is hidden with one cursor
    Step 1: Place both cursors and check that C1–C2 is shown with the
        statistics of the selected signal only, the order of the cursors
        does not matter
    Step 2: Select another signal and check that C1–C2 is updated at once
    Step 3: Show N and check that it is computed for C1–C2
    Step 4: Remove C2 and check that C1–C2 is hidden
    """
    pwin = make_plot_window(two_axes_set(), signal_info=INFO)
    panel = pwin.panel
    table = panel.stats_table
    calls = []
    # pylint: disable-next=too-many-arguments,too-many-positional-arguments
    def counted(t, y, x0, x1, metrics=None, hold=False):
        if x0 == 10.0:
            calls.append(id(t))
        return range_stats(t, y, x0, x1, metrics, hold)
    monkeypatch.setattr("plotter.signal_panel.range_stats", counted)

    panel.set_cursors(10.0, math.nan, 1)
    assert table.isColumnHidden(STATS_CURSORS)
    assert not calls

    for pos1, pos2 in ((10.0, 30.0), (30.0, 10.0)):
        panel.set_cursors(pos1, pos2, 1)
        assert not table.isColumnHidden(STATS_CURSORS)
        assert stats_column(panel, STATS_CURSORS) == {
            "Min": "900", "Max": "1000", "P-P": "100", "Mean": "962.5",
            "RMS": "963.392",
        }
    assert calls == [id(pwin.signals[0].t)] * 2

    panel.select(2)
    assert stats_column(panel, STATS_CURSORS)["Min"] == "84.1"
    assert stats_column(panel, STATS_CURSORS)["Max"] == "90"
    assert calls[-1] == id(pwin.signals[2].t)

    panel.metric_actions["n"].trigger()
    assert stats_column(panel, STATS_CURSORS)["N"] == "2"

    panel.set_cursors(10.0, math.nan, 1)
    assert table.isColumnHidden(STATS_CURSORS)

def test_signal_panel_cursor_stats_delay(make_plot_window, monkeypatch,
                                         qtbot):
    """
    Unit-test for the statistics between the cursors while a cursor is
    dragged

    Step 0: Place both cursors and count the calls of range_stats()
    Step 1: Move C2 several times while it is dragged and check that C1–C2
        is not updated at once
    Step 2: Wait for the update and check that it is computed once, not
        earlier than CURSOR_STATS_MS after the last move
    Step 3: Release C2 and check that C1–C2 is updated at once
    """
    pwin = make_plot_window(two_axes_set(), signal_info=INFO)
    panel = pwin.panel
    panel.set_cursors(10.0, 30.0, 2)
    assert stats_column(panel, STATS_CURSORS)["Mean"] == "962.5"
    calls = []
    # pylint: disable-next=too-many-arguments,too-many-positional-arguments
    def counted(t, y, x0, x1, metrics=None, hold=False):
        calls.append((x0, x1))
        return range_stats(t, y, x0, x1, metrics, hold)
    monkeypatch.setattr("plotter.signal_panel.range_stats", counted)

    for pos in (25.0, 22.0, 20.0):
        panel.set_cursors(10.0, pos, 2, True)
    moved = time.monotonic()
    assert not calls
    assert stats_column(panel, STATS_CURSORS)["Mean"] == "962.5"
    assert row_texts(panel, "c2")[1] == "1000 rpm"

    qtbot.waitUntil(lambda: stats_column(panel, STATS_CURSORS)["Mean"] ==
                    "950")
    assert time.monotonic() - moved >= 0.9 * CURSOR_STATS_MS / 1000
    assert calls == [(10.0, 20.0)]

    panel.set_cursors(10.0, 15.0, 2, False)
    assert stats_column(panel, STATS_CURSORS)["Mean"] == "925"
    assert calls == [(10.0, 20.0), (10.0, 15.0)]
    qtbot.wait(2 * CURSOR_STATS_MS)
    assert len(calls) == 2

def test_signal_panel_copy(make_plot_window):
    """
    Unit-test for copying the readings and the statistics

    Step 0: Place both cursors and press Copy in the menu of the statistics
    Step 1: Check the clipboard: the full name of the selected signal with
        its unit, the shown readings and the shown statistics as
        tab-separated values in the shown form
    Step 2: Remove C2 and check that its rows and C1–C2 are not copied
    """
    pwin = make_plot_window(two_axes_set(), signal_info=INFO, time_unit="s",
                            drawstyle="steps")
    panel = pwin.panel
    panel.set_cursors(10.0, 20.0, 1)
    assert panel.stats_table.actions()[0] is panel.copy_action
    panel.copy_action.trigger()
    view = stats_column(panel, STATS_VIEW)
    assert view == stats_column(panel, STATS_ALL)
    assert QGuiApplication.clipboard().text() == (
        f"{SPEED_SA0}\trpm\n"
        "C1\t10.000000 s\t900 rpm\n"
        "C2\t20.000000 s\t1000 rpm\n"
        "Δ\t+10.000000 s\t+100 rpm\n"
        "Rate\t0.1 Hz\t10 rpm/s\n"
        "\tAll\tView\tC1–C2\n"
        f"Min\t800\t{view['Min']}\t900\n"
        f"Max\t1000\t{view['Max']}\t1000\n"
        f"P-P\t200\t{view['P-P']}\t100\n"
        f"Mean\t900\t{view['Mean']}\t900\n"
        f"RMS\t903.696\t{view['RMS']}\t900\n"
    )

    panel.select(3)
    panel.set_cursors(10.0, math.nan, 1)
    assert panel.copy_text().split("\n")[:3] == [
        STATE, "C1\t10.000000 s\t1 (On)", "\tAll\tView"
    ]

def test_signal_panel_distribution_metrics(make_plot_window):
    """
    Unit-test for the quantiles and Jitter of held states with a value table

    Check All, View and C1–C2 in the copied text: the quantiles with the
    names of the values, Jitter in units of time, the held values at the ends
    of the ranges are weighed. Jitter of two samples is N/A
    """
    plot_set = [[pd.DataFrame({"t": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 11],
                               STATE: [0] * 6 + [1, 1, 2, 2, 2]})]]
    panel = make_plot_window(plot_set, signal_info=INFO, time_unit="s",
                             drawstyle="steps",
                             metrics=["median", "p5", "p95", "jitter"]).panel
    panel.set_view_range(5.5, 9.5)
    panel.set_cursors(11.0, 8.0, 1)
    assert panel.copy_text().split("\n")[-6:] == [
        "\tAll\tView\tC1–C2", "Median\t0 (Off)\t1 (On)\t2 (Error)",
        "P5\t0 (Off)\t0 (Off)\t2 (Error)",
        "P95\t2 (Error)\t2 (Error)\t2 (Error)",
        "Jitter\t300.000 ms\t0.000000 s\t500.000 ms", "",
    ]
    panel.set_cursors(8.5, 10.0, 1)
    assert stats_column(panel, STATS_CURSORS)["Jitter"] == "N/A"

def test_signal_panel_width(make_plot_window, qtbot):
    """
    Unit-test for the default width of the panel

    Check that three columns of the statistics fit a time of 11 characters
    at PANEL_WIDTH without eliding
    """
    pwin = make_plot_window(two_axes_set(), signal_info=INFO, time_unit="s")
    pwin.resize(1200, 800)
    qtbot.waitExposed(pwin)
    panel = pwin.panel
    panel.set_cursors(10.0, 20.0, 1)
    qtbot.waitUntil(lambda: panel.width() == PANEL_WIDTH)
    table = panel.stats_table
    for column in range(len(STATS_COLUMNS)):
        table.item(0, column).setText("12.345678 s")
        assert table.sizeHintForColumn(column) <= table.columnWidth(column)

@pytest.mark.parametrize("key, value, unit, x_unit, expected", [
    ("min", 1.0, None, "s", "1 (On)"),
    ("p2p", 1.0, "rpm", "s", "1"),
    ("integral", 12.5, "rpm", "s", "12.5 rpm·s"),
    ("integral", 12.5, "rpm", None, "12.5"),
    ("integral", 12.5, None, "s", "12.5"),
    ("integral", math.nan, "rpm", "s", "N/A"),
    ("duty", 50.0, "rpm", "s", "50 %"),
    ("duty", 100 / 3, None, "s", "33.3333 %"),
    ("duty", math.nan, None, "s", "N/A"),
    ("n", 3.0, "rpm", "s", "3"),
    ("changes", 0.0, None, None, "0"),
    ("t_min", 0.0125, "rpm", "s", "12.500 ms"),
    ("t_max", 1500.0, "rpm", "Hz", "1.5 kHz"),
    ("t_min", 0.25, None, "Hz", "0.25 Hz"),
    ("t_max", 0.25, None, None, "0.25"),
    ("t_max", math.nan, None, "Hz", "N/A"),
    ("period", 0.0125, "rpm", None, "0.0125"),
    ("period", math.nan, "rpm", "s", "N/A"),
    ("p95", 2.5, "rpm", "s", "2.5"),
    ("jitter", 0.0005, None, "s", "500.000 µs"),
])
# pylint: disable-next=too-many-arguments,too-many-positional-arguments
def test_metric_text(key, value, unit, x_unit, expected):
    """
    Unit-test for metric_text() function

    Check the texts of the kinds of metrics: values with the names of the
    value table, numbers, integrals with the unit times seconds, percents,
    counts and positions on the X axis in s, Hz or without a unit
    """
    info = SignalInfo(unit=unit, choices={1: "On"})
    assert metric_text(METRICS_BY_KEY[key], value, info, x_unit) == expected
