""" Unit-tests for signal_stats.py entities """

import math

import numpy as np
import pytest

# modules under test
from plotter import DEFAULT_METRICS, METRIC_GROUPS, METRICS, METRICS_BY_KEY, \
                    MetricKind, known_metrics, quantile, range_stats, \
                    segment, time_at_or_below, time_histogram, \
                    time_in_states, value_at
from plotter import signal_stats

T = np.array([0.0, 10.0, 20.0, 30.0])
Y = np.array([2.0, 3.0, -1.0, 5.0])

# Metrics which are not NaN for an empty range
COUNTS = ("changes", "n")
# Metrics computed for a range of zero length
AT_POINT = ("min", "max", "p2p", "t_min", "t_max", "changes", "n")

def arrays(*values) -> list[np.ndarray]:
    """
    Gets float64 arrays of the lists 'values'
    """
    return [np.array(value, dtype=np.float64) for value in values]

def approx(expected: dict[str, float], **kwargs) -> dict:
    """
    Gets 'expected' metrics compared approximately (with the tolerances of
    pytest.approx() 'kwargs'), NaN equal to NaN
    """
    return {key: pytest.approx(value, nan_ok=True, **kwargs)
            for key, value in expected.items()}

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

@pytest.mark.parametrize("x0, x1, hold, nodes, samples, prev", [
    # ends between the samples: the values of the curve at the ends
    (5.0, 25.0, False, ([5, 10, 20, 25], [2.5, 3, -1, 2]),
     ([10, 20], [3, -1]), 2.0),
    (5.0, 25.0, True, ([5, 10, 20, 25], [2, 3, -1, -1]),
     ([10, 20], [3, -1]), 2.0),
    # ends at the samples: they are nodes and samples, not inner nodes
    (10.0, 20.0, True, ([10, 20], [3, -1]), ([10, 20], [3, -1]), 2.0),
    # clipped to the signal
    (-10.0, 100.0, False, ([0, 10, 20, 30], [2, 3, -1, 5]),
     ([0, 10, 20, 30], [2, 3, -1, 5]), np.nan),
    (-math.inf, math.inf, True, ([0, 10, 20, 30], [2, 3, -1, 5]),
     ([0, 10, 20, 30], [2, 3, -1, 5]), np.nan),
    (25.0, 100.0, True, ([25, 30], [-1, 5]), ([30], [5]), -1.0),
    # a range of zero length
    (10.0, 10.0, False, ([10, 10], [3, 3]), ([10], [3]), 2.0),
    (15.0, 15.0, False, ([15, 15], [1, 1]), ([], []), 3.0),
    (30.0, 40.0, False, ([30, 30], [5, 5]), ([30], [5]), -1.0),
])
# pylint: disable-next=too-many-arguments,too-many-positional-arguments
def test_segment(x0, x1, hold, nodes, samples, prev):
    """
    Unit-test for segment() function

    Check that the range is clipped to the signal, the nodes are its ends
    with the values of the drawn curve (held with 'hold', interpolated
    otherwise) and the samples strictly inside, the samples are the ones at
    the range with its ends and the previous value is the last sample before
    the range
    """
    seg = segment(T, Y, x0, x1, hold)
    assert not seg.empty
    assert (seg.x0, seg.x1) == (nodes[0][0], nodes[0][-1])
    assert seg.duration == nodes[0][-1] - nodes[0][0]
    assert seg.hold == hold
    assert list(seg.node_t) == nodes[0]
    assert list(seg.node_y) == pytest.approx(nodes[1])
    assert list(seg.t) == samples[0]
    assert list(seg.y) == samples[1]
    assert seg.prev == pytest.approx(prev, nan_ok=True)

