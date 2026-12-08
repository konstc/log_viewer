""" Unit-tests for the cursor tool of the plot window with the signal panel """

import math

from matplotlib.backend_bases import MouseButton, MouseEvent
from matplotlib.colors import to_rgba
import pandas as pd
import pytest

from plotter import PlotWindow
from plotter.toolbar.cursor import GRAB_DISTANCE, second_cursor_style

from .mpl_events import drag_cursor, enable_cursor, key_event, mouse_event, \
                        toolbar_action

NAN = math.nan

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

def cursor_line_pos(cursor, number: int = 1) -> float:
    """
    Gets the position of the drawn line of the cursor 'number'
    """
    # pylint: disable-next=protected-access
    return cursor._lines[number][0].get_xdata()[0]

def nan_equal(actual: tuple, expected: tuple) -> bool:
    """
    Checks that the tuples are equal, NaN equal to NaN
    """
    return len(actual) == len(expected) and all(
        (isinstance(a, float) and isinstance(e, float) and
         math.isnan(a) and math.isnan(e)) or a == e
        for a, e in zip(actual, expected)
    )

def place(pwin: PlotWindow, pos1: float, pos2: float) -> None:
    """
    Places C1 at 'pos1' by the left button and C2 at 'pos2' by the right one
    """
    drag_cursor(pwin, [pos1])
    drag_cursor(pwin, [pos2], button=MouseButton.RIGHT)

def grab_limit(pwin: PlotWindow) -> float:
    """
    Gets the distance in figure pixels at which a press grabs a cursor
    """
    return GRAB_DISTANCE * pwin.canvas.device_pixel_ratio

def pixels_between(pwin: PlotWindow, x0: float, x1: float) -> float:
    """
    Gets the distance in figure pixels between the positions 'x0' and 'x1'
    on the X axis of the drawn 'pwin'
    """
    pwin.canvas.draw()
    ax = pwin.canvas.figure.axes[0]
    pixels = ax.transData.transform([(x0, 0.0), (x1, 0.0)])[:, 0]
    return abs(pixels[1] - pixels[0])

def test_cursor_snaps_to_selected(make_plot_window):
    """
    Unit-test for snapping the cursor to the samples of the selected signal

    Step 0: Instantiate a PlotWindow, enable the cursor and check that there
        are no readings while the mouse moves without a press
    Step 1: Place the cursor near 13 and check that it snaps to the nearest
        sample of the slow signal selected by default
    Step 2: Select the fast signal and check that the cursor stays in place
    Step 3: Place the cursor near 13 again (too far from its line to grab
        it) and check that it snaps to the nearest sample of the fast signal
    """
    pwin = make_plot_window(cursor_plot_set())
    cursor = enable_cursor(pwin)
    mouse_event(pwin, "motion_notify_event", 13.0, button=None)
    assert readings(pwin) == ("—", "—", ["", ""])
    assert not cursor.placed(1)

    drag_cursor(pwin, [13.0])
    assert cursor.placed(1) and not cursor.placed(2)
    assert nan_equal(cursor.positions, (10.0, NAN))
    assert cursor_line_pos(cursor) == 10.0
    assert readings(pwin) == ("10", "1", ["1", "2.5"])

    pwin.panel.select(1)
    assert cursor.positions[0] == 10.0
    assert readings(pwin) == ("10", "2.5", ["1", "2.5"])

    assert pixels_between(pwin, 10.0, 13.0) > grab_limit(pwin)
    drag_cursor(pwin, [13.0])
    assert cursor.positions[0] == 12.0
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
    assert cursor.positions[0] == 10.0

    for key, expected in (("right", 20.0), ("right", 30.0), ("left", 20.0)):
        key_event(pwin, key)
        assert cursor.positions[0] == expected
        assert cursor_line_pos(cursor) == expected
    assert readings(pwin)[0] == "20.000000 s"

    pwin.panel.select(1)
    assert cursor.positions[0] == 20.0
    for key, expected in (("right", 24.0), ("left", 20.0), ("left", 16.0),
                          ("left", 12.0)):
        key_event(pwin, key)
        assert cursor.positions[0] == expected
    assert readings(pwin) == ("12.000000 s", "3", ["1.2", "3"])

    pwin.panel.select(0)
    key_event(pwin, "right")
    assert cursor.positions[0] == 20.0
    key_event(pwin, "left")
    assert cursor.positions[0] == 10.0
    for _ in range(5):
        key_event(pwin, "right")
    assert cursor.positions[0] == 40.0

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
    assert cursor.positions[0] == 24.0

    pwin.panel.select(0)
    key_event(pwin, "right")
    assert cursor.positions[0] == 30.0

    pwin.panel.select(1)
    for expected in (28.0, 24.0):
        key_event(pwin, "left")
        assert cursor.positions[0] == expected
    pwin.panel.select(0)
    key_event(pwin, "left")
    assert cursor.positions[0] == 20.0

