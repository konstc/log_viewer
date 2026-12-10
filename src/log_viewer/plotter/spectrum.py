""" Amplitude spectra of sampled signals

A signal is a pair of arrays of the same size: sample times 't' in ascending
order and sample values 'y'. The FFT needs uniformly sampled values, so an
irregularly sampled signal (e.g. a J1939 message with jitter, dropped frames
or sent on events) is resampled to a uniform grid first: its values are taken
from the curve drawn on the plot, held between the samples or linearly
interpolated.

The spectrum is the one-sided amplitude spectrum corrected for the coherent
gain of the window: a sine of amplitude A at the center of a frequency bin
gives a peak of exactly A in the units of the signal with any window.
"""

from dataclasses import dataclass, field
import math
from typing import Literal

import numpy as np

from .signal_info import format_frequency, format_number

# Maximum number of points of the uniform grid of a resampled signal
N_MAX = 2 ** 22

# Maximum relative deviation of the sampling intervals of a uniformly sampled
# signal from its sampling step
UNIFORM_TOLERANCE = 0.01

# The last sample closer than this part of the step to the next point of the
# grid gets this point (rounding errors of the times)
GRID_TOLERANCE = 1e-6

# Values of a spectrum in dB are not lower than this ratio to the peak: -120 dB
DB_FLOOR = 1e-6

# Coefficients a[j] of the periodic (DFT-even) cosine-sum windows:
# w[k] = Σ (-1)^j * a[j] * cos(2πjk/n), k = 0…n-1
WINDOWS = {
    "rect": (1.0,),
    "hann": (0.5, 0.5),
    "hamming": (0.54, 0.46),
    "blackman": (0.42, 0.5, 0.08),
    # As scipy.signal.windows.flattop
    "flattop": (0.21557895, 0.41663158, 0.277263158, 0.083578947,
                0.006947368),
}

# Names of the windows in the descriptions of spectra
WINDOW_TITLES = {
    "rect": "rectangular",
    "hann": "Hann",
    "hamming": "Hamming",
    "blackman": "Blackman",
    "flattop": "flat top",
}

@dataclass(frozen=True)
class SpectrumOptions:
    """
    Options of the amplitude spectrum

    :param window: Window applied before the FFT, a key of WINDOWS
    :param scale: "linear" for the amplitude in the units of the signal, "db"
        for 20·log10 of the amplitude, dB re 1 unit of the signal
    :param detrend: The mean of the signal is removed before the window
    """
    window: Literal["rect", "hann", "hamming", "blackman", "flattop"] = "hann"
    scale: Literal["linear", "db"] = "linear"
    detrend: bool = True

@dataclass(frozen=True)
class SpectrumInfo:
    """
    How the amplitude spectrum was computed

    :param fs: Sampling frequency of the transformed series: 1/step
    :param n: Number of points of the DFT
    :param samples: Number of samples of the signal
    :param resampled: The signal was irregularly sampled and resampled to a
        uniform grid
    :param decimated: The grid was limited to N_MAX points, so its step is
        greater than the sampling step of the signal. The signal is not
        filtered before: frequencies above fs/2 may be aliased
    :param options: Options of the spectrum
    """
    fs: float
    n: int
    samples: int
    resampled: bool = False
    decimated: bool = False
    options: SpectrumOptions = field(default_factory=SpectrumOptions)

    @property
    def df(self) -> float:
        """
        Gets the frequency resolution: fs/n
        """
        return self.fs / self.n

def sampling_step(t: np.ndarray) -> float:
    """
    Gets the sampling step of the sample times 't': the median of the positive
    intervals between the samples. Raises ValueError if there are none
    """
    intervals = np.diff(np.asarray(t, dtype=np.float64))
    intervals = intervals[intervals > 0]
    if intervals.size == 0:
        raise ValueError("No positive sampling intervals")
    return float(np.median(intervals))

def is_uniform(t: np.ndarray, step: float) -> bool:
    """
    Checks that the sample times 't' are uniform with 'step': all intervals
    between the samples differ from 'step' by at most UNIFORM_TOLERANCE of it.
    Repeated times (zero intervals) make the times irregular
    """
    intervals = np.diff(np.asarray(t, dtype=np.float64))
    return bool(np.all(np.abs(intervals - step) <= UNIFORM_TOLERANCE * step))

def _grid(duration: float, step: float) -> tuple[int, float]:
    """
    Gets the number of points and the step of the uniform grid with 'step'
    over [0, 'duration']. A grid of more than N_MAX points gets N_MAX points
    with a greater step
    """
    size = math.floor(duration / step + GRID_TOLERANCE) + 1
    if size > N_MAX:
        return N_MAX, duration / (N_MAX - 1)
    return size, step