@pytest.mark.parametrize("x0, x1, t", [
    (31.0, 40.0, T),
    (-10.0, -1.0, T),
    (20.0, 10.0, T),
    (np.nan, 10.0, T),
    (0.0, np.nan, T),
    (-math.inf, math.inf, np.empty(0)),
])
def test_segment_empty(x0, x1, t):
    """
    Unit-test for segment() function with an empty range

    Check that a range out of the signal, a reversed range, a range with NaN
    ends and a signal without samples give an empty segment without nodes and
    samples
    """
    seg = segment(t, Y[:t.size], x0, x1, False)
    assert seg.empty
    assert seg.node_t.size == seg.node_y.size == seg.t.size == 0
    assert math.isnan(seg.duration)

@pytest.mark.parametrize("x0, x1, held, lines", [
    (5.0, 25.0, [5, 10, 5, 0], [2.5, 7.5, 7.5, 2.5]),
    (-math.inf, math.inf, [10, 10, 10, 0], [5, 10, 10, 5]),
    (10.0, 20.0, [10, 0], [5, 5]),
    (15.0, 15.0, [0, 0], [0, 0]),
])
def test_segment_weights(x0, x1, held, lines):
    """
    Unit-test for the weights of the nodes of a segment

    Step 0: Check that a held node weighs the time until the next node (the
        last one weighs 0) and a node of lines weighs half of the intervals at
        both of its sides
    Step 1: Check that the weights sum to the length of the range
    """
    for hold, expected in ((True, held), (False, lines)):
        seg = segment(T, Y, x0, x1, hold)
        assert list(seg.weights) == pytest.approx(expected)
        assert float(np.sum(seg.weights)) == pytest.approx(seg.duration)

@pytest.mark.parametrize("hold", [True, False])
def test_segment_weights_sum(hold):
    """
    Unit-test for the sum of the weights of a signal sampled irregularly

    Check that the weights of any range sum to its length, while the empty
    range has no weights
    """
    rng = np.random.default_rng(1)
    t = np.cumsum(rng.uniform(0.001, 0.1, 1000))
    y = rng.normal(size=t.size)
    for x0, x1 in ((-math.inf, math.inf), (t[10], t[500]),
                   (t[10] + 0.0005, t[500] - 0.0005)):
        seg = segment(t, y, x0, x1, hold)
        assert float(np.sum(seg.weights)) == pytest.approx(seg.duration,
                                                           rel=1e-12)
    assert segment(t, y, 1e9, 2e9, hold).weights.size == 0

def polyline_stats(t: np.ndarray, y: np.ndarray, x0: float, x1: float,
                   hold: bool) -> dict[str, float]:
    """
    Gets Mean, RMS, Std, Integral and Duty of the signal ('t', 'y') at the
    range [x0, x1] by the exact integrals of the drawn curve: of the held
    values with 'hold', otherwise of the line between the samples and of its
    square
    """
    seg = segment(t, y, x0, x1, hold)
    dt = np.diff(seg.node_t)
    y0, y1 = seg.node_y[:-1], seg.node_y[1:]
    if hold:
        integral, square = np.dot(y0, dt), np.dot(y0 * y0, dt)
        nonzero = y0 != 0
    else:
        integral = np.dot(y0 + y1, dt) / 2
        square = np.dot(y0 * y0 + y0 * y1 + y1 * y1, dt) / 3
        nonzero = (y0 != 0) | (y1 != 0)
    mean = integral / seg.duration
    rms = math.sqrt(square / seg.duration)
    return {"mean": mean, "rms": rms,
            "std": math.sqrt(max(rms * rms - mean * mean, 0.0)),
            "integral": integral,
            "duty": 100 * np.dot(nonzero, dt) / seg.duration}

def test_metrics_hold_as_curve():
    """
    Unit-test for the metrics over time of held values sampled irregularly

    Check that Mean, RMS, Std, Integral and Duty are the exact integrals of
    the held values, for the whole signal and for a range between samples
    """
    rng = np.random.default_rng(2)
    t = np.cumsum(rng.uniform(0.01, 1.0, 500))
    y = np.where(rng.random(t.size) < 0.3, 0.0, rng.normal(1, 2, t.size))
    for x0, x1 in ((-math.inf, math.inf), (t[3] + 0.005, t[400] - 0.005)):
        expected = polyline_stats(t, y, x0, x1, True)
        assert range_stats(t, y, x0, x1, list(expected), True) == \
               approx(expected, rel=1e-12)

