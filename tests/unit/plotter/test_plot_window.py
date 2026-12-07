""" Unit-tests for plot_window.py entities """

import numpy as np
import pandas as pd
import pytest

# modules under test
from plotter import PlotWindow, SignalInfo, SignalPanel
from plotter.plot_window import DRAWSTYLES, series_arrays

def enum_plot_set() -> list[list[pd.DataFrame]]:
    """
    Gets a plot set of two enum-like signals sampled at different timestamps
    on separate axes
    """
    return [
        [pd.DataFrame({"timestamp": [0, 10, 20], "state": [2, 3, 2]})],
        [pd.DataFrame({"timestamp": [5, 15, 25], "mode": [0, 1, 0]})]
    ]

def signal_lines(pwin: PlotWindow) -> dict:
    """
    Gets the plot lines of signals of 'pwin' (without cursor lines) by signal
    names
    """
    return {line.get_label(): line
            for ax in pwin.canvas.figure.axes for line in ax.get_lines()
            if not line.get_label().startswith("_")}

def axes_labels(pwin: PlotWindow) -> list[tuple[list[str], str]]:
    """
    Gets the labels of plot lines and the Y label of each axes of 'pwin'
    """
    return [([line.get_label() for line in ax.get_lines()
              if not line.get_label().startswith("_")],
             ax.get_ylabel())
            for ax in pwin.canvas.figure.axes]

def ytick_labels(pwin: PlotWindow) -> list[list[str]]:
    """
    Gets the Y tick labels of each axes of drawn 'pwin'
    """
    pwin.canvas.draw()
    return [[label.get_text() for label in ax.get_yticklabels()]
            for ax in pwin.canvas.figure.axes]

def test_plot_window(setup_plot_list, make_plot_window):
    """
    Unit-tests for PlotWindow with the signal panel

    Step 0: Instantiate a PlotWindow with setup_plot_list fixture (an empty
        plot list and two series with unsorted timestamps)
    Step 1: Check that each signal has float64 samples sorted by time, its
        own line, metadata and the index of its axes
    Step 2: Check that the panel is placed next to the canvas in the splitter
        and none of them can be collapsed
    Step 3: Check that the toolbar has the checked "Signals" button
    Step 4: Check that the axes have no legends: the panel shows the names
        and the lines of the signals
    """
    pwin = make_plot_window(setup_plot_list)

    assert [signal.name for signal in pwin.signals] == ["sig1", "sig2"]
    sig1, sig2 = pwin.signals
    assert sig1.t.dtype == np.float64 and sig1.y.dtype == np.float64
    assert list(sig1.t) == [0, 2, 4] and list(sig1.y) == [0, 2, 4]
    assert list(sig2.t) == [1, 3, 5] and list(sig2.y) == [0, 2, 4]
    axes = pwin.canvas.figure.axes
    assert sig1.line in axes[1].get_lines()
    assert sig2.line in axes[2].get_lines()
    assert (sig1.plot, sig2.plot) == (1, 2)
    assert (sig1.ax, sig2.ax) == (axes[1], axes[2])
    assert sig1.info == SignalInfo()

    assert isinstance(pwin.panel, SignalPanel)
    assert pwin.splitter.widget(0) is pwin.canvas
    assert pwin.splitter.widget(1) is pwin.panel
    assert not pwin.splitter.isCollapsible(0)
    assert not pwin.splitter.isCollapsible(1)
    assert pwin.panel.sizeHint().width() == 300
    assert not pwin.panel.isHidden()

    # pylint: disable-next=protected-access
    panel_action = pwin.toolbar._actions["_panel"]
    assert panel_action.text() == "Signals"
    assert panel_action.isCheckable() and panel_action.isChecked()

    pwin.canvas.draw()
    assert all(ax.get_legend() is None for ax in axes)

def test_series_arrays():
    """
    Unit-test for series_arrays() function

    Step 0: Check that unsorted samples are sorted by time, the order of the
        samples with the same time is kept
    Step 1: Check that samples with a time or a value which is not a number
        are dropped
    """
    t, y = series_arrays(pd.DataFrame({"ts": [3, 1, 2, 1],
                                       "sig": [30, 10, 20, 11]}))
    assert list(t) == [1, 1, 2, 3] and list(y) == [10, 11, 20, 30]
    assert t.dtype == np.float64 and y.dtype == np.float64

    t, y = series_arrays(pd.DataFrame({"ts": ["0", "x", "2", "3"],
                                       "sig": [0.5, 1, None, 3]}))
    assert list(t) == [0, 3] and list(y) == [0.5, 3]

    t, y = series_arrays(pd.DataFrame({"ts": [], "sig": []}))
    assert t.size == 0 and y.size == 0

