""" Signal metadata module """

from dataclasses import dataclass

import numpy as np

@dataclass(frozen=True)
class SignalInfo:
    """
    Metadata of a signal from a database: unit, comment and the value table
    (raw value -> its name). Missing metadata is None
    """
    unit: str | None = None
    comment: str | None = None
    choices: dict[int, str] | None = None

def format_value(value: float, info: SignalInfo) -> str:
    """
    Formats the signal 'value' as text: "N/A" for NaN, "<value> (<name>)"
    for an integer value present in the value table of 'info', the plain
    number otherwise
    """
    if np.isnan(value):
        return "N/A"
    if info.choices and float(value).is_integer():
        name = info.choices.get(int(value))
        if name is not None:
            return f"{int(value)} ({name})"
    return str(value)