def test_metrics_lines_mean_integral():
    """
    Unit-test for Mean and Integral of lines sampled irregularly

    Check that they are the exact integrals of the line between the samples,
    for the whole signal and for a range between samples
    """
    rng = np.random.default_rng(3)
    t = np.cumsum(rng.uniform(0.01, 1.0, 500))
    y = rng.normal(1, 2, t.size)
    for x0, x1 in ((-math.inf, math.inf), (t[3] + 0.005, t[400] - 0.005)):
        expected = polyline_stats(t, y, x0, x1, False)
        keys = ["mean", "integral"]
        assert range_stats(t, y, x0, x1, keys, False) == \
               approx({key: expected[key] for key in keys}, rel=1e-12)

def test_metrics_white_noise():
    """
    Unit-test for RMS and Std of white noise drawn with lines

    Step 0: Check that RMS and Std are the RMS and the standard deviation of
        the samples within 1 %
    Step 1: Check that RMS of the line between the samples would be about
        √(2/3) of it: the line is not the signal
    """
    rng = np.random.default_rng(4)
    t = np.arange(100_000) * 1e-3
    y = rng.normal(0.5, 2.0, t.size)
    stats = range_stats(t, y, -math.inf, math.inf, ["rms", "std"], False)
    assert stats == approx({"rms": math.sqrt(np.mean(y * y)),
                            "std": float(np.std(y))}, rel=0.01)
    polyline = polyline_stats(t, y, -math.inf, math.inf, False)
    assert polyline["std"] == pytest.approx(stats["std"] * math.sqrt(2 / 3),
                                            rel=0.01)

@pytest.mark.parametrize("hold", [True, False])
def test_metrics_sine(hold):
    """
    Unit-test for the metrics over time of a sine of 50 Hz sampled at 1 kHz

    Check that RMS and Std of 5 periods are exactly A/√2 and Mean is 0
    """
    amplitude = 3.0
    t = np.arange(101) * 1e-3
    y = amplitude * np.sin(2 * np.pi * 50 * t)
    stats = range_stats(t, y, -math.inf, math.inf, ["mean", "rms", "std"],
                        hold)
    assert stats["rms"] == pytest.approx(amplitude / math.sqrt(2), rel=1e-9)
    assert stats["std"] == pytest.approx(amplitude / math.sqrt(2), rel=1e-9)
    assert stats["mean"] == pytest.approx(0.0, abs=1e-12)

def test_metrics_constant():
    """
    Unit-test for the metrics of a constant signal sampled irregularly

    Check every metric with the values held and interpolated: the level and
    the quantiles are the constant, the extremes are at the start, there are
    no changes, the periods and the jitter are of the distances between the
    samples
    """
    t, y = arrays([0, 1, 2, 4], [3, 3, 3, 3])
    expected = {
        "min": 3, "max": 3, "p2p": 0, "mean": 3, "rms": 3, "std": 0,
        "integral": 12, "median": 3, "p5": 3, "p95": 3, "t_min": 0,
        "t_max": 0, "changes": 0, "duty": 100, "n": 4, "period": 4 / 3,
        "period_min": 1, "period_max": 2, "jitter": math.sqrt(2 / 9),
    }
    for hold in (True, False):
        stats = range_stats(t, y, -math.inf, math.inf, hold=hold)
        assert list(stats) == list(METRICS_BY_KEY)
        assert stats == approx(expected)

