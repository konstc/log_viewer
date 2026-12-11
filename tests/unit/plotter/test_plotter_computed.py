""" Unit-tests for computed channels of the plotters """

import math

import numpy as np
import pytest

# modules under test
from plotter import ComputedChannel, J1939DumpPlotter, PlotterPlotError, \
                    SignalInfo, SimpleCsvPlotter

from .test_plotter import RX, TX, capture_windows, open_example_dump

def open_csv(tmp_path, text: str, timestamp_unit: str = "none",
             name: str = "signals.csv") -> SimpleCsvPlotter:
    """
    Opens a CSV file with ';' delimiter and the content 'text'
    """
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    plotter = SimpleCsvPlotter(path, ";", "timestamp", {}, timestamp_unit)
    plotter.open()
    return plotter

# Id and Iq sampled at different times: Iq misses the samples at 1 and 3
CURRENTS = ("timestamp;Id;Iq\n"
            "0;3;4\n"
            "1;6;\n"
            "2;9;12\n"
            "3;12;\n"
            "4;15;20\n")

def plotted(window: dict, axes: int = 0, line: int = 0) -> tuple:
    """
    Gets the columns and the arrays of the 'line' on the 'axes' of the plot
    window created with the arguments 'window'
    """
    frame = window["plot_set"][axes][line]
    return (list(frame.columns), frame.iloc[:, 0].to_numpy(),
            frame.iloc[:, 1].to_numpy())

def test_csv_computed_vars(tmp_path):
    """
    Unit-test for set_computed(), plot_vars, is_computed() and signal_info()
    of SimpleCsvPlotter

    Step 0: Check that set_computed() returns the status of each channel:
        None for the available ones, the errors for a missing reference, a
        name of a column and the name of the timestamp column
    Step 1: Check that plot_vars has the columns and then the available
        computed channels
    Step 2: Check that the computed channel has its unit and the comment of
        the expression and the description, a column with the name of an
        unavailable channel keeps its metadata
    """
    plotter = open_csv(tmp_path, CURRENTS)
    assert plotter.plot_vars == ["Id", "Iq"]
    statuses = plotter.set_computed([
        ComputedChannel("Current", "hypot({Id}, {Iq})", "A",
                        "Current magnitude"),
        ComputedChannel("Bad", "{Nope} * 2"),
        ComputedChannel("Id", "{Iq}"),
        ComputedChannel("timestamp", "{Iq}"),
        ComputedChannel("Double", "{Current} * 2"),
    ])
    assert statuses == {
        "Current": None,
        "Double": None,
        "Bad": "{Nope} not found",
        "Id": "the name is taken by a signal of the file",
        "timestamp": "the name is reserved",
    }
    assert plotter.plot_vars == ["Id", "Iq", "Current", "Double"]
    assert plotter.is_computed("Current")
    assert plotter.is_computed("Double")
    assert not plotter.is_computed("Bad")
    assert not plotter.is_computed("Id")

    assert plotter.signal_info("Current") == SignalInfo(
        unit="A", comment="= hypot({Id}, {Iq})\nCurrent magnitude"
    )
    assert plotter.signal_info("Double") == SignalInfo(
        comment="= {Current} * 2"
    )
    assert plotter.signal_info("Id") == SignalInfo()
    assert plotter.signal_info("Bad") == SignalInfo()

    assert plotter.set_computed([]) == {}
    assert plotter.plot_vars == ["Id", "Iq"]

def test_j1939_computed_vars(tmp_path):
    """
    Unit-test for computed channels of J1939DumpPlotter

    Check that references are resolved by the suffixes of the decoded
    signals, plot_vars has the decoded signals and the computed channels,
    the decoded signals keep their metadata from the database
    """
    plotter = open_example_dump(tmp_path)
    sources = list(plotter.plot_vars)
    statuses = plotter.set_computed([
        ComputedChannel("Sum", "{ExampleMessageRx.RxSignal1} + {TxSignal1}",
                        "unit"),
        ComputedChannel("Missing", "{Signal1}"),
        ComputedChannel("Missing2", "{RxSignal1} + {TxSignal}"),
    ])
    assert statuses == {
        "Sum": None,
        "Missing": "{Signal1} not found",
        "Missing2": "{TxSignal} not found",
    }
    assert plotter.plot_vars == sources + ["Sum"]
    assert plotter.signal_info("Sum") == SignalInfo(
        unit="unit", comment="= {ExampleMessageRx.RxSignal1} + {TxSignal1}"
    )
    assert plotter.signal_info(TX + "TxSignal1") == SignalInfo(unit="unit")
    assert plotter.signal_info(TX + "TxSignal2").choices == {
        0: "Off", 1: "N/A", 2: "N/A", 3: "On"
    }

