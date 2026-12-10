""" Log viewer's main window module """

# Dialogs and plotters are imported where they are used: they pull in pandas,
# matplotlib and cantools, which would otherwise delay the application start
# pylint: disable=import-outside-toplevel

import logging
import os
from functools import lru_cache
from math import ceil
from typing import TYPE_CHECKING

from jsonschema import validate
from PyQt6.QtCore import pyqtSlot, Qt, QEvent, QItemSelection, \
                         QItemSelectionModel, QMimeData, QRectF, QSize, QTimer
from PyQt6.QtGui import QAction, QColor, QDropEvent, QIcon, QKeySequence, \
                        QPixmap, QShortcut, QTextDocument
from PyQt6.QtWidgets import QDialog, QFileDialog, QLabel, QListWidget, \
                            QListWidgetItem, QMainWindow, QMessageBox, \
                            QStyledItemDelegate, QStyle, QStyleOptionViewItem

from generated_ui import Ui_MainWindow
from settings_schema import APP_SETTINGS_SCHEMA
from signal_filter import compile_filter
from signal_text import signal_tooltip
from toolbar import PlotMode
from utils import get_icons_path, load_settings, save_settings

if TYPE_CHECKING:
    from plotter import BasePlotter

# Extensions of the files opened in each application mode, in lower case. A
# file whose extension belongs only to another mode is opened after switching
# to that mode
MODE_EXTENSIONS = {
    "simple_csv": (".csv",),
    "j1939_dump": (".asc", ".blf", ".csv", ".log"),
}

# Extensions of the files which can be opened in any of the modes
SUPPORTED_EXTENSIONS = tuple(sorted({ext for exts in MODE_EXTENSIONS.values()
                                     for ext in exts}))

MODE_NAMES = {
    "simple_csv": "Simple CSV reader",
    "j1939_dump": "J1939 dump decoder",
}

_FILE_TYPE_NAMES = {
    "simple_csv": "CSV",
    "j1939_dump": "J1939-CAN dump file",
}

def _file_extension(path: str) -> str:
    """
    Gets the extension of the file 'path' in lower case
    """
    return os.path.splitext(path)[1].lower()

def _file_dialog_filter(mode: str) -> str:
    """
    Gets the filter of the file dialog for the files of 'mode' mode
    """
    patterns = " ".join("*" + ext for ext in MODE_EXTENSIONS[mode])
    return f"{_FILE_TYPE_NAMES[mode]} ({patterns})"

def path_from_mime(mime: QMimeData | None) -> str | None:
    """
    Gets the path of the file dragged with 'mime' data if it is a single local
    file with an extension supported in any mode, otherwise None
    """
    if mime is None or not mime.hasUrls():
        return None
    urls = mime.urls()
    if len(urls) != 1 or not urls[0].isLocalFile():
        return None
    path = urls[0].toLocalFile()
    if _file_extension(path) not in SUPPORTED_EXTENSIONS:
        return None
    return path

def _accept_file_drag(event: QDropEvent) -> str | None:
    """
    Accepts the drag and drop 'event' if it carries a file to open, ignores it
    otherwise. Returns the path of the file
    """
    path = path_from_mime(event.mimeData())
    if path is None or not event.possibleActions() & Qt.DropAction.CopyAction:
        event.ignore()
        return None
    # The file is only read. Accepting the move action, proposed when Shift is
    # held, would make the drag source (e.g. a file manager) delete the file
    event.setDropAction(Qt.DropAction.CopyAction)
    event.accept()
    return path