def test_metrics_ramp():
    """
    Unit-test for the metrics of a ramp from 0 to 1 drawn with lines

    Step 0: Check the metrics of two samples: Mean is 1/2 and Integral is T/2
        as of the line, RMS is √(1/2) and Duty is 50 % by the trapezoidal
        weights of the samples, not 1/√3 and 100 % of the line
    Step 1: Check that more samples on the same line give the same Mean and
        Integral, while RMS tends to 1/√3 of the ramp
    Step 2: Check that a part of the ramp gets the interpolated values at its
        ends
    """
    expected = {"min": 0, "max": 1, "p2p": 1, "mean": 0.5,
                "rms": math.sqrt(0.5), "std": 0.5, "integral": 1,
                "t_min": 0, "t_max": 2, "duty": 50}
    t, y = arrays([0, 2], [0, 1])
    assert range_stats(t, y, 0, 2, expected) == approx(expected)
    t = np.linspace(0, 2, 1001)
    stats = range_stats(t, t / 2, -10, 10, ["mean", "integral", "rms"])
    assert stats == approx({"mean": 0.5, "integral": 1,
                            "rms": 1 / math.sqrt(3)}, rel=1e-5)

    t, y = arrays([0, 0.5, 1, 2], [0, 0.25, 0.5, 1])
    stats = range_stats(t, y, 0.5, 1.5)
    assert stats == approx({
        "min": 0.25, "max": 0.75, "p2p": 0.5, "mean": 0.5,
        "rms": math.sqrt(9 / 32), "std": math.sqrt(1 / 32),
        "integral": 0.5, "median": 0.5, "p5": 0.25, "p95": 0.75,
        "t_min": 0.5, "t_max": 1.5, "changes": 1, "duty": 100, "n": 2,
        "period": 0.5, "period_min": 0.5, "period_max": 0.5,
        "jitter": np.nan,
    })

def test_metrics_step():
    """
    Unit-test for the metrics of a step with held values

    Step 0: Check that each value is held until the next sample: the step
        from 0 to 2 at 1 of the range of 3 has Mean 4/3, Duty 2/3
    Step 1: Check that the same samples drawn with lines differ: Mean of the
        line, Duty of the trapezoidal weights, the zero sample weighs a half
        of its interval
    Step 2: Check a range starting between samples: the held value at its
        start is a node
    """
    t, y = arrays([0, 1, 3], [0, 2, 2])
    stats = range_stats(t, y, 0, 3, hold=True)
    assert stats == approx({
        "min": 0, "max": 2, "p2p": 2, "mean": 4 / 3, "rms": math.sqrt(8 / 3),
        "std": math.sqrt(8 / 3 - 16 / 9), "integral": 4, "median": 2,
        "p5": 0, "p95": 2, "t_min": 0, "t_max": 1, "changes": 1,
        "duty": 200 / 3, "n": 3, "period": 1.5, "period_min": 1,
        "period_max": 2, "jitter": 0.5,
    })
    stats = range_stats(t, y, 0, 3, ["mean", "integral", "duty"], False)
    assert stats == approx({"mean": 5 / 3, "integral": 5, "duty": 250 / 3})

    stats = range_stats(t, y, 0.5, 2, ["min", "mean", "integral", "duty"],
                        hold=True)
    assert stats == approx({"min": 0, "mean": 4 / 3, "integral": 2,
                            "duty": 200 / 3})

@pytest.mark.parametrize("hold, y, mean", [
    (True, [0, 10, 10], 1.0),
    (False, [0, 0, 10], 0.5),
])
def test_metrics_irregular_sampling(hold, y, mean):
    """
    Unit-test for the metrics of a signal sampled irregularly

    Check that Mean is weighted by time: the last short interval of 1 of 10
    weighs 1/10, while the mean of the samples would weigh it 1/3 or 2/3
    """
    t, y = arrays([0, 9, 10], y)
    stats = range_stats(t, y, 0, 10, ["mean", "integral", "period"], hold)
    assert stats == approx({"mean": mean, "integral": 10 * mean,
                            "period": 5})
    assert stats["mean"] != pytest.approx(float(np.mean(y)))

