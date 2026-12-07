""" Signal panel of the plot window: the list of signals, the cursor readings
and the statistics of the selected signal """

from dataclasses import dataclass
import math

import numpy as np
from matplotlib.axes import Axes
from matplotlib.colors import to_rgba
from matplotlib.lines import Line2D
from PyQt6.QtCore import QEvent, QItemSelectionModel, QModelIndex, QPointF, \
                         QSize, Qt, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QAction, QColor, QFontDatabase, QIcon, QImage, \
                        QPainter, QPalette, QPen, QPixmap
from PyQt6.QtWidgets import QAbstractItemView, QFrame, QGridLayout, \
                            QHBoxLayout, QHeaderView, QLabel, QSizePolicy, \
                            QSplitter, QTableWidget, QTableWidgetItem, \
                            QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from signal_text import signal_tooltip

from .signal_info import SignalInfo, format_number, format_time, \
                         format_value, short_names
from .signal_stats import DEFAULT_METRICS, METRICS, Metric, known_metrics, \
                          range_stats, value_at

# Default width of the panel
PANEL_WIDTH = 300

# Size of the samples of plot lines
SAMPLE_SIZE = QSize(20, 10)

# Text shown instead of a value which does not exist (e.g. without a cursor)
NO_VALUE = "—"

# Rows of the cursor readings: keys and names
CURSOR_ROWS = (("c1", "C1"), ("c2", "C2"), ("delta", "Δ"), ("rate", "Rate"))

# Columns of the statistics: the whole signal, the visible range of the X
# axis, the range between the cursors
STATS_COLUMNS = ("All", "View", "C1–C2")
STATS_ALL, STATS_VIEW, STATS_CURSORS = range(len(STATS_COLUMNS))

# Palette role of the secondary texts
SECONDARY = QPalette.ColorRole.PlaceholderText

_PEN_STYLES = {
    "-": Qt.PenStyle.SolidLine,
    "solid": Qt.PenStyle.SolidLine,
    "--": Qt.PenStyle.DashLine,
    "dashed": Qt.PenStyle.DashLine,
    "-.": Qt.PenStyle.DashDotLine,
    "dashdot": Qt.PenStyle.DashDotLine,
    ":": Qt.PenStyle.DotLine,
    "dotted": Qt.PenStyle.DotLine,
}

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
        otherwise linearly interpolated
    :param time_unit: Unit of the X axis ("s" or None if it is unknown)
    :param spectrum: Signals are spectra: the X axis is a frequency
    :param metrics: Ids of the shown metrics of the statistics
    :param cursor_color: Matplotlib color of the cursor line
    :param cursor_style: Matplotlib linestyle of the cursor line
    :param cursor_width: Width of the cursor line
    """
    hold: bool = False
    time_unit: str | None = None
    spectrum: bool = False
    metrics: tuple[str, ...] | list[str] = DEFAULT_METRICS
    cursor_color: str = "red"
    cursor_style: str = "dashed"
    cursor_width: float = 0.5

def line_pixmap(color, linestyle, width: float, ratio: float = 1.0) -> QPixmap:
    """
    Draws a sample of a plot line with matplotlib 'color', 'linestyle' and
    'width' on a transparent pixmap of SAMPLE_SIZE for the device pixel
    'ratio'
    """
    image = QImage(round(SAMPLE_SIZE.width() * ratio),
                   round(SAMPLE_SIZE.height() * ratio),
                   QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(ratio)
    image.fill(Qt.GlobalColor.transparent)

    pen = QPen(QColor.fromRgbF(*to_rgba(color)))
    pen.setStyle(_PEN_STYLES.get(linestyle, Qt.PenStyle.SolidLine))
    pen.setWidthF(min(max(width * 1.5, 1.5), 3.0))
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)

    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(pen)
    middle = SAMPLE_SIZE.height() / 2
    painter.drawLine(QPointF(0, middle), QPointF(SAMPLE_SIZE.width(), middle))
    painter.end()
    # The pixmap may get the format of the screen: the ratio is set after it
    pixmap = QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(ratio)
    return pixmap

def _value_text(value: float, info: SignalInfo) -> str:
    """
    Gets the text of the signal 'value' with the unit of the signal
    """
    text = format_value(value, info)
    if info.unit and not math.isnan(value):
        text += " " + info.unit
    return text

def _metric_text(metric: Metric, value: float, info: SignalInfo) -> str:
    """
    Gets the text of the 'value' of 'metric' of a signal with metadata 'info'
    """
    if metric.sample:
        return format_value(value, info)
    return format_number(value)

def _secondary_label(text: str = "") -> QLabel:
    """
    Gets a label with 'text' of the secondary color of the palette
    """
    label = QLabel(text)
    label.setForegroundRole(SECONDARY)
    return label

def _selectable(index: QModelIndex) -> bool:
    """
    Checks that the item 'index' can be selected
    """
    return bool(index.flags() & Qt.ItemFlag.ItemIsSelectable)

class ElidedLabel(QLabel):
    """
    Label showing its text elided in the middle if it does not fit
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._text = ""

    def full_text(self) -> str:
        """
        Gets the text which is not elided
        """
        return self._text

    def set_full_text(self, text: str) -> None:
        """
        Sets the text shown elided if it does not fit
        """
        self._text = text
        self.updateGeometry()
        self.__elide()

    def __elide(self) -> None:
        super().setText(self.fontMetrics().elidedText(
            self._text, Qt.TextElideMode.ElideMiddle,
            self.contentsRect().width()
        ))

    def sizeHint(self) -> QSize: # pylint: disable=invalid-name
        """
        Overrided sizeHint() from QLabel: the size of the full text
        """
        margins = self.contentsMargins()
        return QSize(self.fontMetrics().horizontalAdvance(self._text) +
                     margins.left() + margins.right() + 1,
                     super().sizeHint().height())

    def minimumSizeHint(self) -> QSize: # pylint: disable=invalid-name
        """
        Overrided minimumSizeHint() from QLabel: the text can be elided
        """
        return QSize(self.fontMetrics().horizontalAdvance("…"),
                     super().minimumSizeHint().height())

    def resizeEvent(self, event) -> None: # pylint: disable=invalid-name
        """
        Overrided resizeEvent() from QLabel: elides the text for the new size
        """
        super().resizeEvent(event)
        self.__elide()