def test_computed_not_opened(tmp_path):
    """
    Unit-test for computed channels of plotters which are not opened

    Check that no channel is available: the references are not found, the
    preview shows that no file is opened
    """
    path = tmp_path / "signals.csv"
    path.write_text(CURRENTS, encoding="utf-8")
    plotters = [SimpleCsvPlotter(path, ";", "timestamp", {}),
                J1939DumpPlotter(path, ["dbc/example_db.dbc"])]
    for plotter in plotters:
        assert plotter.set_computed([ComputedChannel("x", "{Id}")]) == {
            "x": "{Id} not found"
        }
        assert plotter.plot_vars == []
        assert plotter.preview(ComputedChannel("y", "{Id}"), True) == \
               "Error: no file opened"

@pytest.mark.parametrize("drawstyle, values", [
    ("steps", [5, math.hypot(6, 4), 15, math.hypot(12, 12), 25]),
    ("lines", [5, math.hypot(6, 8), 15, math.hypot(12, 16), 25]),
    ("auto", [5, math.hypot(6, 8), 15, math.hypot(12, 16), 25]),
])
def test_csv_computed_plot(drawstyle, values, tmp_path, monkeypatch):
    """
    Unit-test for plotting a computed channel of SimpleCsvPlotter

    Check that the channel is computed at the samples of both columns with
    the values of the column with missing samples held or interpolated as
    drawn ("auto" is "lines" for CSV), the plot has the timestamp column and
    the metadata of the channel
    """
    windows = capture_windows(monkeypatch)
    plotter = open_csv(tmp_path, CURRENTS)
    plotter.set_computed([ComputedChannel("Current", "hypot({Id}, {Iq})",
                                          "A")])
    plotter.plot([["Id", "Current"]], False, drawstyle=drawstyle)
    columns, t, y = plotted(windows[0], line=1)
    assert columns == ["timestamp", "Current"]
    assert np.allclose(t, [0, 1, 2, 3, 4])
    assert np.allclose(y, values)
    assert windows[0]["signal_info"]["Current"].unit == "A"
    assert not plotter.skipped

def test_j1939_computed_plot(tmp_path, monkeypatch):
    """
    Unit-test for plotting a computed channel of J1939DumpPlotter

    Check that the time column of the computed channel is "Time, s" and the
    values are computed with the decoded signals
    """
    windows = capture_windows(monkeypatch)
    plotter = open_example_dump(tmp_path)
    plotter.set_computed([
        ComputedChannel("Sum", "{RxSignal1} + {TxSignal1} * {TxSignal2}"),
        ComputedChannel("Rate", "der({Sum})"),
    ])
    plotter.plot([["Sum"], ["Rate"]], False)
    columns, t, y = plotted(windows[0])
    assert columns == ["Time, s", "Sum"]
    idx = np.arange(10)
    assert np.allclose(t, idx)
    assert np.allclose(y, idx + idx * (idx % 4))
    columns, t, y = plotted(windows[0], axes=1)
    assert columns == ["Time, s", "Rate"]
    assert np.allclose(t, idx[1:])
    assert np.allclose(y, np.diff(idx + idx * (idx % 4)))
    assert windows[0]["time_unit"] == "s"

def count_evaluations(monkeypatch) -> list[str]:
    """
    Counts the computations of expressions by the plotters: returns the list
    getting the text of each computed expression
    """
    # pylint: disable-next=import-outside-toplevel
    from plotter import plotter as module
    calls = []
    evaluate = module.evaluate
    def counted(expression, signals, hold):
        calls.append(expression.text)
        return evaluate(expression, signals, hold)
    monkeypatch.setattr(module, "evaluate", counted)
    return calls

