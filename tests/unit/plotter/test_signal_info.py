""" Unit-tests for signal_info.py entities """

import numpy as np
import pytest

# modules under test
from plotter import SignalInfo, format_frequency, format_number, \
                    format_signed, format_signed_time, format_signed_x, \
                    format_time, format_value, format_x, short_names

CHOICES = {0: "Off", 1: "On", 3: "Error"}

@pytest.mark.parametrize("value, choices, expected", [
    (1.0,    CHOICES, "1 (On)"),
    (np.float64(3.0), CHOICES, "3 (Error)"),
    (np.int8(0), CHOICES, "0 (Off)"),
    (2.0,    CHOICES, "2"),
    (-1.0,   CHOICES, "-1"),
    (0.5,    CHOICES, "0.5"),
    (1.0001, CHOICES, "1.0001"),
    (np.nan, CHOICES, "N/A"),
    (np.nan, None,    "N/A"),
    (1.0,    None,    "1"),
    (1.0,    {},      "1"),
    (np.float32(86.8), None, "86.8"),
])
def test_format_value(value, choices, expected):
    """
    Unit-test for format_value() function

    Check that an integer value present in the value table is formatted with
    its name, while an absent or fractional value, or a value of a signal
    without a value table is formatted by format_number() and NaN is "N/A"
    """
    assert format_value(value, SignalInfo(choices=choices)) == expected

def test_signal_info_default():
    """
    Unit-test for the default SignalInfo

    Check that all metadata is absent
    """
    info = SignalInfo()
    assert (info.unit, info.comment, info.choices) == (None, None, None)

@pytest.mark.parametrize("value, expected", [
    (0.0,                "0"),
    (-0.0,               "0"),
    (1.0,                "1"),
    (-2.5,               "-2.5"),
    (np.float32(86.8),   "86.8"),
    (86.80000305175781,  "86.8"),
    (np.int64(42),       "42"),
    (1 / 3,              "0.333333"),
    (123456.7,           "123457"),
    (999999.5,           "1000000"),
    (123456789.0,        "123457000"),
    (999999999.0,        "1e+09"),
    (1e9,                "1e+09"),
    (-1.5e10,            "-1.5e+10"),
    (1e-4,               "0.0001"),
    (0.000123456789,     "0.000123457"),
    (9.99e-5,            "9.99e-05"),
    (1e-12,              "1e-12"),
    (np.nan,             "N/A"),
    (np.inf,             "inf"),
    (-np.inf,            "-inf"),
])
def test_format_number(value, expected):
    """
    Unit-test for format_number() function

    Check that numbers are rounded to 6 significant digits without trailing
    zeros and artifacts of float32, an exponent is used only out of
    [1e-4, 1e9) (also after rounding), NaN is "N/A"
    """
    assert format_number(value) == expected

@pytest.mark.parametrize("value, unit, expected", [
    (12.3,               "s",  "12.300000 s"),
    (-1.5,               "s",  "-1.500000 s"),
    (0.0,                "s",  "0.000000 s"),
    (1600000000.123456,  "s",  "1600000000.123456 s"),
    (0.0123,             "s",  "12.300 ms"),
    (-0.5,               "s",  "-500.000 ms"),
    (0.001,              "s",  "1.000 ms"),
    (1.23e-5,            "s",  "12.300 µs"),
    (1.2345e-9,          "s",  "0.001 µs"),
    (-1e-13,             "s",  "0.000 µs"),
    (0.9999996,          "s",  "1.000000 s"),
    (0.0009999996,       "s",  "1.000 ms"),
    (np.nan,             "s",  "N/A"),
    (12.3456789,         None, "12.3457"),
    (0.0123,             None, "0.0123"),
    (np.nan,             None, "N/A"),
])
def test_format_time(value, unit, expected):
    """
    Unit-test for format_time() function

    Check that seconds get the SI prefix fitting the value (also after
    rounding) with the resolution of 1 µs (1 ns for µs) and a fixed number of
    decimals, other units are formatted by format_number() without a unit
    """
    assert format_time(value, unit) == expected

@pytest.mark.parametrize("value, expected", [
    (2.5,      "+2.5"),
    (-2.5,     "-2.5"),
    (0.0,      "0"),
    (-0.0,     "0"),
    (1e-12,    "+1e-12"),
    (123456.7, "+123457"),
    (np.inf,   "+inf"),
    (np.nan,   "N/A"),
])
def test_format_signed(value, expected):
    """
    Unit-test for format_signed() function

    Check that differences are formatted by format_number() with "+" for
    positive values only
    """
    assert format_signed(value) == expected