def _plot_item_tooltips(plotter: "BasePlotter",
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

class PlotItemList:
    """
    A list of items to plot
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

    def __mark_item(self, item: str, plot: int) -> None:
        """
        Assigns item with name 'item' to 'plot' plot
        """
        self._items[item].setText(
            self.item_template.format(item=item,
                                      plot="[PLOT" + str(plot) + "]")
        )
        flags = self._items[item].flags()
        self._items[item].setFlags(flags & ~(Qt.ItemFlag.ItemIsSelectable))
        self._items[item].setBackground(Qt.GlobalColor.lightGray)
        self._items[item].setSelected(False)

    def __unmark_item(self, item: str) -> None:
        """
        Clears the plot assignment for item with name 'item'
        """
        self._items[item].setText(
            self.item_template.format(item=item, plot="")
        )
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
                return [[plot for plot in sel_items]]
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
                  tooltips: dict[str, str] | None = None) -> None:
        """
        Adds the list 'list' with item names. Items present in 'tooltips' get
        the given tooltips
        """
        tooltips = tooltips or {}
        for item in items:
            self._items[item] = QListWidgetItem(
                self.item_template.format(item=item, plot="")
            )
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

# Public methods include the overrided Qt event handlers
# pylint: disable-next=too-many-instance-attributes,too-many-public-methods
class MainWindow(QMainWindow):
    """
    LogViewer's main window
    """

    def __init__(self) -> None:
        """
        Constructs a main window of the LogViewer
        """
        super().__init__()

        self._ready = False
        self._file = ""
        self._plot_windows = {}
        self._plot_windows_actions = {}
        self._plotter = None

        self._settings = load_settings()
        validate(self._settings, APP_SETTINGS_SCHEMA)

        # Setup the UI from Qt Designer
        self._ui = Ui_MainWindow()
        self._ui.setupUi(self)
        delegate = PlotItemDelegate(self._ui.listWidget)
        self._ui.listWidget.setItemDelegate(delegate)
        self._plot_items = PlotItemList([], self._ui.listWidget)

        # A file can be dropped anywhere in the window: the list does not
        # accept drops, so they are passed to the window
        self.setAcceptDrops(True)

        # Signal filter setup
        # Escape and Down keys and files dragged over the filter are handled in
        # eventFilter().
        self._ui.filterEdit.installEventFilter(self)
        self._filter_shortcut = QShortcut(QKeySequence.StandardKey.Find, self)
        self._count_timer = QTimer(self)
        self._count_timer.setSingleShot(True)
        self._count_timer.setInterval(0)

        # Setup action icons
        self._ui.actionPlot.setIcon(self.__icon("plot.png"))
        self._ui.actionSpectrum.setIcon(self.__icon("spectrum.png"))
        self._ui.actionAssign.setIcon(self.__icon("plus.png"))
        self._ui.actionClear.setIcon(self.__icon("delete.png"))
        self._ui.actionSelectAll.setIcon(self.__icon("select_all.png"))
        self._ui.actionSelectClear.setIcon(self.__icon("select_clear.png"))

        # Status bar setup
        self._status_mode = QLabel()
        self._ui.statusbar.addPermanentWidget(self._status_mode)
        self.__update()

        # Tool bar setup
        self._ui.toolBar.addActions([self._ui.actionPlot,
                                    self._ui.actionSpectrum,
                                    self._ui.actionSelectAll,
                                    self._ui.actionSelectClear,
                                    self._ui.actionAssign,
                                    self._ui.actionClear])

        # Slots configuration
        self._ui.actionAssign.triggered.connect(self.assign_plot)
        self._ui.actionClear.triggered.connect(self.clear_assignment)
        self._ui.actionClose.triggered.connect(self.file_close)
        self._ui.actionCloseAll.triggered.connect(self.close_all_plot_window)
        self._ui.actionPlot.triggered.connect(self.plot)
        self._ui.actionOpen.triggered.connect(self.file_open)
        self._ui.actionRefresh.triggered.connect(self.file_refresh)
        self._ui.actionAbout.triggered.connect(self.about_dialog_open)
        self._ui.actionSettings.triggered.connect(self.settings_dialog_open)
        self._ui.actionSelectAll.triggered.connect(self.select_all)
        self._ui.actionSelectClear.triggered.connect(self.select_clear)
        self._ui.toolBar.plot_mode_updated.connect(self.plot_mode_updated)
        self._ui.filterEdit.textChanged.connect(self.filter_changed)
        self._filter_shortcut.activated.connect(self.filter_focus)
        self._ui.listWidget.itemSelectionChanged.connect(
            self._count_timer.start
        )
        self._count_timer.timeout.connect(self.__update_count)

        logging.info("Successfully started")

    def __icon(self, name: str) -> QIcon:
        """
        Gets QIcon for a given 'name' filename
        """
        filename = get_icons_path() / name

        pmap = QPixmap(str(filename))
        pmap.setDevicePixelRatio(self.devicePixelRatioF() or 1)
        if self.palette().color(self.backgroundRole()).value() < 128:
            icon_color = self.palette().color(self.foregroundRole())
            mask = pmap.createMaskFromColor(
                QColor("black"),
                Qt.MaskMode.MaskOutColor
            )
            pmap.fill(icon_color)
            pmap.setMask(mask)
        return QIcon(pmap)

    def __update_actions(self) -> None:
        """
        Updates all QActions according to current application state
        """
        self._ui.actionRefresh.setEnabled(self._ready)
        self._ui.actionClose.setEnabled(self._ready)
        self._ui.actionPlot.setEnabled(self._ready)
        self._ui.actionSpectrum.setEnabled(self._ready)
        self._ui.actionSelectAll.setEnabled(self._ready)
        self._ui.actionSelectClear.setEnabled(self._ready)
        self._ui.filterEdit.setEnabled(self._ready)
        self._ui.countLabel.setEnabled(self._ready)

        if (self._ready and self._ui.toolBar.plot_mode ==
                                                     PlotMode.PLOTMODE_MANUAL):
            self._ui.actionAssign.setEnabled(True)
            self._ui.actionClear.setEnabled(True)
        else:
            self._ui.actionAssign.setEnabled(False)
            self._ui.actionClear.setEnabled(False)

    def __update(self) -> None:
        """
        Updates application widgets according to current application mode
        """
        # Update statusbar
        self._status_mode.setText(
            "Mode: " + MODE_NAMES.get(self._settings["mode"], "unknown")
        )

        # Update plot items: the current filter applies to the added ones
        self._plot_items.clear()
        if self._ready:
            plot_vars = self._plotter.plot_vars
            self._plot_items.add_items(
                plot_vars, _plot_item_tooltips(self._plotter, plot_vars)
            )
        self.__update_count()

        # Update toolbar
        self._ui.toolBar.plot_mode_box.setEnabled(self._ready)
        self._ui.toolBar.plot_mode_changed(
            self._ui.toolBar.plot_mode_box.currentIndex()
        )

        self.__update_actions()

    def __update_count(self) -> None:
        """
        Updates the counter of shown and selected plot items
        """
        self._count_timer.stop()
        self._ui.countLabel.setText(
            f"Shown {self._plot_items.shown_count} of "
            f"{self._plot_items.total_count} · "
            f"selected {self._plot_items.selected_count}"
        )

    def __focus_list(self) -> None:
        """
        Moves the keyboard focus from the filter to the list of plot items. If
        the current item is hidden, the first shown one becomes current
        """
        list_widget = self._ui.listWidget
        current = list_widget.currentItem()
        if current is None or current.isHidden():
            for row in range(list_widget.count()):
                if not list_widget.isRowHidden(row):
                    list_widget.setCurrentRow(
                        row, QItemSelectionModel.SelectionFlag.NoUpdate
                    )
                    break
        list_widget.setFocus(Qt.FocusReason.OtherFocusReason)

    def __import(self) -> None:
        """
        Performs import from opened self._file according to current application
        mode
        """
        if self._file:
            from import_dialog import ImportDialog
            from plotter import SimpleCsvPlotter, J1939DumpPlotter, \
                                PlotterInitError, computed_channels

            if self._settings["mode"] == "simple_csv":
                try:
                    self._plotter = SimpleCsvPlotter(
                        self._file,
                        self._settings["simple_csv"]["delimiter"],
                        self._settings["simple_csv"]["timestamp"],
                        self._settings["simple_csv"]["scales"],
                        self._settings["simple_csv"]["timestamp_unit"]
                    )
                    self._plotter.open()
                    self._ready = True
                    logging.info("Successfully opened: %s", self._file)
                # pandas raises ValueError subclasses for malformed files
                except (PlotterInitError, OSError, ValueError) as err:
                    logging.error(err, exc_info=True)
                    QMessageBox.critical(None, "Critical error", str(err))
            elif self._settings["mode"] == "j1939_dump":
                try:
                    self._plotter = J1939DumpPlotter(
                            self._file,
                            self._settings["j1939_dump"]["db"],
                            self._settings["j1939_dump"]["asc_base"],
                            self._settings["j1939_dump"]["asc_rel_timestamp"]
                        )
                    dialog = ImportDialog(self._plotter)
                    if dialog.exec() == QDialog.DialogCode.Accepted:
                        self._ready = True
                        logging.info("Successfully opened: %s", self._file)
                    else:
                        logging.warning("Failed to open: %s", self._file)
                except PlotterInitError as err:
                    logging.error(err, exc_info=True)
                    QMessageBox.critical(None, "Critical error", str(err))

            # Computed channels are kept separately for each mode
            if self._plotter is not None and self._plotter.is_opened:
                self._plotter.set_computed(computed_channels(
                    self._settings[self._settings["mode"]]["computed"]
                ))

    def __save_settings(self) -> None:
        """
        Performs saving current application settings to a json
        """
        save_settings(self._settings)
        logging.info("Changed application configuration")

    def __settings_changed(self,
                           mode_changed: bool,
                           reopen: bool = False) -> None:
        """
        Saves the changed application settings and updates the window. If the
        mode is changed, the file opened in the previous mode is closed.
        Otherwise the opened file is opened again with the changed settings
        if 'reopen', as by Refresh: the plot windows stay open
        """
        self.__save_settings()
        if mode_changed and self._ready:
            self.file_close()
        elif reopen and self._ready:
            self.file_refresh()
        else:
            self.__update()

    def __database_configured(self) -> bool:
        """
        Checks that the databases are configured if the current mode requires
        them, otherwise warns that the file opening is cancelled
        """
        if self._settings["mode"] != "j1939_dump" or \
           self._settings["j1939_dump"]["db"]:
            return True
        QMessageBox.warning(
            self,
            "Warning",
            "No database configured. File opening is cancelled. "
            "Please add .dbc files in "
            "Application -> Settings -> "
            "J1939 dump decoder -> Database setup.",
            QMessageBox.StandardButton.Ok
        )
        return False

    def __select_mode(self, path: str) -> bool:
        """
        Checks that the file 'path' can be opened in the current mode. If its
        extension belongs to another mode, asks to switch to it. Returns True
        if the file can be opened in the (switched) current mode
        """
        ext = _file_extension(path)
        if ext in MODE_EXTENSIONS.get(self._settings["mode"], ()):
            return True

        modes = [mode for mode, exts in MODE_EXTENSIONS.items() if ext in exts]
        if not modes:
            logging.warning("Unsupported file type: %s", path)
            QMessageBox.warning(
                self,
                "Warning",
                f"Unsupported file type:\n{path}\n\n"
                f"Supported file types: {', '.join(SUPPORTED_EXTENSIONS)}",
                QMessageBox.StandardButton.Ok
            )
            return False

        answer = QMessageBox.question(
            self,
            "Switch mode",
            f"This file requires {MODE_NAMES[modes[0]]} mode. Switch mode?"
        )
        if answer != QMessageBox.StandardButton.Yes:
            return False
        self._settings["mode"] = modes[0]
        self.__settings_changed(mode_changed=True)
        return True

    def open_path(self, path: str | os.PathLike[str]) -> bool:
        """
        Opens the file 'path' according to the current application mode
        instead of the opened file. Used by the file dialog, the command line
        and drag and drop. Plot windows of the closed file stay opened.
        Returns True if the file is opened
        """
        path = os.path.abspath(path)
        if not os.path.isfile(path):
            logging.warning("File not found: %s", path)
            QMessageBox.warning(self, "Warning", f"File not found:\n{path}",
                                QMessageBox.StandardButton.Ok)
            return False
        if not self.__select_mode(path) or not self.__database_configured():
            return False

        if self._ready:
            self.file_close()
        self._file = path
        self.__import()
        self.__update()
        return self._ready

    @pyqtSlot()
    def file_open(self) -> None:
        """
        Performs select and open file according to current application mode
        """
        if not self.__database_configured():
            return
        path, _ = QFileDialog.getOpenFileName(
            None,
            "Open log-file",
            "./",
            _file_dialog_filter(self._settings["mode"])
        )
        if path:
            self.open_path(path)

    @pyqtSlot()
    def file_refresh(self) -> None:
        """
        Repeats import from previously opened self._file
        """
        self.__import()
        self.__update()

    @pyqtSlot()
    def file_close(self) -> None:
        """
        Closes previously opened self._file
        """
        logging.info("Closed: %s", self._file)
        self._file = ""
        self._plotter = None
        self._ready = False
        self.__update()
        self._ui.filterEdit.clear()

    @pyqtSlot()
    def about_dialog_open(self) -> None:
        """
        Opens "About" window
        """
        from about_dialog import AboutDialog

        dialog = AboutDialog()
        dialog.exec()

    @pyqtSlot()
    def settings_dialog_open(self) -> None:
        """
        Opens application settings dialog
        """
        from settings_dialog import CursorSettings, AppearanceSettings, \
                                    SettingsData, SettingsDialog, \
                                    SimpleCsvSettings, J1939DumpSettings, \
                                    SpectrumSettings

        spectrum = self._settings["plot"]["spectrum"]
        dialog = SettingsDialog(
            SettingsData(
                self._settings["mode"],
                AppearanceSettings(
                    CursorSettings(
                        self._settings["plot"]["cursor"]["style"],
                        self._settings["plot"]["cursor"]["width"],
                        self._settings["plot"]["cursor"]["color"]
                    ),
                    self._settings["plot"]["style"],
                    self._settings["plot"]["linestyle"],
                    self._settings["plot"]["linewidth"],
                    self._settings["plot"]["marker"],
                    self._settings["plot"]["drawstyle"]
                ),
                SimpleCsvSettings(
                    self._settings["simple_csv"]["delimiter"],
                    self._settings["simple_csv"]["timestamp"],
                    # A copy: the dialog must not change the settings, which
                    # are compared with its result
                    dict(self._settings["simple_csv"]["scales"]),
                    self._settings["simple_csv"]["timestamp_unit"]
                ),
                J1939DumpSettings(
                    self._settings["j1939_dump"]["asc_base"],
                    self._settings["j1939_dump"]["asc_rel_timestamp"],
                    self._settings["j1939_dump"]["db"]
                ),
                SpectrumSettings(
                    spectrum["window"],
                    spectrum["scale"],
                    spectrum["detrend"]
                )
            )
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            ret = dialog.get_settings()
            mode_changed = self._settings["mode"] != ret.mode
            self._settings["mode"] = ret.mode
            self._settings["plot"]["style"] = ret.appearance.plotstyle
            self._settings["plot"]["linestyle"] = ret.appearance.linestyle
            self._settings["plot"]["linewidth"] = ret.appearance.linewidth
            self._settings["plot"]["marker"] = ret.appearance.marker
            self._settings["plot"]["drawstyle"] = ret.appearance.drawstyle
            self._settings["plot"]["cursor"]["style"] = \
                                                    ret.appearance.cursor.style
            self._settings["plot"]["cursor"]["width"] = \
                                                    ret.appearance.cursor.width
            self._settings["plot"]["cursor"]["color"] = \
                                                    ret.appearance.cursor.color
            simple_csv = {
                "delimiter": ret.simple_csv.delimiter,
                "timestamp": ret.simple_csv.timestamp,
                "timestamp_unit": ret.simple_csv.timestamp_unit,
                "scales": ret.simple_csv.scales,
            }
            csv_changed = any(self._settings["simple_csv"][key] != value
                              for key, value in simple_csv.items())
            self._settings["simple_csv"].update(simple_csv)
            self._settings["j1939_dump"]["asc_base"] = ret.j1939_dump.asc_base
            self._settings["j1939_dump"]["asc_rel_timestamp"] = \
                                                   ret.j1939_dump.rel_timestamp
            self._settings["j1939_dump"]["db"] = ret.j1939_dump.databases
            self._settings["plot"]["spectrum"] = {
                "window": ret.spectrum.window,
                "scale": ret.spectrum.scale,
                "detrend": ret.spectrum.detrend,
            }
            # The opened CSV file gets the changed settings of its reader
            self.__settings_changed(
                mode_changed, csv_changed and ret.mode == "simple_csv"
            )

    @pyqtSlot()
    def plot(self) -> None:
        """
        Plots selected items
        """
        from plotter import PlotterPlotError, SpectrumOptions

        vars_set = self._plot_items.selected_plots(self._ui.toolBar.plot_mode)
        spectrum = self._ui.actionSpectrum.isChecked()
        logging.info("Trying to plot: %s", str(vars_set))
        marker = "x" if self._settings["plot"]["marker"] else "none"
        spectrum_settings = self._settings["plot"]["spectrum"]

        if vars_set:
            try:
                pwin = self._plotter.plot(
                    vars_set,
                    spectrum,
                    plotstyle=self._settings["plot"]["style"],
                    linestyle=self._settings["plot"]["linestyle"],
                    linewidth=self._settings["plot"]["linewidth"],
                    marker=marker,
                    cursor_style=self._settings["plot"]["cursor"]["style"],
                    cursor_width=self._settings["plot"]["cursor"]["width"],
                    cursor_color=self._settings["plot"]["cursor"]["color"],
                    drawstyle=self._settings["plot"]["drawstyle"],
                    panel_visible=self._settings["plot"]["panel"]["visible"],
                    metrics=self._settings["plot"]["panel"]["metrics"],
                    spectrum_options=SpectrumOptions(
                        window=spectrum_settings["window"],
                        scale=spectrum_settings["scale"],
                        detrend=spectrum_settings["detrend"]
                    )
                )
                title = pwin.windowTitle()

                # Close the same plot window if it already exists
                if title in self._plot_windows:
                    self._plot_windows[title].close()
                self._plot_windows[title] = pwin
                self._plot_windows[title].closed.connect(
                    self.del_plot_window
                )
                pwin.panel_settings_changed.connect(self.save_panel_settings)

                # Add action to Window menu
                if not title in self._plot_windows_actions:
                    self._plot_windows_actions[title] = QAction(self)
                    self._plot_windows_actions[title].setText(title)
                    self._plot_windows_actions[title].triggered.connect(
                        lambda: self.activate_plot_window(title)
                    )
                    self._ui.menuWindow.addAction(
                        self._plot_windows_actions[title]
                    )
                self._ui.actionCloseAll.setEnabled(True)
            except PlotterPlotError:
                pass

    @pyqtSlot(dict)
    def save_panel_settings(self, panel: dict) -> None:
        """
        Saves the settings of the panel changed in a plot window: they are
        used by the plot windows opened later

        Slot for processing "panel_settings_changed" signal from plot windows
        """
        self._settings["plot"]["panel"] = {
            "visible": bool(panel["visible"]),
            "metrics": list(panel["metrics"]),
        }
        self.__save_settings()

    @pyqtSlot(str)
    def del_plot_window(self, title: str) -> None:
        """
        Actions after closing plot window with "title" title
        """
        if title in self._plot_windows:
            self._ui.menuWindow.removeAction(self._plot_windows_actions[title])
            del self._plot_windows_actions[title]
            del self._plot_windows[title]
        if len(self._plot_windows) == 0:
            self._ui.actionCloseAll.setEnabled(False)

    @pyqtSlot(str)
    def activate_plot_window(self, title: str) -> None:
        """
        Sets focus to plot window with "title" title
        """
        if title in self._plot_windows:
            self._plot_windows[title].activateWindow()

    @pyqtSlot()
    def close_all_plot_window(self) -> None:
        """
        Sends close() to all opened plot windows
        """
        for pwin in list(self._plot_windows.values()):
            pwin.close()

    @pyqtSlot()
    def assign_plot(self) -> None:
        """
        Assigns selected items to a single plot
        """
        self._plot_items.assign_selected()

    @pyqtSlot()
    def clear_assignment(self) -> None:
        """
        Clears plot assignment for all items
        """
        self._plot_items.clear_plot_assignment()

    @pyqtSlot()
    def plot_mode_updated(self) -> None:
        """
        Handles current plot mode update event
        """
        if self._ui.toolBar.plot_mode != PlotMode.PLOTMODE_MANUAL:
            self._plot_items.clear_plot_assignment()
        self.__update_actions()

    @pyqtSlot()
    def select_all(self) -> None:
        """
        Selects all shown items in the current plot list
        """
        self._plot_items.select_all()

    @pyqtSlot()
    def select_clear(self) -> None:
        """
        Clear selection in the current plot list
        """
        self._plot_items.select_clear()

    @pyqtSlot(str)
    def filter_changed(self, query: str) -> None:
        """
        Shows only the plot items matching the filter 'query'
        """
        self._plot_items.set_filter(query)
        self.__update_count()

    @pyqtSlot()
    def filter_focus(self) -> None:
        """
        Moves the keyboard focus to the signal filter
        """
        self._ui.filterEdit.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self._ui.filterEdit.selectAll()

    def eventFilter(self, watched, event): # pylint: disable=invalid-name
        """
        Overrided eventFilter() from QObject: in the signal filter Escape
        clears it and Down moves the focus to the list. Dragged files and
        links are not typed into the filter: the ignored drag enter event is
        passed to the window
        """
        if watched is self._ui.filterEdit:
            if event.type() == QEvent.Type.KeyPress:
                if event.key() == Qt.Key.Key_Escape:
                    self._ui.filterEdit.clear()
                    return True
                if event.key() == Qt.Key.Key_Down:
                    self.__focus_list()
                    return True
            elif event.type() == QEvent.Type.DragEnter and \
                 event.mimeData().hasUrls():
                event.ignore()
                return True
        return super().eventFilter(watched, event)

    def dragEnterEvent(self, event): # pylint: disable=invalid-name
        """
        Overrided dragEnterEvent() from QWidget: accepts a file to open
        """
        _accept_file_drag(event)

    def dragMoveEvent(self, event): # pylint: disable=invalid-name
        """
        Overrided dragMoveEvent() from QWidget: accepts a file to open
        """
        _accept_file_drag(event)

    def dropEvent(self, event): # pylint: disable=invalid-name
        """
        Overrided dropEvent() from QWidget: opens the dropped file after the
        drop is finished. A modal dialog shown while handling the drop would
        block the drag source (e.g. the file manager)
        """
        path = _accept_file_drag(event)
        if path is not None:
            QTimer.singleShot(0, lambda: self.open_path(path))