def test_computed_cache(tmp_path, monkeypatch):
    """
    Unit-test for the cache of computed channels

    Step 0: Plot a channel depending on another one and check that both are
        computed once
    Step 1: Plot both channels and their spectra again and check that
        nothing is computed
    Step 2: Plot them with another drawstyle and check that they are
        computed again for it
    Step 3: Set the channels again and check that the cache is cleared
    """
    capture_windows(monkeypatch)
    calls = count_evaluations(monkeypatch)
    plotter = open_csv(tmp_path, CURRENTS)
    channels = [ComputedChannel("Current", "hypot({Id}, {Iq})"),
                ComputedChannel("Double", "{Current} * 2")]
    plotter.set_computed(channels)

    plotter.plot([["Double"]], False, drawstyle="lines")
    assert calls == ["hypot({Id}, {Iq})", "{Current} * 2"]
    plotter.plot([["Current", "Double"]], False, drawstyle="lines")
    plotter.plot([["Current", "Double"]], True, drawstyle="lines")
    assert len(calls) == 2

    plotter.plot([["Current"]], False, drawstyle="steps")
    assert len(calls) == 3
    plotter.plot([["Double"]], False, drawstyle="steps")
    assert len(calls) == 4

    plotter.set_computed(channels)
    plotter.plot([["Current"]], False, drawstyle="steps")
    assert len(calls) == 5

def test_computed_spectrum(tmp_path, monkeypatch):
    """
    Unit-test for the spectrum of a computed channel

    Check that the spectrum of a channel doubling a sine is twice the spectrum
    of the sine, its metadata has the unit of the channel and the comment of
    the expression followed by the description of the spectrum
    """
    windows = capture_windows(monkeypatch)
    t = np.arange(64) * 0.5
    sine = 3 * np.sin(2 * np.pi * 4 * np.arange(64) / 64)
    text = "timestamp;sine\n" + "".join(f"{a};{b}\n" for a, b in zip(t, sine))
    plotter = open_csv(tmp_path, text, timestamp_unit="s")
    plotter.set_computed([ComputedChannel("Double", "2 * {sine}", "V",
                                          "Twice the sine")])
    plotter.plot([["sine", "Double"]], True)
    _, freqs, single = plotted(windows[0])
    columns, double_freqs, double = plotted(windows[0], line=1)
    assert columns == ["Frequency, Hz", "Double"]
    assert np.allclose(double_freqs, freqs)
    assert np.allclose(double, 2 * single)
    assert double.max() == pytest.approx(6.0)
    info = windows[0]["signal_info"]["Double"]
    assert info.unit == "V"
    assert info.comment.startswith("= 2 * {sine}\nTwice the sine\n"
                                   "Amplitude spectrum")

def test_computed_skipped(tmp_path, monkeypatch, caplog):
    """
    Unit-test for the skipped plot vars of plot()

    Step 0: Plot a signal, a channel which cannot be computed and a channel
        without a spectrum and check that the failed channel is skipped with
        a warning and listed in 'skipped' with the reason
    Step 1: Plot the spectra of them and check that the channel and the
        signal without spectra are skipped too
    Step 2: Check that plotting only the failed channel leads to
        PlotterPlotError, while it is listed in 'skipped'
    Step 3: Check that a successful plot clears 'skipped'
    """
    windows = capture_windows(monkeypatch)
    plotter = open_csv(tmp_path, CURRENTS + "5;;7\n")
    plotter.set_computed([
        ComputedChannel("Far", "{Id} + shift({Id}, 100)"),
        ComputedChannel("Last", "where(t > 4, {Iq}, 0 / 0)"),
        ComputedChannel("Nan", "sqrt(-{Id})"),
    ])
    with caplog.at_level("WARNING"):
        plotter.plot([["Id", "Far"], ["Nan"], ["Last"]], False)
    assert [[list(frame.columns)[1] for frame in plots]
            for plots in windows[0]["plot_set"]] == [["Id"], ["Last"]]
    assert plotter.skipped == [("Far", "no common time range"),
                               ("Nan", "no finite values")]
    warnings = [record.getMessage() for record in caplog.records
                if record.levelname == "WARNING"]
    assert warnings == ["Plot of Far is skipped: no common time range",
                        "Plot of Nan is skipped: no finite values"]

    plotter.plot([["Id", "Far", "Last"]], True)
    assert [list(frame.columns)[1] for frame in windows[1]["plot_set"][0]] \
           == ["Id"]
    assert [name for name, _ in plotter.skipped] == ["Far", "Last"]
    assert "At least two samples" in plotter.skipped[1][1]

    with pytest.raises(PlotterPlotError):
        plotter.plot([["Far"]], False)
    assert plotter.skipped == [("Far", "no common time range")]
    assert len(windows) == 2

    plotter.plot([["Id"]], False)
    assert not plotter.skipped

