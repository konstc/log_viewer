""" Values and statistics of sampled signals

A signal is a pair of float64 arrays of the same size: sample times 't' in
ascending order and sample values 'y'. Samples are looked up by binary search,
so the functions take logarithmic time plus the time of the statistics of the
selected samples.

The statistics of a range of the X axis are computed for the nodes of the
curve drawn on the plot: the samples inside the range and the values of the
curve at its ends. The value of a sample is held until the next sample
("steps" drawstyle) or linearly interpolated between the samples ("lines").
The metrics over time weigh the values of the nodes by time, the weights sum
to the length of the range T. With held values a node weighs the time until
the next node. With lines a node weighs half of the intervals at both of its
sides (trapezoidal weights): the line only connects the samples and is not
the signal, so the squares of the samples are weighed rather than the square
of the line, which would underestimate RMS of noisy signals
"""

from dataclasses import dataclass
from enum import Enum
from functools import cached_property
from typing import Callable, Iterable

import numpy as np

def value_at(t: np.ndarray, y: np.ndarray, x: float, hold: bool) -> float:
    """
    Gets the value of the signal ('t', 'y') at 'x'. With 'hold' it is the
    value of the last sample at or before 'x' (the last sample is held after
    the end of the signal), otherwise it is linearly interpolated between the
    neighbouring samples (NaN after the last sample). NaN before the first
    sample, for NaN 'x' and for a signal without samples
    """
    if t.size == 0 or not x >= t[0]:
        return np.nan
    # The last sample at or before x
    idx = int(np.searchsorted(t, x, side="right")) - 1
    if hold or t[idx] == x:
        return float(y[idx])
    if idx + 1 == t.size:
        return np.nan
    t0, t1 = t[idx], t[idx + 1]
    y0, y1 = y[idx], y[idx + 1]
    return float(y0 + (y1 - y0) * (x - t0) / (t1 - t0))

@dataclass(frozen=True, eq=False)
class Segment: # pylint: disable=too-many-instance-attributes
    """
    A signal at a range of the X axis clipped to the samples of the signal

    :param x0: Start of the range, NaN if the range is empty
    :param x1: End of the range, NaN if the range is empty
    :param node_t: X of the nodes of the drawn curve: x0, the samples strictly
        inside the range and x1
    :param node_y: Values of the nodes: the values of the curve at x0 and x1
        and the values of the samples inside
    :param t: Times of the samples at [x0, x1], both ends included
    :param y: Values of the samples at [x0, x1]
    :param prev: Value of the last sample before x0, NaN if there is none
    :param hold: The value of a node is held until the next node, otherwise
        it is linearly interpolated between the nodes
    """
    x0: float
    x1: float
    node_t: np.ndarray
    node_y: np.ndarray
    t: np.ndarray
    y: np.ndarray
    prev: float
    hold: bool

    @property
    def empty(self) -> bool:
        """
        Checks that the range has no part of the signal
        """
        return self.node_t.size == 0

    @property
    def duration(self) -> float:
        """
        Gets the length of the range T, NaN for an empty range
        """
        return self.x1 - self.x0

    @cached_property
    def weights(self) -> np.ndarray:
        """
        Gets the weights of the nodes over time, they sum to the length of
        the range T. With 'hold' a node weighs the time until the next node
        (the last node weighs 0), otherwise half of the intervals at both of
        its sides (trapezoidal weights)
        """
        dt = np.diff(self.node_t)
        weights = np.zeros(self.node_t.size)
        if self.hold:
            weights[:-1] = dt
        else:
            weights[:-1] += dt / 2
            weights[1:] += dt / 2
        return weights

    @cached_property
    def integrals(self) -> tuple[float, float]:
        """
        Gets the integrals of the signal and of its square over the range by
        the weights of the nodes: Σw·y and Σw·y²
        """
        weighted = self.weights * self.node_y
        return float(np.sum(weighted)), float(np.dot(weighted, self.node_y))

def _empty_segment(hold: bool) -> Segment:
    """
    Gets the segment of an empty range
    """
    empty = np.empty(0)
    return Segment(np.nan, np.nan, empty, empty, empty, empty, np.nan, hold)

