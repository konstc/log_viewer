""" Unit-tests for plotter.py entities """

import base64

import cantools
from cantools.database.conversion import BaseConversion
import numpy as np
import pandas as pd
import pytest

# modules under test
from plotter import BasePlotter, SimpleCsvPlotter, J1939DumpPlotter, \
                    LogOpenProgress, PlotWindow, PlotterInitError, \
                    PlotterPlotError, SignalInfo
from plotter.plotter import _signal_dtype

def test_base_plotter_init():
    """
    Unit-test for BasePlotter.__init__ function

    Check that an attempt to instantiate a BasePlotter leads to an TypeError
    exception
    """
    with pytest.raises(TypeError):
        # pylint: disable-next=abstract-class-instantiated
        BasePlotter("")

# pylint: disable-next=unused-argument
def test_simple_csv_plotter(setup_simple_csv_file, qtbot):
    """
    Unit-tests for SimpleCsvPlotter methods

    Step 0-2: Check that an attempt to instantiate a SimpleCsvPlotter with an
        empty filename/delimeter/timestamp leads to a PlotterInitError 
        exception
    Step 3: Check that attempt to instantiate a SimpleCsvPlotter with a
        non-existent filename leads to a PlotterInitError exception
    Step 4: Instantiate a SimpleCsvPlotter with setup_simple_csv_file fixture
    Step 5: Check that is_opened property is False
    Step 6: Check that plot_vars property is []
    Step 7: Check that attempt to call plot() method in unopened state leads to
        PlotterPlotError exception
    Step 8: Call open() method and check that it returns
        LogOpenProgress.OPEN_COMPLETED
    Step 9: Check that is_opened property is True
    Step 10: Check that plot_vars property contains expected signals
    Step 11: Call plot() method with expected signals
    Step 12: Check that the returned object has a PlotWindow type
    """
    with pytest.raises(PlotterInitError):
        SimpleCsvPlotter("", ";", "timestamp", {})

    with pytest.raises(PlotterInitError):
        SimpleCsvPlotter(setup_simple_csv_file, "", "timestamp", {})

    with pytest.raises(PlotterInitError):
        SimpleCsvPlotter(setup_simple_csv_file, ";", "", {})

    with pytest.raises(PlotterInitError):
        SimpleCsvPlotter("Path", ";", "timestamp", {})

    plotter = SimpleCsvPlotter(setup_simple_csv_file, ";", "timestamp", {})

    assert not plotter.is_opened
    assert not plotter.plot_vars
    with pytest.raises(PlotterPlotError):
        plotter.plot(["sig1"], False, False)

    assert plotter.open() == LogOpenProgress.OPEN_COMPLETED
    assert plotter.is_opened
    assert plotter.plot_vars == ["sig1"]

    pwin = plotter.plot([["sig1"]], False)
    assert isinstance(pwin, PlotWindow)
    pwin.close()
    qtbot.wait(10)