class SectionHeader(QWidget):
    """
    Header of a section of the panel: the title and the selected signal with
    its line sample and unit on the right
    """

    def __init__(self, title: str, parent=None) -> None:
        super().__init__(parent)
        self.title = _secondary_label(title)
        self.sample = QLabel()
        self.name = ElidedLabel()
        self.name.setAlignment(Qt.AlignmentFlag.AlignRight |
                               Qt.AlignmentFlag.AlignVCenter)
        self.unit = _secondary_label()
        self.sample.hide()
        self.unit.hide()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 0, 6, 0)
        layout.addWidget(self.title)
        layout.addStretch(1)
        layout.addWidget(self.sample)
        layout.addWidget(self.name)
        layout.addWidget(self.unit)

    def set_signal(self,
                   sample: QPixmap | None,
                   name: str,
                   tooltip: str = "",
                   unit: str = "") -> None:
        """
        Shows the signal 'name' with its line 'sample' and 'unit' (if any)
        """
        self.sample.setPixmap(sample if sample is not None else QPixmap())
        self.sample.setVisible(sample is not None)
        self.name.set_full_text(name)
        self.name.setToolTip(tooltip)
        self.unit.setText(unit)
        self.unit.setVisible(bool(unit))

@dataclass
class CursorRow:
    """
    Labels of a row of the cursor readings
    """
    sample: QLabel
    name: QLabel
    x: QLabel
    y: QLabel

    def widgets(self) -> tuple[QLabel, QLabel, QLabel, QLabel]:
        """
        Gets the labels of the row in the order of the columns
        """
        return (self.sample, self.name, self.x, self.y)

    def set_visible(self, visible: bool) -> None:
        """
        Shows or hides the row
        """
        for widget in self.widgets():
            widget.setVisible(visible)

class SignalTree(QTreeWidget):
    """
    Tree of signals in which exactly one signal is selected. Group items can
    not be selected and are skipped by the keyboard navigation
    """

    # pylint: disable-next=invalid-name
    def moveCursor(self, cursorAction, modifiers) -> QModelIndex:
        """
        Overrided moveCursor() from QTreeWidget: groups are always expanded
        and are skipped
        """
        action = QAbstractItemView.CursorAction
        if cursorAction in (action.MoveLeft, action.MoveRight):
            return self.currentIndex()
        index = super().moveCursor(cursorAction, modifiers)
        steps = (self.indexBelow, self.indexAbove)
        if cursorAction in (action.MoveUp, action.MovePrevious,
                            action.MovePageUp):
            steps = (self.indexAbove, self.indexBelow)
        for step in steps:
            found = index
            while found.isValid() and not _selectable(found):
                found = step(found)
            if found.isValid():
                return found
        return self.currentIndex()

    # pylint: disable-next=invalid-name
    def selectionCommand(self, index, _event=None):
        """
        Overrided selectionCommand() from QTreeWidget: the selection is never
        cleared, e.g. by a click on an empty space or by Ctrl+click
        """
        if index.isValid() and _selectable(index):
            return (QItemSelectionModel.SelectionFlag.ClearAndSelect |
                    QItemSelectionModel.SelectionFlag.Rows)
        return QItemSelectionModel.SelectionFlag.NoUpdate

