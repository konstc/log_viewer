""" Unit-tests for plot_window.py entities """

from matplotlib.lines import STEP_LOOKUP_MAP
import numpy as np
import pandas as pd
import pytest

# modules under test
from plotter import PlotProperty, PlotProperties, PlotPropertiesHeader, \
                    PlotWindow, SignalInfo, prepare_merged_plot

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

def property_text(pwin: PlotWindow, signal: str, prop: PlotProperty) -> str:
    """
    Gets the text of the property 'prop' of 'signal' of 'pwin'
    """
    props = pwin.plot_properties
    # pylint: disable-next=protected-access
    return props.topLevelItem(props._signals.index(signal)).text(prop.value)

def property_value(pwin: PlotWindow, signal: str) -> str:
    """
    Gets the text of the Value property of 'signal' of 'pwin'
    """
    return property_text(pwin, signal, PlotProperty.Value)

def axes_labels(pwin: PlotWindow) -> list[tuple[list[str], list[str], str]]:
    """
    Gets the labels of plot lines, the legend texts and the Y label of each
    axes of 'pwin'
    """
    return [([line.get_label() for line in ax.get_lines()
              if not line.get_label().startswith("_")],
             [text.get_text() for text in ax.get_legend().get_texts()],
             ax.get_ylabel())
            for ax in pwin.canvas.figure.axes]

def ytick_labels(pwin: PlotWindow) -> list[list[str]]:
    """
    Gets the Y tick labels of each axes of drawn 'pwin'
    """
    pwin.canvas.draw()
    return [[label.get_text() for label in ax.get_yticklabels()]
            for ax in pwin.canvas.figure.axes]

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

# pylint: disable-next=unused-argument
def test_plot_window_units(qtbot):
    """
    Unit-test for units of signals in PlotWindow

    Step 0: Instantiate a PlotWindow with units of signals
    Step 1: Check that the legend shows "name [unit]" for signals with a unit
        and the name for the others
    Step 2: Check the Y labels: the unit shared by all signals of the axes,
        unique units joined by commas, empty without units
    Step 3: Check that the Unit column follows the Signal column, is shown
        and contains units of signals
    """
    pwin = PlotWindow(units_plot_set(), "Test PlotWindow",
                      signal_info=UNITS_INFO)

    assert axes_labels(pwin) == [
        (["speed [km/h]", "limit [km/h]"],
         ["speed [km/h]", "limit [km/h]"], "km/h"),
        (["rpm [rpm]", "torque [Nm]", "ratio"],
         ["rpm [rpm]", "torque [Nm]", "ratio"], "rpm, Nm"),
        (["counter"], ["counter"], ""),
    ]

    props = pwin.plot_properties
    assert PlotProperty.Unit.value == PlotProperty.Signal.value + 1
    assert props.headerItem().text(PlotProperty.Unit.value) == "Unit"
    assert not props.isColumnHidden(PlotProperty.Unit.value)
    assert {sig: property_text(pwin, sig, PlotProperty.Unit)
            for sig in ["Cursor position", "speed", "limit", "rpm", "torque",
                        "ratio", "counter"]} == {
        "Cursor position": "", "speed": "km/h", "limit": "km/h", "rpm": "rpm",
        "torque": "Nm", "ratio": "", "counter": ""
    }
    # Plot points are not renamed: names of signals are the keys
    assert list(pwin.plot_points.columns) == [
        "timestamp", "speed", "limit", "rpm", "torque", "ratio", "counter"
    ]

    pwin.close()
    qtbot.wait(10)

# pylint: disable-next=unused-argument
def test_plot_window_without_signal_info(qtbot):
    """
    Unit-test for PlotWindow without metadata of signals

    Step 0: Instantiate a PlotWindow without signal_info
    Step 1: Check that the legend shows names, Y labels are empty and the
        Unit column is hidden and empty
    """
    pwin = PlotWindow(units_plot_set(), "Test PlotWindow")

    for lines, legend, ylabel in axes_labels(pwin):
        assert legend == lines
        assert " [" not in "".join(lines)
        assert ylabel == ""
    assert pwin.plot_properties.isColumnHidden(PlotProperty.Unit.value)
    assert property_text(pwin, "speed", PlotProperty.Unit) == ""

    pwin.close()
    qtbot.wait(10)

STATES = {0: "Off", 1: "On", 2: "Error", 3: "N/A"}

# pylint: disable-next=unused-argument
def test_plot_window_enum_ticks(qtbot):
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
    pwin = PlotWindow(plot_set, "Test PlotWindow", signal_info=info)

    state_ticks, mode_ticks, code_ticks = ytick_labels(pwin)
    assert state_ticks == ["0 (Off)", "1 (On)", "2 (Error)", "3 (N/A)"]
    assert list(pwin.canvas.figure.axes[0].get_yticks()) == [0, 1, 2, 3]
    assert not any("(" in label for label in mode_ticks + code_ticks)

    pwin.close()
    qtbot.wait(10)

@pytest.mark.parametrize("drawstyle, cursor_pos, expected", [
    ("steps", 5,  "2 (Error)"),
    ("steps", 10, "3 (N/A)"),
    ("lines", 5,  "2.5"),
])
# pylint: disable-next=unused-argument
def test_plot_window_choices_properties(drawstyle, cursor_pos, expected,
                                        qtbot):
    """
    Unit-test for properties of signals with value tables in PlotWindow

    Step 0: Instantiate a PlotWindow with a signal with a value table and a
        signal without it
    Step 1: Check that Max and Min of the signal with the value table are
        shown with names of values, RMS is a plain number
    Step 2: Place the cursor and check that the value under it is shown with
        its name if it is an integer value present in the table
    Step 3: Check that values of the signal without a value table are plain
        numbers
    """
    pwin = PlotWindow(enum_plot_set(), "Test PlotWindow", drawstyle=drawstyle,
                      signal_info={"state": SignalInfo(choices=STATES)})

    pwin.toolbar.tooldata.cursor_pos = cursor_pos
    pwin.refresh_properties()
    assert property_value(pwin, "state") == expected
    assert property_text(pwin, "state", PlotProperty.Max) == "3 (N/A)"
    assert property_text(pwin, "state", PlotProperty.Min) == "2 (Error)"
    float(property_text(pwin, "state", PlotProperty.RMS))
    assert property_text(pwin, "mode", PlotProperty.Max) == "1.0"
    assert property_text(pwin, "mode", PlotProperty.Min) == "0.0"

    pwin.close()
    qtbot.wait(10)