def test_cursor_readings_while_dragging(make_plot_window):
    """
    Unit-test for the readings while the cursor is dragged

    Step 0: Instantiate a PlotWindow with "steps" drawstyle
    Step 1: Press the mouse and move it without releasing
    Step 2: Check that the readings follow the snapped cursor position before
        the release
    Step 3: Release the mouse and check that the cursor is placed there
    Step 4: Disable the cursor mode and check that the cursor and the
        readings are kept
    Step 5: Press Esc and check that the readings are cleared
    """
    pwin = make_plot_window(cursor_plot_set(), drawstyle="steps")
    cursor = enable_cursor(pwin)

    mouse_event(pwin, "button_press_event", 2.0)
    assert cursor.dragging
    assert readings(pwin) == ("0", "0", ["0", "0"])
    for pos, expected in ((18.0, ("20", "2", ["2", "5"])),
                          (27.0, ("30", "3", ["3", "7"]))):
        mouse_event(pwin, "motion_notify_event", pos, button=None)
        assert cursor.dragging
        assert readings(pwin) == expected

    mouse_event(pwin, "button_release_event", 27.0)
    assert not cursor.dragging and cursor.positions[0] == 30.0
    mouse_event(pwin, "motion_notify_event", 3.0, button=None)
    assert cursor.positions[0] == 30.0

    toolbar_action(pwin, "_cursor").trigger()
    assert not cursor.mouse_enabled
    assert cursor.positions[0] == 30.0
    assert readings(pwin) == ("30", "3", ["3", "7"])
    assert pwin.toolbar.tooldata.cursor1_pos == 30.0

    key_event(pwin, "escape")
    assert readings(pwin) == ("—", "—", ["", ""])
    assert math.isnan(pwin.toolbar.tooldata.cursor1_pos)

@pytest.mark.parametrize("button, modifiers, expected", [
    (MouseButton.LEFT, None, (20.0, NAN)),
    (MouseButton.RIGHT, None, (NAN, 20.0)),
    (MouseButton.LEFT, ["shift"], (NAN, 20.0)),
    (MouseButton.RIGHT, ["shift"], (NAN, 20.0)),
    (MouseButton.MIDDLE, None, (NAN, NAN)),
])
def test_cursor_buttons(button, modifiers, expected, make_plot_window):
    """
    Unit-test for placing the cursors by the mouse buttons

    Check that the left button places C1, the right one or Shift+left
    places C2, the middle one places nothing, the placed cursor is active
    """
    pwin = make_plot_window(cursor_plot_set())
    cursor = enable_cursor(pwin)
    drag_cursor(pwin, [21.0], button=button, modifiers=modifiers)
    assert nan_equal(cursor.positions, expected)
    if not math.isnan(expected[1]):
        assert cursor.active_cursor == 2
    tooldata = pwin.toolbar.tooldata
    assert nan_equal((tooldata.cursor1_pos, tooldata.cursor2_pos), expected)

def test_cursor_signals(make_plot_window):
    """
    Unit-test for the signal of the changes of the cursors

    Check that cursors_changed of the toolbar is emitted with the positions,
    the active cursor and the dragging state on the press, the moves, the
    release, the keys, Lock and Clear
    """
    pwin = make_plot_window(cursor_plot_set())
    enable_cursor(pwin)
    emitted = []
    pwin.toolbar.cursors_changed.connect(
        lambda *args: emitted.append(tuple(args))
    )

    drag_cursor(pwin, [9.0, 19.0])
    drag_cursor(pwin, [31.0], button=MouseButton.RIGHT)
    key_event(pwin, "1")
    key_event(pwin, "right")
    toolbar_action(pwin, "_cursor_lock").trigger()
    key_event(pwin, "escape")
    expected = [
        (10.0, NAN, 1, True), (20.0, NAN, 1, True), (20.0, NAN, 1, False),
        (20.0, 30.0, 2, True), (20.0, 30.0, 2, False),
        (20.0, 30.0, 1, False), (30.0, 30.0, 1, False),
        (30.0, 30.0, 1, False),
        (NAN, NAN, 1, False),
    ]
    assert len(emitted) == len(expected)
    assert all(nan_equal(actual, wanted)
               for actual, wanted in zip(emitted, expected)), emitted