@pytest.mark.parametrize("value, unit, expected", [
    (0.0125,  "s",  "+12.500 ms"),
    (-0.0125, "s",  "-12.500 ms"),
    (2.0,     "s",  "+2.000000 s"),
    (0.0,     "s",  "0.000000 s"),
    (1e-13,   "s",  "0.000 µs"),
    (np.nan,  "s",  "N/A"),
    (0.125,   None, "+0.125"),
    (-3.0,    None, "-3"),
])
def test_format_signed_time(value, unit, expected):
    """
    Unit-test for format_signed_time() function

    Check that differences of positions are formatted by format_time() with
    "+" for positive values which are not shown as zero
    """
    assert format_signed_time(value, unit) == expected

@pytest.mark.parametrize("value, expected", [
    (0.5,         "0.5 Hz"),
    (80.0,        "80 Hz"),
    (999.0,       "999 Hz"),
    (999.9999999, "1 kHz"),
    (1000.0,      "1 kHz"),
    (1500.0,      "1.5 kHz"),
    (999999.9999, "1 MHz"),
    (2.5e6,       "2.5 MHz"),
    (5e9,         "5000 MHz"),
    (np.inf,      "inf"),
    (np.nan,      "N/A"),
])
def test_format_frequency(value, expected):
    """
    Unit-test for format_frequency() function

    Check that frequencies get the prefix fitting the value (also after
    rounding): Hz, kHz or MHz
    """
    assert format_frequency(value) == expected

@pytest.mark.parametrize("value, unit, expected", [
    (0.0125, "s",  "12.500 ms"),
    (2.0,    "s",  "2.000000 s"),
    (0.25,   "Hz", "0.25 Hz"),
    (1500.0, "Hz", "1.5 kHz"),
    (0.0,    "Hz", "0 Hz"),
    (np.nan, "Hz", "N/A"),
    (0.25,   None, "0.25"),
    (1500.0, None, "1500"),
])
def test_format_x(value, unit, expected):
    """
    Unit-test for format_x() function

    Check that positions on the X axis are formatted by format_time() for
    seconds, by format_frequency() for hertz and by format_number() for an
    unknown unit
    """
    assert format_x(value, unit) == expected

@pytest.mark.parametrize("value, unit, expected", [
    (0.0125,  "s",  "+12.500 ms"),
    (-0.0125, "s",  "-12.500 ms"),
    (0.125,   "Hz", "+0.125 Hz"),
    (-1500.0, "Hz", "-1.5 kHz"),
    (1e6,     "Hz", "+1 MHz"),
    (0.0,     "Hz", "0 Hz"),
    (np.nan,  "Hz", "N/A"),
    (1000.0,  None, "+1000"),
    (-3.0,    None, "-3"),
])
def test_format_signed_x(value, unit, expected):
    """
    Unit-test for format_signed_x() function

    Check that differences of positions on the X axis are formatted by
    format_x() with "+" for positive values which are not shown as zero
    """
    assert format_signed_x(value, unit) == expected

def test_short_names_j1939():
    """
    Unit-test for short_names() function with J1939 signals

    Step 0: Check that a signal gets "Message.Signal" if it is unique
    Step 1: Check that signals with the same "Message.Signal" of different
        SAs get the components from the left up to the SA
    Step 2: Check that signals of different messages with the same signal
        name get "Message.Signal"
    """
    names = ["CAN0.SA0.PDU2.GE0.EEC1.EngineSpeed",
             "CAN0.SA0.PDU2.GE0.EEC1.EngineTorque",
             "CAN0.SA3.PDU2.GE0.EEC1.EngineSpeed",
             "CAN0.SA3.PDU1.DA0.TSC1.EngineSpeed"]
    assert short_names(names) == {
        names[0]: "SA0.PDU2.GE0.EEC1.EngineSpeed",
        names[1]: "EEC1.EngineTorque",
        names[2]: "SA3.PDU2.GE0.EEC1.EngineSpeed",
        names[3]: "TSC1.EngineSpeed",
    }
    assert short_names(names[:1]) == {names[0]: "EEC1.EngineSpeed"}

def test_short_names_other():
    """
    Unit-test for short_names() function with names which are not J1939
    signals

    Step 0: Check that names without dots are kept as is
    Step 1: Check that CSV names with dots get the shortest unique suffix of
        at least two components
    Step 2: Check that a name which is a suffix of another one is kept as is,
        while the other one gets more components
    Step 3: Check that an empty list gives no names
    """
    assert short_names(["speed", "torque"]) == {"speed": "speed",
                                                "torque": "torque"}
    assert short_names(["motor.phase.current", "motor.phase.voltage",
                        "a.b"]) == {
        "motor.phase.current": "phase.current",
        "motor.phase.voltage": "phase.voltage",
        "a.b": "a.b",
    }
    assert short_names(["x.y.z", "y.z"]) == {"x.y.z": "x.y.z", "y.z": "y.z"}
    assert short_names(["x.y.z", "y.z", "z"]) == {"x.y.z": "x.y.z",
                                                  "y.z": "y.z", "z": "z"}
    assert not short_names([])
