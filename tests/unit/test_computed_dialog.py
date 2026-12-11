""" Unit-tests for computed_dialog.py: the dialogs of computed channels """

import re

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QListWidget

from plotter import ComputedChannel, SimpleCsvPlotter

# modules under test
from computed_dialog import CHECK_DELAY_MS, NAME_ROLE, STATUS_NO_FILE, \
                            STATUS_OK, ComputedChannelEditor, \
                            ComputedChannelsDialog, offline_statuses

from .plotter.test_plotter import RX, TX, open_example_dump

# Id and Iq sampled at different times
CURRENTS = ("timestamp;Id;Iq;Motor.Id\n"
            "0;3;4;1\n"
            "1;6;;2\n"
            "2;9;12;3\n"
            "3;12;;4\n"
            "4;15;20;5\n")

CHANNELS = [
    ComputedChannel("Current", "hypot({Id}, {Iq})", "A", "Current magnitude"),
    ComputedChannel("Bad", "{Nope} * 2"),
    ComputedChannel("Syntax", "sin({Id}"),
    ComputedChannel("Double", "{Current} * 2"),
]

@pytest.fixture(name="plotter")
def fixture_plotter(tmp_path) -> SimpleCsvPlotter:
    """
    Opened CSV file with the columns Id, Iq and Motor.Id
    """
    path = tmp_path / "currents.csv"
    path.write_text(CURRENTS, encoding="utf-8")
    plotter = SimpleCsvPlotter(path, ";", "timestamp", {})
    plotter.open()
    return plotter

def make_editor(qtbot, channel=None, others=(), plotter=None,
                hold=False) -> ComputedChannelEditor:
    """
    Creates a shown editor of 'channel' among 'others'
    """
    editor = ComputedChannelEditor(channel, list(others), plotter, hold)
    qtbot.addWidget(editor)
    editor.show()
    qtbot.waitExposed(editor)
    return editor

def ui(dialog):
    """
    Gets the widgets of 'dialog'
    """
    return dialog._ui # pylint: disable=protected-access

def ok_enabled(editor: ComputedChannelEditor) -> bool:
    """
    Checks that OK of the editor is enabled
    """
    return ui(editor).buttonBox.button(
        QDialogButtonBox.StandardButton.Ok
    ).isEnabled()

def status(editor: ComputedChannelEditor) -> str:
    """
    Gets the plain text of the status of the expression
    """
    return re.sub(r"<[^>]+>", "", ui(editor).statusLabel.text()) \
           .replace("&gt;", ">").replace("&lt;", "<").replace("&#x27;", "'") \
           .replace("&amp;", "&")

def set_expression(editor: ComputedChannelEditor, text: str) -> None:
    """
    Replaces the expression of 'editor' with 'text' and checks it at once
    """
    ui(editor).expressionEdit.setPlainText(text)
    editor.check()

def double_click(qtbot, list_widget: QListWidget, text: str) -> None:
    """
    Double clicks the item of 'list_widget' starting with 'text'
    """
    items = [list_widget.item(row) for row in range(list_widget.count())
             if list_widget.item(row).text().startswith(text)]
    assert len(items) == 1, text
    list_widget.scrollToItem(items[0])
    double_click_at(qtbot, list_widget,
                    list_widget.visualItemRect(items[0]).center())

def double_click_at(qtbot, view, pos) -> None:
    """
    Double clicks the item view 'view' at 'pos': an item view handles a
    double click after a click at the same item
    """
    qtbot.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=pos)
    qtbot.mouseDClick(view.viewport(), Qt.MouseButton.LeftButton, pos=pos)

def cursor_position(editor: ComputedChannelEditor) -> int:
    """
    Gets the position of the cursor in the expression
    """
    return ui(editor).expressionEdit.textCursor().position()