def test_cursor_grab(make_plot_window):
    """
    Unit-test for grabbing the placed cursors

    Step 0: Place C1 at 10 and C2 at 30
    Step 1: Press the left button near the C2 line, drag it to 20 and check
        that C2 is moved and becomes active, while C1 stays
    Step 2: Press the right button near the C1 line and check that C1 is
        grabbed by it
    Step 3: Press farther from a line and check that a new C1 is placed
    Step 4: Zoom out until the lines are nearer than the grab distance and
        check that the nearest of them is grabbed
    """
    pwin = make_plot_window(cursor_plot_set())
    cursor = enable_cursor(pwin)
    place(pwin, 10.0, 30.0)
    limit = grab_limit(pwin)
    key_event(pwin, "1")
    assert cursor.active_cursor == 1

    mouse_event(pwin, "button_press_event", 30.0, offset_px=0.6 * limit)
    assert cursor.active_cursor == 2 and cursor.dragging
    assert cursor.positions == (10.0, 30.0)
    mouse_event(pwin, "motion_notify_event", 21.0, button=None)
    mouse_event(pwin, "button_release_event", 21.0)
    assert cursor.positions == (10.0, 20.0)

    mouse_event(pwin, "button_press_event", 10.0, button=MouseButton.RIGHT,
                offset_px=-0.6 * limit)
    mouse_event(pwin, "button_release_event", 10.0, button=MouseButton.RIGHT)
    assert cursor.active_cursor == 1
    assert cursor.positions == (10.0, 20.0)

    # Not near a line, but nearer to the sample at 20 than to the next one
    assert pixels_between(pwin, 20.0, 25.0) > 1.4 * limit
    mouse_event(pwin, "button_press_event", 20.0, offset_px=1.4 * limit)
    mouse_event(pwin, "button_release_event", 20.0)
    assert cursor.positions == (20.0, 20.0)
    assert cursor.active_cursor == 1

    pwin.panel.select(1)
    place(pwin, 20.0, 24.0)
    ax = pwin.canvas.figure.axes[0]
    ax.set_xlim(-2000, 2000)
    pixels = ax.transData.transform([(20.0, 0), (24.0, 0)])[:, 0]
    assert pixels[1] - pixels[0] < limit
    for pos, offset, expected in ((24.0, 1.0, 2), (20.0, -1.0, 1)):
        mouse_event(pwin, "button_press_event", pos, offset_px=offset)
        mouse_event(pwin, "button_release_event", pos)
        assert cursor.active_cursor == expected
        assert cursor.positions == (20.0, 24.0)

def test_cursor_active_keys(make_plot_window):
    """
    Unit-test for choosing the active cursor by the keys

    Step 0: Place C1 and C2 and check that C2 is active as the last placed
    Step 1: Press 1 and check that Left/Right and the toolbar buttons move
        C1
    Step 2: Press 2 and check that they move C2
    Step 3: Remove the cursors, place C1 only and check that 2 keeps C1
        active
    """
    pwin = make_plot_window(cursor_plot_set())
    cursor = enable_cursor(pwin)
    place(pwin, 10.0, 30.0)
    assert cursor.active_cursor == 2
    assert pwin.toolbar.tooldata.active_cursor == 2

    key_event(pwin, "1")
    assert pwin.toolbar.tooldata.active_cursor == 1
    key_event(pwin, "right")
    toolbar_action(pwin, "_cursor_move_forward").trigger()
    assert cursor.positions == (30.0, 30.0)

    key_event(pwin, "2")
    key_event(pwin, "right")
    toolbar_action(pwin, "_cursor_move_back").trigger()
    toolbar_action(pwin, "_cursor_move_back").trigger()
    assert cursor.positions == (30.0, 20.0)

    key_event(pwin, "escape")
    drag_cursor(pwin, [10.0])
    key_event(pwin, "2")
    assert cursor.active_cursor == 1