def test_metrics_square_wave():
    """
    Unit-test for the states of a square wave of held values

    Step 0: Check that Duty is 50 % and Changes is the number of switches
    Step 1: Check that Changes counts the samples after the start of the range
        compared with the previous samples, also before the range
    Step 2: Check Duty of lines by the trapezoidal weights: a nonzero sample
        between zero samples weighs half of the intervals at both of its
        sides, as much as the held value
    """
    t, y = arrays(range(9), [0, 1, 0, 1, 0, 1, 0, 1, 0])
    stats = range_stats(t, y, 0, 8, ["mean", "changes", "duty", "n"], True)
    assert stats == approx({"mean": 0.5, "changes": 8, "duty": 50, "n": 9})

    for x0, x1, changes in ((2, 5, 3), (2.5, 5, 3), (3, 3.5, 0),
                            (2.5, 3, 1), (-5, 0, 0)):
        assert range_stats(t, y, x0, x1, ["changes"], True) == \
               {"changes": changes}, (x0, x1)
    assert range_stats(t, y, 0, 8, ["changes"], False) == {"changes": 8}

    t, y = arrays([0, 1, 2, 3], [0, 0, 1, 0])
    assert range_stats(t, y, 0, 3, ["duty"], False) == \
           approx({"duty": 100 / 3})
    assert range_stats(t, y, 0, 3, ["duty"], True) == \
           approx({"duty": 100 / 3})
    t, y = arrays([0, 1, 2, 4], [1, 0, 0, 3])
    assert range_stats(t, y, 0, 4, ["duty"], False) == \
           approx({"duty": 100 * (0.5 + 1) / 4})
    assert range_stats(t, y, 0, 4, ["duty"], True) == \
           approx({"duty": 25})

def test_metrics_frames():
    """
    Unit-test for the metrics of frames with a dropped frame

    Step 0: Check N and the periods of all samples: the longest one is the
        gap of the dropped frames
    Step 1: Check that a range counts only the samples in it
    Step 2: Check that a range with one sample has no periods
    """
    t, y = arrays([0, 1, 2, 5, 6], [0, 0, 0, 0, 0])
    keys = ["n", "period", "period_min", "period_max"]
    assert range_stats(t, y, -math.inf, math.inf, keys) == \
           approx({"n": 5, "period": 1.5, "period_min": 1, "period_max": 3})
    assert range_stats(t, y, 0.5, 5.5, keys) == \
           approx({"n": 3, "period": 2, "period_min": 1, "period_max": 3})
    assert range_stats(t, y, 2.5, 5.5, keys) == \
           approx({"n": 1, "period": np.nan, "period_min": np.nan,
                   "period_max": np.nan})

def test_metrics_extremes():
    """
    Unit-test for the positions of the extremes

    Step 0: Check that t(Min) and t(Max) are the first of the repeated
        extremes
    Step 1: Check that an end of the range may be the extreme: its value is
        interpolated
    """
    t, y = arrays([0, 1, 2, 3, 4], [1, 5, 0, 5, 0])
    assert range_stats(t, y, 0, 4, ["t_min", "t_max"], True) == \
           {"t_min": 2.0, "t_max": 1.0}
    assert range_stats(t, y, 0.5, 1.5, ["min", "max", "t_min", "t_max"],
                       False) == {"min": 2.5, "max": 5.0, "t_min": 1.5,
                                  "t_max": 1.0}

@pytest.mark.parametrize("x0, x1", [
    (31.0, 40.0), (-10.0, -1.0), (20.0, 10.0), (np.nan, np.nan)
])
def test_metrics_empty_range(x0, x1):
    """
    Unit-test for the metrics of an empty range

    Check that the counts are 0 and the other metrics are NaN for a range
    out of the signal, a reversed range and NaN ends
    """
    stats = range_stats(T, Y, x0, x1)
    assert list(stats) == list(METRICS_BY_KEY)
    for key, value in stats.items():
        if key in COUNTS:
            assert value == 0, key
        else:
            assert math.isnan(value), key
    stats = range_stats(np.empty(0), np.empty(0), -math.inf, math.inf)
    assert all(math.isnan(value) or key in COUNTS
               for key, value in stats.items())

