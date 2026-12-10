""" Signal panel of the plot window: the list of signals, the cursor readings
and the statistics of the selected signal """

from dataclasses import dataclass
import math

import numpy as np
from matplotlib.axes import Axes
from matplotlib.lines import Line2D
from PyQt6.QtCore import QEvent, QSize, Qt, QTimer, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QAction, QFont, QFontDatabase, QGuiApplication, QIcon
from PyQt6.QtWidgets import QAbstractItemView, QFrame, QGridLayout, \
                            QHeaderView, QLabel, QSizePolicy, QSplitter, \
                            QTableWidget, QTableWidgetItem, QTreeWidget, \
                            QTreeWidgetItem, QVBoxLayout, QWidget

from signal_text import signal_tooltip

from .panel_widgets import SAMPLE_SIZE, SECONDARY, CursorRow, SectionHeader, \
                           SignalTree, line_pixmap, secondary_label, set_bold
from .signal_info import SignalInfo, format_frequency, format_number, \
                         format_signed, format_signed_x, format_value, \
                         format_x, short_names
from .signal_stats import DEFAULT_METRICS, METRIC_GROUPS, METRICS, Metric, \
                          MetricKind, known_metrics, range_stats, value_at
from .toolbar.cursor import C1, C2, second_cursor_style

# Default width of the panel
PANEL_WIDTH = 360

# Text shown instead of a value which does not exist (e.g. without a cursor)
NO_VALUE = "—"

# Rows of the cursor readings: keys and names
CURSOR_ROWS = (("c1", "C1"), ("c2", "C2"), ("delta", "Δ"), ("rate", "Rate"))

# Columns of the statistics: the whole signal, the visible range of the X
# axis, the range between the cursors
STATS_COLUMNS = ("All", "View", "C1–C2")
STATS_ALL, STATS_VIEW, STATS_CURSORS = range(len(STATS_COLUMNS))
STATS_TOOLTIPS = ("The whole signal", "The visible range of the X axis",
                  "The range between the cursors")

# The statistics between the cursors are updated this long after the last
# move of a dragged cursor and at once when it is released
CURSOR_STATS_MS = 100

@dataclass(eq=False)
class PanelSignal:
    """
    A signal of the plot window

    :param name: Full name of the signal
    :param t: Sample times (or frequencies of a spectrum) in ascending order
    :param y: Sample values
    :param line: Line drawing the signal
    :param info: Metadata of the signal
    :param plot: Index of the axes of the signal
    """
    name: str
    t: np.ndarray
    y: np.ndarray
    line: Line2D
    info: SignalInfo
    plot: int

    @property
    def ax(self) -> Axes:
        """
        Gets the axes of the signal
        """
        return self.line.axes

@dataclass
class PanelOptions:
    """
    Display options of the signal panel

    :param hold: Values between samples are held ("steps" drawstyle),
        otherwise linearly interpolated. Spectra are always interpolated
    :param time_unit: Unit of the time of the signals ("s" or None if it is
        unknown). The X axis of spectra is in Hz if the time is in seconds
    :param spectrum: Signals are spectra: the X axis is a frequency
    :param metrics: Ids of the shown metrics of the statistics
    :param cursor_color: Matplotlib color of the cursor lines
    :param cursor_style: Matplotlib linestyle of the C1 line, the C2 line
        has second_cursor_style() of it
    :param cursor_width: Width of the cursor lines
    """
    hold: bool = False
    time_unit: str | None = None
    spectrum: bool = False
    metrics: tuple[str, ...] | list[str] = DEFAULT_METRICS
    cursor_color: str = "red"
    cursor_style: str = "dashed"
    cursor_width: float = 0.5

def _x_unit(options: PanelOptions) -> str | None:
    """
    Gets the unit of the X axis of the panel with 'options': the time unit
    for signals over time, "Hz" for spectra of signals over seconds, None if
    it is unknown
    """
    if not options.spectrum:
        return options.time_unit
    return "Hz" if options.time_unit == "s" else None