def test_cursor_lock(make_plot_window):
    """
    Unit-test for moving the cursors locked together

    Step 0: Place C1 at 10 and C2 at 30, check that Lock is enabled and lock
        them
    Step 1: Step C2 to the right and check that C1 follows it, then check
        that the pair stops at the end of the data
    Step 2: Drag C1 beyond the allowed range and check that it stops where
        C2 is at the end, drag it to the start and check that Δt is kept
    Step 3: Unlock, place C2 at 30, select the fast signal, place C1 at 12,
        lock them and check that the active cursor snaps to the fast samples,
        while the other one keeps Δt = 18 without snapping
    Step 4: Press Esc and check that Lock is turned off
    """
    pwin = make_plot_window(cursor_plot_set())
    cursor = enable_cursor(pwin)
    lock = toolbar_action(pwin, "_cursor_lock")
    drag_cursor(pwin, [10.0])
    assert not lock.isEnabled()
    drag_cursor(pwin, [30.0], button=MouseButton.RIGHT)
    assert lock.isEnabled() and lock.isCheckable()
    lock.trigger()
    assert cursor.locked and lock.isChecked()

    key_event(pwin, "right")
    assert cursor.positions == (20.0, 40.0)
    key_event(pwin, "right")
    assert cursor.positions == (20.0, 40.0)

    drag_cursor(pwin, [20.0, 35.0])
    assert cursor.active_cursor == 1
    assert cursor.positions == (20.0, 40.0)
    drag_cursor(pwin, [20.0, 3.0])
    assert cursor.positions == (0.0, 20.0)
    key_event(pwin, "left")
    assert cursor.positions == (0.0, 20.0)

    lock.trigger()
    assert not cursor.locked
    drag_cursor(pwin, [30.0], button=MouseButton.RIGHT)
    pwin.panel.select(1)
    drag_cursor(pwin, [12.0])
    assert cursor.positions == (12.0, 30.0)
    lock.trigger()
    drag_cursor(pwin, [12.0, 16.0])
    assert cursor.positions == (16.0, 34.0)
    key_event(pwin, "right")
    assert cursor.positions == (20.0, 38.0)
    key_event(pwin, "right")
    assert cursor.positions == (20.0, 38.0)
    key_event(pwin, "2")
    key_event(pwin, "left")
    assert cursor.positions == (18.0, 36.0)
    assert pwin.toolbar.tooldata.active_cursor == 2

    key_event(pwin, "escape")
    assert not cursor.locked and not lock.isChecked()
    assert not lock.isEnabled()

def test_cursor_lock_bounds(make_plot_window):
    """
    Unit-test for the bounds of the locked cursors

    Check that the pair stops at the first and the last samples of all
    signals of the window, not of the selected one
    """
    plot_set = [[pd.DataFrame({"timestamp": [0, 10, 20], "a": [0, 1, 2]})],
                [pd.DataFrame({"timestamp": [-5, 5, 15, 25],
                               "b": [0, 1, 2, 3]})]]
    pwin = make_plot_window(plot_set)
    cursor = enable_cursor(pwin)
    pwin.panel.select(0)
    place(pwin, 10.0, 20.0)
    key_event(pwin, "1")
    toolbar_action(pwin, "_cursor_lock").trigger()
    key_event(pwin, "right")
    assert cursor.positions == (10.0, 20.0)
    key_event(pwin, "left")
    key_event(pwin, "left")
    assert cursor.positions == (0.0, 10.0)
    pwin.panel.select(1)
    key_event(pwin, "left")
    assert cursor.positions == (-5.0, 5.0)
    key_event(pwin, "left")
    assert cursor.positions == (-5.0, 5.0)
    drag_cursor(pwin, [-5.0, 26.0])
    assert cursor.positions == (15.0, 25.0)