def test_csv_computed_preview(tmp_path, monkeypatch):
    """
    Unit-test for preview() of SimpleCsvPlotter

    Step 0: Check that a channel which is not set is computed with the set
        channels: the number of samples and the range of the timestamps
    Step 1: Check that a channel replaces the set channel of the same name
    Step 2: Check the errors of the resolution, the syntax and the
        computation
    Step 3: Check that the set channels and their cache are not changed
    """
    capture_windows(monkeypatch)
    plotter = open_csv(tmp_path, CURRENTS)
    plotter.set_computed([ComputedChannel("Current", "hypot({Id}, {Iq})")])
    plotter.plot([["Current"]], False)
    assert plotter.preview(ComputedChannel("New", "{Current} + {Id}"),
                           False) == "5 samples from 0 to 4"
    assert plotter.preview(ComputedChannel("New", "{Current} + {Iq}"),
                           True) == "5 samples from 0 to 4"
    assert plotter.preview(ComputedChannel("New", "der({Iq})"),
                           False) == "2 samples from 2 to 4"

    assert plotter.preview(ComputedChannel("Current", "shift({Id}, 1)"),
                           False) == "5 samples from 1 to 5"

    assert plotter.preview(ComputedChannel("New", "{Nope}"), False) == \
           "Error: {Nope} not found"
    assert plotter.preview(ComputedChannel("New", "{Id} +"), False) == \
           "Error: syntax error at 1: invalid syntax"
    assert plotter.preview(ComputedChannel("New", "{Id} + shift({Id}, 9)"),
                           False) == "Error: no common time range"
    assert plotter.preview(ComputedChannel("New", "{New}"), False) == \
           "Error: cycle: New → New"
    assert plotter.preview(ComputedChannel("Id", "{Iq}"), False) == \
           "Error: the name is taken by a signal of the file"

    assert plotter.plot_vars == ["Id", "Iq", "Current"]
    columns = plotter._series("Current", False) # pylint: disable=protected-access
    assert np.allclose(columns["Current"], [5, 10, 15, 20, 25])

def test_j1939_computed_preview(tmp_path):
    """
    Unit-test for preview() of J1939DumpPlotter

    Check that the range of the timestamps is shown in seconds
    """
    plotter = open_example_dump(tmp_path)
    plotter.set_computed([])
    assert plotter.preview(ComputedChannel("x", f"{{{RX}RxSignal1}} * 2"),
                           True) == "10 samples from 0.000000 s to 9.000000 s"


@pytest.mark.parametrize("drawstyle, expected", [
    ("steps", True), ("lines", False), ("auto", None),
])
def test_plotter_holds(drawstyle, expected, tmp_path):
    """
    Unit-test for holds() of the plotters

    Check that the values are held with "steps", interpolated with "lines",
    "auto" is "lines" for CSV and "steps" for J1939
    """
    plotter = open_csv(tmp_path, CURRENTS)
    dump = open_example_dump(tmp_path)
    if expected is None:
        assert not plotter.holds(drawstyle)
        assert dump.holds(drawstyle)
    else:
        assert plotter.holds(drawstyle) == expected
        assert dump.holds(drawstyle) == expected
