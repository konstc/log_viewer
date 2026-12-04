""" Unit-tests for signal_info.py entities """

import numpy as np
import pytest

# modules under test
from plotter import SignalInfo, format_value

CHOICES = {0: "Off", 1: "On", 3: "Error"}

@pytest.mark.parametrize("value, choices, expected", [
    (1.0,    CHOICES, "1 (On)"),
    (np.float64(3.0), CHOICES, "3 (Error)"),
    (np.int8(0), CHOICES, "0 (Off)"),
    (2.0,    CHOICES, "2.0"),
    (-1.0,   CHOICES, "-1.0"),
    (0.5,    CHOICES, "0.5"),
    (1.0001, CHOICES, "1.0001"),
    (np.nan, CHOICES, "N/A"),
    (np.nan, None,    "N/A"),
    (1.0,    None,    "1.0"),
    (1.0,    {},      "1.0"),
])
def test_format_value(value, choices, expected):
    """
    Unit-test for format_value() function

    Check that an integer value present in the value table is formatted with
    its name, while an absent or fractional value, or a value of a signal
    without a value table is formatted as a plain number and NaN is "N/A"
    """
    assert format_value(value, SignalInfo(choices=choices)) == expected

def test_signal_info_default():
    """
    Unit-test for the default SignalInfo

    Check that all metadata is absent
    """
    info = SignalInfo()
    assert (info.unit, info.comment, info.choices) == (None, None, None)
