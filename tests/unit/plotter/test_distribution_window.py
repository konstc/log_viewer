""" Unit-tests for distribution_window.py entities in plot windows """

import math
import time

from matplotlib.backend_bases import MouseButton, MouseEvent
from matplotlib.colors import to_rgba
import numpy as np
import pandas as pd
import pytest
from PyQt6.QtGui import QGuiApplication

# modules under test
from plotter import DistributionWindow, SignalInfo, segment
from plotter.distribution_window import DEFAULT_BINS, MAX_BINS, MAX_STATES, \
                                        MIN_BINS, histogram
from plotter.signal_panel import CURSOR_STATS_MS, STATS_ALL, STATS_CURSORS, \
                                 STATS_VIEW

from .mpl_events import drag_cursor, enable_cursor, mouse_event, \
                        toolbar_action

SPEED = "CAN0.SA0.PDU2.GE0.CCVS1.Speed"
GEAR = "CAN0.SA3.PDU2.GE0.ETC2.Gear"
LEVEL = "CAN0.SA0.PDU2.GE0.LFE.Level"

INFO = {
    SPEED: SignalInfo(unit="km/h"),
    GEAR: SignalInfo(choices={0: "Neutral", 1: "Gear1", 2: "Gear2",
                              3: "Gear3"}),
    LEVEL: SignalInfo(unit="%"),
}

def plot_set() -> list[list[pd.DataFrame]]:
    """
    Gets a plot set of three signals over 10 s: a ramp of the speed from 0 to
    100 sampled every 25 ms, the gear with a value table (0 for 3 s, 1 for
    2 s, 3 for 1 s, 2 for 4 s if held) and a level of 11 distinct values
    """
    t = np.arange(401) / 40
    return [[pd.DataFrame({"timestamp": t, SPEED: t * 10})],
            [pd.DataFrame({"timestamp": [0, 3, 5, 6, 10],
                           GEAR: [0, 1, 3, 2, 2]})],
            [pd.DataFrame({"timestamp": t, LEVEL: np.round(t) * 5})]]

@pytest.fixture(name="make_window")
def fixture_make_window(make_plot_window):
    """
    Factory of plot windows of plot_set() with the distribution window open:
    make_window(drawstyle) returns the plot window and the distribution
    window
    """
    def make(drawstyle: str = "lines"):
        pwin = make_plot_window(plot_set(), signal_info=INFO, time_unit="s",
                                drawstyle=drawstyle)
        toolbar_action(pwin, "_distribution").trigger()
        return pwin, pwin.distribution
    return make

def move_mouse(window: DistributionWindow, x: float) -> str:
    """
    Moves the mouse over the position 'x' on the X axis in the middle of the
    plot of 'window'. Returns the reading
    """
    window.canvas.draw()
    ax = window.ax
    pos_x, pos_y = ax.transData.transform((x, sum(ax.get_ylim()) / 2))
    # pylint: disable-next=protected-access
    MouseEvent("motion_notify_event", window.canvas, pos_x, pos_y)._process()
    return window.readout.text()

def place(pwin, pos1: float, pos2: float) -> None:
    """
    Places C1 at 'pos1' and C2 at 'pos2' with the mouse
    """
    enable_cursor(pwin)
    drag_cursor(pwin, [pos1])
    drag_cursor(pwin, [pos2], button=MouseButton.RIGHT)

def test_distribution_toggle(make_plot_window, qtbot):
    """
    Unit-test for opening and closing the distribution window

    Step 0: Check the unchecked "Distribution" button before "Signals"
    Step 1: Press it and check that a separate window of the plot window is
        open for the selected signal at the visible range
    Step 2: Press it again and check that the window is closed
    Step 3: Open the window and close it by itself: the button is unchecked
    Step 4: Open the window and close the plot window: the distribution
        window is closed with it
    """
    pwin = make_plot_window(plot_set(), signal_info=INFO, time_unit="s")
    action = toolbar_action(pwin, "_distribution")
    texts = [item.text() for item in pwin.toolbar.actions() if item.text()]
    assert texts[-2:] == ["Distribution", "Signals"]
    assert action.isCheckable() and not action.isChecked()
    assert pwin.distribution is None

    action.trigger()
    window = pwin.distribution
    assert isinstance(window, DistributionWindow)
    assert window.isWindow() and window.parent() is pwin
    qtbot.waitExposed(window)
    assert window.windowTitle() == "Distribution: CCVS1.Speed — View"
    assert (window.histogram.x0, window.histogram.x1) == (0, 10)

    with qtbot.waitSignal(window.closed):
        action.trigger()
    assert pwin.distribution is None and not action.isChecked()

    action.trigger()
    with qtbot.waitSignal(pwin.distribution.closed):
        pwin.distribution.close()
    assert pwin.distribution is None and not action.isChecked()

    action.trigger()
    with qtbot.waitSignal(pwin.distribution.closed):
        pwin.close()
    assert pwin.distribution is None