def segment(t: np.ndarray,
            y: np.ndarray,
            x0: float,
            x1: float,
            hold: bool) -> Segment:
    """
    Gets the signal ('t', 'y') at the range [x0, x1] ∩ [t[0], t[-1]]. With
    'hold' the values are held between the samples, otherwise they are
    linearly interpolated. The range is empty for a signal without samples,
    for x0 > x1, for NaN ends and if it does not overlap the signal
    """
    if t.size == 0 or not x0 <= x1 or not (x0 <= t[-1] and x1 >= t[0]):
        return _empty_segment(hold)
    x0 = max(float(x0), float(t[0]))
    x1 = min(float(x1), float(t[-1]))

    start = int(np.searchsorted(t, x0, side="left"))
    stop = int(np.searchsorted(t, x1, side="right"))
    # Samples strictly inside the range
    inner_start = int(np.searchsorted(t, x0, side="right"))
    inner_stop = max(int(np.searchsorted(t, x1, side="left")), inner_start)
    node_t = np.concatenate(([x0], t[inner_start:inner_stop], [x1]))
    node_y = np.concatenate(([value_at(t, y, x0, hold)],
                             y[inner_start:inner_stop],
                             [value_at(t, y, x1, hold)]))
    prev = float(y[start - 1]) if start > 0 else np.nan
    return Segment(x0, x1, node_t, node_y, t[start:stop], y[start:stop], prev,
                   hold)

class MetricKind(str, Enum):
    """
    Kind of the value of a metric: how it is shown
    """
    # A value of the signal: shown with its name from the value table
    VALUE = "value"
    # A number in the units of the signal
    NUMBER = "number"
    # A position on the X axis (a time or a frequency)
    X = "x"
    # An integral over the X axis: the unit of the signal times seconds
    INTEGRAL = "integral"
    # A number of items
    COUNT = "count"
    # A percentage
    PERCENT = "percent"

    def __str__(self):
        return self.value

# Groups of the metrics in the order they are shown
METRIC_GROUPS = ("Level", "Extremes", "States", "Frames")

@dataclass(frozen=True)
class Metric: # pylint: disable=too-many-instance-attributes
    """
    A statistic of a signal at a range of the X axis

    :param key: Id of the metric, e.g. in the settings
    :param title: Name shown to the user
    :param func: Computes the metric of a segment of a signal
    :param kind: Kind of the value: how it is shown
    :param group: Group of the metric in METRIC_GROUPS
    :param description: Definition of the metric shown to the user
    :param spectrum: The metric makes sense for a spectrum
    :param spectrum_title: Name shown for spectra, 'title' if it is empty
    """
    key: str
    title: str
    func: Callable[[Segment], float]
    kind: MetricKind
    group: str
    description: str
    spectrum: bool = False
    spectrum_title: str = ""

    def label(self, spectrum: bool) -> str:
        """
        Gets the name shown for spectra ('spectrum') or for signals over time
        """
        return (self.spectrum_title or self.title) if spectrum else self.title

def _over_time(seg: Segment) -> bool:
    """
    Checks that the metrics over time can be computed for the segment: its
    duration is not zero
    """
    return bool(seg.duration > 0)

def _min(seg: Segment) -> float:
    return np.nan if seg.empty else float(np.min(seg.node_y))

def _max(seg: Segment) -> float:
    return np.nan if seg.empty else float(np.max(seg.node_y))

def _p2p(seg: Segment) -> float:
    return np.nan if seg.empty else float(np.ptp(seg.node_y))

def _mean(seg: Segment) -> float:
    if not _over_time(seg):
        return np.nan
    return seg.integrals[0] / seg.duration

def _rms(seg: Segment) -> float:
    if not _over_time(seg):
        return np.nan
    return float(np.sqrt(seg.integrals[1] / seg.duration))

def _std(seg: Segment) -> float:
    if not _over_time(seg):
        return np.nan
    mean = seg.integrals[0] / seg.duration
    return float(np.sqrt(max(seg.integrals[1] / seg.duration - mean * mean,
                             0.0)))

def _integral(seg: Segment) -> float:
    return seg.integrals[0] if _over_time(seg) else np.nan

def _t_min(seg: Segment) -> float:
    return np.nan if seg.empty else float(seg.node_t[np.argmin(seg.node_y)])

def _t_max(seg: Segment) -> float:
    return np.nan if seg.empty else float(seg.node_t[np.argmax(seg.node_y)])

def _changes(seg: Segment) -> float:
    # Each sample at (x0, x1] is compared with the previous one, which may be
    # before x0
    values = np.concatenate(([seg.prev], seg.y))
    changed = values[1:] != values[:-1]
    if changed.size and np.isnan(seg.prev):
        changed[0] = False
    return float(np.count_nonzero(changed & (seg.t > seg.x0)))