def test_plotter_spectrum(setup_simple_csv_file, monkeypatch):
    """
    Unit-test for spectrum plotting of BasePlotter.plot()

    Step 0: Open setup_simple_csv_file and call plot() method with spectrum
    Step 1: Check that the plotted frequencies are the one-sided DFT sample
        frequencies of the signal
    Step 2: Check that the plotted values are magnitudes of the signal's DFT
    """
    plot_sets = []
    monkeypatch.setattr("plotter.plotter.PlotWindow",
                        lambda plot_set, **_: plot_sets.append(plot_set))

    plotter = SimpleCsvPlotter(setup_simple_csv_file, ";", "timestamp", {})
    plotter.open()
    plotter.plot([["sig1"]], True)

    signal = np.array([0, 1, 2, 1, 0, -1, -2, -1])
    size = signal.size
    freqs = np.arange(size // 2 + 1) / size
    expected = np.abs([
        np.sum(signal * np.exp(-2j * np.pi * k * np.arange(size) / size))
        for k in range(size // 2 + 1)
    ])

    spectrum = plot_sets[0][0][0]
    assert np.allclose(spectrum["freqs"], freqs)
    assert np.allclose(spectrum["sig1"], expected)

def open_plotter(kind: str, request) -> tuple[BasePlotter, str]:
    """
    Opens a plotter of 'kind' ("csv" or "j1939") with a small file. Returns
    the opened plotter and the name of a signal to plot
    """
    if kind == "csv":
        plotter = SimpleCsvPlotter(
            request.getfixturevalue("setup_simple_csv_file"),
            ";", "timestamp", {}
        )
        var = "sig1"
    else:
        path = str(request.getfixturevalue("tmp_path") / "dump.csv")
        pd.DataFrame([{
            "timestamp": idx, "arbitration_id": "0xdf00064",
            "extended": 1, "remote": 0, "error": 0, "dlc": 2,
            "data": base64.b64encode(bytes([idx % 4, 0])).decode()
        } for idx in range(10)]).to_csv(path, index=False)
        plotter = J1939DumpPlotter(path, ["dbc/example_db.dbc"])
        var = "SA100.PDU2.GE0.ExampleMessageRx.RxSignal1"
    while plotter.open() == LogOpenProgress.OPEN_IN_PROGRESS:
        pass
    return plotter, var

@pytest.mark.parametrize("kind, spectrum, drawstyle, expected", [
    ("csv",   False, "auto",  "default"),
    ("csv",   False, "steps", "steps-post"),
    ("csv",   False, "lines", "default"),
    ("j1939", False, "auto",  "steps-post"),
    ("j1939", False, "steps", "steps-post"),
    ("j1939", False, "lines", "default"),
    ("csv",   True,  "steps", "default"),
    ("j1939", True,  "auto",  "default"),
    ("j1939", True,  "steps", "default"),
])
# pylint: disable-next=too-many-arguments,too-many-positional-arguments,unused-argument
def test_plotter_drawstyle(kind, spectrum, drawstyle, expected, request,
                           qtbot):
    """
    Unit-test for the drawstyle of BasePlotter.plot()

    Step 0: Open a plotter of 'kind' and plot a signal (or its spectrum) with
        'drawstyle'
    Step 1: Check that the plotted line has 'expected' matplotlib drawstyle:
        "auto" is "steps" for J1939 dumps and "lines" for CSV, "steps" and
        "lines" override it, spectrum is always drawn with lines
    """
    plotter, var = open_plotter(kind, request)
    pwin = plotter.plot([[var]], spectrum, drawstyle=drawstyle)

    lines = [line for ax in pwin.canvas.figure.axes for line in ax.get_lines()
             if line.get_label() == var]
    assert len(lines) == 1
    assert lines[0].get_drawstyle() == expected

    pwin.close()
    qtbot.wait(10)

def test_plotter_default_drawstyle():
    """
    Unit-test for DEFAULT_DRAWSTYLE of plotters

    Check that J1939 dumps are drawn with steps and CSV with lines by default
    """
    assert J1939DumpPlotter.DEFAULT_DRAWSTYLE == "steps"
    assert SimpleCsvPlotter.DEFAULT_DRAWSTYLE == "lines"

def test_plotter_time_unit():
    """
    Unit-test for TIME_UNIT of plotters

    Check that timestamps of J1939 dumps are in seconds, while the unit of
    the CSV timestamp column is unknown
    """
    assert J1939DumpPlotter.TIME_UNIT == "s"
    assert SimpleCsvPlotter.TIME_UNIT is None
    assert BasePlotter.TIME_UNIT is None

@pytest.mark.parametrize("kind, spectrum, time_unit", [
    ("csv",   False, None),
    ("j1939", False, "s"),
    ("j1939", True,  None),
])
def test_plotter_window_options(kind, spectrum, time_unit, request,
                                monkeypatch):
    """
    Unit-test for the options of the plot window passed by BasePlotter.plot()

    Check that the time unit of the plotter (none for a spectrum), the
    spectrum flag and the panel settings are passed to the plot window, the
    default panel settings are passed if they are not given
    """
    windows = []
    monkeypatch.setattr("plotter.plotter.PlotWindow",
                        lambda **kwargs: windows.append(kwargs))
    plotter, var = open_plotter(kind, request)

    plotter.plot([[var]], spectrum, panel_visible=False, metrics=["rms"])
    plotter.plot([[var]], spectrum)
    for kwargs in windows:
        assert kwargs["time_unit"] == time_unit
        assert kwargs["spectrum"] == spectrum
    assert [(kwargs["panel_visible"], kwargs["metrics"])
            for kwargs in windows] == [(False, ["rms"]), (True, None)]

# pylint: disable-next=unused-argument
def test_j1939_dump_plotter(setup_j1939_dump_file, qtbot):
    """
    Unit-tests for J1939DumpPlotter methods

    Step 0-1: Check that an attempt to instantiate a J1939DumpPlotter with an
        empty filename/dbc_files leads to a PlotterInitError exception
    Step 2: Check that an attempt to instantiate a J1939DumpPlotter with a
        non-existent dbc file leads to a PlotterInitError exception
    Step 3: Instantiate a J1939DumpPlotter with setup_j1939_dump_file fixture
    Step 4: Check that is_opened property is False
    Step 5: Check that plot_vars property is []
    Step 6: Perform opening process with checking that processed property is
        always increments
    Step 7: Check that final call returns LogOpenProgress.OPEN_COMPLETED
    Step 8: Check that plot_vars property contains expected signals
    Step 9: Call plot() method with expected signals
    Step 10: Check that the returned object has a PlotWindow type
    """
    with pytest.raises(PlotterInitError):
        J1939DumpPlotter("", ["dbc/example_db.dbc"])

    with pytest.raises(PlotterInitError):
        J1939DumpPlotter(setup_j1939_dump_file, [""])

    with pytest.raises(PlotterInitError):
        J1939DumpPlotter(setup_j1939_dump_file, ["dbc/example_db.dbc1"])

    plotter = J1939DumpPlotter(setup_j1939_dump_file, ["dbc/example_db.dbc"])

    assert not plotter.is_opened
    assert not plotter.plot_vars

    processed = plotter.processed
    while True:
        progress = plotter.open()
        if progress == LogOpenProgress.OPEN_IN_PROGRESS:
            assert plotter.processed > processed
            processed = plotter.processed
        else:
            break

    assert plotter.open() == LogOpenProgress.OPEN_COMPLETED
    assert any(sig in ["SA100.PDU2.GE0.ExampleMessageRx.RxSignal1",
                       "SA100.PDU2.GE0.ExampleMessageRx.RxSignal2",
                       "SA249.PDU1.DA100.ExampleMessageTx.TxSignal1",
                       "SA249.PDU1.DA100.ExampleMessageTx.TxSignal2"]
                    for sig in plotter.plot_vars)

    pwin = plotter.plot([["SA100.PDU2.GE0.ExampleMessageRx.RxSignal1"]], False)
    assert isinstance(pwin, PlotWindow)
    pwin.close()
    qtbot.wait(10)

# pylint: disable-next=unused-argument
def test_j1939_dump_plotter_instances(tmp_path, qtbot):
    """
    Unit-test for J1939DumpPlotter storage of message instances

    Step 0: Generate a dump with ExampleMessageRx from two source addresses
        (more rows than J1939DumpPlotter.BUFFER_ROWS for each of them)
    Step 1: Open the dump and check that each opening step processes
        J1939DumpPlotter.BATCH_FRAMES messages
    Step 2: Check that plot_vars contains signals of both instances only
    Step 3: Check that decoded values and timestamps of each instance are
        stored in the original order without NaN values
    Step 4: Check that temporary files are removed
    """
    rows = J1939DumpPlotter.BUFFER_ROWS * 2 + 10
    records = []
    for idx in range(rows):
        for src in (100, 101):
            value = idx % 256
            data = base64.b64encode(bytes([value, (idx + src) % 4])).decode()
            records.append({
                "timestamp": idx + src / 1000,
                "arbitration_id": hex(0x0df00000 | src),
                "extended": 1, "remote": 0, "error": 0, "dlc": 2,
                "data": data
            })
    path = str(tmp_path / "dump.csv")
    pd.DataFrame(records).to_csv(path, index=False)

    plotter = J1939DumpPlotter(path, ["dbc/example_db.dbc"])
    steps = 0
    while plotter.open() == LogOpenProgress.OPEN_IN_PROGRESS:
        steps += 1
        assert plotter.processed == steps * J1939DumpPlotter.BATCH_FRAMES
    assert plotter.is_opened
    assert plotter.processed == rows * 2
    assert steps == rows * 2 // J1939DumpPlotter.BATCH_FRAMES

    assert sorted(plotter.plot_vars) == [
        "SA100.PDU2.GE0.ExampleMessageRx.RxSignal1",
        "SA100.PDU2.GE0.ExampleMessageRx.RxSignal2",
        "SA101.PDU2.GE0.ExampleMessageRx.RxSignal1",
        "SA101.PDU2.GE0.ExampleMessageRx.RxSignal2",
    ]

    for src in (100, 101):
        prefix = f"SA{src}.PDU2.GE0.ExampleMessageRx."
        sig1 = plotter._get_series(prefix + "RxSignal1")
        sig2 = plotter._get_series(prefix + "RxSignal2")
        assert len(sig1) == rows and len(sig2) == rows
        assert list(sig1["timestamp"]) == [i + src / 1000 for i in range(rows)]
        # RxSignal1 is a signed 8-bit signal
        assert list(sig1[prefix + "RxSignal1"]) == [
            (i % 256) - 256 if i % 256 > 127 else i % 256 for i in range(rows)
        ]
        assert list(sig2[prefix + "RxSignal2"]) == [
            (i + src) % 4 for i in range(rows)
        ]
        # Stored in compact dtypes, but returned as float for plotting
        # pylint: disable-next=protected-access
        frame = plotter._frames[prefix[:-1]]
        assert frame["RxSignal1"].dtype == np.int8
        assert frame["RxSignal2"].dtype == np.int8
        assert sig1[prefix + "RxSignal1"].dtype == np.float64

    # pylint: disable-next=protected-access
    assert plotter._temp_dir is None

# pylint: disable-next=too-many-arguments,too-many-positional-arguments
@pytest.mark.parametrize(
    "length, signed, scale, offset, is_float, mux, expected", [
        (8,  False, 1,       0,    False, None, np.uint8),
        (8,  True,  1,       0,    False, None, np.int8),
        (16, False, 1,       -40,  False, None, np.int32),
        (64, False, 1,       0,    False, None, np.uint64),
        (8,  False, 2,       -100, False, None, np.int16),
        (16, False, 0.03125, -273, False, None, np.float32),
        (32, False, 0.001,   0,    False, None, np.float64),
        (8,  False, 1,       0,    False, [1],  np.float32),
        (32, False, 1,       0,    True,  None, np.float32),
        (64, False, 1,       0,    True,  None, np.float64),
    ]
)
def test_signal_dtype(length, signed, scale, offset, is_float, mux, expected):
    """
    Unit-test for _signal_dtype function

    Check that the smallest suitable dtype is selected for a signal
    """
    signal = cantools.database.can.Signal(
        "sig", 0, length, is_signed=signed,
        conversion=BaseConversion.factory(scale=scale, offset=offset,
                                          is_float=is_float),
        multiplexer_ids=mux
    )
    assert _signal_dtype(signal) == expected

MUX_DBC = """VERSION ""

NS_ :

BS_:

BU_: Ecu

BO_ 2566848612 MuxMessage: 3 Ecu
 SG_ Mux M : 0|8@1+ (1,0) [0|255] "" Ecu
 SG_ SigA m0 : 8|8@1+ (1,0) [0|255] "" Ecu
 SG_ SigB m1 : 8|16@1+ (0.5,0) [0|32767.5] "" Ecu
"""

# pylint: disable-next=unused-argument
def test_j1939_dump_plotter_multiplexed(tmp_path, qtbot):
    """
    Unit-test for J1939DumpPlotter with a multiplexed message

    Step 0: Generate a dump with a message multiplexed by values 0 and 1
    Step 1: Open the dump
    Step 2: Check that each multiplexed signal contains only values of its
        multiplexer value and the multiplexer itself has an integer dtype
    """
    dbc_path = str(tmp_path / "mux.dbc")
    with open(dbc_path, "w", encoding="utf-8") as dbc_file:
        dbc_file.write(MUX_DBC)

    records = []
    for idx in range(100):
        mux = idx % 2
        payload = bytes([mux, idx, 0]) if mux == 0 else bytes([mux, idx, 1])
        records.append({
            "timestamp": idx, "arbitration_id": "0x18ff0064",
            "extended": 1, "remote": 0, "error": 0, "dlc": 3,
            "data": base64.b64encode(payload).decode()
        })
    path = str(tmp_path / "dump.csv")
    pd.DataFrame(records).to_csv(path, index=False)

    plotter = J1939DumpPlotter(path, [dbc_path])
    while plotter.open() == LogOpenProgress.OPEN_IN_PROGRESS:
        pass

    prefix = "SA100.PDU2.GE0.MuxMessage."
    assert sorted(plotter.plot_vars) == [prefix + "Mux", prefix + "SigA",
                                         prefix + "SigB"]
    # pylint: disable=protected-access
    sig_a = plotter._get_series(prefix + "SigA")
    sig_b = plotter._get_series(prefix + "SigB")
    assert list(sig_a["timestamp"]) == list(range(0, 100, 2))
    assert list(sig_a[prefix + "SigA"]) == list(range(0, 100, 2))
    assert list(sig_b["timestamp"]) == list(range(1, 100, 2))
    assert list(sig_b[prefix + "SigB"]) == [
        (idx + 256) * 0.5 for idx in range(1, 100, 2)
    ]
    assert plotter._frames[prefix[:-1]]["Mux"].dtype == np.uint8

def test_simple_csv_plotter_signal_info(setup_simple_csv_file):
    """
    Unit-test for SimpleCsvPlotter.signal_info()

    Check that CSV columns have no metadata
    """
    plotter = SimpleCsvPlotter(setup_simple_csv_file, ";", "timestamp", {})
    plotter.open()
    assert plotter.signal_info("sig1") == SignalInfo()
    assert plotter.signal_info("unknown") == SignalInfo()

RX = "SA100.PDU2.GE0.ExampleMessageRx."
TX = "SA249.PDU1.DA100.ExampleMessageTx."

def open_example_dump(tmp_path) -> J1939DumpPlotter:
    """
    Opens a dump with ExampleMessageRx and ExampleMessageTx of
    dbc/example_db.dbc
    """
    path = str(tmp_path / "dump.csv")
    pd.DataFrame([{
        "timestamp": idx, "arbitration_id": arb_id,
        "extended": 1, "remote": 0, "error": 0, "dlc": 2,
        "data": base64.b64encode(bytes([idx, idx % 4])).decode()
    } for idx in range(10) for arb_id in ("0xdf00064", "0x55064f9")]
    ).to_csv(path, index=False)
    plotter = J1939DumpPlotter(path, ["dbc/example_db.dbc"])
    while plotter.open() == LogOpenProgress.OPEN_IN_PROGRESS:
        pass
    return plotter

def test_j1939_dump_plotter_signal_info(tmp_path):
    """
    Unit-test for J1939DumpPlotter.signal_info() with dbc/example_db.dbc

    Step 0: Open a dump with both messages of the database
    Step 1: Check that the unit is taken from the database and a signal
        without a unit has unit=None
    Step 2: Check that value tables are taken from the database with names
        as plain strings
    Step 3: Check that an unknown plot var has no metadata
    """
    plotter = open_example_dump(tmp_path)

    assert plotter.signal_info(TX + "TxSignal1") == SignalInfo(unit="unit")
    assert plotter.signal_info(RX + "RxSignal1") == SignalInfo()

    tx_info = plotter.signal_info(TX + "TxSignal2")
    assert tx_info.unit is None
    assert tx_info.comment is None
    assert tx_info.choices == {0: "Off", 1: "N/A", 2: "N/A", 3: "On"}
    # cantools NamedSignalValue is equal to its name, but is not a string
    assert all(isinstance(name, str) for name in tx_info.choices.values())
    assert plotter.signal_info(RX + "RxSignal2").choices == {
        0: "Fault1", 1: "Fault2", 2: "Fault3", 3: "Fault4"
    }

    assert plotter.signal_info("unknown") == SignalInfo()

COMMENT_DBC = """VERSION ""

NS_ :

BS_:

BU_: Ecu

BO_ 2566848612 Message: 2 Ecu
 SG_ Speed : 0|8@1+ (1,0) [0|255] "km/h" Ecu
 SG_ State : 8|8@1+ (1,0) [0|255] "" Ecu

CM_ SG_ 2566848612 Speed "Vehicle speed";
CM_ SG_ 2566848612 State "First line
Second line";
VAL_ 2566848612 State 0 "Off" 1 "On" ;
"""

def test_j1939_dump_plotter_signal_comment(tmp_path):
    """
    Unit-test for J1939DumpPlotter.signal_info() with signal comments

    Step 0: Open a dump with a database with signal comments
    Step 1: Check that comments are taken from the database along with the
        unit and the value table
    Step 2: Check that an empty unit is None
    """
    dbc_path = tmp_path / "comment.dbc"
    dbc_path.write_text(COMMENT_DBC, encoding="utf-8")
    path = str(tmp_path / "dump.csv")
    pd.DataFrame([{
        "timestamp": idx, "arbitration_id": "0x18ff0064",
        "extended": 1, "remote": 0, "error": 0, "dlc": 2,
        "data": base64.b64encode(bytes([idx, idx % 2])).decode()
    } for idx in range(10)]).to_csv(path, index=False)
    plotter = J1939DumpPlotter(path, [str(dbc_path)])
    while plotter.open() == LogOpenProgress.OPEN_IN_PROGRESS:
        pass

    prefix = "SA100.PDU2.GE0.Message."
    assert plotter.signal_info(prefix + "Speed") == SignalInfo(
        unit="km/h", comment="Vehicle speed"
    )
    assert plotter.signal_info(prefix + "State") == SignalInfo(
        comment="First line\nSecond line", choices={0: "Off", 1: "On"}
    )

    # pylint: disable-next=protected-access
    plotter._db.get_message_by_name("Message").get_signal_by_name(
        "Speed"
    ).unit = ""
    assert plotter.signal_info(prefix + "Speed").unit is None

# pylint: disable-next=unused-argument
def test_j1939_dump_plotter_plot_signal_info(tmp_path, qtbot):
    """
    Unit-test for metadata of signals in plots of J1939DumpPlotter

    Step 0: Plot a signal with a unit and a signal with a value table on
        separate axes
    Step 1: Check that the unit is shown on the Y axis and in the panel, the
        values - on the Y axis and in the panel, the cursor position is shown
        in seconds
    Step 2: Plot spectra of the same signals
    Step 3: Check that neither units nor values are shown, the cursor
        position is a frequency
    """
    plotter = open_example_dump(tmp_path)
    vars_set = [[TX + "TxSignal1"], [TX + "TxSignal2"]]

    pwin = plotter.plot(vars_set, False)
    pwin.canvas.draw()
    unit_ax, enum_ax = pwin.canvas.figure.axes
    assert unit_ax.get_lines()[0].get_label() == TX + "TxSignal1"
    assert unit_ax.get_ylabel() == "unit"
    assert [label.get_text() for label in enum_ax.get_yticklabels()] == \
           ["0 (Off)", "1 (N/A)", "2 (N/A)", "3 (On)"]
    panel = pwin.panel
    assert [panel.item(idx).text(1) for idx in range(2)] == ["unit", ""]
    assert panel.stats_header.unit.text() == "[unit]"
    panel.set_cursors(3.0, np.nan)
    assert [panel.item(idx).text(1) for idx in range(2)] == \
           ["3 unit", "3 (On)"]
    assert panel.cursor_rows["c1"].x.text() == "3.000000 s"
    pwin.close()
    qtbot.wait(10)

    pwin = plotter.plot(vars_set, True)
    pwin.canvas.draw()
    for ax, pvars in zip(pwin.canvas.figure.axes, vars_set):
        assert ax.get_lines()[0].get_label() == pvars[0]
        assert ax.get_ylabel() == ""
        assert not any("(" in label.get_text()
                       for label in ax.get_yticklabels())
    panel = pwin.panel
    assert [panel.item(idx).text(1) for idx in range(2)] == ["", ""]
    assert panel.stats_header.unit.isHidden()
    panel.set_cursors(0.25, np.nan)
    assert panel.cursor_rows["c1"].x.text() == "0.25"
    assert "(" not in panel.item(1).text(1)
    pwin.close()
    qtbot.wait(10)
