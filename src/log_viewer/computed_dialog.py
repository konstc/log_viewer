""" Dialogs of computed channels: the channels of a mode and the editor of a
channel """

from collections import Counter
from html import escape
from typing import TYPE_CHECKING

from PyQt6.QtCore import Qt, QItemSelectionModel, QTimer, pyqtSlot
from PyQt6.QtGui import QBrush, QColor, QFontDatabase, QTextCursor
from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QHeaderView, \
                            QListWidgetItem, QTableWidgetItem, QWidget

from generated_ui import Ui_ComputedChannelEditor, Ui_ComputedChannelsDialog
from plot_items import COMPUTED_PREFIX
from plotter import FUNCTIONS, ComputedChannel, ExpressionError, \
                    is_valid_name, parse, short_names
from signal_filter import compile_filter

if TYPE_CHECKING:
    from plotter import BasePlotter

# The expression and the name are checked this long after their last change
CHECK_DELAY_MS = 300

# Statuses of channels in the list: available in the opened file, the syntax
# is valid while no file is opened
STATUS_OK = "OK"
STATUS_NO_FILE = "no file opened"

# Colors of the statuses
ERROR_COLOR = "#c62828"
WARNING_COLOR = "#a65f00"
OK_COLOR = "#2e7d32"
NO_FILE_COLOR = "#757575"

# Data roles of the items of the signal list: the full name of the signal
# and the inserted reference
NAME_ROLE = Qt.ItemDataRole.UserRole
REFERENCE_ROLE = Qt.ItemDataRole.UserRole + 1

def _colored(color: str, html: str) -> str:
    """
    Gets the rich text 'html' in 'color'
    """
    return f"<span style=\"color:{color}\">{html}</span>"

def _status_html(color: str,
                 title: str,
                 message: str,
                 offset: int | None = None) -> str:
    """
    Gets the rich text of a status in 'color': "<title>: <message>". The title
    of an error at 'offset' of the expression gets its position counted from
    1 and is a link to it
    """
    if offset is not None:
        title = f"<a href=\"#{offset}\">{escape(title)} at {offset + 1}</a>"
    else:
        title = escape(title)
    return _colored(color, f"{title}: {escape(message)}")

def offline_statuses(channels: list[ComputedChannel]) -> list[str]:
    """
    Gets the statuses of 'channels' without an opened file: invalid and
    duplicate names, syntax errors, otherwise STATUS_NO_FILE
    """
    counts = Counter(channel.name for channel in channels)
    statuses = []
    for channel in channels:
        if not is_valid_name(channel.name):
            statuses.append("invalid name")
        elif counts[channel.name] > 1:
            statuses.append("duplicate name")
        else:
            try:
                parse(channel.expression)
                statuses.append(STATUS_NO_FILE)
            except ExpressionError as err:
                statuses.append(err.describe("syntax error"))
    return statuses

def _unique_name(name: str, taken: set[str], suffix: str) -> str:
    """
    Gets 'name' with 'suffix' and a number if needed, not present in 'taken'
    """
    candidate = name + suffix
    number = 2
    while candidate in taken:
        candidate = f"{name}{suffix}{number}"
        number += 1
    return candidate