@pytest.mark.parametrize("hold", [True, False])
def test_metrics_zero_length(hold):
    """
    Unit-test for the metrics of a range of zero length

    Check that the metrics of the nodes and the counts are computed, while
    the metrics over time are NaN
    """
    stats = range_stats(T, Y, 10.0, 10.0, hold=hold)
    assert {key: stats[key] for key in AT_POINT} == {
        "min": 3.0, "max": 3.0, "p2p": 0.0, "t_min": 10.0, "t_max": 10.0,
        "changes": 0.0, "n": 1.0,
    }
    assert all(math.isnan(value) for key, value in stats.items()
               if key not in AT_POINT)

def test_range_stats_metrics():
    """
    Unit-test for range_stats() function with the given metrics

    Check that only the given known metrics are computed in the order of the
    registry, unknown ones are ignored
    """
    assert range_stats(T, Y, 0.0, 30.0, ["rms", "unknown", "min"]) == {
        "min": -1.0,
        "rms": pytest.approx(math.sqrt((5 * 4 + 10 * 9 + 10 * 1 +
                                        5 * 25) / 30))
    }
    assert not range_stats(T, Y, 0.0, 30.0, [])
    assert list(range_stats(T, Y, 50.0, 60.0, ["max"])) == ["max"]

def test_metrics_registry():
    """
    Unit-test for the registry of metrics

    Step 0: Check the ids, titles, kinds and groups of the metrics in the
        order they are shown: the quantiles of the Distribution group after
        Level, Jitter at the end of Frames
    Step 1: Check the metrics making sense for a spectrum and their titles:
        not the quantiles and Jitter
    Step 2: Check that each metric has a definition, the metrics are found by
        ids and the default ones are registered, the new ones are not shown
        by default
    Step 3: Check that known_metrics() keeps the registered ids only in the
        order of the registry
    """
    assert [(metric.key, metric.title, metric.kind, metric.group)
            for metric in METRICS] == [
        ("min", "Min", MetricKind.VALUE, "Level"),
        ("max", "Max", MetricKind.VALUE, "Level"),
        ("p2p", "P-P", MetricKind.NUMBER, "Level"),
        ("mean", "Mean", MetricKind.NUMBER, "Level"),
        ("rms", "RMS", MetricKind.NUMBER, "Level"),
        ("std", "Std", MetricKind.NUMBER, "Level"),
        ("integral", "Integral", MetricKind.INTEGRAL, "Level"),
        ("median", "Median", MetricKind.VALUE, "Distribution"),
        ("p5", "P5", MetricKind.VALUE, "Distribution"),
        ("p95", "P95", MetricKind.VALUE, "Distribution"),
        ("t_min", "t(Min)", MetricKind.X, "Extremes"),
        ("t_max", "t(Max)", MetricKind.X, "Extremes"),
        ("changes", "Changes", MetricKind.COUNT, "States"),
        ("duty", "Duty", MetricKind.PERCENT, "States"),
        ("n", "N", MetricKind.COUNT, "Frames"),
        ("period", "Period", MetricKind.X, "Frames"),
        ("period_min", "Period min", MetricKind.X, "Frames"),
        ("period_max", "Period max", MetricKind.X, "Frames"),
        ("jitter", "Jitter", MetricKind.X, "Frames"),
    ]
    assert METRIC_GROUPS == ("Level", "Distribution", "Extremes", "States",
                             "Frames")
    assert MetricKind.VALUE == "value" and str(MetricKind.X) == "x"

    assert [metric.label(True) for metric in METRICS if metric.spectrum] == \
           ["Min", "Max", "P-P", "f(Min)", "f(Max)"]
    assert METRICS_BY_KEY["t_min"].label(False) == "t(Min)"
    assert METRICS_BY_KEY["p95"].description == \
           "95 % of the time the value is not greater"

    assert all(metric.description for metric in METRICS)
    assert not {"median", "p5", "p95", "jitter"} & set(DEFAULT_METRICS)
    assert all(METRICS_BY_KEY[metric.key] is metric for metric in METRICS)
    assert DEFAULT_METRICS == ("min", "max", "p2p", "mean", "rms")
    assert all(key in METRICS_BY_KEY for key in DEFAULT_METRICS)
    assert known_metrics(["rms", "mean", "min", "rms", "x"]) == \
           ["min", "mean", "rms"]
    assert not known_metrics([])

