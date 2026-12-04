""" Unit-tests for plotter_utils.py entities """

import numpy as np
import pandas as pd
import pytest

# modules under test
from plotter import prepare_merged_plot, get_plot_minmax, get_plot_rms, \
                    SignalInfo

def test_prepare_merged_plot(setup_plot_list):
    """
    Unit-test for prepare_merged_plot() function with fill="linear"

    Step 0: call test_prepare_merged_plot with setup_plot_list fixture
    Step 1: check that returned Dataframe has expected size & columns
    Step 2: check that data in "timestamp" column is sorted
    Step 3: check that NaN values are interpolated
    Step 4: check that return Dataframe is empty on empty input
    Step 5: check that "linear" is the default fill
    """
    merged_df = prepare_merged_plot(setup_plot_list, fill="linear")

    # Check merged_df size
    assert len(merged_df.columns) == 3
    assert len(merged_df.index) == 6
    assert merged_df.columns[0] == "timestamp"
    assert merged_df.columns[1] == "sig1"
    assert merged_df.columns[2] == "sig2"

    # Check "timestamp" for monotonic
    for i in range(1, 6):
        assert merged_df.iloc[i, 0] > merged_df.iloc[i - 1, 0]

    # Check "sig1" for interpolation
    assert merged_df.iloc[1, 1] == 1
    assert merged_df.iloc[3, 1] == 3

    # Check "sig2" for interpolation
    assert np.isnan(merged_df.iloc[0, 2])
    assert merged_df.iloc[2, 2] == 1
    assert merged_df.iloc[4, 2] == 3

    # Check for empty input
    assert prepare_merged_plot([], fill="linear").empty

    # Check the default fill
    assert prepare_merged_plot(setup_plot_list).equals(merged_df)

def test_prepare_merged_plot_ffill_between_samples():
    """
    Unit-test for prepare_merged_plot() function with fill="ffill": values
    between samples

    Step 0: merge an enum-like "state" signal with a signal sampled between
        its samples
    Step 1: check that a value between samples is equal to the previous
        sample, not an intermediate value
    Step 2: check that the last sample is held until the end
    """
    plot_set = [[
        pd.DataFrame({"timestamp": [0, 10, 20], "state": [2, 3, 2]}),
        pd.DataFrame({"timestamp": [5, 15, 25], "other": [0, 0, 0]})
    ]]

    merged_df = prepare_merged_plot(plot_set, fill="ffill")
    assert list(merged_df["timestamp"]) == [0, 5, 10, 15, 20, 25]
    assert list(merged_df["state"]) == [2, 2, 3, 3, 2, 2]

    # The same values are interpolated with fill="linear"
    linear_df = prepare_merged_plot(plot_set, fill="linear")
    assert list(linear_df["state"]) == [2, 2.5, 3, 2.5, 2, 2]

def test_prepare_merged_plot_ffill_before_first_sample():
    """
    Unit-test for prepare_merged_plot() function with fill="ffill": values
    before the first sample

    Step 0: merge a signal with a signal which starts later
    Step 1: check that values of the later signal before its first sample are
        NaN, and its samples are held after that
    """
    merged_df = prepare_merged_plot([
        [pd.DataFrame({"timestamp": [0, 5, 10, 15], "early": [1, 2, 3, 4]})],
        [pd.DataFrame({"timestamp": [7, 12], "late": [10, 20]})]
    ], fill="ffill")

    assert list(merged_df["timestamp"]) == [0, 5, 7, 10, 12, 15]
    assert merged_df["late"][:2].isna().all()
    assert list(merged_df["late"][2:]) == [10, 10, 20, 20]
    assert list(merged_df["early"]) == [1, 2, 2, 3, 3, 4]

def test_prepare_merged_plot_ffill_two_series(setup_plot_list):
    """
    Unit-test for prepare_merged_plot() function with fill="ffill": two series
    with different timestamps

    Step 0: call prepare_merged_plot() with setup_plot_list fixture (an empty
        plot list and two series with different unsorted timestamps)
    Step 1: check that returned Dataframe has expected columns and sorted
        timestamps of both series
    Step 2: check that each series keeps its samples at its own timestamps,
        holds them at timestamps of the other series and is NaN before its
        first sample
    Step 3: check that return Dataframe is empty on empty input
    """
    merged_df = prepare_merged_plot(setup_plot_list, fill="ffill")

    assert list(merged_df.columns) == ["timestamp", "sig1", "sig2"]
    assert list(merged_df["timestamp"]) == [0, 1, 2, 3, 4, 5]

    # sig1 is sampled at 0, 2, 4, sig2 - at 1, 3, 5
    assert list(merged_df["sig1"]) == [0, 0, 2, 2, 4, 4]
    assert np.isnan(merged_df["sig2"][0])
    assert list(merged_df["sig2"][1:]) == [0, 0, 2, 2, 4]

    assert prepare_merged_plot([], fill="ffill").empty

def test_prepare_merged_plot_unknown_fill(setup_plot_list):
    """
    Unit-test for prepare_merged_plot() function with an unknown fill

    Check that ValueError is raised
    """
    with pytest.raises(ValueError):
        prepare_merged_plot(setup_plot_list, fill="nearest")

def test_get_plot_minmax(setup_plot_df):
    """
    Unit-test for get_plot_minmax() function

    Step 0: check that returned min, max are as expected for column "sig1" of
        setup_plot_df fixture
    Step 1: check that returned min, max are "N/A" for column "sig2" of
        setup_plot_df fixture
    Step 2: check that returned min, max are "N/A" for some empty input
        Dataframe
    """
    pmax, pmin = get_plot_minmax(setup_plot_df, "sig1")
    assert pmax == "2"
    assert pmin == "-2"

    pmax, pmin = get_plot_minmax(setup_plot_df, "sig2")
    assert pmax == "N/A"
    assert pmin == "N/A"

    pmax, pmin = get_plot_minmax(pd.DataFrame({}), "sig1")
    assert pmax == "N/A"
    assert pmin == "N/A"

def test_get_plot_minmax_choices(setup_plot_df):
    """
    Unit-test for get_plot_minmax() function with a value table

    Check that the minimum and maximum present in the value table are
    formatted with their names, and an absent one as a plain number
    """
    info = SignalInfo(choices={2: "High", -1: "Low"})
    assert get_plot_minmax(setup_plot_df, "sig1", info) == ("2 (High)", "-2")

def test_get_plot_rms(setup_plot_df):
    """
    Unit test for get_plot_rms() function

    Step 0: check that rms is as expected for column "sig1" of setup_plot_df
        fixture
    Step 1: check that rms is "N/A" for column "sig2" of setup_plot_df fixture
    Step 2: check that rms is "N/A" for some empty input Dataframe
    """
    rms = get_plot_rms(setup_plot_df, "sig1")
    assert rms == str(np.sqrt(1.5))

    rms = get_plot_rms(setup_plot_df, "sig2")
    assert rms == "N/A"

    rms = get_plot_rms(pd.DataFrame({}), "sig1")
    assert rms == "N/A"
