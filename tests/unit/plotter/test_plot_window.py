""" Unit-tests for plot_window.py entities """

import matplotlib as mpl
from matplotlib.backend_bases import MouseButton, MouseEvent
from matplotlib.image import imread
import numpy as np
import pandas as pd
import pytest
from PyQt6.QtWidgets import QFileDialog

# modules under test
from plotter import PlotWindow, SignalInfo, SignalPanel
from plotter.plot_window import DRAWSTYLES, HIGHLIGHT_WIDTH, series_arrays
from plotter.signal_panel import PANEL_WIDTH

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
    assert pwin.panel.sizeHint().width() == PANEL_WIDTH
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

def test_plot_window_default_width(setup_plot_df, qtbot):
    """
    Unit-test for the default width of PlotWindow

    Check that the window is wide enough for the whole toolbar, all of its
    buttons are shown, if the screen is wide enough for it, otherwise the
    window is as wide as the screen
    """
    pwin = PlotWindow([[setup_plot_df]], "Test PlotWindow")
    try:
        qtbot.waitExposed(pwin)
        margins = pwin.verticalLayout.contentsMargins()
        needed = pwin.toolbar.sizeHint().width() + margins.left() + \
                 margins.right()
        available = pwin.screen().availableGeometry().width()
        assert pwin.width() >= min(needed, available)
        if needed <= available:
            assert all(pwin.toolbar.widgetForAction(action).isVisible()
                       for action in pwin.toolbar.actions() if action.text())
    finally:
        pwin.close()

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

def record_saves(pwin: PlotWindow, monkeypatch, error: bool = False) -> list:
    """
    Replaces savefig() of the figure of 'pwin' with a stub recording the
    path and the legends of each axes at the time of saving: their texts and
    location codes, None for axes without a legend. The stub raises OSError
    if 'error'. Returns the list of the records
    """
    saves = []
    def savefig(path, *_args, **_kwargs):
        legends = [ax.get_legend() for ax in pwin.canvas.figure.axes]
        saves.append((path, [
            None if legend is None else
            # pylint: disable-next=protected-access
            ([text.get_text() for text in legend.get_texts()], legend._loc)
            for legend in legends
        ]))
        if error:
            raise OSError("Disk is full")
    monkeypatch.setattr(pwin.canvas.figure, "savefig", savefig)
    return saves

def test_plot_window_save_legends(setup_plot_list, make_plot_window,
                                  monkeypatch):
    """
    Unit-test for the legends of the saved figure

    Step 0: Instantiate a PlotWindow with units of signals and an axes
        without signals
    Step 1: Save the figure and check that the axes with signals have
        legends with full names and units at the best location while saving
    Step 2: Check that the legends are removed after saving
    Step 3: Check that the legends are removed if saving fails
    """
    pwin = make_plot_window(units_plot_set() + setup_plot_list[:1],
                            signal_info=UNITS_INFO)
    saves = record_saves(pwin, monkeypatch)
    pwin.save_figure("plot.png")
    assert saves == [("plot.png", [
        (["speed [km/h]", "limit [km/h]"], 0),
        (["rpm [rpm]", "torque [Nm]", "ratio"], 0),
        (["counter"], 0),
        None,
    ])]
    assert all(ax.get_legend() is None for ax in pwin.canvas.figure.axes)

    record_saves(pwin, monkeypatch, error=True)
    with pytest.raises(OSError):
        pwin.save_figure("plot.png")
    assert all(ax.get_legend() is None for ax in pwin.canvas.figure.axes)

def test_plot_window_save_legend_location(make_plot_window, monkeypatch):
    """
    Unit-test for the location of the legends of the saved figure

    Check that the legend of axes with more than LEGEND_BEST_MAX_SAMPLES
    samples is placed in the upper right corner, the others - at the best
    location
    """
    monkeypatch.setattr("plotter.plot_window.LEGEND_BEST_MAX_SAMPLES", 4)
    pwin = make_plot_window(units_plot_set())
    saves = record_saves(pwin, monkeypatch)
    pwin.save_figure("plot.png")
    # 4, 6 and 2 samples; codes of "best" and "upper right" locations
    assert [legend[1] for legend in saves[0][1]] == [0, 1, 0]

