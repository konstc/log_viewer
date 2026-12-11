""" Log viewer's plotter package """

# pylint: disable=wrong-import-position
import matplotlib

# Backend must be selected before pyplot is imported by the modules below
matplotlib.use("qtagg")

from .exceptions import PlotterInvalidData, PlotterInitError, \
                        PlotterPlotError
from .expression import FUNCTIONS, Expression, ExpressionError, Function, \
                        evaluate, parse
from .computed import NAME_PATTERN, ComputedChannel, NameIndex, Resolution, \
                      computed_channels, computed_settings, is_valid_name, \
                      resolve
from .plotter import BasePlotter, LogOpenProgress, SimpleCsvPlotter, \
                     J1939DumpPlotter
from .signal_info import SignalInfo, format_frequency, format_number, \
                         format_signed, format_signed_time, \
                         format_signed_x, format_time, format_value, \
                         format_x, short_names
from .spectrum import SpectrumInfo, SpectrumOptions, amplitude_spectrum
from .signal_stats import DEFAULT_METRICS, METRIC_GROUPS, METRICS, \
                          METRICS_BY_KEY, Metric, MetricKind, Segment, \
                          known_metrics, quantile, range_stats, segment, \
                          time_at_or_below, time_histogram, time_in_states, \
                          value_at
from .signal_panel import PanelOptions, PanelSignal, SignalPanel
from .distribution_window import DistributionOptions, DistributionWindow, \
                                  Histogram
from .plot_window import PlotWindow