def test_editor_new_without_file(qtbot):
    """
    Unit-test for the editor of a new channel without an opened file

    Step 0: Check that the empty channel cannot be saved: the name is asked
        for and the expression is empty
    Step 1: Enter a name and an expression and check that the channel can be
        saved, while the references are not checked and Check is disabled
    Step 2: Check that the edited channel has the entered values without
        the spaces around
    """
    editor = make_editor(qtbot)
    assert not ok_enabled(editor)
    assert ui(editor).nameStatusLabel.text() == \
           "Enter the name of the channel"
    assert status(editor) == "Error at 1: empty expression"

    ui(editor).nameEdit.setText(" Power ")
    ui(editor).unitEdit.setText("W ")
    ui(editor).descriptionEdit.setText(" Electrical power")
    set_expression(editor, " {U} * {I}\n")
    assert ok_enabled(editor)
    assert ui(editor).nameStatusLabel.text() == ""
    assert status(editor) == \
           "OK: no file opened, the references are not checked"
    assert not ui(editor).checkButton.isEnabled()
    assert editor.channel() == ComputedChannel("Power", "{U} * {I}", "W",
                                               "Electrical power")

@pytest.mark.parametrize("name, error", [
    ("", "Enter the name of the channel"),
    ("1x", "Invalid name: use letters, digits, '_' and '.', start with "
           "a letter or '_'"),
    ("x y", "Invalid name"),
    ("Bad", "A computed channel with this name already exists"),
    ("Iq", "A signal of the opened file has this name"),
    ("Motor.Id", "A signal of the opened file has this name"),
    ("Current", None),
    ("Motor.Current_2", None),
])
def test_editor_name_checks(name, error, plotter, qtbot):
    """
    Unit-test for the checks of the name in the editor

    Check that the name matches the pattern, is unique among the other
    channels of the mode and differs from the signals of the opened file.
    The edited channel may keep its name. OK is disabled with an invalid
    name
    """
    editor = make_editor(qtbot, CHANNELS[0], CHANNELS[1:], plotter)
    ui(editor).nameEdit.setText(name)
    editor.check()
    assert editor.name_error() == error or \
           editor.name_error().startswith(error)
    assert ui(editor).nameStatusLabel.text() == (editor.name_error() or "")
    assert ok_enabled(editor) == (error is None)

def test_editor_live_check(plotter, qtbot):
    """
    Unit-test for the check of the expression while it is typed

    Step 0: Type an expression and check that the status is updated
        CHECK_DELAY_MS after the last change
    Step 1: Check the statuses of an unknown name (a syntax error with its
        position, OK disabled), an unknown reference (a warning, OK enabled),
        full names of signals and computed channels and a cycle
    """
    editor = make_editor(qtbot, None, CHANNELS, plotter)
    ui(editor).nameEdit.setText("Sum")
    editor.check()
    # pylint: disable-next=protected-access
    assert editor._timer.interval() == CHECK_DELAY_MS == 300
    qtbot.keyClicks(ui(editor).expressionEdit, "{Id} + x")
    assert status(editor) == "Error at 1: empty expression"
    qtbot.waitUntil(lambda: "unknown name 'x'" in status(editor),
                    timeout=2000)
    assert status(editor) == "Error at 8: unknown name 'x', signals are " \
                             "referenced in braces: {x}"
    assert not ok_enabled(editor)

    set_expression(editor, "{Id} + {Nope}")
    assert status(editor) == "Warning at 8: {Nope} not found. The channel " \
                             "can be saved, but it is unavailable in the " \
                             "opened file"
    assert ok_enabled(editor)
    set_expression(editor, "{Id} * {Iq} + {Motor.Id}")
    assert status(editor) == "OK"
    set_expression(editor, "sqrt({Id} {Iq})")
    assert status(editor).startswith("Error at ")
    assert not ok_enabled(editor)

    exact = make_editor(qtbot, None, [ComputedChannel("A.Id", "{Iq}")],
                        plotter)
    ui(exact).nameEdit.setText("x")
    set_expression(exact, "{Id} * 2 + {A.Id}")
    assert status(exact) == "OK"
    cycle = make_editor(qtbot, CHANNELS[0], CHANNELS[1:], plotter)
    set_expression(cycle, "{Double} + 1")
    assert status(cycle) == "Warning: cycle: Current → Double → Current. " \
                            "The channel can be saved, but it is " \
                            "unavailable in the opened file"
    assert ok_enabled(cycle)