def _duty(seg: Segment) -> float:
    if not _over_time(seg):
        return np.nan
    return 100.0 * float(np.dot(seg.weights, seg.node_y != 0)) / seg.duration

def _count(seg: Segment) -> float:
    return float(seg.t.size)

def _period(seg: Segment) -> float:
    if not _over_time(seg) or seg.t.size < 2:
        return np.nan
    return float(seg.t[-1] - seg.t[0]) / (seg.t.size - 1)

def _period_min(seg: Segment) -> float:
    if not _over_time(seg) or seg.t.size < 2:
        return np.nan
    return float(np.min(np.diff(seg.t)))

def _period_max(seg: Segment) -> float:
    if not _over_time(seg) or seg.t.size < 2:
        return np.nan
    return float(np.max(np.diff(seg.t)))

# Registry of metrics in the order they are shown
METRICS: tuple[Metric, ...] = (
    Metric("min", "Min", _min, MetricKind.VALUE, "Level",
           "Minimum of the signal including the values at the ends of the "
           "range", spectrum=True),
    Metric("max", "Max", _max, MetricKind.VALUE, "Level",
           "Maximum of the signal including the values at the ends of the "
           "range", spectrum=True),
    Metric("p2p", "P-P", _p2p, MetricKind.NUMBER, "Level",
           "Peak to peak: Max − Min", spectrum=True),
    Metric("mean", "Mean", _mean, MetricKind.NUMBER, "Level",
           "Mean over time: ∫y dt / T"),
    Metric("rms", "RMS", _rms, MetricKind.NUMBER, "Level",
           "Root mean square over time: √(∫y² dt / T)"),
    Metric("std", "Std", _std, MetricKind.NUMBER, "Level",
           "Standard deviation (AC RMS): √(RMS² − Mean²)"),
    Metric("integral", "Integral", _integral, MetricKind.INTEGRAL, "Level",
           "Integral over the range: ∫y dt"),
    Metric("t_min", "t(Min)", _t_min, MetricKind.X, "Extremes",
           "Position of the first minimum on the X axis", spectrum=True,
           spectrum_title="f(Min)"),
    Metric("t_max", "t(Max)", _t_max, MetricKind.X, "Extremes",
           "Position of the first maximum on the X axis", spectrum=True,
           spectrum_title="f(Max)"),
    Metric("changes", "Changes", _changes, MetricKind.COUNT, "States",
           "Number of samples in the range which differ from the previous "
           "sample"),
    Metric("duty", "Duty", _duty, MetricKind.PERCENT, "States",
           "Share of the range where the value is not zero"),
    Metric("n", "N", _count, MetricKind.COUNT, "Frames",
           "Number of samples in the range"),
    Metric("period", "Period", _period, MetricKind.X, "Frames",
           "Mean distance between neighbouring samples"),
    Metric("period_min", "Period min", _period_min, MetricKind.X, "Frames",
           "Shortest distance between neighbouring samples"),
    Metric("period_max", "Period max", _period_max, MetricKind.X, "Frames",
           "Longest distance between neighbouring samples, e.g. a dropped "
           "frame"),
)

METRICS_BY_KEY = {metric.key: metric for metric in METRICS}

# Metrics shown by default
DEFAULT_METRICS = ("min", "max", "p2p", "mean", "rms")

def known_metrics(keys: Iterable[str]) -> list[str]:
    """
    Gets the ids of the registered metrics of 'keys' in the order of the
    registry. Unknown ids are ignored
    """
    wanted = set(keys)
    return [metric.key for metric in METRICS if metric.key in wanted]

# pylint: disable-next=too-many-arguments,too-many-positional-arguments
def range_stats(t: np.ndarray,
                y: np.ndarray,
                x0: float,
                x1: float,
                metrics: Iterable[str] | None = None,
                hold: bool = False) -> dict[str, float]:
    """
    Gets the metrics of the signal ('t', 'y') at the range [x0, x1] clipped
    to the signal by metric ids: all registered metrics or only 'metrics'
    (unknown ids are ignored). With 'hold' the values are held between the
    samples, otherwise they are linearly interpolated, as they are drawn.
    The counts of an empty range are 0, its other metrics are NaN. The
    metrics over time of a range of zero length are NaN
    """
    keys = list(METRICS_BY_KEY) if metrics is None else known_metrics(metrics)
    seg = segment(t, y, x0, x1, hold)
    return {key: METRICS_BY_KEY[key].func(seg) for key in keys}