def test_cursor_escape(make_plot_window):
    """
    Unit-test for removing the cursors by Esc and by "Clear Cursors"

    Step 0: Place both cursors and press Esc: both are removed
    Step 1: Check that the keys do nothing without cursors
    Step 2: Place both cursors again and press "Clear Cursors"
    """
    pwin = make_plot_window(cursor_plot_set())
    cursor = enable_cursor(pwin)
    place(pwin, 10.0, 30.0)
    key_event(pwin, "escape")
    assert nan_equal(cursor.positions, (NAN, NAN))
    for key in ("right", "left", "1", "2"):
        key_event(pwin, key)
    assert nan_equal(cursor.positions, (NAN, NAN))

    place(pwin, 10.0, 30.0)
    toolbar_action(pwin, "_cursor_clear").trigger()
    assert nan_equal(cursor.positions, (NAN, NAN))
    assert nan_equal((pwin.toolbar.tooldata.cursor1_pos,
                      pwin.toolbar.tooldata.cursor2_pos), (NAN, NAN))

def rect_zoom(pwin: PlotWindow, x0: float, x1: float) -> None:
    """
    Drags a zoom rectangle from 'x0' to 'x1' over the whole height of the
    first axes of 'pwin'
    """
    pwin.canvas.draw()
    ax = pwin.canvas.figure.axes[0]
    bottom, top = ax.get_ylim()
    start = ax.transData.transform((x0, bottom + 0.1 * (top - bottom)))
    end = ax.transData.transform((x1, top - 0.1 * (top - bottom)))
    # pylint: disable=protected-access
    MouseEvent("button_press_event", pwin.canvas, *start,
               button=MouseButton.LEFT)._process()
    MouseEvent("motion_notify_event", pwin.canvas, *end)._process()
    MouseEvent("button_release_event", pwin.canvas, *end,
               button=MouseButton.LEFT)._process()
    # pylint: enable=protected-access

def test_cursor_modes(make_plot_window):
    """
    Unit-test for the cursors in the modes of the toolbar

    Step 0: Check that the mouse places no cursor out of the cursor mode
    Step 1: Place both cursors in the cursor mode
    Step 2: Switch to Zoom Rect and check that the cursors stay, a click does
        not move them, while a dragged rectangle zooms
    Step 3: Press Back, Forward and Home and check that the cursors stay
    Step 4: Leave the cursor mode and check that the mouse is ignored, while
        the keys move the cursors
    """
    pwin = make_plot_window(cursor_plot_set())
    cursor = pwin.toolbar.cursor_tool
    drag_cursor(pwin, [10.0])
    drag_cursor(pwin, [10.0], button=MouseButton.RIGHT)
    assert nan_equal(cursor.positions, (NAN, NAN))

    enable_cursor(pwin)
    place(pwin, 10.0, 30.0)

    toolbar_action(pwin, "_zoom_rect").trigger()
    assert not toolbar_action(pwin, "_cursor").isChecked()
    assert not cursor.mouse_enabled
    drag_cursor(pwin, [20.0])
    drag_cursor(pwin, [20.0], button=MouseButton.RIGHT)
    assert cursor.positions == (10.0, 30.0)
    rect_zoom(pwin, 5.0, 35.0)
    assert pwin.canvas.figure.axes[0].get_xlim() == pytest.approx((5, 35),
                                                                  abs=0.5)
    assert cursor.positions == (10.0, 30.0)

    for callback in ("_back", "_forward", "_home"):
        toolbar_action(pwin, callback).trigger()
        assert cursor.positions == (10.0, 30.0), callback
    assert pwin.toolbar.tooldata.cursor2_pos == 30.0

    enable_cursor(pwin)
    toolbar_action(pwin, "_cursor").trigger()
    drag_cursor(pwin, [20.0])
    assert cursor.positions == (10.0, 30.0)
    key_event(pwin, "right")
    assert cursor.positions == (10.0, 40.0)
    key_event(pwin, "1")
    key_event(pwin, "right")
    assert cursor.positions == (20.0, 40.0)