def test_editor_ambiguous_reference(tmp_path, qtbot):
    """
    Unit-test for the status of an ambiguous reference in the editor

    Check that the candidates are listed
    """
    plotter = open_example_dump(tmp_path)
    editor = make_editor(qtbot, None, [], plotter)
    ui(editor).nameEdit.setText("x")
    set_expression(editor, "2 * {Signal2} + {PDU2.GE0}")
    assert status(editor) == "Warning at 5: {Signal2} not found; " \
                             "{PDU2.GE0} not found. The channel can be " \
                             "saved, but it is unavailable in the opened file"
    set_expression(editor, "{RxSignal1} + {GE0.ExampleMessageRx.RxSignal2}")
    assert status(editor) == "OK"
    other = ComputedChannel("Other.RxSignal1", "{TxSignal1}")
    editor_two = make_editor(qtbot, None, [other], plotter)
    ui(editor_two).nameEdit.setText("x")
    set_expression(editor_two, "{RxSignal1}")
    assert status(editor_two) == (
        f"Warning at 1: {{RxSignal1}} is ambiguous: Other.RxSignal1, "
        f"{RX}RxSignal1. The channel can be saved, but it is unavailable in "
        f"the opened file"
    )

def test_editor_go_to_error(plotter, qtbot):
    """
    Unit-test for the link of the status to the error

    Check that the status of an error links to its position and the link
    moves the cursor of the expression there
    """
    editor = make_editor(qtbot, None, [], plotter)
    set_expression(editor, "{Id} +\n  foo({Iq})")
    assert status(editor) == "Error at 10: unknown function 'foo'"
    link = re.search(r'href="([^"]+)"', ui(editor).statusLabel.text())
    assert link.group(1) == "#9"
    ui(editor).statusLabel.linkActivated.emit(link.group(1))
    assert cursor_position(editor) == 9

def test_editor_insert_signal(tmp_path, qtbot):
    """
    Unit-test for the list of the signals of the editor

    Step 0: Check that the list has the other computed channels in italics
        with "ƒ " first, then the decoded signals
    Step 1: Double click a signal and a computed channel and check that their
        references by the shortest unique suffixes are inserted at the cursor
    Step 2: Filter the list and check that only the matching names are shown
    """
    plotter = open_example_dump(tmp_path)
    editor = make_editor(qtbot, None, [ComputedChannel("Sum", "{TxSignal1}")],
                         plotter)
    signals = ui(editor).signalList
    names = [signals.item(row).text() for row in range(signals.count())]
    assert names == ["ƒ Sum"] + sorted(plotter.source_vars)
    assert signals.item(0).font().italic()
    assert not signals.item(1).font().italic()

    set_expression(editor, " * 2")
    double_click(qtbot, signals, RX + "RxSignal1")
    assert ui(editor).expressionEdit.toPlainText() == \
           "{ExampleMessageRx.RxSignal1} * 2"
    cursor = ui(editor).expressionEdit.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    ui(editor).expressionEdit.setTextCursor(cursor)
    ui(editor).expressionEdit.insertPlainText(" + ")
    double_click(qtbot, signals, "ƒ Sum")
    assert ui(editor).expressionEdit.toPlainText() == \
           "{ExampleMessageRx.RxSignal1} * 2 + {Sum}"
    editor.check()
    assert status(editor) == "OK"

    qtbot.keyClicks(ui(editor).signalFilterEdit, "tx signal1")
    shown = [signals.item(row).data(NAME_ROLE) for row in
             range(signals.count()) if not signals.item(row).isHidden()]
    assert shown == [TX + "TxSignal1"]
    ui(editor).signalFilterEdit.clear()
    assert not any(signals.item(row).isHidden()
                   for row in range(signals.count()))

