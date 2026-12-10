""" Unit-tests for the unit of the timestamp column of SimpleCsvPlotter """

import numpy as np
import pandas as pd
import pytest

# modules under test
from plotter import J1939DumpPlotter, PlotterInitError, SimpleCsvPlotter

from .test_plotter import capture_windows, open_example_dump

# Timestamps of the test CSV files, unsorted, and the values at them
TIMESTAMPS = [30, 0, 10, 20, 40]
VALUES = [9.0, 0.0, 1.0, 4.0, 16.0]

def write_csv(path, times=None, column: str = "timestamp") -> str:
    """
    Writes a CSV file 'path' with ';' delimiter, the time 'column' with
    'times' (TIMESTAMPS by default) and "sig" with VALUES. Returns the path
    as a string
    """
    pd.DataFrame({
        column: TIMESTAMPS if times is None else times,
        "sig": VALUES,
    }).to_csv(path, sep=";", index=False)
    return str(path)

def open_csv(path: str,
             unit: str,
             scales: dict[str, float] | None = None) -> SimpleCsvPlotter:
    """
    Opens the CSV file 'path' with the timestamp column of 'unit'
    """
    plotter = SimpleCsvPlotter(path, ";", "timestamp", scales or {}, unit)
    plotter.open()
    return plotter

def timestamps(plotter: SimpleCsvPlotter) -> list[float]:
    """
    Gets the timestamps of the signal of the opened 'plotter'
    """
    # pylint: disable-next=protected-access
    return list(plotter._get_series("sig")["timestamp"])

@pytest.mark.parametrize("unit, divisor", [
    ("s", 1.0), ("ms", 1e3), ("us", 1e6), ("ns", 1e9),
])
def test_simple_csv_plotter_timestamp_unit(unit, divisor, tmp_path):
    """
    Unit-test for the conversion of the timestamp column of SimpleCsvPlotter

    Step 0: Check that the time unit is unknown before the file is opened
    Step 1: Open a CSV with the timestamp column of 'unit' and check that the
        timestamps are converted into float seconds and sorted, the time unit
        is "s"
    Step 2: Check that TIME_UNIT of the class stays unknown
    """
    plotter = SimpleCsvPlotter(write_csv(tmp_path / "log.csv"), ";",
                               "timestamp", {}, unit)
    assert plotter.time_unit is None
    plotter.open()
    assert timestamps(plotter) == pytest.approx(
        [value / divisor for value in sorted(TIMESTAMPS)], rel=1e-12
    )
    # pylint: disable-next=protected-access
    assert plotter._df["timestamp"].dtype == np.float64
    assert plotter.time_unit == "s"
    assert SimpleCsvPlotter.TIME_UNIT is None

def test_simple_csv_plotter_timestamp_unknown(tmp_path):
    """
    Unit-test for SimpleCsvPlotter with the unknown unit of the timestamps

    Step 0: Check that "none" is the default unit: the timestamps are kept
        and the time unit is unknown
    Step 1: Check that a unit which is not supported leads to a
        PlotterInitError exception
    """
    path = write_csv(tmp_path / "log.csv")
    for plotter in (SimpleCsvPlotter(path, ";", "timestamp", {}),
                    open_csv(path, "none")):
        plotter.open()
        assert timestamps(plotter) == sorted(TIMESTAMPS)
        assert plotter.time_unit is None

    for unit in ("min", "", "S"):
        with pytest.raises(PlotterInitError):
            SimpleCsvPlotter(path, ";", "timestamp", {}, unit)

def test_simple_csv_plotter_timestamp_unit_no_column(tmp_path, caplog):
    """
    Unit-test for SimpleCsvPlotter with a unit of the timestamps and without
    the timestamp column

    Check that the rows are numbered, the time unit is unknown and the given
    unit is ignored with a warning
    """
    path = write_csv(tmp_path / "log.csv", column="time")
    with caplog.at_level("WARNING"):
        plotter = open_csv(path, "ms")
    assert timestamps(plotter) == list(range(len(VALUES)))
    assert plotter.time_unit is None
    assert any("ms" in record.getMessage() and
               "timestamp" in record.getMessage()
               for record in caplog.records if record.levelname == "WARNING")

def test_simple_csv_plotter_timestamp_unit_not_numbers(tmp_path):
    """
    Unit-test for SimpleCsvPlotter with timestamps which are not numbers

    Step 0: Check that the timestamps of a unit lead to ValueError, shown by
        the main window as a failure of the opening
    Step 1: Check that the same file is opened with the unknown unit
    """
    path = write_csv(tmp_path / "log.csv",
                     times=["12:00:00.030", "12:00:00.000",
                            "12:00:00.010", "12:00:00.020",
                            "12:00:00.040"])
    with pytest.raises(ValueError):
        open_csv(path, "ms")
    assert open_csv(path, "none").is_opened

