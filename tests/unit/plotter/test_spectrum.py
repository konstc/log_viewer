""" Unit-tests for spectrum.py entities """

import numpy as np
import pytest

# modules under test
from plotter import SpectrumInfo, SpectrumOptions, amplitude_spectrum
from plotter.spectrum import WINDOWS, describe, is_uniform, resample, \
                             sampling_step, window

# Sampling step of the uniform test signals: 100 Hz
STEP = 0.01

def tone(size: int,
         cycles: float,
         amplitude: float = 1.0,
         step: float = STEP) -> tuple[np.ndarray, np.ndarray]:
    """
    Gets a uniformly sampled sine of 'amplitude' with 'cycles' periods over
    'size' samples with 'step': the times and the values
    """
    k = np.arange(size)
    return k * step, amplitude * np.sin(2 * np.pi * cycles * k / size)

def jittered_times(size: int, jitter: float, seed: int = 1) -> np.ndarray:
    """
    Gets 'size' sample times with the intervals of STEP changed by up to
    ±'jitter' of it
    """
    rng = np.random.default_rng(seed)
    intervals = STEP * (1 + rng.uniform(-jitter, jitter, size - 1))
    return np.concatenate(([0.0], np.cumsum(intervals)))

@pytest.mark.parametrize("name", list(WINDOWS))
@pytest.mark.parametrize("size", [1, 2, 7, 64])
def test_window_length(name, size):
    """
    Unit-test for window() function

    Check that each window has the requested number of points
    """
    assert window(name, size).shape == (size,)

def test_window_values():
    """
    Unit-test for window() function

    Step 0: Check that the rectangular window is ones
    Step 1: Check that Hann is periodic: 0.5 - 0.5·cos(2πk/n), zero at k = 0
        only, 1 at k = n/2
    Step 2: Check flat top at k = 0 as scipy.signal.windows.flattop(n,
        sym=False) and its peak
    Step 3: Check that an unknown window leads to ValueError
    """
    assert np.array_equal(window("rect", 8), np.ones(8))

    hann = window("hann", 8)
    k = np.arange(8)
    assert np.allclose(hann, 0.5 - 0.5 * np.cos(2 * np.pi * k / 8),
                       rtol=0, atol=1e-15)
    assert hann[0] == 0 and hann[4] == pytest.approx(1.0)
    assert np.all(hann[1:] > 0)
    assert np.allclose(window("hamming", 4), [0.08, 0.54, 1.0, 0.54])

    flattop = window("flattop", 100)
    assert flattop[0] == pytest.approx(-0.000421051, abs=1e-12)
    assert flattop[50] == pytest.approx(1.000000003, abs=1e-12)

    with pytest.raises(ValueError):
        window("kaiser", 8)

def test_sampling_step_uniform():
    """
    Unit-test for sampling_step() and is_uniform() functions

    Step 0: Check an exact grid: the step is found, the times are uniform
    Step 1: Check intervals with a jitter of ±0.5 %: uniform
    Step 2: Check intervals with a jitter of ±3 %: not uniform, the step is
        the median interval
    Step 3: Check that a dropped frame does not change the step, but the
        times are not uniform
    Step 4: Check that repeated times are skipped by the step and make the
        times irregular
    Step 5: Check that times without positive intervals lead to ValueError
    """
    times = np.arange(100) * STEP
    assert sampling_step(times) == pytest.approx(STEP, rel=1e-12)
    assert is_uniform(times, sampling_step(times))

    times = jittered_times(1000, 0.005)
    assert sampling_step(times) == pytest.approx(STEP, rel=1e-3)
    assert is_uniform(times, sampling_step(times))

    times = jittered_times(1000, 0.03)
    assert sampling_step(times) == pytest.approx(STEP, rel=3e-3)
    assert sampling_step(times) == pytest.approx(np.median(np.diff(times)))
    assert not is_uniform(times, sampling_step(times))

    times = np.delete(np.arange(100) * STEP, 50)
    assert sampling_step(times) == pytest.approx(STEP)
    assert not is_uniform(times, sampling_step(times))

    times = np.array([0.0, 0.01, 0.01, 0.02, 0.03])
    assert sampling_step(times) == pytest.approx(0.01)
    assert not is_uniform(times, sampling_step(times))

    with pytest.raises(ValueError):
        sampling_step(np.array([1.0, 1.0, 1.0]))
    with pytest.raises(ValueError):
        sampling_step(np.array([1.0]))

