""" Distribution window of a plot window: the time the selected signal spends
at its values in a range of the X axis """

from dataclasses import dataclass
import math

import matplotlib.pyplot as plt
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg
from matplotlib.figure import Figure
import numpy as np
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QButtonGroup, QCheckBox, QHBoxLayout, QLabel, \
                            QPushButton, QRadioButton, QSpinBox, \
                            QVBoxLayout, QWidget

from .signal_info import SignalInfo, format_number, format_time, \
                         format_value, short_names
from .signal_panel import CURSOR_STATS_MS, STATS_ALL, STATS_COLUMNS, \
                          STATS_CURSORS, STATS_TOOLTIPS, STATS_VIEW, \
                          PanelSignal
from .signal_stats import Segment, segment, time_at_or_below, \
                          time_histogram, time_in_states

# A signal without a value table is shown by its states (a bar of each
# value) if the range has at most this many distinct values
MAX_STATES = 32

# Number of the bins of values: the limits and the default
MIN_BINS = 5
MAX_BINS = 500
DEFAULT_BINS = 50

# Width of the bar of a state, the states are 1 apart on the X axis
STATE_WIDTH = 0.8

# The labels of the states are rotated if there are more of them
ROTATED_STATES = 8

# Default size of the window
WINDOW_WIDTH = 720
WINDOW_HEIGHT = 480

@dataclass(frozen=True)
class DistributionOptions:
    """
    Display options of the distribution window

    :param hold: Values between samples are held ("steps" drawstyle),
        otherwise the samples are weighed by trapezoids ("lines"), as in the
        statistics
    :param time_unit: Unit of the time of the signals ("s" or None if it is
        unknown)
    :param plotstyle: Matplotlib style of the plot
    """
    hold: bool = False
    time_unit: str | None = None
    plotstyle: str = "default"

@dataclass(frozen=True)
class Histogram:
    """
    Distribution of a signal over time at a range of the X axis

    :param x0: Start of the range clipped to the signal, NaN if it is empty
    :param x1: End of the range clipped to the signal, NaN if it is empty
    :param states: One bar of each distinct value, otherwise bins of values
        of equal width
    :param values: Distinct values of the states in ascending order or the
        edges of the bins
    :param times: Time of each state or bin
    :param below: Time with a value ≤ each edge of the bins, empty for states
    """
    x0: float
    x1: float
    states: bool
    values: np.ndarray
    times: np.ndarray
    below: np.ndarray

    @property
    def duration(self) -> float:
        """
        Gets the length of the range T, NaN for an empty range
        """
        return self.x1 - self.x0

    @property
    def empty(self) -> bool:
        """
        Checks that no time of the range has a value: the range is empty or
        of zero length
        """
        return self.times.size == 0 or not self.duration > 0

    def percent(self, time):
        """
        Gets the share of the range of 'time' (a number or an array) in %
        """
        return 100.0 * time / self.duration

def histogram(seg: Segment, info: SignalInfo, bins: int) -> Histogram:
    """
    Gets the distribution of the segment 'seg' of a signal with metadata
    'info': by states if the signal has a value table or at most MAX_STATES
    distinct values in the range, otherwise by 'bins' bins of equal width
    from the minimum to the maximum
    """
    states, times = time_in_states(seg)
    if info.choices or states.size <= MAX_STATES:
        return Histogram(seg.x0, seg.x1, True, states, times, np.empty(0))
    # There are several distinct values: the minimum is below the maximum
    edges = np.linspace(states[0], states[-1], bins + 1)
    return Histogram(seg.x0, seg.x1, False, edges, time_histogram(seg, edges),
                     time_at_or_below(seg, edges))

def _table_name(value: float, info: SignalInfo) -> str:
    """
    Gets the name of the signal 'value' in the value table of 'info', an
    empty text if it is not there
    """
    if info.choices and float(value).is_integer():
        return info.choices.get(int(value), "")
    return ""

def _tsv_number(value: float) -> str:
    """
    Gets the text of a number for a spreadsheet: up to 15 significant digits
    keeping absolute times, "N/A" for NaN
    """
    return "N/A" if math.isnan(value) else f"{value:.15g}"

