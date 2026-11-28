""" Unit-tests for plot_window.py entities """

from matplotlib.lines import STEP_LOOKUP_MAP
import numpy as np
import pandas as pd
import pytest

# modules under test
from plotter import PlotProperty, PlotProperties, PlotPropertiesHeader, \
                    PlotWindow, prepare_merged_plot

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

def property_value(pwin: PlotWindow, signal: str) -> str:
    """
    Gets the text of the Value property of 'signal' of 'pwin'
    """
    props = pwin.plot_properties
    # pylint: disable-next=protected-access
    return props.topLevelItem(props._signals.index(signal)).text(
        PlotProperty.Value.value
    )

def drawn_step_height(line, pos: float) -> float:
    """
    Gets the height of the drawn step of 'line' at 'pos': the last vertex of
    the path drawn by matplotlib for the drawstyle of 'line' at or before
    'pos'. NaN before the first vertex
    """
    xs, ys = STEP_LOOKUP_MAP[line.get_drawstyle()](line.get_xdata(),
                                                   line.get_ydata())
    drawn = ys[xs <= pos]
    return drawn[-1] if len(drawn) else np.nan

# pylint: disable-next=unused-argument
def test_plot_window(setup_plot_list, qtbot):
    """
    Unit-tests for PlotWindow methods with subobjects

    Step 0: Instantiate a PlotWindow with setup_plot_list fixture
    Step 1: Check that the header object of plot_properties has a
        PlotPropertiesHeader type
    Step 2: Check that the header has "_max", "_min" and "_rms" attributes
    Step 3: Check that all above attributes is not checked
    Step 4-6: Check that corresponding sections are hidden when corresponding
        signals are emitted
    Step 7: Check that the plot_properties attribute of the PlotWindow object
        has a PlotProperties type
    Step 8: Check that props._signals corresponds to setup_plot_list fixture
    Step 9: Check initial states of all properties
    Step 10-12: Check that set_property() method sets the corresponding
        signal's property
    """
    pwin = PlotWindow(setup_plot_list, "Test PlotWindow")

    # PlotPropertiesHeader tests

    props_head = pwin.plot_properties.header()
    assert isinstance(props_head, PlotPropertiesHeader)

    assert hasattr(props_head, "_max")
    assert hasattr(props_head, "_min")
    assert hasattr(props_head, "_rms")

    # pylint: disable=protected-access
    assert not props_head._max.isChecked()
    assert not props_head._min.isChecked()
    assert not props_head._rms.isChecked()

    props_head._max.triggered.emit(True)
    assert not props_head.isSectionHidden(PlotProperty.Max.value)
    props_head._max.triggered.emit(False)
    assert props_head.isSectionHidden(PlotProperty.Max.value)

    props_head._min.triggered.emit(True)
    assert not props_head.isSectionHidden(PlotProperty.Min.value)
    props_head._min.triggered.emit(False)
    assert props_head.isSectionHidden(PlotProperty.Min.value)

    props_head._rms.triggered.emit(True)
    assert not props_head.isSectionHidden(PlotProperty.RMS.value)
    props_head._rms.triggered.emit(False)
    assert props_head.isSectionHidden(PlotProperty.RMS.value)

    # PlotProperties tests

    props = pwin.plot_properties
    assert isinstance(props, PlotProperties)

    assert props._signals == ["Cursor position", "sig1", "sig2"]
    for idx, sig in enumerate(props._signals):
        assert props.topLevelItem(idx).text(PlotProperty.Signal.value) == sig
        assert props.topLevelItem(idx).text(PlotProperty.Value.value) == "N/A"
    for idx, sig in enumerate(props._signals[1:], start=1):
        assert props.topLevelItem(idx).text(PlotProperty.Max.value) != "N/A"
        assert props.topLevelItem(idx).text(PlotProperty.Min.value) != "N/A"
        assert props.topLevelItem(idx).text(PlotProperty.RMS.value) != "N/A"

    props.set_property("sig1", PlotProperty.Max, "10.0")
    assert props.topLevelItem(props._signals.index("sig1")).text(
        PlotProperty.Max.value
    ) == "10.0"

    props.set_property("sig1", PlotProperty.Min, "10.0")
    assert props.topLevelItem(props._signals.index("sig1")).text(
        PlotProperty.Min.value
    ) == "10.0"

    props.set_property("sig1", PlotProperty.RMS, "10.0")
    assert props.topLevelItem(props._signals.index("sig1")).text(
        PlotProperty.RMS.value
    ) == "10.0"

    # Process pending canvas redraws before the window is deleted
    pwin.close()
    qtbot.wait(10)

@pytest.mark.parametrize("drawstyle, mpl_drawstyle, fill", [
    ("steps", "steps-post", "ffill"),
    ("lines", "default", "linear"),
])
# pylint: disable-next=unused-argument
def test_plot_window_drawstyle(drawstyle, mpl_drawstyle, fill, qtbot):
    """
    Unit-test for the drawstyle of PlotWindow

    Step 0: Instantiate a PlotWindow with markers and 'drawstyle'
    Step 1: Check that lines of all signals on all axes have 'mpl_drawstyle'
    Step 2: Check that markers are enabled and the line data are the samples
        of the signals, i.e. markers are drawn at the samples
    Step 3: Check that the plot points are merged with 'fill'
    """
    plot_set = enum_plot_set()
    pwin = PlotWindow(plot_set, "Test PlotWindow", marker="x",
                      drawstyle=drawstyle)

    lines = signal_lines(pwin)
    assert sorted(lines) == ["mode", "state"]
    for plots in plot_set:
        for plot in plots:
            line = lines[plot.columns[1]]
            assert line.get_drawstyle() == mpl_drawstyle
            assert line.get_marker() == "x"
            assert list(line.get_xdata()) == list(plot.iloc[:, 0])
            assert list(line.get_ydata()) == list(plot.iloc[:, 1])

    assert pwin.plot_points.equals(prepare_merged_plot(plot_set, fill))

    pwin.close()
    qtbot.wait(10)

# pylint: disable-next=unused-argument
def test_plot_window_steps_cursor_value(qtbot):
    """
    Unit-test for values under the cursor of PlotWindow with "steps"
    drawstyle

    Step 0: Instantiate a PlotWindow with "steps" drawstyle
    Step 1: Place the cursor at each plot point and check that the value of
        each signal is the height of its drawn step at the cursor position,
        and "N/A" before the first sample of the signal
    Step 2: Check that a value between samples is not interpolated
    """
    pwin = PlotWindow(enum_plot_set(), "Test PlotWindow", drawstyle="steps")
    lines = signal_lines(pwin)

    for pos in pwin.plot_points["timestamp"]:
        pwin.toolbar.tooldata.cursor_pos = pos
        pwin.refresh_properties()
        assert property_value(pwin, "Cursor position") == str(pos)
        for name, line in lines.items():
            height = drawn_step_height(line, pos)
            if np.isnan(height):
                assert property_value(pwin, name) == "N/A"
            else:
                assert float(property_value(pwin, name)) == height

    pwin.toolbar.tooldata.cursor_pos = 5
    pwin.refresh_properties()
    assert property_value(pwin, "state") == "2.0"

    pwin.close()
    qtbot.wait(10)

def test_plot_window_unknown_drawstyle(setup_plot_list):
    """
    Unit-test for PlotWindow with an unknown drawstyle

    Check that ValueError is raised
    """
    with pytest.raises(ValueError):
        PlotWindow(setup_plot_list, "Test PlotWindow", drawstyle="auto")