@pytest.mark.parametrize("hold, expected", [
    (True,  [10, 10, 20, 20, 20, 20, 30, 30, 40]),
    (False, [10, 15, 20, 22.5, 25, 27.5, 30, 35, 40]),
])
def test_resample_values(hold, expected):
    """
    Unit-test for resample() function

    Check that the values at the uniform grid are held (the last sample at or
    before a point) or linearly interpolated, as the curve on the plot
    """
    grid, values = resample(np.array([0.0, 1.0, 3.0, 4.0]),
                            np.array([10.0, 20.0, 30.0, 40.0]), 0.5, hold)
    assert np.allclose(grid, np.arange(9) * 0.5)
    assert np.allclose(values, expected)

def test_resample_bounds():
    """
    Unit-test for the grid of resample() function

    Step 0: Check that the grid starts at the first sample and its last point
        is not after the last sample
    Step 1: Check that absolute times of BLF files (~1.7e9 s) keep the step
        of 10 ms: the values are taken at the right samples
    """
    grid, values = resample(np.array([2.0, 3.0, 4.3]),
                            np.array([1.0, 2.0, 3.0]), 1.0, True)
    assert grid[0] == 2.0
    assert np.allclose(grid, [2.0, 3.0, 4.0])
    assert grid[-1] <= 4.3
    assert np.array_equal(values, [1.0, 2.0, 2.0])

    start = 1.7e9
    times = start + np.array([0.0, 0.008, 0.025, 0.034])
    samples = np.array([1.0, 2.0, 4.0, 8.0])
    grid, values = resample(times, samples, 0.01, True)
    assert grid.size == 4
    assert grid[0] == times[0] and grid[-1] <= times[-1]
    assert np.allclose(grid - start, [0.0, 0.01, 0.02, 0.03], atol=1e-6)
    assert np.array_equal(values, [1.0, 2.0, 2.0, 4.0])
    _, values = resample(times, samples, 0.01, False)
    assert np.allclose(values, [1.0, 2.0 + 2.0 * 2 / 17, 2.0 + 2.0 * 12 / 17,
                                4.0 + 4.0 * 5 / 9], rtol=1e-4)

@pytest.mark.parametrize("hold", [True, False])
def test_resample_n_max(hold, monkeypatch):
    """
    Unit-test for the limit of the grid of resample() function

    Check that a grid of more than N_MAX points gets N_MAX points from the
    first sample to the last one
    """
    monkeypatch.setattr("plotter.spectrum.N_MAX", 11)
    times = np.arange(1001) * 0.001
    grid, values = resample(times, times * 2, 0.001, hold)
    assert grid.size == 11
    assert np.allclose(grid, np.arange(11) * 0.1)
    assert grid[-1] <= times[-1]
    assert np.allclose(values, grid * 2, atol=0.002 if hold else 1e-12)

@pytest.mark.parametrize("name", list(WINDOWS))
def test_amplitude_spectrum_bin_centered(name):
    """
    Unit-test for the amplitude of amplitude_spectrum()

    Check that a sine of amplitude 2 at the center of bin 50 (N = 2000) gives
    the peak of exactly 2 at its frequency with each window
    """
    times, values = tone(2000, 50, amplitude=2.0)
    freqs, amplitudes, _ = amplitude_spectrum(
        times, values, False, SpectrumOptions(window=name)
    )
    assert int(np.argmax(amplitudes)) == 50
    assert freqs[50] == pytest.approx(50 / (2000 * STEP))
    assert amplitudes[50] == pytest.approx(2.0, abs=1e-9)

def test_amplitude_spectrum_half_bin():
    """
    Unit-test for the scalloping loss of amplitude_spectrum()

    Check that a sine between two bins has the peak less than 0.2 % off its
    amplitude with the flat top window and ≈0.85 of it (-1.42 dB) with Hann
    """
    times, values = tone(2000, 50.5)
    _, amplitudes, _ = amplitude_spectrum(
        times, values, False, SpectrumOptions(window="flattop")
    )
    assert abs(np.max(amplitudes) - 1.0) < 0.002

    _, amplitudes, _ = amplitude_spectrum(times, values, False)
    assert np.max(amplitudes) == pytest.approx(0.8488, abs=1e-3)
    assert 20 * np.log10(np.max(amplitudes)) == pytest.approx(-1.42, abs=0.01)