# pylint: disable-next=too-many-instance-attributes
class DistributionWindow(QWidget):
    """
    Window of a plot window with the distribution of the selected signal
    over time at a range of the X axis: the whole signal, the visible range
    or the range between the cursors. The values are weighed by time as in
    the statistics. A signal with a value table or a few distinct values is
    shown by states, a bar of each value, other signals by bins of values of
    equal width with the cumulative share of the time
    """

    # The window is closed
    closed = pyqtSignal()

    # pylint: disable-next=too-many-arguments
    def __init__(self,
                 signals: list[PanelSignal],
                 options: DistributionOptions | None = None,
                 *,
                 index: int | None = None,
                 view: tuple[float, float] | None = None,
                 cursors: tuple[float, float] = (math.nan, math.nan),
                 parent=None) -> None:
        """
        :param signals: Signals of the plot window
        :param options: Display options
        :param index: Index of the selected signal, None without signals
        :param view: Visible range of the X axis
        :param cursors: Positions of C1 and C2, NaN if a cursor is not placed
        :param parent: The plot window: the window belongs to it
        """
        super().__init__(parent, Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

        self._signals = signals
        self._options = options or DistributionOptions()
        names = short_names([signal.name for signal in signals])
        self._names = [names[signal.name] for signal in signals]
        self._index = index
        self._view = view
        self._cursors = cursors
        # Segments of the whole signals by their indices: their distributions
        # are computed once
        self._all: dict[int, Segment] = {}
        # Segment of the shown distribution
        self._segment: Segment | None = None
        self.histogram: Histogram | None = None

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(CURSOR_STATS_MS)
        self._timer.timeout.connect(self.__update)

        self.range_group = QButtonGroup(self)
        self.bins = QSpinBox()
        self.cumulative = QCheckBox("Cumulative")
        self.copy_button = QPushButton("Copy")
        plt.style.use(self._options.plotstyle)
        self.canvas = FigureCanvasQTAgg(Figure(layout="tight"))
        self.ax = self.canvas.figure.add_subplot()
        self.cumulative_ax = None
        self.readout = QLabel()

        layout = QVBoxLayout(self)
        layout.addLayout(self.__create_controls())
        layout.addWidget(self.canvas, 1)
        layout.addWidget(self.readout)
        self.readout.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.readout.setMinimumHeight(self.readout.fontMetrics().height())
        self.canvas.mpl_connect("motion_notify_event", self.__mouse_moved)
        self.canvas.mpl_connect("figure_leave_event", self.__mouse_left)

        self.resize(WINDOW_WIDTH, WINDOW_HEIGHT)
        self.__update_cursor_button()
        self.__update()

    @property
    def range(self) -> int:
        """
        Gets the shown range: STATS_ALL, STATS_VIEW or STATS_CURSORS
        """
        return self.range_group.checkedId()

    @property
    def range_name(self) -> str:
        """
        Gets the name of the shown range: "All", "View" or "C1–C2"
        """
        return STATS_COLUMNS[self.range]

    def set_signal(self, index: int) -> None:
        """
        Shows the distribution of the signal 'index'
        """
        if index != self._index:
            self._index = index
            self.__update()

    def set_view_range(self, left: float, right: float) -> None:
        """
        Sets the visible range [left, right] of the X axis, the distribution
        is updated if it is shown for it
        """
        if (left, right) == self._view:
            return
        self._view = (left, right)
        if self.range == STATS_VIEW:
            self.__update()

    @pyqtSlot(float, float, bool)
    def set_cursors(self,
                    pos1: float,
                    pos2: float,
                    dragging: bool = False) -> None:
        """
        Sets the positions of the cursors 'pos1' and 'pos2' (NaN if a cursor
        is not placed). The range between them can be chosen only if both of
        them are placed: without them it is replaced with the visible range.
        Its distribution is updated CURSOR_STATS_MS after the last move while
        a cursor is 'dragging', otherwise at once
        """
        self._cursors = (pos1, pos2)
        self.__update_cursor_button()
        if self.range != STATS_CURSORS:
            return
        if not self.__both_placed():
            self.range_group.button(STATS_VIEW).setChecked(True)
            self.__update()
        elif dragging:
            self._timer.start()
        else:
            self.__update()

    def bar_at(self, x: float) -> int | None:
        """
        Gets the index of the bar of the shown distribution at the position
        'x' of the X axis, None if there is no bar
        """
        hist = self.histogram
        if hist is None or hist.empty or not math.isfinite(x):
            return None
        if hist.states:
            idx = round(x)
            if 0 <= idx < hist.values.size and \
               abs(x - idx) <= STATE_WIDTH / 2:
                return idx
            return None
        edges = hist.values
        if not edges[0] <= x <= edges[-1]:
            return None
        # The last bin includes its right edge
        return min(int(np.searchsorted(edges, x, side="right")) - 1,
                   edges.size - 2)

    def bar_text(self, idx: int) -> str:
        """
        Gets the reading of the bar 'idx' of the shown distribution: the
        state or the bin, its share of the time and the time, for a bin also
        the share of the time with a value up to its upper edge
        """
        hist = self.histogram
        time = float(hist.times[idx])
        share = f"{hist.percent(time):.1f} % " \
                f"({format_time(time, self._options.time_unit)})"
        if hist.states:
            value = hist.values[idx]
            name = _table_name(value, self.__signal().info) or \
                   format_number(value)
            return f"{name}: {share}"
        lower, upper = hist.values[idx], hist.values[idx + 1]
        close = "]" if idx == hist.times.size - 1 else ")"
        below = hist.percent(float(hist.below[idx + 1]))
        return f"[{format_number(lower)}, {format_number(upper)}{close}: " \
               f"{share} · ≤ {format_number(upper)}: {below:.1f} %"

    def copy_text(self) -> str:
        """
        Gets the shown distribution as tab-separated values: the rows of the
        full name of the signal, its unit, the range, its start, end and
        length, then the rows of the states (value, name, time, %) or of the
        bins (lower, upper, time, %). Numbers are not rounded, times are in
        the units of the X axis (seconds if they are known)
        """
        signal = self.__signal()
        hist = self.histogram
        if signal is None or hist is None:
            return ""
        rows = [["Signal", signal.name], ["Unit", signal.info.unit or ""],
                ["Range", self.range_name],
                ["Start", _tsv_number(hist.x0)],
                ["End", _tsv_number(hist.x1)],
                ["Duration", _tsv_number(hist.duration)]]
        if not hist.empty:
            percents = hist.percent(hist.times)
            if hist.states:
                rows.append(["value", "name", "time", "%"])
                rows += [[_tsv_number(value),
                          _table_name(value, signal.info),
                          _tsv_number(time), _tsv_number(percent)]
                         for value, time, percent in zip(hist.values,
                                                         hist.times,
                                                         percents)]
            else:
                rows.append(["lower", "upper", "time", "%"])
                rows += [[_tsv_number(lower), _tsv_number(upper),
                          _tsv_number(time), _tsv_number(percent)]
                         for lower, upper, time, percent in zip(
                             hist.values[:-1], hist.values[1:], hist.times,
                             percents
                         )]
        return "".join("\t".join(row) + "\n" for row in rows)

    @pyqtSlot()
    def copy(self) -> None:
        """
        Copies copy_text() into the clipboard

        Slot for processing "clicked" signal from self.copy_button
        """
        QGuiApplication.clipboard().setText(self.copy_text())

    def __signal(self) -> PanelSignal | None:
        """
        Gets the selected signal
        """
        if self._index is None:
            return None
        return self._signals[self._index]

    def __both_placed(self) -> bool:
        """
        Checks that both cursors are placed
        """
        return not any(math.isnan(pos) for pos in self._cursors)

    def __create_controls(self) -> QHBoxLayout:
        """
        Creates the row of the controls: the range, the number of bins, the
        cumulative share and Copy
        """
        row = QHBoxLayout()
        for column, (title, tooltip) in enumerate(zip(STATS_COLUMNS,
                                                      STATS_TOOLTIPS)):
            button = QRadioButton(title)
            button.setToolTip(tooltip)
            self.range_group.addButton(button, column)
            row.addWidget(button)
        self.range_group.button(STATS_VIEW).setChecked(True)
        self.range_group.idClicked.connect(self.__range_clicked)
        row.addSpacing(12)

        row.addWidget(QLabel("Bins:"))
        self.bins.setRange(MIN_BINS, MAX_BINS)
        self.bins.setValue(DEFAULT_BINS)
        self.bins.setToolTip("Number of bins of values of equal width from "
                             "the minimum to the maximum")
        # Changed when the typed number is complete
        self.bins.setKeyboardTracking(False)
        self.bins.valueChanged.connect(self.__bins_changed)
        row.addWidget(self.bins)

        self.cumulative.setChecked(True)
        self.cumulative.setToolTip("Share of the time with a value up to "
                                   "the value on the X axis")
        self.cumulative.toggled.connect(self.__draw)
        row.addWidget(self.cumulative)
        row.addStretch(1)

        self.copy_button.setToolTip("Copy the distribution to the clipboard "
                                    "as tab-separated values")
        self.copy_button.clicked.connect(self.copy)
        row.addWidget(self.copy_button)
        return row

    def __update_cursor_button(self) -> None:
        """
        Enables the range between the cursors if both of them are placed
        """
        self.range_group.button(STATS_CURSORS).setEnabled(
            self.__both_placed()
        )

    def __range_segment(self) -> Segment | None:
        """
        Gets the segment of the selected signal at the shown range, None
        without a signal
        """
        signal = self.__signal()
        if signal is None:
            return None
        hold = self._options.hold
        if self.range == STATS_ALL:
            if self._index not in self._all:
                self._all[self._index] = segment(signal.t, signal.y,
                                                 -math.inf, math.inf, hold)
            return self._all[self._index]
        if self.range == STATS_VIEW:
            left, right = self._view or (math.nan, math.nan)
        else:
            left, right = min(self._cursors), max(self._cursors)
        return segment(signal.t, signal.y, left, right, hold)

    @pyqtSlot(int)
    def __range_clicked(self, _column: int) -> None:
        """
        Shows the distribution at the chosen range

        Slot for processing "idClicked" signal from self.range_group
        """
        self.__update()

    @pyqtSlot(int)
    def __bins_changed(self, _bins: int) -> None:
        """
        Shows the distribution of the same range by the new number of bins

        Slot for processing "valueChanged" signal from self.bins
        """
        self.__update(reuse=True)

    @pyqtSlot()
    def __update(self, reuse: bool = False) -> None:
        """
        Computes and shows the distribution of the selected signal at the
        shown range. The segment of the range is computed again unless it is
        'reuse'd

        Slot for processing "timeout" signal from self._timer
        """
        self._timer.stop()
        if not reuse or self._segment is None:
            self._segment = self.__range_segment()
        signal = self.__signal()
        self.histogram = None if signal is None else \
                         histogram(self._segment, signal.info,
                                   self.bins.value())
        hist = self.histogram
        # Without values the controls are kept, e.g. while the view is moved
        # over a gap
        if hist is not None and not hist.empty:
            self.bins.setEnabled(not hist.states)
            self.cumulative.setEnabled(not hist.states)
        name = "" if self._index is None else f" {self._names[self._index]}"
        self.setWindowTitle(f"Distribution:{name} — {self.range_name}")
        self.__draw()

    @pyqtSlot()
    def __draw(self) -> None:
        """
        Draws the shown distribution

        Slot for processing "toggled" signal from self.cumulative
        """
        figure = self.canvas.figure
        figure.clear()
        self.ax = figure.add_subplot()
        self.cumulative_ax = None
        ax = self.ax
        ax.grid(True)
        ax.set_axisbelow(True)
        ax.set_ylabel("% of time")
        signal = self.__signal()
        if signal is not None and signal.info.unit:
            ax.set_xlabel(signal.info.unit)
        hist = self.histogram
        if hist is None or hist.empty:
            ax.set_title(f"{self.range_name}: no samples")
        else:
            unit = self._options.time_unit
            ax.set_title(f"{self.range_name}, "
                         f"T = {format_time(hist.duration, unit)}")
            if hist.states:
                self.__draw_states(signal)
            else:
                self.__draw_bins(signal)
        self.readout.setText("")
        self.canvas.draw_idle()

    def __draw_states(self, signal: PanelSignal) -> None:
        """
        Draws the bars of the states of the shown distribution of 'signal'
        labeled with the values and their names
        """
        hist = self.histogram
        positions = np.arange(hist.values.size)
        self.ax.bar(positions, hist.percent(hist.times), width=STATE_WIDTH,
                    color=signal.line.get_color())
        labels = [format_value(value, signal.info) for value in hist.values]
        if hist.values.size > ROTATED_STATES:
            self.ax.set_xticks(positions, labels, rotation=45, ha="right")
        else:
            self.ax.set_xticks(positions, labels)

    def __draw_bins(self, signal: PanelSignal) -> None:
        """
        Draws the bars of the bins of the shown distribution of 'signal' and
        the cumulative share of the time on the right axis if it is checked
        """
        hist = self.histogram
        edges = hist.values
        self.ax.bar(edges[:-1], hist.percent(hist.times),
                    width=np.diff(edges), align="edge",
                    color=signal.line.get_color())
        self.ax.set_xlim(edges[0], edges[-1])
        if self.cumulative.isChecked():
            self.cumulative_ax = self.ax.twinx()
            self.cumulative_ax.plot(edges, hist.percent(hist.below),
                                    color=plt.rcParams["text.color"])
            self.cumulative_ax.set_ylim(0, 100)
            self.cumulative_ax.set_ylabel("% of time ≤ value")

    def __mouse_moved(self, event) -> None:
        """
        Shows the reading of the bar under the mouse, nothing if there is no
        bar

        Callback of "motion_notify_event" event of self.canvas
        """
        idx = None
        if self.ax.bbox.contains(event.x, event.y):
            x = self.ax.transData.inverted().transform((event.x, event.y))[0]
            idx = self.bar_at(x)
        self.readout.setText("" if idx is None else self.bar_text(idx))

    def __mouse_left(self, _event) -> None:
        """
        Clears the reading

        Callback of "figure_leave_event" event of self.canvas
        """
        self.readout.setText("")

    def closeEvent(self, event) -> None: # pylint: disable=invalid-name
        """
        Overrided closeEvent() from QWidget: emits closed()
        """
        self._timer.stop()
        self.closed.emit()
        super().closeEvent(event)