class ComputedChannelEditor(QDialog):
    """
    Editor of a computed channel: its name, unit, description and expression.
    The expression is checked while it is typed, the signals of the opened
    file, the other computed channels and the functions are inserted from
    their lists
    """

    # pylint: disable-next=too-many-arguments,too-many-positional-arguments
    def __init__(self,
                 channel: ComputedChannel | None,
                 others: list[ComputedChannel],
                 plotter: "BasePlotter | None",
                 hold: bool,
                 parent: QWidget | None = None) -> None:
        """
        :param channel: Edited channel, None for a new one
        :param others: The other computed channels of the mode
        :param plotter: Plotter of the opened file, None if no file is opened
        :param hold: Values are held between the samples by the check of the
            channel, otherwise they are interpolated
        """
        super().__init__(parent)
        self._ui = Ui_ComputedChannelEditor()
        self._ui.setupUi(self)
        self._others = list(others)
        self._plotter = plotter
        self._hold = hold
        self._sources = set(plotter.source_vars) if plotter else set()
        self._other_names = {other.name for other in self._others}

        self._ui.expressionEdit.setFont(
            QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        )
        self._ui.nameStatusLabel.setStyleSheet(f"color: {ERROR_COLOR}")
        self._ui.splitter.setStretchFactor(0, 3)
        self._ui.splitter.setStretchFactor(1, 2)
        if channel is not None:
            self._ui.nameEdit.setText(channel.name)
            self._ui.unitEdit.setText(channel.unit)
            self._ui.descriptionEdit.setText(channel.description)
            self._ui.expressionEdit.setPlainText(channel.expression)
        if plotter is None:
            self._ui.checkButton.setEnabled(False)
            self._ui.checkButton.setToolTip("Open a file to check the channel")
        self.__fill_signals(plotter.source_vars if plotter else [])
        self.__fill_functions()

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(CHECK_DELAY_MS)
        self._timer.timeout.connect(self.check)
        self._ui.nameEdit.textChanged.connect(self.__changed)
        self._ui.expressionEdit.textChanged.connect(self.__changed)
        self._ui.statusLabel.linkActivated.connect(self.go_to_error)
        self._ui.checkButton.clicked.connect(self.check_channel)
        self._ui.signalFilterEdit.textChanged.connect(self.filter_signals)
        self._ui.signalList.itemDoubleClicked.connect(self.insert_signal)
        self._ui.functionList.itemDoubleClicked.connect(self.insert_function)
        self.check()
        self._ui.expressionEdit.setFocus()

    def __fill_signals(self, sources: list[str]) -> None:
        """
        Fills the list of the signals of the file 'sources' and the other
        computed channels: they come first in italics with COMPUTED_PREFIX.
        Each item inserts the reference by the shortest unique suffix of its
        name
        """
        computed = sorted(name for name in self._other_names
                          if is_valid_name(name) and name not in self._sources)
        shorts = short_names(sources + computed)
        for name in computed + sorted(sources):
            item = QListWidgetItem(name)
            if name not in self._sources:
                item.setText(COMPUTED_PREFIX + name)
                font = item.font()
                font.setItalic(True)
                item.setFont(font)
            item.setData(NAME_ROLE, name)
            item.setData(REFERENCE_ROLE, "{" + shorts[name] + "}")
            item.setToolTip(f"{name}\nInserts {{{shorts[name]}}}")
            self._ui.signalList.addItem(item)

    def __fill_functions(self) -> None:
        """
        Fills the list of the functions with their signatures and
        descriptions
        """
        for func in FUNCTIONS.values():
            item = QListWidgetItem(f"{func.signature} — {func.description}")
            item.setData(NAME_ROLE, func.name)
            item.setToolTip(f"{func.signature}\n{func.description}")
            self._ui.functionList.addItem(item)

    def name(self) -> str:
        """
        Gets the entered name without the spaces around
        """
        return self._ui.nameEdit.text().strip()

    def expression(self) -> str:
        """
        Gets the entered expression
        """
        return self._ui.expressionEdit.toPlainText()

    def channel(self) -> ComputedChannel:
        """
        Gets the edited channel
        """
        return ComputedChannel(self.name(), self.expression().strip(),
                               self._ui.unitEdit.text().strip(),
                               self._ui.descriptionEdit.text().strip())

    def name_error(self) -> str | None:
        """
        Gets the error of the entered name, None if it is valid
        """
        name = self.name()
        if not name:
            return "Enter the name of the channel"
        if not is_valid_name(name):
            return "Invalid name: use letters, digits, '_' and '.', start " \
                   "with a letter or '_'"
        if name in self._other_names:
            return "A computed channel with this name already exists"
        if name in self._sources:
            return "A signal of the opened file has this name"
        return None

    def __check_name(self) -> str:
        """
        Gets the name of the channel to check its expression: the entered one
        if it is valid, otherwise a free one
        """
        if self.name_error() is None:
            return self.name()
        return _unique_name("_edited", self._other_names | self._sources, "")

    def __expression_status(self) -> tuple[bool, str]:
        """
        Checks the expression: gets whether its syntax is valid and the rich
        text of its status. An expression with a valid syntax may be
        unavailable in the opened file
        """
        text = self.expression()
        try:
            parse(text)
        except ExpressionError as err:
            return False, _status_html(ERROR_COLOR, "Error", err.message,
                                       err.offset)
        if self._plotter is None:
            return True, _status_html(NO_FILE_COLOR, "OK", "no file opened, "
                                      "the references are not checked")
        name = self.__check_name()
        resolution = self._plotter.resolve_computed(
            self._others + [ComputedChannel(name, text)]
        )[name]
        if resolution.error is None:
            return True, _colored(OK_COLOR, STATUS_OK)
        return True, _status_html(
            WARNING_COLOR, "Warning", f"{resolution.error}. The channel can "
            "be saved, but it is unavailable in the opened file",
            resolution.offset
        )

    @pyqtSlot()
    def __changed(self) -> None:
        """
        Checks the channel CHECK_DELAY_MS after the last change of the name or
        the expression. The result of the last check is outdated
        """
        self._ui.checkLabel.clear()
        self._timer.start()

    @pyqtSlot()
    def check(self) -> None:
        """
        Checks the name and the expression of the channel and shows their
        statuses. The channel can be saved if the name is valid and the
        syntax of the expression is valid
        """
        self._timer.stop()
        name_error = self.name_error()
        self._ui.nameStatusLabel.setText(name_error or "")
        self._ui.formLayout.setRowVisible(self._ui.nameStatusLabel,
                                          name_error is not None)
        syntax_ok, status = self.__expression_status()
        self._ui.statusLabel.setText(status)
        self._ui.buttonBox.button(
            QDialogButtonBox.StandardButton.Ok
        ).setEnabled(name_error is None and syntax_ok)

    def can_save(self) -> bool:
        """
        Checks that the channel can be saved by the last check
        """
        return self._ui.buttonBox.button(
            QDialogButtonBox.StandardButton.Ok
        ).isEnabled()

    @pyqtSlot(str)
    def go_to_error(self, link: str) -> None:
        """
        Moves the cursor of the expression to the position of the error of the
        status 'link': "#<position>"
        """
        offset = min(int(link.lstrip("#")), len(self.expression()))
        cursor = self._ui.expressionEdit.textCursor()
        cursor.setPosition(offset)
        self._ui.expressionEdit.setTextCursor(cursor)
        self._ui.expressionEdit.setFocus()

    @pyqtSlot()
    def check_channel(self) -> None:
        """
        Computes the channel with the opened file and shows the number of
        samples and the time range or the error
        """
        if self._plotter is None:
            return
        self.check()
        channel = ComputedChannel(self.__check_name(), self.expression())
        self._ui.checkLabel.setText(
            self._plotter.preview(channel, self._hold, self._others)
        )

    @pyqtSlot(str)
    def filter_signals(self, query: str) -> None:
        """
        Shows only the signals whose names match 'query'
        """
        matches = compile_filter(query)
        for row in range(self._ui.signalList.count()):
            item = self._ui.signalList.item(row)
            item.setHidden(not matches(item.data(NAME_ROLE)))

    def __insert(self, text: str, back: int = 0) -> None:
        """
        Inserts 'text' into the expression at the cursor instead of the
        selected text and moves the cursor 'back' characters to the left
        """
        cursor = self._ui.expressionEdit.textCursor()
        cursor.insertText(text)
        if back:
            cursor.movePosition(QTextCursor.MoveOperation.Left,
                                QTextCursor.MoveMode.MoveAnchor, back)
        self._ui.expressionEdit.setTextCursor(cursor)
        self._ui.expressionEdit.setFocus()

    @pyqtSlot(QListWidgetItem)
    def insert_signal(self, item: QListWidgetItem) -> None:
        """
        Inserts the reference of the signal 'item' into the expression at the
        cursor
        """
        self.__insert(item.data(REFERENCE_ROLE))

    @pyqtSlot(QListWidgetItem)
    def insert_function(self, item: QListWidgetItem) -> None:
        """
        Inserts the call of the function 'item' into the expression at the
        cursor and puts the cursor before its closing parenthesis. The
        selected text becomes its argument
        """
        # Line breaks of the selected text are paragraph separators
        selected = self._ui.expressionEdit.textCursor().selectedText() \
                   .replace(" ", "\n")
        self.__insert(f"{item.data(NAME_ROLE)}({selected})", 1)

    def accept(self) -> None:
        """
        Overrided accept() from QDialog: the channel is checked at once, it is
        not accepted if it cannot be saved
        """
        self.check()
        if self.can_save():
            super().accept()