def test_amplitude_spectrum_detrend():
    """
    Unit-test for the removal of the mean by amplitude_spectrum()

    Step 0: Check that a sine with an offset has zero amplitude at 0 Hz and
        the same peak if the mean is removed
    Step 1: Check that the amplitude at 0 Hz is the offset otherwise
    """
    times, values = tone(2000, 50, amplitude=2.0)
    values = values + 1.5
    _, amplitudes, _ = amplitude_spectrum(times, values, False)
    assert amplitudes[0] == pytest.approx(0.0, abs=1e-9)
    assert amplitudes[50] == pytest.approx(2.0, abs=1e-9)

    _, amplitudes, _ = amplitude_spectrum(times, values, False,
                                          SpectrumOptions(detrend=False))
    assert amplitudes[0] == pytest.approx(1.5, abs=1e-9)
    assert amplitudes[50] == pytest.approx(2.0, abs=1e-9)

def test_amplitude_spectrum_nyquist():
    """
    Unit-test for the Nyquist bin of amplitude_spectrum()

    Check that ±1 samples of an even number with the rectangular window give
    1 at fs/2: the Nyquist bin is not doubled
    """
    values = np.array([1.0, -1.0] * 8)
    freqs, amplitudes, info = amplitude_spectrum(
        np.arange(16) * STEP, values, False, SpectrumOptions(window="rect")
    )
    assert freqs[-1] == pytest.approx(info.fs / 2)
    assert amplitudes[-1] == pytest.approx(1.0)
    assert np.allclose(amplitudes[:-1], 0.0, atol=1e-12)

@pytest.mark.parametrize("step", [0.5, 1.0, 0.001])
def test_amplitude_spectrum_frequencies(step):
    """
    Unit-test for the frequencies of amplitude_spectrum()

    Check that the frequencies are rfftfreq(N, step) with the step of the
    sample times
    """
    times = 3.0 + np.arange(10) * step
    freqs, amplitudes, info = amplitude_spectrum(times, np.arange(10.0), True)
    assert np.allclose(freqs, np.fft.rfftfreq(10, step))
    assert amplitudes.shape == freqs.shape
    assert info.fs == pytest.approx(1 / step)

def test_amplitude_spectrum_db():
    """
    Unit-test for the dB scale of amplitude_spectrum()

    Step 0: Check that the values are 20·log10 of the linear amplitudes, not
        lower than -120 dB from the peak
    Step 1: Check that a zero spectrum is NaN in dB
    """
    times, values = tone(256, 16, amplitude=10.0)
    options = SpectrumOptions(window="rect", scale="db")
    _, linear, _ = amplitude_spectrum(times, values, False,
                                      SpectrumOptions(window="rect"))
    _, decibels, _ = amplitude_spectrum(times, values, False, options)
    assert decibels[16] == pytest.approx(20.0)
    assert np.min(decibels) == pytest.approx(20.0 - 120.0)
    assert np.allclose(decibels, 20 * np.log10(np.maximum(linear, 10e-6)))

    _, decibels, _ = amplitude_spectrum(times, values * 0 + 3.0, False,
                                        options)
    assert np.all(np.isnan(decibels))
    _, decibels, _ = amplitude_spectrum(
        times, values * 0, False, SpectrumOptions(scale="db", detrend=False)
    )
    assert np.all(np.isnan(decibels))

    with pytest.raises(ValueError):
        amplitude_spectrum(times, values, False, SpectrumOptions(scale="log"))

@pytest.mark.parametrize("start", [0.0, 1.7e9])
@pytest.mark.parametrize("hold", [True, False])
def test_amplitude_spectrum_j1939(hold, start):
    """
    Unit-test for amplitude_spectrum() of an irregularly sampled signal

    Step 0: Sample a sine of 3 Hz and amplitude 1 every 10 ms with a jitter
        of ±0.3 ms over 20 s (also at absolute times of BLF files)
    Step 1: Check that it is resampled, the peak is at 3 Hz within Δf and
        its amplitude is within 1 %
    Step 2: Drop the frames of 0.5 s and check that the peak stays at 3 Hz
        (the gap reduces the amplitude)
    """
    rng = np.random.default_rng(7)
    times = np.arange(2000) * STEP + rng.uniform(-3e-4, 3e-4, 2000)
    values = np.sin(2 * np.pi * 3 * times)
    times = times + start

    freqs, amplitudes, info = amplitude_spectrum(times, values, hold)
    assert info.resampled and not info.decimated
    assert info.samples == 2000
    peak = int(np.argmax(amplitudes))
    assert abs(freqs[peak] - 3.0) <= info.df
    assert amplitudes[peak] == pytest.approx(1.0, rel=0.01)

    kept = (times - start < 5.0) | (times - start >= 5.5)
    freqs, amplitudes, info = amplitude_spectrum(times[kept], values[kept],
                                                 hold)
    assert abs(freqs[np.argmax(amplitudes)] - 3.0) <= info.df