def test_editor_insert_function(qtbot):
    """
    Unit-test for the list of the functions of the editor

    Step 0: Check that each function is listed with its signature and its
        description
    Step 1: Double click a function and check that its call is inserted with
        the cursor between the parentheses
    Step 2: Select a part of the expression, double click a function and
        check that the part becomes its argument
    """
    editor = make_editor(qtbot)
    functions = ui(editor).functionList
    assert functions.count() == 30
    assert functions.item(13).text() == \
           "hypot(x, y) — Length of the vector (x, y): √(x² + y²)"

    ui(editor).expressionEdit.setFocus()
    qtbot.keyClicks(ui(editor).expressionEdit, "2 * ")
    double_click(qtbot, functions, "hypot(")
    assert ui(editor).expressionEdit.toPlainText() == "2 * hypot()"
    assert cursor_position(editor) == 10
    qtbot.keyClicks(ui(editor).expressionEdit, "{Id}, {Iq}")
    assert ui(editor).expressionEdit.toPlainText() == \
           "2 * hypot({Id}, {Iq})"

    cursor = ui(editor).expressionEdit.textCursor()
    cursor.setPosition(4)
    cursor.setPosition(21, cursor.MoveMode.KeepAnchor)
    ui(editor).expressionEdit.setTextCursor(cursor)
    double_click(qtbot, functions, "mavg(")
    assert ui(editor).expressionEdit.toPlainText() == \
           "2 * mavg(hypot({Id}, {Iq}))"
    assert cursor_position(editor) == 26

def test_editor_check_button(plotter, qtbot):
    """
    Unit-test for the Check button of the editor

    Step 0: Check that the channel is computed with the other channels of
        the dialog, which are not set in the plotter: the number of samples
        and the time range are shown
    Step 1: Check that the errors of the computation and of the references
        are shown
    Step 2: Check that a change of the expression clears the result
    """
    editor = make_editor(qtbot, None, CHANNELS, plotter, hold=True)
    set_expression(editor, "{Current} - {Id}")
    qtbot.mouseClick(ui(editor).checkButton, Qt.MouseButton.LeftButton)
    assert ui(editor).checkLabel.text() == "5 samples from 0 to 4"

    set_expression(editor, "der({Iq}) + {Id}")
    ui(editor).checkButton.click()
    assert ui(editor).checkLabel.text() == "3 samples from 2 to 4"
    set_expression(editor, "{Id} + shift({Id}, 10)")
    ui(editor).checkButton.click()
    assert ui(editor).checkLabel.text() == "Error: no common time range"
    set_expression(editor, "{Bad} + 1")
    ui(editor).checkButton.click()
    assert ui(editor).checkLabel.text() == \
           "Error: depends on unavailable channel 'Bad'"

    qtbot.keyClicks(ui(editor).expressionEdit, " ")
    assert ui(editor).checkLabel.text() == ""

def test_editor_accept(plotter, qtbot):
    """
    Unit-test for accepting the editor

    Check that the channel is checked at once when OK is pressed: it is not
    accepted with an invalid name or a syntax error, it is accepted with an
    unresolved reference
    """
    editor = make_editor(qtbot, CHANNELS[0], CHANNELS[1:], plotter)
    ui(editor).nameEdit.setText("Bad")
    editor.accept()
    assert editor.isVisible()
    ui(editor).nameEdit.setText("Current2")
    ui(editor).expressionEdit.setPlainText("{Id} +")
    editor.accept()
    assert editor.isVisible()
    ui(editor).expressionEdit.setPlainText("{Id} + {Nope}")
    editor.accept()
    assert not editor.isVisible()
    assert editor.result() == QDialog.DialogCode.Accepted
    assert editor.channel() == ComputedChannel(
        "Current2", "{Id} + {Nope}", "A", "Current magnitude"
    )