class ComputedChannelsDialog(QDialog):
    """
    Computed channels of a mode with their statuses in the opened file. The
    channels are added, edited, duplicated and removed in the dialog, the
    changes are taken by channels() after it is accepted
    """

    # pylint: disable-next=too-many-arguments,too-many-positional-arguments
    def __init__(self,
                 channels: list[ComputedChannel],
                 plotter: "BasePlotter | None",
                 hold: bool,
                 mode_name: str,
                 parent: QWidget | None = None) -> None:
        """
        :param channels: Computed channels of the mode
        :param plotter: Plotter of the opened file, None if no file is opened
        :param hold: Values are held between the samples by the checks of
            the channels, otherwise they are interpolated
        :param mode_name: Name of the mode
        """
        super().__init__(parent)
        self._ui = Ui_ComputedChannelsDialog()
        self._ui.setupUi(self)
        self._channels = list(channels)
        self._plotter = plotter
        self._hold = hold

        self._ui.modeLabel.setText(
            f"Computed channels of {mode_name} mode. " +
            ("The statuses are for the opened file." if plotter else
             "No file is opened: only the syntax is checked.")
        )
        header = self._ui.channelTable.horizontalHeader()
        for column in (0, 1):
            header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(False)
        self._ui.channelTable.setColumnWidth(3, 220)

        self._ui.addButton.clicked.connect(self.add_channel)
        self._ui.editButton.clicked.connect(self.edit_channel)
        self._ui.duplicateButton.clicked.connect(self.duplicate_channels)
        self._ui.removeButton.clicked.connect(self.remove_channels)
        self._ui.channelTable.cellDoubleClicked.connect(self.edit_channel)
        self._ui.channelTable.itemSelectionChanged.connect(
            self.__update_buttons
        )
        self.__fill([])

    def channels(self) -> list[ComputedChannel]:
        """
        Gets the computed channels with the changes of the dialog
        """
        return list(self._channels)

    def statuses(self) -> list[str]:
        """
        Gets the statuses of the channels: STATUS_OK if the channel is
        available in the opened file, otherwise why it is not. Without an
        opened file only the names and the syntax are checked, see
        offline_statuses()
        """
        if self._plotter is None:
            return offline_statuses(self._channels)
        resolved = self._plotter.resolve_computed(self._channels)
        return [resolved[channel.name].error or STATUS_OK
                for channel in self._channels]

    def selected_rows(self) -> list[int]:
        """
        Gets the selected rows in ascending order
        """
        return sorted(index.row() for index in
                      self._ui.channelTable.selectionModel().selectedRows())

    def __fill(self, selected: list[int]) -> None:
        """
        Shows the channels with their statuses and selects the rows
        'selected'
        """
        table = self._ui.channelTable
        table.setRowCount(len(self._channels))
        for row, (channel, status) in enumerate(zip(self._channels,
                                                    self.statuses())):
            items = [QTableWidgetItem(text) for text in
                     (channel.name, channel.unit, channel.expression, status)]
            items[2].setToolTip(channel.expression)
            items[3].setToolTip(status)
            if status == STATUS_OK:
                color = OK_COLOR
            elif status == STATUS_NO_FILE:
                color = NO_FILE_COLOR
            else:
                color = ERROR_COLOR
            items[3].setForeground(QBrush(QColor(color)))
            if channel.description:
                items[0].setToolTip(channel.description)
            for column, item in enumerate(items):
                table.setItem(row, column, item)
        self.select_rows(selected)

    def select_rows(self, rows: list[int]) -> None:
        """
        Selects the channels in 'rows' instead of the selected ones
        """
        table = self._ui.channelTable
        model = table.selectionModel()
        model.clearSelection()
        for row in rows:
            model.select(table.model().index(row, 0),
                         QItemSelectionModel.SelectionFlag.Select |
                         QItemSelectionModel.SelectionFlag.Rows)
        if rows:
            table.setCurrentCell(rows[0], 0,
                                 QItemSelectionModel.SelectionFlag.NoUpdate)
        self.__update_buttons()

    @pyqtSlot()
    def __update_buttons(self) -> None:
        """
        Enables the buttons of the selected channels: Edit for one channel,
        Duplicate and Remove for any
        """
        count = len(self.selected_rows())
        self._ui.editButton.setEnabled(count == 1)
        self._ui.duplicateButton.setEnabled(count > 0)
        self._ui.removeButton.setEnabled(count > 0)

    def __edit(self,
               channel: ComputedChannel | None,
               others: list[ComputedChannel]) -> ComputedChannel | None:
        """
        Edits 'channel' (a new one if None) among the 'others' in the editor.
        Gets the edited channel, None if the editor is cancelled
        """
        editor = ComputedChannelEditor(channel, others, self._plotter,
                                       self._hold, self)
        if editor.exec() == QDialog.DialogCode.Accepted:
            return editor.channel()
        return None

    @pyqtSlot()
    def add_channel(self) -> None:
        """
        Adds a channel defined in the editor to the end
        """
        channel = self.__edit(None, self._channels)
        if channel is not None:
            self._channels.append(channel)
            self.__fill([len(self._channels) - 1])

    @pyqtSlot()
    def edit_channel(self) -> None:
        """
        Edits the selected channel in the editor
        """
        rows = self.selected_rows()
        if len(rows) != 1:
            return
        row = rows[0]
        channel = self.__edit(self._channels[row],
                              self._channels[:row] + self._channels[row + 1:])
        if channel is not None:
            self._channels[row] = channel
            self.__fill([row])

    @pyqtSlot()
    def duplicate_channels(self) -> None:
        """
        Inserts the copies of the selected channels after them with unique
        names: "<name>_copy", "<name>_copy2", …
        """
        taken = {channel.name for channel in self._channels}
        selected = []
        for row in reversed(self.selected_rows()):
            channel = self._channels[row]
            name = _unique_name(channel.name, taken, "_copy")
            taken.add(name)
            self._channels.insert(row + 1, ComputedChannel(
                name, channel.expression, channel.unit, channel.description
            ))
            selected = [row + 1] + [idx + 1 for idx in selected]
        self.__fill(selected)

    @pyqtSlot()
    def remove_channels(self) -> None:
        """
        Removes the selected channels, the next channel gets selected
        """
        rows = self.selected_rows()
        if not rows:
            return
        for row in reversed(rows):
            del self._channels[row]
        self.__fill([min(rows[0], len(self._channels) - 1)]
                    if self._channels else [])