@pytest.mark.parametrize("drawstyle, mpl_drawstyle", [
    ("steps", "steps-post"),
    ("lines", "default"),
])
def test_plot_window_drawstyle(drawstyle, mpl_drawstyle, make_plot_window):
    """
    Unit-test for the drawstyle of PlotWindow

    Step 0: Instantiate a PlotWindow with markers and 'drawstyle'
    Step 1: Check that lines of all signals on all axes have 'mpl_drawstyle'
    Step 2: Check that markers are enabled and the line data are the samples
        of the signals, i.e. markers are drawn at the samples
    """
    plot_set = enum_plot_set()
    pwin = make_plot_window(plot_set, marker="x", drawstyle=drawstyle)

    lines = signal_lines(pwin)
    assert sorted(lines) == ["mode", "state"]
    for plots in plot_set:
        for plot in plots:
            line = lines[plot.columns[1]]
            assert line.get_drawstyle() == mpl_drawstyle
            assert line.get_marker() == "x"
            assert list(line.get_xdata()) == list(plot.iloc[:, 0])
            assert list(line.get_ydata()) == list(plot.iloc[:, 1])
    assert DRAWSTYLES[drawstyle][0] == mpl_drawstyle

def test_plot_window_unknown_drawstyle(setup_plot_list):
    """
    Unit-test for PlotWindow with an unknown drawstyle

    Check that ValueError is raised
    """
    with pytest.raises(ValueError):
        PlotWindow(setup_plot_list, "Test PlotWindow", drawstyle="auto")

def units_plot_set() -> list[list[pd.DataFrame]]:
    """
    Gets a plot set of signals with the same units on the 1st axes, with
    different units and without a unit on the 2nd one and a signal without a
    unit on the 3rd one
    """
    return [
        [pd.DataFrame({"timestamp": [0, 10], "speed": [0, 50]}),
         pd.DataFrame({"timestamp": [5, 15], "limit": [80, 90]})],
        [pd.DataFrame({"timestamp": [0, 10], "rpm": [800, 900]}),
         pd.DataFrame({"timestamp": [5, 15], "torque": [10, 20]}),
         pd.DataFrame({"timestamp": [0, 15], "ratio": [1, 2]})],
        [pd.DataFrame({"timestamp": [0, 10], "counter": [1, 2]})]
    ]

UNITS_INFO = {
    "speed": SignalInfo(unit="km/h"),
    "limit": SignalInfo(unit="km/h"),
    "rpm": SignalInfo(unit="rpm"),
    "torque": SignalInfo(unit="Nm"),
    "ratio": SignalInfo(comment="No unit"),
}

def test_plot_window_units(make_plot_window):
    """
    Unit-test for units of signals in PlotWindow

    Step 0: Instantiate a PlotWindow with units of signals
    Step 1: Check that the lines are labeled with the names of the signals
    Step 2: Check the Y labels: the unit shared by all signals of the axes,
        unique units joined by commas, empty without units
    Step 3: Check that the signals keep their names and get their metadata
    """
    pwin = make_plot_window(units_plot_set(), signal_info=UNITS_INFO)

    assert axes_labels(pwin) == [
        (["speed", "limit"], "km/h"),
        (["rpm", "torque", "ratio"], "rpm, Nm"),
        (["counter"], ""),
    ]
    assert [signal.name for signal in pwin.signals] == [
        "speed", "limit", "rpm", "torque", "ratio", "counter"
    ]
    assert [signal.info for signal in pwin.signals] == [
        UNITS_INFO.get(signal.name, SignalInfo()) for signal in pwin.signals
    ]

def test_plot_window_without_signal_info(make_plot_window):
    """
    Unit-test for PlotWindow without metadata of signals

    Step 0: Instantiate a PlotWindow without signal_info
    Step 1: Check that Y labels are empty and the values of the list of the
        panel have no units
    """
    pwin = make_plot_window(units_plot_set())

    assert all(ylabel == "" for _, ylabel in axes_labels(pwin))
    assert all(pwin.panel.item(idx).text(1) == ""
               for idx in range(len(pwin.signals)))

STATES = {0: "Off", 1: "On", 2: "Error", 3: "N/A"}

def test_plot_window_enum_ticks(make_plot_window):
    """
    Unit-test for Y ticks of signals with value tables in PlotWindow

    Step 0: Instantiate a PlotWindow with a single signal with a value table
        on the 1st axes, two such signals on the 2nd one and a single signal
        with a long value table on the 3rd one
    Step 1: Check that only the 1st axes has ticks at the values of the table
        labeled with their names
    """
    plot_set = [
        [pd.DataFrame({"timestamp": [0, 10, 20], "state": [2, 3, 2]})],
        [pd.DataFrame({"timestamp": [0, 10, 20], "mode": [0, 1, 0]}),
         pd.DataFrame({"timestamp": [5, 15, 25], "gear": [1, 0, 1]})],
        [pd.DataFrame({"timestamp": [0, 10, 20], "code": [1, 2, 3]})],
    ]
    info = {
        "state": SignalInfo(choices=STATES),
        "mode": SignalInfo(choices=STATES),
        "gear": SignalInfo(choices={0: "N", 1: "D"}),
        "code": SignalInfo(choices={val: f"C{val}" for val in range(17)}),
    }
    pwin = make_plot_window(plot_set, signal_info=info)

    state_ticks, mode_ticks, code_ticks = ytick_labels(pwin)
    assert state_ticks == ["0 (Off)", "1 (On)", "2 (Error)", "3 (N/A)"]
    assert list(pwin.canvas.figure.axes[0].get_yticks()) == [0, 1, 2, 3]
    assert not any("(" in label for label in mode_ticks + code_ticks)