def test_distribution_no_spectrum(make_plot_window):
    """
    Unit-test for the toolbar of spectra

    Check that a plot window of spectra has no "Distribution" button
    """
    spectra = [[pd.DataFrame({"freqs": [0.0, 0.5, 1.0],
                              "sig": [4.0, 2.5, 1.0]})]]
    pwin = make_plot_window(spectra, spectrum=True)
    # pylint: disable-next=protected-access
    assert "_distribution" not in pwin.toolbar._actions
    assert "Distribution" not in [item.text()
                                  for item in pwin.toolbar.actions()]
    pwin.toolbar.set_distribution_checked(True)

def test_distribution_selection(make_window, monkeypatch):
    """
    Unit-test for following the signal selected in the panel

    Step 0: Check that the window shows the distribution of the selected
        signal with its short name in the title
    Step 1: Select other signals and check that the window follows them
    Step 2: Show All and check that the whole signal is computed once for
        each signal
    """
    pwin, window = make_window()
    assert not window.histogram.states

    pwin.panel.select(1)
    assert window.windowTitle() == "Distribution: ETC2.Gear — View"
    assert window.histogram.states
    pwin.panel.select(2)
    assert window.windowTitle() == "Distribution: LFE.Level — View"

    calls = []
    def counted(t, y, x0, x1, hold):
        calls.append((id(t), x0))
        return segment(t, y, x0, x1, hold)
    monkeypatch.setattr("plotter.distribution_window.segment", counted)
    window.range_group.button(STATS_ALL).click()
    assert window.windowTitle() == "Distribution: LFE.Level — All"
    for index in (0, 2, 0, 2):
        pwin.panel.select(index)
    assert calls == [(id(pwin.signals[2].t), -math.inf),
                     (id(pwin.signals[0].t), -math.inf)]

def test_distribution_ranges(make_window, qtbot):
    """
    Unit-test for the ranges of the distribution

    Step 0: Check that View is shown and C1–C2 can not be chosen without
        the cursors
    Step 1: Show All and check that a change of the view does not change it
    Step 2: Show View and check that it is updated after the delay of the
        view statistics, not at once
    Step 3: Place both cursors, show C1–C2 and check its range
    Step 4: Remove the cursors and check that View is shown again
    """
    pwin, window = make_window()
    cursors_button = window.range_group.button(STATS_CURSORS)
    assert window.range == STATS_VIEW
    assert not cursors_button.isEnabled()

    window.range_group.button(STATS_ALL).click()
    assert window.range_name == "All"
    pwin.canvas.figure.axes[0].set_xlim(2, 4)
    qtbot.wait(200)
    assert (window.histogram.x0, window.histogram.x1) == (0, 10)

    window.range_group.button(STATS_VIEW).click()
    assert (window.histogram.x0, window.histogram.x1) == (2, 4)
    pwin.canvas.figure.axes[0].set_xlim(5, 9)
    assert window.histogram.x0 == 2
    qtbot.waitUntil(lambda: window.histogram.x0 == 5)
    assert window.histogram.x1 == 9
    assert window.ax.get_title() == "View, T = 4.000000 s"

    place(pwin, 6.0, 8.0)
    assert cursors_button.isEnabled() and window.range == STATS_VIEW
    cursors_button.click()
    assert window.windowTitle() == "Distribution: CCVS1.Speed — C1–C2"
    assert (window.histogram.x0, window.histogram.x1) == (6, 8)

    pwin.toolbar.cursor_tool.clear()
    assert window.range == STATS_VIEW and not cursors_button.isEnabled()
    assert (window.histogram.x0, window.histogram.x1) == (5, 9)