def test_distribution_hold():
    """
    Unit-test for the distribution of held values: 0 for 3 s in two pieces
    and 10 for 1 s

    Step 0: Check the sorted values with a positive weight (the last sample
        weighs 0) and the cumulative time
    Step 1: Check that the share of the time with a value ≤ 0 is 0.75
    Step 2: Check the quantiles: Median and the quantile 0.75 are 0, the
        next values and P95 are 10
    Step 3: Check the time in each state
    """
    t, y = arrays([0, 1, 2, 4, 5], [0, 10, 0, 10, 0])
    seg = segment(t, y, -math.inf, math.inf, True)
    values, cumulative = seg.distribution
    assert list(values) == [0, 0, 10, 10]
    assert list(cumulative) == [1, 3, 4, 5]

    seg = segment(t, y, 0, 4, True)
    assert list(time_at_or_below(seg, np.array([-1, 0, 5, 10]))) == \
           [0, 3, 3, 4]
    assert time_at_or_below(seg, np.array([0]))[0] / seg.duration == 0.75

    assert quantile(seg, 0.5) == 0
    assert quantile(seg, 0.75) == 0
    assert quantile(seg, 0.76) == 10
    assert quantile(seg, 0.95) == 10
    assert quantile(seg, 1.0) == 10
    stats = range_stats(t, y, 0, 4, ["median", "p5", "p95"], True)
    assert stats == {"median": 0, "p5": 0, "p95": 10}

    states, times = time_in_states(seg)
    assert dict(zip(states, times)) == {0: 3, 10: 1}

def test_quantile_rounding():
    """
    Unit-test for quantile() with rounded sums of time

    Check that a share of the time equal to q up to the rounding of the
    differences of the times gives the value reaching it, not the next one:
    5 is held for exactly a half, 5 % and 95 % of the time
    """
    for times, q in (([0.1, 0.15, 0.2], 0.5), ([0, 0.005, 0.1], 0.05),
                     ([2.9, 3.09, 3.1], 0.95)):
        t, y = arrays(times, [5, 7, 7])
        seg = segment(t, y, -math.inf, math.inf, True)
        assert quantile(seg, q) == 5, times
        assert quantile(seg, q + 0.01) == 7, times

def test_distribution_sine():
    """
    Unit-test for the quantiles of a sine of amplitude A drawn with lines

    Check that 10⁵ samples of 5 periods give P95 = A·sin(0.45π),
    P5 = −A·sin(0.45π) and Median = 0 within 10⁻³·A
    """
    amplitude = 3.0
    t = np.arange(100_001) * (5 / 100_000)
    y = amplitude * np.sin(2 * np.pi * t)
    stats = range_stats(t, y, -math.inf, math.inf, ["median", "p5", "p95"])
    tolerance = 1e-3 * amplitude
    expected = amplitude * math.sin(0.45 * math.pi)
    assert stats["p95"] == pytest.approx(expected, abs=tolerance)
    assert stats["p5"] == pytest.approx(-expected, abs=tolerance)
    assert stats["median"] == pytest.approx(0, abs=tolerance)