def test_simple_csv_plotter_timestamp_scale(tmp_path, caplog):
    """
    Unit-test for the scale of the timestamp column of SimpleCsvPlotter

    Step 0: Open a CSV with timestamps in ms and a scale of the timestamp
        column and check that the scale is applied to the seconds with a
        warning about the double conversion
    Step 1: Open it with the unknown unit and check that the scale is
        applied to the timestamps as is without warnings
    """
    path = write_csv(tmp_path / "log.csv")
    with caplog.at_level("WARNING"):
        plotter = open_csv(path, "ms", {"timestamp": 2.0})
    assert timestamps(plotter) == pytest.approx(
        [value * 2e-3 for value in sorted(TIMESTAMPS)]
    )
    assert plotter.time_unit == "s"
    assert len([record for record in caplog.records
                if record.levelname == "WARNING"]) == 1

    caplog.clear()
    with caplog.at_level("WARNING"):
        plotter = open_csv(path, "none", {"timestamp": 2.0})
    assert timestamps(plotter) == [value * 2 for value in sorted(TIMESTAMPS)]
    assert not caplog.records

def test_plotter_time_unit_property(tmp_path):
    """
    Unit-test for BasePlotter.time_unit

    Check that the time unit of J1939 dumps is TIME_UNIT of the class: "s"
    """
    plotter = open_example_dump(tmp_path)
    assert plotter.time_unit == J1939DumpPlotter.TIME_UNIT == "s"

@pytest.mark.parametrize("unit, time_unit, time_column, freq_column", [
    ("ms",   "s",  "Time, s",   "Frequency, Hz"),
    ("none", None, "timestamp", "Frequency"),
])
# pylint: disable-next=too-many-arguments,too-many-positional-arguments
def test_simple_csv_plotter_plot_time_unit(unit, time_unit, time_column,
                                           freq_column, tmp_path,
                                           monkeypatch):
    """
    Unit-test for the plots of SimpleCsvPlotter with the unit of the
    timestamps

    Step 0: Plot a signal of a CSV with the timestamps of 'unit' and check
        the time unit and the time column (the label of the X axis) passed
        to the plot window
    Step 1: Plot its spectrum and check the frequency column, the time unit
        and the sampling frequency in the description of the spectrum
    """
    windows = capture_windows(monkeypatch)
    plotter = open_csv(write_csv(tmp_path / "log.csv"), unit)
    plotter.plot([["sig"]], False)
    plotter.plot([["sig"]], True)

    assert len(windows) == 2
    plot, spectrum = windows[0], windows[1]
    assert plot["time_unit"] == spectrum["time_unit"] == time_unit
    assert list(plot["plot_set"][0][0].columns) == [time_column, "sig"]
    assert list(spectrum["plot_set"][0][0].columns) == [freq_column, "sig"]
    fs_text = "fs = 100 Hz" if unit == "ms" else "fs = 0.1,"
    assert fs_text in spectrum["signal_info"]["sig"].comment

# pylint: disable-next=unused-argument
def test_simple_csv_plotter_window_ms(tmp_path, qtbot):
    """
    Unit-test for the plot window of a CSV with timestamps in ms

    Step 0: Plot a signal and check that the X axis is labeled "Time, s"
    Step 1: Place both cursors and check that their positions and Δt are
        shown with SI prefixes, the rate in Hz and Δy/Δt in 1/s
    Step 2: Check that t(Max) of the statistics is shown with a prefix
    Step 3: Plot the spectrum and check that the X axis is labeled
        "Frequency, Hz" and the cursor position is in Hz
    """
    plotter = open_csv(write_csv(tmp_path / "log.csv"), "ms")
    pwin = plotter.plot([["sig"]], False, metrics=["max", "t_max"])
    pwin.canvas.draw()
    assert pwin.signals[0].ax.get_xlabel() == "Time, s"
    panel = pwin.panel
    panel.set_cursors(0.01, 0.03, 1)
    rows = {key: (row.x.text(), row.y.text())
            for key, row in panel.cursor_rows.items()}
    assert rows["c1"] == ("10.000 ms", "1")
    assert rows["c2"] == ("30.000 ms", "9")
    assert rows["delta"] == ("+20.000 ms", "+8")
    assert rows["rate"] == ("50 Hz", "400 /s")
    table = panel.stats_table
    stats = {table.verticalHeaderItem(row).text(): table.item(row, 0).text()
             for row in range(table.rowCount()) if not table.isRowHidden(row)}
    assert stats == {"Max": "16", "t(Max)": "40.000 ms"}
    pwin.close()

    pwin = plotter.plot([["sig"]], True)
    pwin.canvas.draw()
    assert pwin.signals[0].ax.get_xlabel() == "Frequency, Hz"
    pwin.panel.set_cursors(20.0, np.nan)
    assert pwin.panel.cursor_rows["c1"].x.text() == "20 Hz"
    pwin.close()
    qtbot.wait(10)

# pylint: disable-next=unused-argument
def test_simple_csv_plotter_window_unknown_unit(tmp_path, qtbot):
    """
    Unit-test for the plot window of a CSV with the unknown time unit

    Check that the X axis is labeled with the name of the timestamp column,
    the positions of the cursors and the rate are plain numbers
    """
    plotter = open_csv(write_csv(tmp_path / "log.csv"), "none")
    pwin = plotter.plot([["sig"]], False)
    pwin.canvas.draw()
    assert pwin.signals[0].ax.get_xlabel() == "timestamp"
    pwin.panel.set_cursors(10.0, 30.0, 1)
    rows = {key: (row.x.text(), row.y.text())
            for key, row in pwin.panel.cursor_rows.items()}
    assert rows["c1"] == ("10", "1")
    assert rows["delta"] == ("+20", "+8")
    assert rows["rate"] == ("0.05", "0.4")
    pwin.close()
    qtbot.wait(10)