def test_plot_window_save_file(make_plot_window, tmp_path, monkeypatch):
    """
    Unit-test for saving the figure by the "Save" button of the toolbar

    Step 0: Instantiate a PlotWindow and choose a file in the save dialog
    Step 1: Press "Save" and check that the figure is saved into the file
        with the legends
    Step 2: Check that the window has no legends after saving
    """
    path = tmp_path / "plot.png"
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName",
        lambda *_args: (str(path), "Portable Network Graphics (*.png)")
    )
    monkeypatch.setitem(mpl.rcParams, "savefig.directory", str(tmp_path))
    pwin = make_plot_window(units_plot_set(), signal_info=UNITS_INFO)

    # pylint: disable-next=protected-access
    pwin.toolbar._actions["_save_figure"].trigger()
    assert path.stat().st_size > 0
    assert all(ax.get_legend() is None for ax in pwin.canvas.figure.axes)

    saves = record_saves(pwin, monkeypatch)
    # pylint: disable-next=protected-access
    pwin.toolbar._actions["_save_figure"].trigger()
    assert saves[0][0] == str(path)
    assert saves[0][1][0][0] == ["speed [km/h]", "limit [km/h]"]

def test_plot_window_save_highlight(make_plot_window, monkeypatch):
    """
    Unit-test for the highlight of the selected signal in the saved figure

    Step 0: Instantiate a PlotWindow with the line width 2 and select the
        3rd signal
    Step 1: Save the figure and check that all lines and the samples of the
        lines in the legends have the base width and zorder while saving
    Step 2: Check that the selected line is highlighted again after saving,
        also if saving fails
    """
    pwin = make_plot_window(units_plot_set(), linewidth=2.0)
    pwin.panel.select(2)
    lines = [signal.line for signal in pwin.signals]
    base_zorder = lines[0].get_zorder()

    def is_highlighted() -> bool:
        return lines[2].get_linewidth() == pytest.approx(2.0 * HIGHLIGHT_WIDTH) \
               and lines[2].get_zorder() > base_zorder

    saves = []
    def savefig(*_args, **_kwargs):
        legends = [ax.get_legend() for ax in pwin.canvas.figure.axes]
        saves.append((
            {(line.get_linewidth(), line.get_zorder()) for line in lines},
            {line.get_linewidth() for legend in legends
             for line in legend.get_lines()}
        ))
    monkeypatch.setattr(pwin.canvas.figure, "savefig", savefig)
    assert is_highlighted()
    pwin.save_figure("plot.png")
    assert saves == [({(2.0, base_zorder)}, {2.0})]
    assert is_highlighted()

    record_saves(pwin, monkeypatch, error=True)
    with pytest.raises(OSError):
        pwin.save_figure("plot.png")
    assert is_highlighted()

def test_plot_window_save_without_cursors(make_plot_window, tmp_path):
    """
    Unit-test for the cursors in the saved figure

    Step 0: Instantiate a PlotWindow with red cursors and place both of them
    Step 1: Save the figure into a PNG file and check that it has no red
        pixels: the cursors are not saved
    Step 2: Check that the cursors stay placed after saving
    """
    pwin = make_plot_window([[pd.DataFrame({"timestamp": [0, 10, 20],
                                            "sig": [0, 0, 0]})]],
                            cursor_color="red", cursor_width=1.0)
    pwin.canvas.draw()
    cursor = pwin.toolbar.cursor_tool
    cursor.set_snap_points(np.array([5.0, 15.0]))
    pwin.toolbar.cursor_tool.set_mouse_enabled(True)
    ax = pwin.canvas.figure.axes[0]
    for x, button in ((5.0, MouseButton.LEFT), (15.0, MouseButton.RIGHT)):
        pos = ax.transData.transform((x, 0.0))
        for name in ("button_press_event", "button_release_event"):
            # pylint: disable-next=protected-access
            MouseEvent(name, pwin.canvas, *pos, button=button)._process()
    assert cursor.positions == (5.0, 15.0)

    path = tmp_path / "plot.png"
    pwin.save_figure(str(path))
    image = imread(str(path))
    red = (image[..., 0] > 0.8) & (image[..., 1] < 0.3) & (image[..., 2] < 0.3)
    assert not red.any()
    assert cursor.positions == (5.0, 15.0)