def test_time_histogram():
    """
    Unit-test for time_histogram() function

    Step 0: Check that the time of held values in the bins sums to T: a value
        exactly at an edge is in the bin to the right of it, the last edge is
        included in the last bin
    Step 1: Check that the values out of the edges are not counted
    Step 2: Check that the histogram of an irregular signal drawn with lines
        is np.histogram() of the nodes weighted by time
    """
    t, y = arrays([0, 1, 2, 3, 4, 6], [0, 1, 2, 3, 3, 9])
    seg = segment(t, y, 0, 6, True)
    hist = time_histogram(seg, np.array([0, 1, 2, 3]))
    assert list(hist) == [1, 1, 4]
    assert list(time_histogram(seg, np.array([0, 1, 2, 3, 9]))) == \
           [1, 1, 1, 3]
    assert float(np.sum(time_histogram(seg, np.array([0, 4.5, 9])))) == 6
    assert list(time_histogram(seg, np.array([0.5, 2.5]))) == [2]

    rng = np.random.default_rng(6)
    t = np.cumsum(rng.uniform(0.01, 1.0, 1000))
    y = np.round(rng.normal(0, 3, t.size))
    seg = segment(t, y, t[5] + 0.001, t[900] - 0.001, False)
    edges = np.linspace(np.min(seg.node_y), np.max(seg.node_y), 11)
    expected, _ = np.histogram(seg.node_y, edges, weights=seg.weights)
    hist = time_histogram(seg, edges)
    assert hist == pytest.approx(expected, rel=1e-9, abs=1e-9)
    assert float(np.sum(hist)) == pytest.approx(seg.duration)

@pytest.mark.parametrize("x0, x1", [(31.0, 40.0), (10.0, 10.0), (15.0, 15.0)])
def test_distribution_empty(x0, x1):
    """
    Unit-test for the distribution of an empty range and a range of zero
    length

    Check that the distribution and the states are empty, the quantiles are
    NaN, the histogram and the time at or below levels are zeros
    """
    for hold in (True, False):
        seg = segment(T, Y, x0, x1, hold)
        values, cumulative = seg.distribution
        assert values.size == cumulative.size == 0
        assert math.isnan(quantile(seg, 0.5))
        states, times = time_in_states(seg)
        assert states.size == times.size == 0
        assert list(time_histogram(seg, np.array([0, 1, 2]))) == [0, 0]
        assert list(time_at_or_below(seg, np.array([0, 10]))) == [0, 0]

def test_metrics_distribution_ranges():
    """
    Unit-test for the quantiles and Jitter of ranges like All, View and
    C1–C2

    Step 0: Check the whole signal: held values 0 for 6 s, 1 for 2 s, 2 for
        3 s and the distances between the samples 1 s and one 2 s
    Step 1: Check a range starting and ending between the samples: the held
        values at its ends are weighed, Jitter is of the samples inside
    Step 2: Check a range with two samples: no Jitter
    """
    t, y = arrays([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 11],
                  [0, 0, 0, 0, 0, 0, 1, 1, 2, 2, 2])
    keys = ["median", "p5", "p95", "jitter"]
    assert range_stats(t, y, -math.inf, math.inf, keys, True) == \
           approx({"median": 0, "p5": 0, "p95": 2, "jitter": 0.3})
    assert range_stats(t, y, 5.5, 9.5, keys, True) == \
           approx({"median": 1, "p5": 0, "p95": 2, "jitter": 0})
    assert range_stats(t, y, 8, 11, keys, True) == \
           approx({"median": 2, "p5": 2, "p95": 2, "jitter": 0.5})
    assert range_stats(t, y, 8.5, 10, keys, True) == \
           approx({"median": 2, "p5": 2, "p95": 2, "jitter": np.nan})

def test_distribution_sorted_once(monkeypatch):
    """
    Unit-test for the cache of the distribution of a segment

    Check that the nodes are sorted once for all quantiles of a range and
    once more for another range
    """
    calls = []
    sort = signal_stats._sorted_by_value # pylint: disable=protected-access
    def counted(values, weights):
        calls.append(values.size)
        return sort(values, weights)
    monkeypatch.setattr(signal_stats, "_sorted_by_value", counted)

    stats = range_stats(T, Y, -math.inf, math.inf, ["median", "p5", "p95"])
    assert len(calls) == 1
    assert stats == {"median": 2, "p5": -1, "p95": 5}
    range_stats(T, Y, 5, 25, ["median", "p95"])
    assert len(calls) == 2
