""" Plotter extra utils module """

from typing import Literal

import numpy as np
import pandas as pd

from .signal_info import SignalInfo, format_value

def prepare_merged_plot(plot_set: list[list[pd.DataFrame]],
                        fill: Literal["linear", "ffill"] = "linear"
                        ) -> pd.DataFrame:
    """
    Merges a set of dataframes into one. Values of a series at timestamps of
    other series are filled according to 'fill':
    - "linear": linearly interpolated between the neighbouring samples;
    - "ffill": the last sample is held until the next one (sample-and-hold).
    Values before the first sample of a series stay NaN in both cases.
    """
    if fill not in ("linear", "ffill"):
        raise ValueError(f"Unknown fill method: {fill}")
    if plot_set:
        m_plot = None
        for plots in plot_set:
            if not plots:
                continue
            for plot in plots:
                if m_plot is None:
                    m_plot = plot
                else:
                    m_plot = (m_plot
                        .merge(
                            plot,
                            how="outer",
                            left_on=m_plot.columns[0],
                            right_on=plot.columns[0])
                    )
        if not m_plot is None:
            m_plot = m_plot.sort_values(m_plot.columns[0], ignore_index=True)
            if fill == "ffill":
                return m_plot.ffill()
            return m_plot.interpolate(method="linear", axis="index")
    return pd.DataFrame([])

def get_plot_minmax(m_plot_df: pd.DataFrame,
                    label: str,
                    info: SignalInfo | None = None) -> tuple[str, str]:
    """
    Returns maximum and minimum of 'label' column of 'm_plot_df' values
    formatted with the signal metadata 'info'
    """
    if m_plot_df.empty:
        return "N/A", "N/A"
    if not label in m_plot_df.columns:
        return "N/A", "N/A"
    if info is None:
        info = SignalInfo()
    pmax = m_plot_df.max()
    pmin = m_plot_df.min()
    return format_value(pmax[label], info), format_value(pmin[label], info)

def get_plot_rms(m_plot_df: pd.DataFrame, label: str) -> str:
    """
    Returns root mean square of 'label' column of 'm_plot_df' values
    """
    if m_plot_df.empty:
        return "N/A"
    if not label in m_plot_df.columns:
        return "N/A"
    return str(np.sqrt((m_plot_df[label]
        .apply(lambda x: x ** 2)
        .sum()) / len(m_plot_df.index)))