@pytest.mark.parametrize("times", [[], [1.0], [2.0, 2.0], [2.0, 2.0, 2.0]])
def test_amplitude_spectrum_errors(times):
    """
    Unit-test for amplitude_spectrum() without a spectrum

    Check that less than two samples or zero duration leads to ValueError
    """
    with pytest.raises(ValueError):
        amplitude_spectrum(np.array(times), np.ones(len(times)), True)

def test_amplitude_spectrum_info(monkeypatch):
    """
    Unit-test for SpectrumInfo of amplitude_spectrum()

    Step 0: Check fs, N, Δf and the options of a uniform signal, which is
        not resampled
    Step 1: Check that a signal with a dropped frame is resampled: N is the
        size of the grid, the number of samples is kept
    Step 2: Limit the grid and check that it is decimated with the step of
        the whole duration over N_MAX - 1
    """
    options = SpectrumOptions(window="blackman", scale="db", detrend=False)
    times, values = tone(2000, 50)
    _, _, info = amplitude_spectrum(times, values, True, options)
    assert info == SpectrumInfo(fs=pytest.approx(100.0), n=2000, samples=2000,
                                resampled=False, decimated=False,
                                options=options)
    assert info.df == pytest.approx(0.05)

    kept = np.delete(np.arange(2000), np.arange(500, 510))
    _, amplitudes, info = amplitude_spectrum(times[kept], values[kept], True)
    assert info.resampled and not info.decimated
    assert (info.n, info.samples) == (2000, 1990)
    assert amplitudes.size == 1001
    assert info.fs == pytest.approx(100.0)
    assert info.options == SpectrumOptions()

    monkeypatch.setattr("plotter.spectrum.N_MAX", 101)
    _, amplitudes, info = amplitude_spectrum(times[kept], values[kept], True)
    assert info.resampled and info.decimated
    assert (info.n, info.samples) == (101, 1990)
    assert info.fs == pytest.approx(100 / times[-1])
    assert amplitudes.size == 51

    _, _, info = amplitude_spectrum(times[::50], values[::50], True)
    assert not info.decimated

def test_describe():
    """
    Unit-test for describe() function

    Step 0: Check the description of a spectrum of a signal over seconds:
        frequencies in Hz
    Step 1: Check the description of a resampled spectrum in dB over an
        unknown time unit: frequencies are numbers
    Step 2: Check the warning of a decimated spectrum
    """
    info = SpectrumInfo(fs=100.0, n=2000, samples=2000)
    assert describe(info, "rpm", "s") == \
           "Amplitude spectrum, Hann window, mean removed; fs = 100 Hz, " \
           "N = 2000, Δf = 0.05 Hz"

    info = SpectrumInfo(fs=100.0, n=2000, samples=1990, resampled=True,
                        options=SpectrumOptions(window="flattop", scale="db",
                                                detrend=False))
    assert describe(info, "rpm", None) == \
           "Amplitude spectrum in dB re 1 rpm, flat top window; fs = 100, " \
           "N = 2000, Δf = 0.05; resampled from 1990 irregular samples"
    assert describe(info).startswith("Amplitude spectrum in dB re 1, ")

    info = SpectrumInfo(fs=2000.0, n=4, samples=10, resampled=True,
                        decimated=True,
                        options=SpectrumOptions(window="rect"))
    assert describe(info, None, "s") == \
           "Amplitude spectrum, rectangular window, mean removed; " \
           "fs = 2 kHz, N = 4, Δf = 500 Hz; resampled from 10 irregular " \
           "samples; decimated to 4 points without anti-aliasing: " \
           "frequencies above 1 kHz may be aliased"