def test_cursor_zoom_range(make_plot_window):
    """
    Unit-test for "Zoom C1–C2"

    Step 0: Place C1 at 30 and C2 at 10
    Step 1: Press "Zoom C1–C2" and check that the X axis shows the range
        between the cursors with the margins of 5 % of Δt and Back is enabled
    Step 2: Press Back and check that the view is restored with the cursors
    Step 3: Press Forward and check the zoomed view again
    Step 4: Place both cursors at the same sample and check that the view is
        not changed
    """
    pwin = make_plot_window(cursor_plot_set())
    cursor = enable_cursor(pwin)
    ax = pwin.canvas.figure.axes[0]
    original = ax.get_xlim()
    place(pwin, 30.0, 10.0)

    toolbar_action(pwin, "_cursor_zoom_range").trigger()
    assert ax.get_xlim() == pytest.approx((9.0, 31.0))
    assert toolbar_action(pwin, "_back").isEnabled()
    assert pwin.toolbar.tooldata.view_xlim_left == pytest.approx(9.0)

    toolbar_action(pwin, "_back").trigger()
    assert ax.get_xlim() == pytest.approx(original)
    assert cursor.positions == (30.0, 10.0)
    toolbar_action(pwin, "_forward").trigger()
    assert ax.get_xlim() == pytest.approx((9.0, 31.0))

    enable_cursor(pwin)
    drag_cursor(pwin, [30.0, 10.0])
    assert cursor.positions == (10.0, 10.0)
    toolbar_action(pwin, "_cursor_zoom_range").trigger()
    assert ax.get_xlim() == pytest.approx((9.0, 31.0))

def test_cursor_buttons_enabled(make_plot_window):
    """
    Unit-test for the availability of the cursor buttons of the toolbar

    Step 0: Check that all cursor buttons are disabled without cursors
    Step 1: Place C1 and check that the buttons of the active cursor and
        "Clear Cursors" are enabled
    Step 2: Place C2 and check that all buttons are enabled
    Step 3: Remove the cursors and check that the buttons are disabled
    """
    pwin = make_plot_window(cursor_plot_set())
    active = ["_cursor_zoom_plus", "_cursor_zoom_minus", "_cursor_zoom_auto",
              "_cursor_move_forward", "_cursor_move_back"]
    pair = ["_cursor_zoom_range", "_cursor_lock"]

    def enabled() -> set[str]:
        return {callback for callback in active + pair + ["_cursor_clear"]
                if toolbar_action(pwin, callback).isEnabled()}

    assert not enabled()
    enable_cursor(pwin)
    drag_cursor(pwin, [10.0])
    assert enabled() == set(active + ["_cursor_clear"])
    drag_cursor(pwin, [30.0], button=MouseButton.RIGHT)
    assert enabled() == set(active + pair + ["_cursor_clear"])
    key_event(pwin, "escape")
    assert not enabled()
    assert [toolbar_action(pwin, callback).text() for callback in pair] == \
           ["Zoom C1–C2", "Lock Δt"]
    assert toolbar_action(pwin, "_cursor_clear").text() == "Clear Cursors"

@pytest.mark.parametrize("style, style2", [
    ("dashed", "-."),
    ("dotted", "-."),
    ("dashdot", "--"),
])
def test_cursor_drawing(style, style2, make_plot_window):
    """
    Unit-test for the drawing of the cursors

    Step 0: Instantiate a PlotWindow with two axes and the cursor settings
    Step 1: Check that C2 has the color and the width of C1 and the
        dash-dotted style (dashed if C1 is dash-dotted)
    Step 2: Check the labels "1" and "2" of the cursor color on the top axes:
        the label of the active cursor is bold
    """
    plot_set = [[plot] for plots in cursor_plot_set() for plot in plots]
    pwin = make_plot_window(plot_set, cursor_style=style, cursor_width=1.0,
                            cursor_color="green")
    cursor = enable_cursor(pwin)
    assert second_cursor_style(style) in ("dashdot", "dashed")
    place(pwin, 10.0, 30.0)
    # pylint: disable=protected-access
    lines, labels = cursor._lines, cursor._labels
    # pylint: enable=protected-access
    axes = pwin.canvas.figure.axes
    assert [line.axes for line in lines[2]] == axes
    assert lines[2][0].get_linestyle() == style2
    for line in lines[1] + lines[2]:
        assert line.get_linewidth() == 1.0
        assert to_rgba(line.get_color()) == to_rgba("green")

    assert [labels[num].get_text() for num in (1, 2)] == ["1", "2"]
    assert all(labels[num].axes is axes[0] for num in (1, 2))
    assert to_rgba(labels[2].get_color()) == to_rgba("green")
    assert labels[2].get_position()[0] == 30.0
    pwin.canvas.draw()
    assert (labels[1].get_fontweight(), labels[2].get_fontweight()) == \
           ("normal", "bold")
    key_event(pwin, "1")
    assert (labels[1].get_fontweight(), labels[2].get_fontweight()) == \
           ("bold", "normal")