def _with_unit(text: str, value: float, unit: str | None) -> str:
    """
    Adds the 'unit' to the 'text' of a 'value' which is not NaN
    """
    if unit and not math.isnan(value):
        return f"{text} {unit}"
    return text

def _value_text(value: float, info: SignalInfo) -> str:
    """
    Gets the text of the signal 'value' with the unit of the signal
    """
    return _with_unit(format_value(value, info), value, info.unit)

def metric_text(metric: Metric,
                value: float,
                info: SignalInfo,
                x_unit: str | None) -> str:
    """
    Gets the text of the 'value' of 'metric' of a signal with metadata 'info'
    by the kind of the metric. 'x_unit' is the unit of the X axis ("s", "Hz"
    or None if it is unknown)
    """
    kind = metric.kind
    if kind == MetricKind.VALUE:
        return format_value(value, info)
    if math.isnan(value):
        return format_number(value)
    if kind == MetricKind.X:
        return format_x(value, x_unit)
    if kind == MetricKind.COUNT:
        return str(int(value))
    unit = None
    if kind == MetricKind.PERCENT:
        unit = "%"
    elif kind == MetricKind.INTEGRAL and x_unit == "s" and info.unit:
        unit = f"{info.unit}·s"
    return _with_unit(format_number(value), value, unit)