def test_distribution_cursor_delay(make_window, qtbot):
    """
    Unit-test for the distribution between the cursors while a cursor is
    dragged

    Step 0: Place both cursors and show C1–C2
    Step 1: Drag C2 and check that the distribution is not updated at once
    Step 2: Wait for the update and check that it is not earlier than
        CURSOR_STATS_MS after the last move
    Step 3: Release C2 and check that it is updated at once
    """
    pwin, window = make_window()
    place(pwin, 2.0, 6.0)
    window.range_group.button(STATS_CURSORS).click()
    assert window.histogram.x1 == 6

    drag_cursor(pwin, [6.0, 7.0, 8.0], release=False)
    moved = time.monotonic()
    assert window.histogram.x1 == 6
    qtbot.waitUntil(lambda: window.histogram.x1 == 8)
    assert time.monotonic() - moved >= 0.9 * CURSOR_STATS_MS / 1000

    mouse_event(pwin, "motion_notify_event", 9.0, button=None)
    mouse_event(pwin, "button_release_event", 9.0)
    assert window.histogram.x1 == 9

def test_distribution_states(make_window):
    """
    Unit-test for the distribution by states

    Step 0: Check the held states of the gear with a value table: a bar of
        each value labeled by format_value(), the shares of the time, no
        bins and no cumulative share
    Step 1: Check a level without a value table of 11 distinct values: it is
        shown by states labeled with numbers, rotated
    """
    pwin, window = make_window("steps")
    pwin.panel.select(1)
    hist = window.histogram
    assert hist.states
    assert list(hist.values) == [0, 1, 2, 3]
    assert list(hist.times) == [3, 2, 4, 1]
    ax = window.ax
    assert [patch.get_height() for patch in ax.patches] == \
           pytest.approx([30, 20, 40, 10])
    assert [label.get_text() for label in ax.get_xticklabels()] == \
           ["0 (Neutral)", "1 (Gear1)", "2 (Gear2)", "3 (Gear3)"]
    assert not window.bins.isEnabled() and not window.cumulative.isEnabled()
    assert window.cumulative_ax is None
    assert ax.get_ylabel() == "% of time" and ax.get_xlabel() == ""

    pwin.panel.select(2)
    hist = window.histogram
    assert hist.states and list(hist.values) == list(range(0, 55, 5))
    labels = window.ax.get_xticklabels()
    assert [label.get_text() for label in labels][:3] == ["0", "5", "10"]
    assert labels[0].get_rotation() == 45
    assert window.ax.get_xlabel() == "%"

def test_distribution_states_limit():
    """
    Unit-test for the choice of the states by histogram()

    Check that a signal without a value table is shown by states up to
    MAX_STATES distinct values, by bins above it, and a signal with a value
    table is always shown by states
    """
    for count, states in ((MAX_STATES, True), (MAX_STATES + 1, False)):
        t = np.arange(count + 1, dtype=np.float64)
        seg = segment(t, t, -math.inf, math.inf, True)
        hist = histogram(seg, SignalInfo(), 10)
        assert hist.states == states
        assert hist.values.size == (count if states else 11)
        assert float(np.sum(hist.times)) == count
    info = SignalInfo(choices={0: "Off"})
    assert histogram(seg, info, 10).states