def resample(t: np.ndarray,
             y: np.ndarray,
             step: float,
             hold: bool) -> tuple[np.ndarray, np.ndarray]:
    """
    Resamples the signal ('t', 'y') to the uniform grid from t[0] with 'step',
    whose last point is not after t[-1]. A grid of more than N_MAX points gets
    N_MAX points with the step (t[-1] - t[0]) / (N_MAX - 1) without filtering.
    With 'hold' the value at a point is the value of the last sample at or
    before it, otherwise it is linearly interpolated, as the curve on the plot.
    Returns the points of the grid and the values at them
    """
    t = np.asarray(t, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    # Absolute times (e.g. ~1.7e9 s of BLF files) lose the precision of the
    # step in float64
    rel = t - t[0]
    duration = float(rel[-1])
    size, step = _grid(duration, step)
    grid = np.minimum(np.arange(size) * step, duration)
    if hold:
        values = y[np.searchsorted(rel, grid, side="right") - 1]
    else:
        values = np.interp(grid, rel, y)
    return t[0] + grid, values

def window(name: str, n: int) -> np.ndarray:
    """
    Gets the periodic (DFT-even) cosine-sum window 'name' (a key of WINDOWS)
    of 'n' points. Raises ValueError for an unknown window
    """
    if name not in WINDOWS:
        raise ValueError(f"Unknown window: {name}")
    phase = 2 * np.pi * np.arange(n) / n
    result = np.zeros(n)
    for j, coef in enumerate(WINDOWS[name]):
        result += (-1) ** j * coef * np.cos(j * phase)
    return result

def _to_db(amplitudes: np.ndarray) -> np.ndarray:
    """
    Gets 20·log10 of 'amplitudes' not lower than DB_FLOOR of the peak, all NaN
    if the peak is zero
    """
    peak = float(np.max(amplitudes))
    if peak <= 0:
        return np.full(amplitudes.shape, np.nan)
    return 20 * np.log10(np.maximum(amplitudes, peak * DB_FLOOR))

def amplitude_spectrum(
        t: np.ndarray,
        y: np.ndarray,
        hold: bool,
        options: SpectrumOptions | None = None
) -> tuple[np.ndarray, np.ndarray, SpectrumInfo]:
    """
    Gets the one-sided amplitude spectrum of the signal ('t', 'y') with
    'options' (the default ones if None). An irregularly sampled signal is
    resampled by resample() with 'hold' and its sampling step. Returns the
    frequencies in 1/unit of 't', the amplitudes in the units of 'y' (or in
    dB) and how the spectrum was computed. Raises ValueError for less than two
    samples and a signal of zero duration
    """
    options = options or SpectrumOptions()
    t = np.asarray(t, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    if t.size < 2 or not t[-1] > t[0]:
        raise ValueError("At least two samples over a positive duration "
                         "are required")

    step = sampling_step(t)
    resampled = not is_uniform(t, step)
    decimated = False
    if resampled:
        _, grid_step = _grid(float(t[-1] - t[0]), step)
        decimated = grid_step > step
        step = grid_step
        _, y = resample(t, y, step, hold)

    if options.detrend:
        y = y - np.mean(y)
    weights = window(options.window, y.size)
    amplitudes = np.abs(np.fft.rfft(y * weights)) * (2 / np.sum(weights))
    # The bins without a negative frequency pair: 0 Hz and fs/2 of even N
    amplitudes[0] /= 2
    if y.size % 2 == 0:
        amplitudes[-1] /= 2
    if options.scale == "db":
        amplitudes = _to_db(amplitudes)
    elif options.scale != "linear":
        raise ValueError(f"Unknown scale: {options.scale}")

    return np.fft.rfftfreq(y.size, step), amplitudes, SpectrumInfo(
        fs=1 / step, n=y.size, samples=t.size, resampled=resampled,
        decimated=decimated, options=options
    )

def describe(info: SpectrumInfo,
             unit: str | None = None,
             time_unit: str | None = None) -> str:
    """
    Gets the description of the spectrum computed as 'info' of a signal in
    'unit' sampled over 'time_unit', e.g. "Amplitude spectrum, Hann window,
    mean removed; fs = 100 Hz, N = 2000, Δf = 0.05 Hz". Frequencies are in Hz
    for 'time_unit' "s", numbers otherwise
    """
    def frequency(value: float) -> str:
        return format_frequency(value) if time_unit == "s" else \
               format_number(value)

    options = info.options
    text = "Amplitude spectrum"
    if options.scale == "db":
        text += f" in dB re 1 {unit}" if unit else " in dB re 1"
    text += f", {WINDOW_TITLES.get(options.window, options.window)} window"
    if options.detrend:
        text += ", mean removed"
    text += f"; fs = {frequency(info.fs)}, N = {info.n}, " \
            f"Δf = {frequency(info.df)}"
    if info.resampled:
        text += f"; resampled from {info.samples} irregular samples"
    if info.decimated:
        text += f"; decimated to {info.n} points without anti-aliasing: " \
                f"frequencies above {frequency(info.fs / 2)} may be aliased"
    return text
