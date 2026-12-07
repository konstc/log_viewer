""" Unit-tests for signal_stats.py entities """

import math

import numpy as np
import pytest

# modules under test
from plotter import DEFAULT_METRICS, METRICS, METRICS_BY_KEY, known_metrics, \
                    range_stats, value_at

T = np.array([0.0, 10.0, 20.0, 30.0])
Y = np.array([2.0, 3.0, -1.0, 5.0])

@pytest.mark.parametrize("x, hold, expected", [
    # exactly at the samples
    (0.0,   True,  2.0),
    (10.0,  True,  3.0),
    (30.0,  True,  5.0),
    (0.0,   False, 2.0),
    (20.0,  False, -1.0),
    (30.0,  False, 5.0),
    # between the samples
    (5.0,   True,  2.0),
    (19.9,  True,  3.0),
    (5.0,   False, 2.5),
    (25.0,  False, 2.0),
    # before the first sample
    (-0.1,  True,  np.nan),
    (-0.1,  False, np.nan),
    # after the last sample
    (30.1,  True,  5.0),
    (1e9,   True,  5.0),
    (30.1,  False, np.nan),
    # no cursor
    (np.nan, True, np.nan),
    (np.nan, False, np.nan),
])
def test_value_at(x, hold, expected):
    """
    Unit-test for value_at() function

    Check the values exactly at the samples, between the samples (held with
    'hold', interpolated otherwise), before the first sample (NaN), after the
    last one (held with 'hold', NaN otherwise) and at NaN
    """
    value = value_at(T, Y, x, hold)
    assert isinstance(value, float)
    if np.isnan(expected):
        assert np.isnan(value)
    else:
        assert value == pytest.approx(expected)

@pytest.mark.parametrize("hold", [True, False])
def test_value_at_single_and_no_samples(hold):
    """
    Unit-test for value_at() function with one sample and without samples

    Step 0: Check that a single sample is the value at its time, NaN before
        it and held after it only with 'hold'
    Step 1: Check that a signal without samples has no values
    """
    t, y = np.array([5.0]), np.array([7.0])
    assert value_at(t, y, 5.0, hold) == 7.0
    assert np.isnan(value_at(t, y, 4.0, hold))
    after = value_at(t, y, 6.0, hold)
    assert after == 7.0 if hold else np.isnan(after)

    assert np.isnan(value_at(np.empty(0), np.empty(0), 0.0, hold))

def test_value_at_duplicate_times():
    """
    Unit-test for value_at() function with samples at the same time

    Check that the last of them is the value at their time and the values
    after it are interpolated from it
    """
    t = np.array([0.0, 1.0, 1.0, 2.0])
    y = np.array([0.0, 1.0, 3.0, 5.0])
    assert value_at(t, y, 1.0, False) == 3.0
    assert value_at(t, y, 1.0, True) == 3.0
    assert value_at(t, y, 1.5, False) == 4.0

def test_range_stats():
    """
    Unit-test for range_stats() function

    Step 0: Check the metrics of the full range
    Step 1: Check the metrics of a partial range with both ends at samples:
        they are included
    Step 2: Check that a range between samples contains only the samples
        inside it
    Step 3: Check that ranges without samples give NaN for all metrics
    """
    stats = range_stats(T, Y, -math.inf, math.inf)
    assert list(stats) == ["min", "max", "rms"]
    assert stats["min"] == -1.0
    assert stats["max"] == 5.0
    assert stats["rms"] == pytest.approx(math.sqrt((4 + 9 + 1 + 25) / 4))
    assert range_stats(T, Y, 0.0, 30.0) == stats

    stats = range_stats(T, Y, 10.0, 20.0)
    assert (stats["min"], stats["max"]) == (-1.0, 3.0)
    assert stats["rms"] == pytest.approx(math.sqrt(5))

    stats = range_stats(T, Y, 5.0, 25.0)
    assert (stats["min"], stats["max"]) == (-1.0, 3.0)
    stats = range_stats(T, Y, 10.0, 10.0)
    assert (stats["min"], stats["max"], stats["rms"]) == (3.0, 3.0, 3.0)

    for x0, x1 in [(11.0, 19.0), (-10.0, -1.0), (31.0, 40.0), (20.0, 10.0),
                   (np.nan, np.nan)]:
        stats = range_stats(T, Y, x0, x1)
        assert list(stats) == ["min", "max", "rms"]
        assert all(np.isnan(value) for value in stats.values()), (x0, x1)
    stats = range_stats(np.empty(0), np.empty(0), -math.inf, math.inf)
    assert all(np.isnan(value) for value in stats.values())

def test_range_stats_metrics():
    """
    Unit-test for range_stats() function with the given metrics

    Check that only the given known metrics are computed in the order of the
    registry, unknown ones are ignored
    """
    assert range_stats(T, Y, 0.0, 30.0, ["rms", "unknown", "min"]) == {
        "min": -1.0, "rms": pytest.approx(math.sqrt(39 / 4))
    }
    assert not range_stats(T, Y, 0.0, 30.0, [])
    assert list(range_stats(T, Y, 50.0, 60.0, ["max"])) == ["max"]

def test_metrics_registry():
    """
    Unit-test for the registry of metrics

    Step 0: Check the ids, titles and the order of the metrics
    Step 1: Check that Min and Max are values of samples which make sense for
        a spectrum, while RMS is not
    Step 2: Check that the metrics are found by ids and the default ones are
        registered
    Step 3: Check that known_metrics() keeps the registered ids only in the
        order of the registry
    """
    assert [(metric.key, metric.title) for metric in METRICS] == [
        ("min", "Min"), ("max", "Max"), ("rms", "RMS")
    ]
    assert [(metric.spectrum, metric.sample) for metric in METRICS] == [
        (True, True), (True, True), (False, False)
    ]
    assert all(METRICS_BY_KEY[metric.key] is metric for metric in METRICS)
    assert all(key in METRICS_BY_KEY for key in DEFAULT_METRICS)
    assert known_metrics(["rms", "mean", "min", "rms"]) == ["min", "rms"]
    assert not known_metrics([])
