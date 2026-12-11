""" List of the plot items of the main window: names of the signals to plot
with their plot assignment """

from functools import lru_cache
from math import ceil
from typing import TYPE_CHECKING, Iterable

from PyQt6.QtCore import Qt, QItemSelection, QItemSelectionModel, QRectF, \
                         QSize
from PyQt6.QtGui import QTextDocument
from PyQt6.QtWidgets import QListWidget, QListWidgetItem, \
                            QStyledItemDelegate, QStyle, QStyleOptionViewItem

from signal_filter import compile_filter
from signal_text import signal_tooltip
from toolbar import PlotMode

if TYPE_CHECKING:
    from plotter import BasePlotter

# Prefix of the shown names of computed channels
COMPUTED_PREFIX = "ƒ "

def plot_item_tooltips(plotter: "BasePlotter",
                       items: list[str]) -> dict[str, str]:
    """
    Gets the tooltips of the plot items 'items' of 'plotter' which have
    metadata
    """
    tooltips = {}
    for item in items:
        tooltip = signal_tooltip(item, plotter.signal_info(item))
        if tooltip:
            tooltips[item] = tooltip
    return tooltips

# Only the order of the items is changed
# pylint: disable-next=too-few-public-methods
class _PlotItem(QListWidgetItem):
    """
    An item of the list sorted by its key: computed channels first, then by
    the name
    """

    def __init__(self, text: str, key: tuple[bool, str]) -> None:
        super().__init__(text)
        self.key = key

    def __lt__(self, other: QListWidgetItem) -> bool:
        if isinstance(other, _PlotItem):
            return self.key < other.key
        return super().__lt__(other)