# pylint: disable-next=too-many-instance-attributes,too-many-public-methods
class SignalPanel(QWidget):
    """
    Panel of the plot window with three sections: the list of signals with
    their values at the active cursor, the cursor readings and the statistics
    of the selected signal. Only the selected signal is used for the
    statistics and the readings
    """

    # Index of the selected signal
    selection_changed = pyqtSignal(int)
    # Ids of the shown metrics, changed by the user
    metrics_changed = pyqtSignal(list)

    def __init__(self,
                 signals: list[PanelSignal],
                 options: PanelOptions | None = None,
                 parent=None) -> None:
        """
        :param signals: Signals of the plot window in the order of the axes
        :param options: Display options
        """
        super().__init__(parent)

        self._signals = signals
        self._options = options or PanelOptions()
        self._x_unit = _x_unit(self._options)
        # Spectra are drawn with lines
        self._hold = self._options.hold and not self._options.spectrum
        self._metrics = known_metrics(self._options.metrics)
        self._selected: int | None = None
        # Positions of C1 and C2 (NaN if a cursor is not placed) and the
        # active cursor
        self._cursors = (math.nan, math.nan)
        self._active = C1
        self._view: tuple[float, float] | None = None
        # Statistics of the whole signals by their indices
        self._all_stats: dict[int, dict[str, float]] = {}
        # Values of the list are shown at a cursor (True) or not (False)
        self._values_at_cursor: bool | None = None

        names = short_names([signal.name for signal in signals])
        self._short_names = [names[signal.name] for signal in signals]
        self._tooltips = [signal_tooltip(signal.name, signal.info) or
                          signal.name for signal in signals]
        ratio = self.devicePixelRatioF() or 1.0
        self._samples = [line_pixmap(signal.line.get_color(),
                                     signal.line.get_linestyle(),
                                     signal.line.get_linewidth(), ratio)
                         for signal in signals]

        self._fixed_font = self.__create_fixed_font()
        self._cursor_stats_timer = self.__create_cursor_stats_timer()

        self._groups: list[QTreeWidgetItem] = []
        self._items: list[QTreeWidgetItem] = []
        self.tree = self.__create_tree()
        self.signals_header = SectionHeader("Signals")
        self.cursor_header = SectionHeader("Cursor")
        self.cursor_rows: dict[str, CursorRow] = {}
        self.stats_header = SectionHeader("Statistics")
        self.copy_action = QAction("Copy", self)
        self.copy_action.triggered.connect(self.copy)
        self.metric_actions: dict[str, QAction] = {}
        self.stats_table = self.__create_stats_table()

        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self.__create_signals_section())
        self.splitter.addWidget(self.__create_cursor_section(ratio))
        self.splitter.addWidget(self.__create_stats_section())
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)
        self.splitter.setStretchFactor(2, 0)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.splitter)

        self.__apply_palette()
        self.__apply_metric_rows()
        self.tree.itemSelectionChanged.connect(self.__selection_changed)
        if signals:
            self.select(0)
        else:
            self.__update_selected()

    @property
    def selected(self) -> int | None:
        """
        Gets the index of the selected signal, None if there are no signals
        """
        return self._selected

    @property
    def metrics(self) -> list[str]:
        """
        Gets the ids of the shown metrics, including the ones which are not
        shown for spectra
        """
        return list(self._metrics)

    def short_name(self, index: int) -> str:
        """
        Gets the short name of the signal 'index'
        """
        return self._short_names[index]

    def item(self, index: int) -> QTreeWidgetItem:
        """
        Gets the item of the signal 'index' in the list
        """
        return self._items[index]

    def select(self, index: int) -> None:
        """
        Selects the signal 'index'
        """
        item = self._items[index]
        self.tree.setCurrentItem(item)
        self.tree.scrollToItem(item)

    @property
    def cursors(self) -> tuple[float, float]:
        """
        Gets the positions of C1 and C2, NaN for a cursor which is not placed
        """
        return self._cursors

    @property
    def active_cursor(self) -> int:
        """
        Gets the active cursor: 1 or 2
        """
        return self._active

    @pyqtSlot(float, float, int, bool)
    def set_cursors(self,
                    pos1: float,
                    pos2: float,
                    active: int = C1,
                    dragging: bool = False) -> None:
        """
        Shows the readings of the cursors at the positions 'pos1' and 'pos2'
        (NaN if a cursor is not placed) and the values of the signals at the
        'active' cursor (1 or 2). The statistics between the cursors are
        delayed while a cursor is 'dragging'
        """
        self._cursors = (pos1, pos2)
        self._active = active
        self.__update_values()
        self.__update_signals_note()
        self.__update_cursor_rows()
        self.__update_cursor_stats(dragging)

    def copy_text(self) -> str:
        """
        Gets the shown readings and statistics of the selected signal as
        tab-separated values: the full name of the signal with its unit, the
        shown rows of the cursor readings, the header of the shown columns of
        the statistics and the rows of the shown metrics
        """
        rows = []
        signal = self.__signal()
        if signal is not None:
            rows.append([signal.name] + ([signal.info.unit]
                                         if signal.info.unit else []))
        for cursor_row in self.cursor_rows.values():
            if not cursor_row.name.isHidden():
                rows.append([cursor_row.name.text(), cursor_row.x.text(),
                             cursor_row.y.text()])
        table = self.stats_table
        columns = [column for column in range(table.columnCount())
                   if not table.isColumnHidden(column)]
        rows.append([""] + [table.horizontalHeaderItem(column).text()
                            for column in columns])
        for row in range(table.rowCount()):
            if not table.isRowHidden(row):
                rows.append([table.verticalHeaderItem(row).text()] +
                            [table.item(row, column).text()
                             for column in columns])
        return "".join("\t".join(row) + "\n" for row in rows)

    @pyqtSlot()
    def copy(self) -> None:
        """
        Copies copy_text() into the clipboard

        Slot for processing "triggered" signal from self.copy_action
        """
        QGuiApplication.clipboard().setText(self.copy_text())

    def set_view_range(self, left: float, right: float) -> None:
        """
        Shows the statistics of the selected signal at the visible range
        [left, right] of the X axis
        """
        self._view = (left, right)
        self.__show_stats(STATS_VIEW, self.__view_stats())

    def __signal(self) -> PanelSignal | None:
        """
        Gets the selected signal
        """
        if self._selected is None:
            return None
        return self._signals[self._selected]

    def __both_placed(self) -> bool:
        """
        Checks that both cursors are placed
        """
        return not any(math.isnan(pos) for pos in self._cursors)

    def __values_pos(self) -> float:
        """
        Gets the position of the values of the list: the active cursor, the
        other one if the active one is not placed, NaN without cursors
        """
        pos1, pos2 = self._cursors
        if self._active == C2:
            return pos1 if math.isnan(pos2) else pos2
        return pos2 if math.isnan(pos1) else pos1

    def __value(self, signal: PanelSignal | None, pos: float) -> float:
        """
        Gets the value of 'signal' at 'pos', NaN without a signal
        """
        if signal is None:
            return math.nan
        return value_at(signal.t, signal.y, pos, self._hold)

    def __create_fixed_font(self) -> QFont:
        """
        Creates the fixed font of the numbers of the size of the panel font
        """
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        if self.font().pointSizeF() > 0:
            font.setPointSizeF(self.font().pointSizeF())
        return font

    def __create_cursor_stats_timer(self) -> QTimer:
        """
        Creates the timer delaying the statistics between the cursors while
        a cursor is dragged
        """
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(CURSOR_STATS_MS)
        timer.timeout.connect(self.__show_cursor_stats)
        return timer

    def __number_label(self) -> QLabel:
        """
        Gets a label of a number of the cursor readings
        """
        label = QLabel(NO_VALUE)
        label.setFont(self._fixed_font)
        label.setAlignment(Qt.AlignmentFlag.AlignRight |
                           Qt.AlignmentFlag.AlignVCenter)
        label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        # The label is as wide as its text if there is room, but it never
        # widens the panel: the canvas would be resized and redrawn while the
        # cursor is moved
        label.setMinimumWidth(1)
        return label

    def __create_tree(self) -> QTreeWidget:
        """
        Creates the list of signals grouped by axes if there are several ones
        """
        tree = SignalTree()
        tree.setColumnCount(2)
        tree.setHeaderHidden(True)
        tree.setFrameShape(QFrame.Shape.NoFrame)
        tree.setRootIsDecorated(False)
        tree.setItemsExpandable(False)
        tree.setExpandsOnDoubleClick(False)
        tree.setUniformRowHeights(True)
        tree.setAllColumnsShowFocus(True)
        tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        tree.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        tree.setIconSize(SAMPLE_SIZE)
        header = tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        # The values are fitted once after all of them are changed:
        # ResizeToContents would fit them after the change of each value
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)

        grouped = len({signal.plot for signal in self._signals}) > 1
        tree.setIndentation(12 if grouped else 0)
        groups = {}
        for index, signal in enumerate(self._signals):
            parent = tree.invisibleRootItem()
            if grouped:
                parent = groups.get(signal.plot)
                if parent is None:
                    parent = QTreeWidgetItem(tree, [f"Plot {signal.plot + 1}"])
                    parent.setFlags(Qt.ItemFlag.ItemIsEnabled)
                    parent.setFirstColumnSpanned(True)
                    groups[signal.plot] = parent
                    self._groups.append(parent)
            item = QTreeWidgetItem(parent, [self._short_names[index], ""])
            item.setIcon(0, QIcon(self._samples[index]))
            item.setData(0, Qt.ItemDataRole.UserRole, index)
            item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight |
                                     Qt.AlignmentFlag.AlignVCenter)
            item.setToolTip(0, self._tooltips[index])
            item.setToolTip(1, self._tooltips[index])
            self._items.append(item)
        tree.expandAll()
        return tree

    def __create_stats_table(self) -> QTableWidget:
        """
        Creates the table of the statistics: metrics by rows, ranges by
        columns, with the context menu of the metrics
        """
        spectrum = self._options.spectrum
        table = QTableWidget(len(METRICS), len(STATS_COLUMNS))
        table.setHorizontalHeaderLabels(list(STATS_COLUMNS))
        table.setVerticalHeaderLabels([metric.label(spectrum)
                                       for metric in METRICS])
        for column, tooltip in enumerate(STATS_TOOLTIPS):
            table.horizontalHeaderItem(column).setToolTip(tooltip)
        for row, metric in enumerate(METRICS):
            table.verticalHeaderItem(row).setToolTip(metric.description)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        table.setShowGrid(False)
        table.setAlternatingRowColors(True)
        table.setWordWrap(False)
        table.setFrameShape(QFrame.Shape.NoFrame)
        table.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.setSizePolicy(QSizePolicy.Policy.Preferred,
                            QSizePolicy.Policy.Fixed)
        table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        table.horizontalHeader().setHighlightSections(False)
        table.verticalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Fixed
        )
        table.verticalHeader().setHighlightSections(False)
        table.setColumnHidden(STATS_CURSORS, True)

        for row in range(len(METRICS)):
            for column in range(len(STATS_COLUMNS)):
                item = QTableWidgetItem(NO_VALUE)
                item.setFont(self._fixed_font)
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight |
                                      Qt.AlignmentFlag.AlignVCenter)
                item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                table.setItem(row, column, item)

        menu = self.__create_stats_menu()
        for widget in (table, table.horizontalHeader(),
                       table.verticalHeader()):
            widget.setContextMenuPolicy(
                Qt.ContextMenuPolicy.ActionsContextMenu
            )
            widget.addActions(menu)
        return table

    def __create_stats_menu(self) -> list[QAction]:
        """
        Creates the actions of the context menu of the statistics: Copy and
        the checkable metrics by groups, separated
        """
        spectrum = self._options.spectrum
        menu = [self.copy_action]
        for group in METRIC_GROUPS:
            actions = []
            for metric in METRICS:
                if metric.group == group and (metric.spectrum or not spectrum):
                    action = QAction(metric.label(spectrum), self)
                    action.setCheckable(True)
                    action.setChecked(metric.key in self._metrics)
                    action.triggered.connect(
                        lambda checked, key=metric.key:
                            self.__toggle_metric(key, checked)
                    )
                    self.metric_actions[metric.key] = action
                    actions.append(action)
            if actions:
                separator = QAction(self)
                separator.setSeparator(True)
                menu += [separator] + actions
        return menu

    def __create_signals_section(self) -> QWidget:
        """
        Creates the section with the list of signals
        """
        section = QWidget()
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self.signals_header)
        layout.addWidget(self.tree)
        return section

    def __create_cursor_section(self, ratio: float) -> QWidget:
        """
        Creates the section with the cursor readings of the selected signal.
        The device pixel 'ratio' is used for the cursor line sample
        """
        grid = QGridLayout()
        grid.setContentsMargins(6, 0, 6, 0)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(2)
        # X has a stable position: Y gets the extra space
        grid.setColumnStretch(2, 0)
        grid.setColumnStretch(3, 1)
        for column, title in ((2, "f" if self._options.spectrum else "t"),
                              (3, "y")):
            label = secondary_label(title)
            label.setAlignment(Qt.AlignmentFlag.AlignRight |
                               Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(label, 0, column)

        for row, (key, name) in enumerate(CURSOR_ROWS, start=1):
            cursor_row = CursorRow(QLabel(), QLabel(name),
                                   self.__number_label(),
                                   self.__number_label())
            for column, widget in enumerate(cursor_row.widgets()):
                grid.addWidget(widget, row, column)
            self.cursor_rows[key] = cursor_row
        for key, style in (("c1", self._options.cursor_style),
                           ("c2", second_cursor_style(
                               self._options.cursor_style
                           ))):
            self.cursor_rows[key].sample.setPixmap(line_pixmap(
                self._options.cursor_color, style,
                self._options.cursor_width, ratio
            ))
        self.cursor_rows["delta"].name.setToolTip(
            "Δf = f2 − f1" if self._options.spectrum else
            "Δt = t2 − t1 and Δy = y2 − y1"
        )
        self.cursor_rows["rate"].name.setToolTip("1/|Δt| and Δy/Δt")
        # Shown when the second cursor is placed
        for key in ("c2", "delta", "rate"):
            self.cursor_rows[key].set_visible(False)

        section = QWidget()
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 6, 0, 6)
        layout.setSpacing(4)
        layout.addWidget(self.cursor_header)
        layout.addLayout(grid)
        section.setSizePolicy(QSizePolicy.Policy.Preferred,
                              QSizePolicy.Policy.Fixed)
        return section

    def __create_stats_section(self) -> QWidget:
        """
        Creates the section with the statistics of the selected signal
        """
        section = QWidget()
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self.stats_header)
        layout.addWidget(self.stats_table)
        section.setSizePolicy(QSizePolicy.Policy.Preferred,
                              QSizePolicy.Policy.Fixed)
        return section

    def __shown_metrics(self) -> list[Metric]:
        """
        Gets the metrics shown in the statistics
        """
        return [metric for metric in METRICS if metric.key in self._metrics
                and (metric.spectrum or not self._options.spectrum)]

    def __apply_metric_rows(self) -> None:
        """
        Shows the rows of the shown metrics only and fits the height of the
        statistics to them
        """
        shown = self.__shown_metrics()
        for row, metric in enumerate(METRICS):
            self.stats_table.setRowHidden(row, metric not in shown)
        self.__fit_stats_table()

    def __fit_stats_table(self) -> None:
        """
        Fits the height of the statistics to its shown rows
        """
        table = self.stats_table
        table.resizeRowsToContents()
        height = table.horizontalHeader().sizeHint().height() + \
                 2 * table.frameWidth()
        for row in range(table.rowCount()):
            if not table.isRowHidden(row):
                height += table.rowHeight(row)
        table.setFixedHeight(height)

    def __apply_palette(self) -> None:
        """
        Applies the secondary color of the palette to the items of the list
        """
        brush = self.palette().brush(SECONDARY)
        for group in self._groups:
            group.setForeground(0, brush)
        self._values_at_cursor = None
        self.__update_values()

    @pyqtSlot()
    def __selection_changed(self) -> None:
        """
        Updates the panel for the signal selected in the list

        Slot for processing "itemSelectionChanged" signal from self.tree
        """
        items = self.tree.selectedItems()
        if not items:
            return
        index = items[0].data(0, Qt.ItemDataRole.UserRole)
        if index is None or index == self._selected:
            return
        self._selected = index
        self.__update_selected()
        self.selection_changed.emit(index)

    def __toggle_metric(self, key: str, checked: bool) -> None:
        """
        Shows ('checked') or hides the metric 'key' in the statistics
        """
        metrics = set(self._metrics)
        if checked:
            metrics.add(key)
        else:
            metrics.discard(key)
        self._metrics = known_metrics(metrics)
        self.__apply_metric_rows()
        self.__show_all_stats()
        self.metrics_changed.emit(self.metrics)

    def __update_selected(self) -> None:
        """
        Shows the selected signal in the headers, the cursor readings and the
        statistics
        """
        index = self._selected
        if index is None:
            self.cursor_header.set_signal(None, "")
            self.stats_header.set_signal(None, "")
        else:
            sample = self._samples[index]
            name = self._short_names[index]
            tooltip = self._tooltips[index]
            unit = self._signals[index].info.unit
            self.cursor_header.set_signal(sample, name, tooltip)
            self.stats_header.set_signal(sample, name, tooltip,
                                         f"[{unit}]" if unit else "")
        self.__update_cursor_rows()
        self.__show_all_stats()

    def __show_all_stats(self) -> None:
        """
        Shows the statistics of the selected signal in all columns
        """
        self.__show_stats(STATS_ALL, self.__all_stats())
        self.__show_stats(STATS_VIEW, self.__view_stats())
        self._cursor_stats_timer.stop()
        self.__show_cursor_stats()

    def __update_signals_note(self) -> None:
        """
        Shows at which cursor the values of the list are if both cursors are
        placed
        """
        note = f"at C{self._active}" if self.__both_placed() else ""
        if note != self.signals_header.note.text():
            self.signals_header.set_note(note)

    def __update_values(self) -> None:
        """
        Shows the values of the signals at the active cursor in the list, only
        their units of the secondary color if there is no cursor
        """
        pos = self.__values_pos()
        at_cursor = not math.isnan(pos)
        if at_cursor != self._values_at_cursor:
            brush = None if at_cursor else self.palette().brush(SECONDARY)
            for item in self._items:
                item.setData(1, Qt.ItemDataRole.ForegroundRole, brush)
            self._values_at_cursor = at_cursor

        changed = False
        for signal, item in zip(self._signals, self._items):
            if at_cursor:
                text = _value_text(self.__value(signal, pos), signal.info)
            else:
                text = signal.info.unit or ""
            if item.text(1) != text:
                item.setText(1, text)
                changed = True
        if changed:
            self.__fit_values()

    def __fit_values(self) -> None:
        """
        Fits the width of the column of values to the shown values
        """
        width = self.tree.sizeHintForColumn(1)
        if width != self.tree.header().sectionSize(1):
            self.tree.header().resizeSection(1, width)

    def __update_cursor_rows(self) -> None:
        """
        Shows the readings of the cursors: the positions of the cursors with
        the values of the selected signal at them, the differences and the
        rates of the selected signal between the cursors if both are placed.
        The name of the active cursor is bold
        """
        signal = self.__signal()
        both = self.__both_placed()
        rows = self.cursor_rows
        rows["c2"].set_visible(not math.isnan(self._cursors[1]))
        rows["delta"].set_visible(both)
        rows["rate"].set_visible(both and not self._options.spectrum)

        values = []
        for (key, cursor), pos in zip((("c1", C1), ("c2", C2)),
                                      self._cursors):
            row = rows[key]
            set_bold(row.name, cursor == self._active and
                                not math.isnan(pos))
            value = math.nan if math.isnan(pos) else \
                    self.__value(signal, pos)
            values.append(value)
            if math.isnan(pos):
                row.x.setText(NO_VALUE)
                row.y.setText(NO_VALUE)
                continue
            row.x.setText(format_x(pos, self._x_unit))
            row.y.setText(NO_VALUE if signal is None else
                          _value_text(value, signal.info))
        if both:
            self.__update_delta_rows(signal, self._cursors[1] -
                                     self._cursors[0], values[1] - values[0])

    def __update_delta_rows(self,
                            signal: PanelSignal | None,
                            dt: float,
                            dy: float) -> None:
        """
        Shows the differences 'dt' = t2 - t1 and 'dy' = y2 - y1 of the
        positions of the cursors and of the values of 'signal' at them, the
        frequency 1/|dt| and the rate dy/dt
        """
        delta, rate = self.cursor_rows["delta"], self.cursor_rows["rate"]
        delta.x.setText(format_signed_x(dt, self._x_unit))
        delta.y.setText(NO_VALUE if signal is None else
                        _with_unit(format_signed(dy), dy, signal.info.unit))
        if self._options.spectrum:
            return
        if dt == 0:
            rate.x.setText(NO_VALUE)
            rate.y.setText(NO_VALUE)
            return
        frequency = 1.0 / abs(dt)
        rate.x.setText(format_frequency(frequency) if self._x_unit == "s"
                       else format_number(frequency))
        # The rate of a value table makes no sense
        if signal is None or signal.info.choices:
            rate.y.setText(NO_VALUE)
            return
        slope = dy / dt
        unit = None
        if self._x_unit == "s":
            unit = f"{signal.info.unit}/s" if signal.info.unit else "/s"
        rate.y.setText(_with_unit(format_number(slope), slope, unit))

    def __update_cursor_stats(self, dragging: bool) -> None:
        """
        Shows the column of the statistics between the cursors if both of
        them are placed. While a cursor is 'dragging' the statistics are
        updated CURSOR_STATS_MS after its last move, otherwise at once
        """
        table = self.stats_table
        shown = not table.isColumnHidden(STATS_CURSORS)
        both = self.__both_placed()
        if both != shown:
            table.setColumnHidden(STATS_CURSORS, not both)
        if not both:
            self._cursor_stats_timer.stop()
        elif dragging and shown:
            self._cursor_stats_timer.start()
        else:
            self._cursor_stats_timer.stop()
            self.__show_cursor_stats()

    @pyqtSlot()
    def __show_cursor_stats(self) -> None:
        """
        Shows the statistics of the selected signal between the cursors

        Slot for processing "timeout" signal from self._cursor_stats_timer
        """
        if not self.stats_table.isColumnHidden(STATS_CURSORS):
            self.__show_stats(STATS_CURSORS, self.__cursor_stats())

    def __all_stats(self) -> dict[str, float] | None:
        """
        Gets the shown metrics of the whole selected signal. They are computed
        once for each signal
        """
        if self._selected is None:
            return None
        cache = self._all_stats.setdefault(self._selected, {})
        missing = [metric.key for metric in self.__shown_metrics()
                   if metric.key not in cache]
        if missing:
            signal = self._signals[self._selected]
            cache.update(range_stats(signal.t, signal.y, -math.inf, math.inf,
                                     missing, self._hold))
        return cache

    def __view_stats(self) -> dict[str, float] | None:
        """
        Gets the shown metrics of the selected signal at the visible range
        """
        signal = self.__signal()
        if signal is None or self._view is None:
            return None
        return range_stats(signal.t, signal.y, *self._view,
                           [metric.key for metric in self.__shown_metrics()],
                           self._hold)

    def __cursor_stats(self) -> dict[str, float] | None:
        """
        Gets the shown metrics of the selected signal between the cursors
        """
        signal = self.__signal()
        if signal is None or not self.__both_placed():
            return None
        return range_stats(signal.t, signal.y, min(self._cursors),
                           max(self._cursors),
                           [metric.key for metric in self.__shown_metrics()],
                           self._hold)

    def __show_stats(self, column: int, stats: dict[str, float] | None) -> None:
        """
        Shows the metrics 'stats' of the selected signal in the 'column' of
        the statistics ("—" for None)
        """
        signal = self.__signal()
        for row, metric in enumerate(METRICS):
            if stats is None or signal is None or metric.key not in stats:
                text = NO_VALUE
            else:
                text = metric_text(metric, stats[metric.key], signal.info,
                                   self._x_unit)
            item = self.stats_table.item(row, column)
            if item.text() != text:
                item.setText(text)

    def sizeHint(self) -> QSize: # pylint: disable=invalid-name
        """
        Overrided sizeHint() from QWidget: PANEL_WIDTH wide
        """
        return QSize(PANEL_WIDTH, super().sizeHint().height())

    def showEvent(self, event) -> None: # pylint: disable=invalid-name
        """
        Overrided showEvent() from QWidget: fits the statistics to the fonts
        of the shown widgets
        """
        super().showEvent(event)
        self.__fit_stats_table()

    def changeEvent(self, event) -> None: # pylint: disable=invalid-name
        """
        Overrided changeEvent() from QWidget: applies the changed palette
        """
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self.__apply_palette()
        elif event.type() == QEvent.Type.FontChange:
            self.__fit_stats_table()