def test_distribution_bins(make_window):
    """
    Unit-test for the distribution by bins

    Step 0: Check the default bins of equal width from the minimum to the
        maximum: their times sum to T, the bars have the color of the line,
        the cumulative share is on the right axis 0…100 %
    Step 1: Change the number of bins and check the bins and its limits
    Step 2: Uncheck Cumulative and check that the right axis is removed
    """
    pwin, window = make_window()
    hist = window.histogram
    assert window.bins.value() == DEFAULT_BINS
    assert window.bins.isEnabled() and window.cumulative.isChecked()
    assert not hist.states
    assert hist.values == pytest.approx(np.linspace(0, 100, DEFAULT_BINS + 1))
    assert float(np.sum(hist.times)) == pytest.approx(10)
    assert hist.times[25] == pytest.approx(0.2)
    ax = window.ax
    assert len(ax.patches) == DEFAULT_BINS
    assert ax.patches[0].get_facecolor() == \
           to_rgba(pwin.signals[0].line.get_color())
    assert ax.get_xlabel() == "km/h" and ax.get_ylabel() == "% of time"
    assert ax.get_title() == "View, T = 10.000000 s"
    cumulative = window.cumulative_ax
    assert cumulative.get_ylim() == (0, 100)
    line = cumulative.get_lines()[0]
    assert list(line.get_xdata()) == pytest.approx(list(hist.values))
    assert line.get_ydata()[-1] == pytest.approx(100)
    assert line.get_ydata()[26] == pytest.approx(52.125)

    window.bins.setValue(10)
    assert window.histogram.values == pytest.approx(np.linspace(0, 100, 11))
    assert len(window.ax.patches) == 10
    assert (window.bins.minimum(), window.bins.maximum()) == \
           (MIN_BINS, MAX_BINS)

    window.cumulative.setChecked(False)
    assert window.cumulative_ax is None
    assert len(window.canvas.figure.axes) == 1
    window.cumulative.setChecked(True)
    assert len(window.canvas.figure.axes) == 2

def test_distribution_readout(make_window):
    """
    Unit-test for the reading of the bar under the mouse

    Step 0: Move the mouse over a bin and check its range, share of the time,
        time and the cumulative share up to its upper edge
    Step 1: Check that the last bin includes its upper edge
    Step 2: Move the mouse out of the axes and check that the reading is
        cleared
    Step 3: Check the reading of a state by its name, between the bars it
        is cleared
    """
    _, window = make_window()
    assert move_mouse(window, 51.0) == \
           "[50, 52): 2.0 % (200.000 ms) · ≤ 52: 52.1 %"
    text = move_mouse(window, 99.5)
    assert text.startswith("[98, 100]: ") and text.endswith("≤ 100: 100.0 %")

    # pylint: disable-next=protected-access
    MouseEvent("motion_notify_event", window.canvas, 1, 1)._process()
    assert window.readout.text() == ""

    pwin, window = make_window("steps")
    pwin.panel.select(1)
    assert move_mouse(window, 3.1) == "Gear3: 10.0 % (1.000000 s)"
    assert move_mouse(window, 2.5) == ""
    assert move_mouse(window, 0.0) == "Neutral: 30.0 % (3.000000 s)"

def test_distribution_copy(make_window):
    """
    Unit-test for copying the distribution

    Step 0: Copy the bins of the speed and check the rows of the signal, its
        unit, the range with its start, end and length, then the bins with
        their times in seconds and shares as numbers
    Step 1: Copy the states of the gear and check their values and names
    """
    pwin, window = make_window()
    window.bins.setValue(10)
    window.copy_button.click()
    rows = QGuiApplication.clipboard().text().split("\n")
    assert rows[:9] == [
        f"Signal\t{SPEED}", "Unit\tkm/h", "Range\tView", "Start\t0",
        "End\t10", "Duration\t10", "lower\tupper\ttime\t%",
        "0\t10\t0.9875\t9.875", "10\t20\t1\t10",
    ]
    assert len(rows) == 7 + 10 + 1 and rows[-1] == ""

    pwin, window = make_window("steps")
    pwin.panel.select(1)
    window.copy_button.click()
    assert QGuiApplication.clipboard().text() == (
        f"Signal\t{GEAR}\nUnit\t\nRange\tView\nStart\t0\nEnd\t10\n"
        "Duration\t10\nvalue\tname\ttime\t%\n0\tNeutral\t3\t30\n"
        "1\tGear1\t2\t20\n2\tGear2\t4\t40\n3\tGear3\t1\t10\n"
    )

def test_distribution_empty_range(make_window):
    """
    Unit-test for a range without samples

    Check that a view out of the signal shows no bars, the controls are
    kept and only the header rows are copied
    """
    pwin, window = make_window()
    window.set_view_range(20, 30)
    assert window.histogram.empty
    assert window.ax.get_title() == "View: no samples"
    assert not window.ax.patches
    assert window.bins.isEnabled()
    assert move_mouse(window, 0.5) == ""
    assert window.copy_text().split("\n")[3:6] == ["Start\tN/A", "End\tN/A",
                                                   "Duration\tN/A"]
    pwin.panel.select(1)
    assert window.histogram.empty