def test_offline_statuses():
    """
    Unit-test for the statuses of channels without an opened file

    Check that invalid and duplicate names and syntax errors are reported,
    the other channels are "no file opened"
    """
    assert offline_statuses(CHANNELS + [ComputedChannel("1x", "{a}"),
                                        ComputedChannel("Bad", "{b}")]) == [
        STATUS_NO_FILE, "duplicate name",
        "syntax error at 4: '(' was never closed", STATUS_NO_FILE,
        "invalid name", "duplicate name",
    ]

def make_manager(qtbot, channels, plotter=None) -> ComputedChannelsDialog:
    """
    Creates a shown dialog of 'channels'
    """
    dialog = ComputedChannelsDialog(channels, plotter, False,
                                    "Simple CSV reader")
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitExposed(dialog)
    return dialog

def table_rows(dialog: ComputedChannelsDialog) -> list[list[str]]:
    """
    Gets the texts of the table of the channels of 'dialog'
    """
    table = ui(dialog).channelTable
    return [[table.item(row, column).text() for column in range(4)]
            for row in range(table.rowCount())]

def test_manager_statuses(plotter, qtbot):
    """
    Unit-test for the statuses of the channels in the dialog

    Step 0: Check that the table shows the name, the unit, the expression
        and the status of each channel in the opened file
    Step 1: Check that without an opened file only the syntax is checked
    """
    dialog = make_manager(qtbot, CHANNELS, plotter)
    assert table_rows(dialog) == [
        ["Current", "A", "hypot({Id}, {Iq})", STATUS_OK],
        ["Bad", "", "{Nope} * 2", "{Nope} not found"],
        ["Syntax", "", "sin({Id}", "syntax error at 4: '(' was never closed"],
        ["Double", "", "{Current} * 2", STATUS_OK],
    ]
    assert ui(dialog).modeLabel.text() == \
           "Computed channels of Simple CSV reader mode. The statuses are " \
           "for the opened file."
    assert dialog.channels() == CHANNELS

    dialog = make_manager(qtbot, CHANNELS)
    assert [row[3] for row in table_rows(dialog)] == [
        STATUS_NO_FILE, STATUS_NO_FILE,
        "syntax error at 4: '(' was never closed", STATUS_NO_FILE,
    ]
    assert "No file is opened" in ui(dialog).modeLabel.text()

# pylint: disable-next=too-few-public-methods
class FakeEditor:
    """
    Replacement of exec() of the editor: records the edited channels and
    their other channels, enters 'values' into the editor and accepts it or
    cancels it
    """

    def __init__(self, monkeypatch) -> None:
        self.calls: list[tuple] = []
        self.values: dict[str, str] = {}
        self.accept = True
        fake = self
        def exec_editor(editor):
            # pylint: disable=protected-access
            fake.calls.append((editor.channel(), list(editor._others)))
            for field, value in fake.values.items():
                widget = getattr(editor._ui, field)
                if field == "expressionEdit":
                    widget.setPlainText(value)
                else:
                    widget.setText(value)
            if fake.accept:
                editor.accept()
            else:
                editor.reject()
            return QDialog.DialogCode(editor.result())
        monkeypatch.setattr(ComputedChannelEditor, "exec", exec_editor)

def select_rows(dialog: ComputedChannelsDialog, rows: list[int]) -> None:
    """
    Selects 'rows' of the table of 'dialog'
    """
    dialog.select_rows(rows)