class PlotItemList:
    """
    A list of items to plot. Computed channels come first, they are shown in
    italics with COMPUTED_PREFIX
    """

    item_template = "<table width=\"100%\">" \
                        "<tr>" \
                            "<td align=\"left\">{item}</td>" \
                            "<td align=\"right\"><i>{plot}</i></td>" \
                        "</tr>" \
                    "</table>"

    def __init__(self, items: list[str], list_widget: QListWidget) -> None:
        """
        Constructs a list of items to plot using 'list' names and external
        QListWidget 'list_widget'
        """
        self._items = {}
        self._computed: set[str] = set()
        self._plots = []
        self._lw = list_widget
        self._filter = compile_filter("")
        self._shown = 0
        self.add_items(items)

    @property
    def total_count(self) -> int:
        """
        Gets the number of all items in the list
        """
        return len(self._items)

    @property
    def shown_count(self) -> int:
        """
        Gets the number of items matching the current filter
        """
        return self._shown

    @property
    def selected_count(self) -> int:
        """
        Gets the number of selected items, including the hidden ones
        """
        return len(self._lw.selectionModel().selectedIndexes())

    def __apply_filter(self, items: list[str]) -> None:
        """
        Hides the items with names 'items' that do not match the current
        filter and shows the others
        """
        for item_name in items:
            item = self._items[item_name]
            hidden = not self._filter(item_name)
            if item.isHidden() != hidden:
                item.setHidden(hidden)
                self._shown += 1 if not hidden else -1

    def __get_selected_items(self) -> list[str]:
        """
        Returns a list of the selected items names
        """
        return [item_name for item_name, item in self._items.items()
                if item.isSelected()]

    def __text(self, item: str, plot: str = "") -> str:
        """
        Gets the rich text of the item with name 'item' assigned to 'plot'
        """
        name = f"<i>{COMPUTED_PREFIX}{item}</i>" if item in self._computed \
               else item
        return self.item_template.format(item=name, plot=plot)

    def is_computed(self, item: str) -> bool:
        """
        Checks that the item with name 'item' is a computed channel
        """
        return item in self._computed

    def __mark_item(self, item: str, plot: int) -> None:
        """
        Assigns item with name 'item' to 'plot' plot
        """
        self._items[item].setText(self.__text(item, f"[PLOT{plot}]"))
        flags = self._items[item].flags()
        self._items[item].setFlags(flags & ~(Qt.ItemFlag.ItemIsSelectable))
        self._items[item].setBackground(Qt.GlobalColor.lightGray)
        self._items[item].setSelected(False)

    def __unmark_item(self, item: str) -> None:
        """
        Clears the plot assignment for item with name 'item'
        """
        self._items[item].setText(self.__text(item))
        flags = self._items[item].flags()
        self._items[item].setFlags(flags | Qt.ItemFlag.ItemIsSelectable)
        self._items[item].setBackground(Qt.GlobalColor.transparent)

    def selected_plots(self, mode: PlotMode) -> list[list[str]]:
        """
        Returns the list of selected item names grouped by separate plots
        """
        if mode == PlotMode.PLOTMODE_MERGED:
            sel_items = self.__get_selected_items()
            if sel_items:
                return [list(sel_items)]
        elif mode == PlotMode.PLOTMODE_SEPARATED:
            sel_items = self.__get_selected_items()
            if sel_items:
                return [[plot] for plot in sel_items]
        else:
            if self._plots:
                return self._plots
        return [[]]

    def add_items(self,
                  items: list[str],
                  tooltips: dict[str, str] | None = None,
                  computed: Iterable[str] = ()) -> None:
        """
        Adds the list 'list' with item names. Items present in 'tooltips' get
        the given tooltips, items present in 'computed' are computed channels
        """
        tooltips = tooltips or {}
        self._computed.update(set(computed) & set(items))
        for item in items:
            self._items[item] = _PlotItem(self.__text(item),
                                          (item not in self._computed, item))
            if item in tooltips:
                self._items[item].setToolTip(tooltips[item])
            self._lw.addItem(self._items[item])
        self._shown += len(items)
        self._lw.sortItems(order=Qt.SortOrder.AscendingOrder)
        self.__apply_filter(items)

    def set_filter(self, query: str) -> None:
        """
        Shows only the items whose names match 'query'. The selection and the
        plot assignment of the hidden items are kept. The filter stays active
        for the items added later
        """
        self._filter = compile_filter(query)
        self.__apply_filter(list(self._items))

    def clear_plot_assignment(self) -> None:
        """
        Clears the plot assignment for all items
        """
        for item_name in self._items:
            self.__unmark_item(item_name)
        self._plots.clear()

    def assign_selected(self) -> None:
        """
        Assigns currently selected items to the next vacant plot
        """
        items = self.__get_selected_items()
        if items:
            for item in items:
                self.__mark_item(item, len(self._plots))
            self._plots.append(items)

    def select_all(self) -> None:
        """
        Sets all items matching the current filter selected
        """
        selection = QItemSelection()
        model = self._lw.model()
        first = None
        for row in range(self._lw.count() + 1):
            if row < self._lw.count() and not self._lw.isRowHidden(row) and \
               self._lw.item(row).flags() & Qt.ItemFlag.ItemIsSelectable:
                if first is None:
                    first = row
            elif first is not None:
                selection.select(model.index(first, 0), model.index(row - 1, 0))
                first = None
        self._lw.selectionModel().select(
            selection, QItemSelectionModel.SelectionFlag.Select
        )

    def select_clear(self) -> None:
        """
        Resets selection for all items, including the hidden ones
        """
        self._lw.clearSelection()

    def clear(self) -> None:
        """
        Deletes all items from the list
        """
        self._lw.clear()
        self._items.clear()
        self._computed.clear()
        self._plots.clear()
        self._shown = 0

@lru_cache(maxsize=65536)
def _html_size(html: str) -> QSize:
    """
    Gets the size of the HTML text 'html' laid out in one line
    """
    doc = QTextDocument()
    doc.setHtml(html)
    doc.setTextWidth(doc.idealWidth())

    # QTextDocument sizes are floats, while QSize accepts only ints
    return QSize(ceil(doc.idealWidth()), ceil(doc.size().height()))

class PlotItemDelegate(QStyledItemDelegate):
    """
    A HTML-based list widget item
    """

    def paint(self, painter, option, index):
        """
        Overrided paint() from QStyledItemDelegate
        """
        options = QStyleOptionViewItem(option)
        self.initStyleOption(options, index)

        painter.save()

        doc = QTextDocument()
        doc.setHtml(options.text)
        doc.setTextWidth(options.rect.width())

        options.text = ""
        options.widget.style().drawControl(
            QStyle.ControlElement.CE_ItemViewItem, options, painter
        )

        painter.translate(options.rect.left(), options.rect.top())
        clip = QRectF(0, 0, options.rect.width(), options.rect.height())
        doc.drawContents(painter, clip)

        painter.restore()

    def sizeHint(self, option, index): # pylint: disable=invalid-name
        """
        Overrided sizeHint() from QStyledItemDelegate
        """
        options = QStyleOptionViewItem(option)
        self.initStyleOption(options, index)
        return _html_size(options.text)
