""" Unit-tests for the cursor tool of the plot window with the signal panel """

import math

import pandas as pd

from plotter import PlotWindow

from .mpl_events import drag_cursor, enable_cursor, key_event, mouse_event

def cursor_plot_set() -> list[list[pd.DataFrame]]:
    """
    Gets a plot set of a slow signal sampled every 10 and a fast one sampled
    every 4 on the same axes
    """
    return [[
        pd.DataFrame({"timestamp": [0, 10, 20, 30, 40],
                      "slow": [0, 1, 2, 3, 4]}),
        pd.DataFrame({"timestamp": list(range(0, 41, 4)),
                      "fast": list(range(11))}),
    ]]

def readings(pwin: PlotWindow) -> tuple[str, str, list[str]]:
    """
    Gets X and Y of the C1 row of the cursor readings and the values of the
    list of the panel of 'pwin'
    """
    row = pwin.panel.cursor_rows["c1"]
    return (row.x.text(), row.y.text(),
            [pwin.panel.item(idx).text(1) for idx in range(len(pwin.signals))])

def cursor_line_pos(cursor) -> float:
    """
    Gets the position of the drawn cursor line
    """
    # pylint: disable-next=protected-access
    return cursor._vlines[0].get_xdata()[0]

def test_cursor_snaps_to_selected(make_plot_window):
    """
    Unit-test for snapping the cursor to the samples of the selected signal

    Step 0: Instantiate a PlotWindow, enable the cursor and check that there
        are no readings while the mouse moves without a press
    Step 1: Place the cursor near 13 and check that it snaps to the nearest
        sample of the slow signal selected by default
    Step 2: Select the fast signal and check that the cursor stays in place
    Step 3: Place the cursor near 13 again and check that it snaps to the
        nearest sample of the fast signal
    """
    pwin = make_plot_window(cursor_plot_set())
    cursor = enable_cursor(pwin)
    mouse_event(pwin, "motion_notify_event", 13.0, button=None)
    assert readings(pwin) == ("—", "—", ["", ""])
    assert not cursor.placed

    drag_cursor(pwin, [13.0])
    assert cursor.placed
    assert cursor.pos == 10.0
    assert cursor_line_pos(cursor) == 10.0
    assert readings(pwin) == ("10", "1", ["1", "2.5"])

    pwin.panel.select(1)
    assert cursor.pos == 10.0
    assert readings(pwin) == ("10", "2.5", ["1", "2.5"])

    drag_cursor(pwin, [13.0])
    assert cursor.pos == 12.0
    assert readings(pwin) == ("12", "3", ["1.2", "3"])

def test_cursor_steps(make_plot_window):
    """
    Unit-test for moving the cursor by the arrow keys

    Step 0: Instantiate a PlotWindow and place the cursor at 10
    Step 1: Press Right, Right, Left and check that the cursor moves by the
        samples of the selected slow signal
    Step 2: Select the fast signal and check that the next steps go to the
        neighbouring samples of the fast signal
    Step 3: Check that the cursor does not move beyond the last sample
    """
    pwin = make_plot_window(cursor_plot_set(), time_unit="s")
    cursor = enable_cursor(pwin)
    drag_cursor(pwin, [9.0])
    assert cursor.pos == 10.0

    for key, expected in (("right", 20.0), ("right", 30.0), ("left", 20.0)):
        key_event(pwin, key)
        assert cursor.pos == expected
        assert cursor_line_pos(cursor) == expected
    assert readings(pwin)[0] == "20.000000 s"

    pwin.panel.select(1)
    assert cursor.pos == 20.0
    for key, expected in (("right", 24.0), ("left", 20.0), ("left", 16.0),
                          ("left", 12.0)):
        key_event(pwin, key)
        assert cursor.pos == expected
    assert readings(pwin) == ("12.000000 s", "3", ["1.2", "3"])

    pwin.panel.select(0)
    key_event(pwin, "right")
    assert cursor.pos == 20.0
    key_event(pwin, "left")
    assert cursor.pos == 10.0
    for _ in range(5):
        key_event(pwin, "right")
    assert cursor.pos == 40.0

def test_cursor_between_samples_after_selection(make_plot_window):
    """
    Unit-test for the steps of the cursor placed between the samples of the
    newly selected signal

    Step 0: Place the cursor at a sample of the fast signal between the
        samples of the slow one
    Step 1: Select the slow signal and check that Right goes to its next
        sample
    Step 2: Go back to 24 by the fast signal, select the slow one and check
        that Left goes to its previous sample
    """
    pwin = make_plot_window(cursor_plot_set())
    pwin.panel.select(1)
    cursor = enable_cursor(pwin)
    drag_cursor(pwin, [24.0])
    assert cursor.pos == 24.0

    pwin.panel.select(0)
    key_event(pwin, "right")
    assert cursor.pos == 30.0

    pwin.panel.select(1)
    for expected in (28.0, 24.0):
        key_event(pwin, "left")
        assert cursor.pos == expected
    pwin.panel.select(0)
    key_event(pwin, "left")
    assert cursor.pos == 20.0

def test_cursor_readings_while_dragging(make_plot_window):
    """
    Unit-test for the readings while the cursor is dragged

    Step 0: Instantiate a PlotWindow with "steps" drawstyle
    Step 1: Press the mouse and move it without releasing
    Step 2: Check that the readings follow the snapped cursor position before
        the release
    Step 3: Release the mouse and check that the cursor is placed there
    Step 4: Disable the cursor and check that the readings are cleared
    """
    pwin = make_plot_window(cursor_plot_set(), drawstyle="steps")
    cursor = enable_cursor(pwin)

    mouse_event(pwin, "button_press_event", 2.0)
    assert not cursor.placed
    assert readings(pwin) == ("0", "0", ["0", "0"])
    for pos, expected in ((18.0, ("20", "2", ["2", "5"])),
                          (27.0, ("30", "3", ["3", "7"]))):
        mouse_event(pwin, "motion_notify_event", pos, button=None)
        assert not cursor.placed
        assert readings(pwin) == expected

    mouse_event(pwin, "button_release_event", 27.0)
    assert cursor.placed and cursor.pos == 30.0
    mouse_event(pwin, "motion_notify_event", 3.0, button=None)
    assert cursor.pos == 30.0

    # pylint: disable-next=protected-access
    pwin.toolbar._actions["_cursor"].trigger()
    assert readings(pwin) == ("—", "—", ["", ""])
    assert math.isnan(pwin.toolbar.tooldata.cursor_pos)