def test_manager_add_edit(plotter, qtbot, monkeypatch):
    """
    Unit-test for adding and editing channels in the dialog

    Step 0: Check that only Add is enabled without a selection
    Step 1: Add a channel and check that the editor gets no channel and all
        channels as the others, the new channel is added to the end with its
        status and selected
    Step 2: Cancel adding and check that nothing is changed
    Step 3: Double click a channel and check that the editor gets it and the
        other channels, the channel is replaced
    Step 4: Check that the channels passed to the dialog are not changed
    """
    channels = list(CHANNELS)
    dialog = make_manager(qtbot, channels, plotter)
    fake = FakeEditor(monkeypatch)
    buttons = ui(dialog)
    assert buttons.addButton.isEnabled()
    assert not buttons.editButton.isEnabled()
    assert not buttons.duplicateButton.isEnabled()
    assert not buttons.removeButton.isEnabled()

    fake.values = {"nameEdit": "Power", "unitEdit": "W",
                   "expressionEdit": "{Id} * {Iq}"}
    qtbot.mouseClick(buttons.addButton, Qt.MouseButton.LeftButton)
    assert fake.calls == [(ComputedChannel("", ""), CHANNELS)]
    assert table_rows(dialog)[-1] == ["Power", "W", "{Id} * {Iq}", STATUS_OK]
    assert dialog.selected_rows() == [4]
    assert buttons.editButton.isEnabled()

    fake.accept = False
    buttons.addButton.click()
    assert len(dialog.channels()) == 5

    fake.accept = True
    fake.values = {"expressionEdit": "{Current} * 3"}
    table = buttons.channelTable
    double_click_at(qtbot, table,
                    table.visualItemRect(table.item(3, 2)).center())
    assert fake.calls[-1] == (CHANNELS[3], CHANNELS[:3] + [
        ComputedChannel("Power", "{Id} * {Iq}", "W")
    ])
    assert dialog.channels()[3] == ComputedChannel("Double", "{Current} * 3")
    assert table_rows(dialog)[3] == ["Double", "", "{Current} * 3", STATUS_OK]
    assert dialog.selected_rows() == [3]

    fake.values = {"nameEdit": "Syntax2", "expressionEdit": "{Id}"}
    select_rows(dialog, [2])
    buttons.editButton.click()
    assert table_rows(dialog)[2] == ["Syntax2", "", "{Id}", STATUS_OK]
    assert channels == CHANNELS

def test_manager_duplicate_remove(plotter, qtbot):
    """
    Unit-test for duplicating and removing channels in the dialog

    Step 0: Duplicate two channels and check that the copies with unique
        names follow them and are selected
    Step 1: Duplicate a channel again and check that the next free name is
        used
    Step 2: Remove two channels and check that the next channel is selected,
        removing the last channel selects the previous one
    """
    dialog = make_manager(qtbot, CHANNELS, plotter)
    buttons = ui(dialog)
    select_rows(dialog, [0, 3])
    assert not buttons.editButton.isEnabled()
    assert buttons.duplicateButton.isEnabled()
    buttons.duplicateButton.click()
    assert [channel.name for channel in dialog.channels()] == [
        "Current", "Current_copy", "Bad", "Syntax", "Double", "Double_copy"
    ]
    assert dialog.channels()[1] == ComputedChannel(
        "Current_copy", "hypot({Id}, {Iq})", "A", "Current magnitude"
    )
    assert dialog.selected_rows() == [1, 5]

    select_rows(dialog, [0])
    buttons.duplicateButton.click()
    assert [channel.name for channel in dialog.channels()][:3] == [
        "Current", "Current_copy2", "Current_copy"
    ]

    select_rows(dialog, [1, 3])
    buttons.removeButton.click()
    assert [channel.name for channel in dialog.channels()] == [
        "Current", "Current_copy", "Syntax", "Double", "Double_copy"
    ]
    assert dialog.selected_rows() == [1]
    select_rows(dialog, [4])
    buttons.removeButton.click()
    assert dialog.selected_rows() == [3]
    select_rows(dialog, [0, 1, 2, 3])
    buttons.removeButton.click()
    assert not dialog.channels()
    assert table_rows(dialog) == []
    assert not buttons.removeButton.isEnabled()
