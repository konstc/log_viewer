""" Values and statistics of sampled signals

A signal is a pair of float64 arrays of the same size: sample times 't' in
ascending order and sample values 'y'. Samples are looked up by binary search,
so the functions take logarithmic time plus the time of the statistics of the
selected samples
"""

from dataclasses import dataclass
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

@dataclass(frozen=True)
class Metric:
    """
    A statistic of samples of a signal

    :param key: Id of the metric, e.g. in the settings
    :param title: Name shown to the user
    :param func: Computes the metric of the sample times and values of at
        least one sample
    :param spectrum: The metric makes sense for a spectrum
    :param sample: The metric is a value of one of the samples, so it is shown
        with its name from the value table of the signal
    """
    key: str
    title: str
    func: Callable[[np.ndarray, np.ndarray], float]
    spectrum: bool = True
    sample: bool = False

def _min(_t: np.ndarray, y: np.ndarray) -> float:
    return float(np.min(y))

def _max(_t: np.ndarray, y: np.ndarray) -> float:
    return float(np.max(y))

def _rms(_t: np.ndarray, y: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(y))))

# Registry of metrics in the order they are shown
METRICS: tuple[Metric, ...] = (
    Metric("min", "Min", _min, spectrum=True, sample=True),
    Metric("max", "Max", _max, spectrum=True, sample=True),
    Metric("rms", "RMS", _rms, spectrum=False),
)

METRICS_BY_KEY = {metric.key: metric for metric in METRICS}

# Metrics shown by default
DEFAULT_METRICS = ("min", "max", "rms")

def known_metrics(keys: Iterable[str]) -> list[str]:
    """
    Gets the ids of the registered metrics of 'keys' in the order of the
    registry. Unknown ids are ignored
    """
    wanted = set(keys)
    return [metric.key for metric in METRICS if metric.key in wanted]

def range_stats(t: np.ndarray,
                y: np.ndarray,
                x0: float,
                x1: float,
                metrics: Iterable[str] | None = None) -> dict[str, float]:
    """
    Gets the metrics of the samples of the signal ('t', 'y') at [x0, x1], both
    ends included, by metric ids: all registered metrics or only 'metrics'
    (unknown ids are ignored). The metrics of no samples are NaN
    """
    keys = list(METRICS_BY_KEY) if metrics is None else known_metrics(metrics)
    start = int(np.searchsorted(t, x0, side="left"))
    stop = int(np.searchsorted(t, x1, side="right"))
    if stop <= start:
        return {key: np.nan for key in keys}
    t_range, y_range = t[start:stop], y[start:stop]
    return {key: METRICS_BY_KEY[key].func(t_range, y_range) for key in keys}
