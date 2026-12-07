""" Log viewer's plotter package """

# pylint: disable=wrong-import-position
import matplotlib

# Backend must be selected before pyplot is imported by the modules below
matplotlib.use("qtagg")

from .exceptions import PlotterInvalidData, PlotterInitError, \
                        PlotterPlotError
from .plotter import BasePlotter, LogOpenProgress, SimpleCsvPlotter, \
                     J1939DumpPlotter
from .signal_info import SignalInfo, format_number, format_time, \
                         format_value, short_names
from .signal_stats import DEFAULT_METRICS, METRICS, METRICS_BY_KEY, Metric, \
                          known_metrics, range_stats, value_at
from .signal_panel import PanelOptions, PanelSignal, SignalPanel
from .plot_window import PlotWindow