# pylint: disable-next=too-many-instance-attributes
class SignalPanel(QWidget):
    """
    Panel of the plot window with three sections: the list of signals with
    their values at the cursor, the cursor readings and the statistics of the
    selected signal. Only the selected signal is used for the statistics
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
        self._x_unit = None if self._options.spectrum else \
                       self._options.time_unit
        self._metrics = known_metrics(self._options.metrics)
        self._selected: int | None = None
        self._cursor = math.nan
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

        self._fixed_font = QFontDatabase.systemFont(
            QFontDatabase.SystemFont.FixedFont
        )
        if self.font().pointSizeF() > 0:
            self._fixed_font.setPointSizeF(self.font().pointSizeF())

        self._groups: list[QTreeWidgetItem] = []
        self._items: list[QTreeWidgetItem] = []
        self.tree = self.__create_tree()
        self.cursor_header = SectionHeader("Cursor")
        self.cursor_rows: dict[str, CursorRow] = {}
        self.stats_header = SectionHeader("Statistics")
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

    @pyqtSlot(float)
    def set_cursor(self, pos: float) -> None:
        """
        Shows the values of the signals at the cursor position 'pos' (NaN if
        there is no cursor)
        """
        self._cursor = pos
        self.__update_values()
        self.__update_cursor_rows()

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
        table = QTableWidget(len(METRICS), len(STATS_COLUMNS))
        table.setHorizontalHeaderLabels(list(STATS_COLUMNS))
        table.setVerticalHeaderLabels([metric.title for metric in METRICS])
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

        for metric in METRICS:
            if metric.spectrum or not self._options.spectrum:
                action = QAction(metric.title, self)
                action.setCheckable(True)
                action.setChecked(metric.key in self._metrics)
                action.triggered.connect(
                    lambda checked, key=metric.key:
                        self.__toggle_metric(key, checked)
                )
                self.metric_actions[metric.key] = action
        for widget in (table, table.horizontalHeader(),
                       table.verticalHeader()):
            widget.setContextMenuPolicy(
                Qt.ContextMenuPolicy.ActionsContextMenu
            )
            widget.addActions(list(self.metric_actions.values()))
        return table

    def __create_signals_section(self) -> QWidget:
        """
        Creates the section with the list of signals
        """
        section = QWidget()
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(SectionHeader("Signals"))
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
            label = _secondary_label(title)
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
        self.cursor_rows["c1"].sample.setPixmap(line_pixmap(
            self._options.cursor_color, self._options.cursor_style,
            self._options.cursor_width, ratio
        ))
        self.cursor_rows["rate"].name.setToolTip("1/Δt and Δy/Δt")
        # The second cursor is not implemented yet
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
        self.__show_stats(STATS_ALL, self.__all_stats())
        self.__show_stats(STATS_VIEW, self.__view_stats())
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
        self.__show_stats(STATS_ALL, self.__all_stats())
        self.__show_stats(STATS_VIEW, self.__view_stats())

    def __update_values(self) -> None:
        """
        Shows the values of the signals at the cursor in the list, only their
        units of the secondary color if there is no cursor
        """
        at_cursor = not math.isnan(self._cursor)
        if at_cursor != self._values_at_cursor:
            brush = None if at_cursor else self.palette().brush(SECONDARY)
            for item in self._items:
                item.setData(1, Qt.ItemDataRole.ForegroundRole, brush)
            self._values_at_cursor = at_cursor

        changed = False
        for signal, item in zip(self._signals, self._items):
            if at_cursor:
                text = _value_text(value_at(signal.t, signal.y, self._cursor,
                                            self._options.hold), signal.info)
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
        Shows the cursor position and the value of the selected signal at it
        """
        row = self.cursor_rows["c1"]
        signal = self.__signal()
        if math.isnan(self._cursor):
            row.x.setText(NO_VALUE)
            row.y.setText(NO_VALUE)
            return
        row.x.setText(format_time(self._cursor, self._x_unit))
        if signal is None:
            row.y.setText(NO_VALUE)
        else:
            row.y.setText(_value_text(value_at(signal.t, signal.y,
                                               self._cursor,
                                               self._options.hold),
                                      signal.info))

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
                                     missing))
        return cache

    def __view_stats(self) -> dict[str, float] | None:
        """
        Gets the shown metrics of the selected signal at the visible range
        """
        signal = self.__signal()
        if signal is None or self._view is None:
            return None
        return range_stats(signal.t, signal.y, *self._view,
                           [metric.key for metric in self.__shown_metrics()])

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
                text = _metric_text(metric, stats[metric.key], signal.info)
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
