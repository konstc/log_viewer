""" Signal metadata module: metadata of signals and their texts """

from collections import Counter
from dataclasses import dataclass
import math

import numpy as np

# Number of significant digits of formatted numbers
SIGNIFICANT_DIGITS = 6

# Decimal exponents of the formatted numbers shown without an exponent: the
# absolute value is in [1e-4, 1e9)
_FIXED_EXPONENTS = range(-4, 9)

# SI prefixes of seconds: name, scale and the number of decimals keeping the
# resolution of 1 µs (1 ns for µs)
_TIME_PREFIXES = (("s", 1.0, 6), ("ms", 1e-3, 3), ("µs", 1e-6, 3))

# Prefixes of hertz: name and scale
_FREQUENCY_PREFIXES = (("Hz", 1.0), ("kHz", 1e3), ("MHz", 1e6))

@dataclass(frozen=True)
class SignalInfo:
    """
    Metadata of a signal from a database: unit, comment and the value table
    (raw value -> its name). Missing metadata is None
    """
    unit: str | None = None
    comment: str | None = None
    choices: dict[int, str] | None = None

def _strip_zeros(text: str) -> str:
    """
    Removes trailing zeros of the fractional part of the number 'text' and the
    decimal point if nothing is left after it
    """
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text

def format_number(value: float) -> str:
    """
    Formats the number 'value' as text with SIGNIFICANT_DIGITS significant
    digits without trailing zeros: "N/A" for NaN, with an exponent only if the
    absolute value is out of [1e-4, 1e9)
    """
    value = float(value)
    if math.isnan(value):
        return "N/A"
    if value == 0:
        return "0"
    if math.isinf(value):
        return "inf" if value > 0 else "-inf"

    # Rounded mantissa and exponent, e.g. "-8.68000" and -1 for -0.868
    mantissa, exponent = f"{value:.{SIGNIFICANT_DIGITS - 1}e}".split("e")
    exponent = int(exponent)
    if exponent not in _FIXED_EXPONENTS:
        return f"{_strip_zeros(mantissa)}e{exponent:+03d}"

    sign = "-" if mantissa.startswith("-") else ""
    digits = mantissa.lstrip("-").replace(".", "")
    # Number of digits before the decimal point
    point = exponent + 1
    if point <= 0:
        text = "0." + "0" * -point + digits
    elif point >= len(digits):
        text = digits + "0" * (point - len(digits))
    else:
        text = digits[:point] + "." + digits[point:]
    return sign + _strip_zeros(text)

def format_time(value: float, unit: str | None) -> str:
    """
    Formats the position 'value' on the X axis measured in 'unit'. Seconds
    ("s") are shown with the SI prefix (s, ms or µs) fitting the value and a
    fixed number of decimals for the resolution of 1 µs, so that the length
    of the text does not change while the cursor is moved, e.g. "12.500 ms".
    Other values are formatted by format_number() without a unit
    """
    if unit != "s" or not math.isfinite(value):
        return format_number(value)

    magnitude = abs(value)
    if magnitude >= 1.0 or magnitude == 0:
        idx = 0
    elif magnitude >= 1e-3:
        idx = 1
    else:
        idx = 2
    while True:
        name, scale, decimals = _TIME_PREFIXES[idx]
        text = f"{value / scale:.{decimals}f}"
        # Rounding may reach the next prefix, e.g. 999.9996 µs is 1 ms
        if idx == 0 or abs(float(text)) < 1000:
            break
        idx -= 1
    if float(text) == 0:
        text = text.lstrip("-")
    return f"{text} {name}"

def _with_sign(text: str, value: float) -> str:
    """
    Adds "+" to the 'text' of a positive 'value' unless it is shown as zero
    after rounding. The text of a negative value already has "-"
    """
    if value > 0 and float(text.split(" ", 1)[0]) != 0:
        return "+" + text
    return text

def format_signed(value: float) -> str:
    """
    Formats the difference 'value' by format_number() with "+" for a
    positive value, e.g. "+2.5" or "-2.5"
    """
    return _with_sign(format_number(value), value)

def format_signed_time(value: float, unit: str | None) -> str:
    """
    Formats the difference 'value' of positions on the X axis measured in
    'unit' by format_time() with "+" for a positive value, e.g. "+12.500 ms"
    """
    return _with_sign(format_time(value, unit), value)

def format_frequency(value: float) -> str:
    """
    Formats the frequency 'value' in Hz by format_number() with the prefix
    fitting the value: Hz, kHz or MHz (also after rounding), e.g. "1.5 kHz"
    """
    value = float(value)
    if not math.isfinite(value):
        return format_number(value)
    idx = 0
    while idx + 1 < len(_FREQUENCY_PREFIXES) and \
          abs(value) >= _FREQUENCY_PREFIXES[idx + 1][1]:
        idx += 1
    while True:
        name, scale = _FREQUENCY_PREFIXES[idx]
        text = format_number(value / scale)
        # Rounding may reach the next prefix, e.g. 999.9999 Hz is 1 kHz
        if idx + 1 == len(_FREQUENCY_PREFIXES) or abs(float(text)) < 1000:
            break
        idx += 1
    return f"{text} {name}"

def format_x(value: float, unit: str | None) -> str:
    """
    Formats the position 'value' on the X axis measured in 'unit': a time in
    seconds ("s") by format_time(), a frequency in hertz ("Hz") by
    format_frequency(), other values by format_number() without a unit
    """
    if unit == "Hz":
        return format_frequency(value)
    return format_time(value, unit)

def format_signed_x(value: float, unit: str | None) -> str:
    """
    Formats the difference 'value' of positions on the X axis measured in
    'unit' by format_x() with "+" for a positive value, e.g. "+12.500 ms" or
    "+1.5 kHz"
    """
    return _with_sign(format_x(value, unit), value)

def format_value(value: float, info: SignalInfo) -> str:
    """
    Formats the signal 'value' as text: "N/A" for NaN, "<value> (<name>)"
    for an integer value present in the value table of 'info', the number
    formatted by format_number() otherwise
    """
    if np.isnan(value):
        return "N/A"
    if info.choices and float(value).is_integer():
        name = info.choices.get(int(value))
        if name is not None:
            return f"{int(value)} ({name})"
    return format_number(value)

def short_names(names: list[str]) -> dict[str, str]:
    """
    Gets short names of the signals 'names': the shortest suffix of at least
    two dot-separated components, which is not a suffix of another name, e.g.
    "EEC1.EngineSpeed" for "CAN0.SA0.PDU2.GE0.EEC1.EngineSpeed". If another
    name has the same suffix, more components are taken from the left. Names
    without dots and names without a unique suffix are kept as is
    """
    parts = {name: name.split(".") for name in names}
    # Number of names ending with each suffix of components
    suffixes = Counter(tuple(comps[-count:]) for comps in parts.values()
                       for count in range(1, len(comps) + 1))

    result = {}
    for name, comps in parts.items():
        result[name] = name
        for count in range(min(2, len(comps)), len(comps) + 1):
            if suffixes[tuple(comps[-count:])] == 1:
                result[name] = ".".join(comps[-count:])
                break
    return result
