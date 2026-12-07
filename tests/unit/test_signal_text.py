""" Unit-tests for signal_text.py entities """

import os
import subprocess
import sys

from PyQt6.QtCore import Qt

from plotter import SignalInfo

# modules under test
import signal_text
from signal_text import TOOLTIP_CHOICES, signal_tooltip

def test_signal_tooltip():
    """
    Unit-test for signal_tooltip() function

    Step 0: Check that there is no tooltip without metadata
    Step 1: Check that the tooltip contains the escaped name, unit, comment
        with line breaks and the value table sorted by values
    Step 2: Check that a tooltip with a unit only has no value table
    Step 3: Check that a long value table is cut to TOOLTIP_CHOICES rows
        followed by the number of the rest
    """
    assert signal_tooltip("sig", SignalInfo()) == ""

    tooltip = signal_tooltip("A<B>.sig", SignalInfo(
        unit="km/h", comment="Speed\nof <vehicle>",
        choices={1: "On", 0: "Off & idle"}
    ))
    assert Qt.mightBeRichText(tooltip)
    assert tooltip.startswith("<b>A&lt;B&gt;.sig</b>")
    assert "Unit: km/h" in tooltip
    assert "Speed<br>of &lt;vehicle&gt;" in tooltip
    assert tooltip.count("<tr>") == 2
    assert tooltip.index("Off &amp; idle") < tooltip.index("On")
    assert "more" not in tooltip

    tooltip = signal_tooltip("sig", SignalInfo(unit="V"))
    assert "Unit: V" in tooltip
    assert "<table" not in tooltip

    choices = {val: f"Value{val}" for val in range(TOOLTIP_CHOICES)}
    tooltip = signal_tooltip("sig", SignalInfo(choices=choices))
    assert tooltip.count("<tr>") == TOOLTIP_CHOICES
    assert "more" not in tooltip

    choices = {val: f"Value{val}" for val in range(TOOLTIP_CHOICES + 4)}
    tooltip = signal_tooltip("sig", SignalInfo(choices=choices))
    assert tooltip.count("<tr>") == TOOLTIP_CHOICES
    assert f"Value{TOOLTIP_CHOICES - 1}<" in tooltip
    assert f"Value{TOOLTIP_CHOICES}<" not in tooltip
    assert tooltip.endswith("… 4 more")
    assert "Unit:" not in tooltip

def test_light_imports():
    """
    Unit-test for the imports of signal_text.py and main_window.py

    Check that they import neither matplotlib nor pandas: the application
    starts without them, plotters are imported when a file is opened
    """
    code = ("import sys, signal_text, main_window; "
            "print(sorted(name for name in ('matplotlib', 'pandas') "
            "if name in sys.modules))")
    env = dict(os.environ,
               PYTHONPATH=os.path.dirname(os.path.abspath(signal_text.__file__)))
    result = subprocess.run([sys.executable, "-c", code], check=True,
                            capture_output=True, text=True, env=env)
    assert result.stdout.strip() == "[]"
