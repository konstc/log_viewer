""" Texts describing signals with their metadata

The module is imported at the application start, so it must not import
matplotlib or pandas (e.g. by importing the plotter package)
"""

from html import escape
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from plotter.signal_info import SignalInfo

# Maximum number of rows of a value table shown in the tooltip of a signal
TOOLTIP_CHOICES = 16

def signal_tooltip(name: str, info: "SignalInfo") -> str:
    """
    Gets the rich text tooltip of the signal 'name' with its metadata 'info':
    unit, comment and up to TOOLTIP_CHOICES rows of the value table. Empty if
    there is no metadata
    """
    if not (info.unit or info.comment or info.choices):
        return ""
    text = f"<b>{escape(name)}</b>"
    if info.unit:
        text += f"<br>Unit: {escape(info.unit)}"
    if info.comment:
        comment = escape(info.comment).replace("\n", "<br>")
        text += f"<p>{comment}</p>"
    if info.choices:
        values = sorted(info.choices)
        text += "<table cellspacing=\"0\" cellpadding=\"1\">" + "".join(
            f"<tr><td align=\"right\">{value}&nbsp;</td>"
            f"<td>{escape(info.choices[value])}</td></tr>"
            for value in values[:TOOLTIP_CHOICES]
        ) + "</table>"
        if len(values) > TOOLTIP_CHOICES:
            text += f"… {len(values) - TOOLTIP_CHOICES} more"
    return text
