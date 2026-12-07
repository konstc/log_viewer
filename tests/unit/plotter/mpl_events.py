""" Helpers sending matplotlib events to plot windows in unit-tests """

from matplotlib.backend_bases import KeyEvent, MouseButton, MouseEvent

from plotter import PlotWindow

def mouse_event(pwin: PlotWindow, name: str, x: float, ax_index: int = 0,
                button: MouseButton | None = MouseButton.LEFT) -> None:
    """
    Sends the mouse event 'name' (e.g. "button_press_event") at the position
    'x' on the X axis in the middle of the axes 'ax_index' of 'pwin'
    """
    pwin.canvas.draw()
    ax = pwin.canvas.figure.axes[ax_index]
    y = sum(ax.get_ylim()) / 2
    pos_x, pos_y = ax.transData.transform((x, y))
    # pylint: disable-next=protected-access
    MouseEvent(name, pwin.canvas, pos_x, pos_y, button=button)._process()

def drag_cursor(pwin: PlotWindow, positions: list[float],
                release: bool = True) -> None:
    """
    Presses the mouse at the first of 'positions' on the X axis, moves it
    to the others and releases it if 'release'
    """
    mouse_event(pwin, "button_press_event", positions[0])
    for x in positions[1:]:
        mouse_event(pwin, "motion_notify_event", x, button=None)
    if release:
        mouse_event(pwin, "button_release_event", positions[-1])

def key_event(pwin: PlotWindow, key: str) -> None:
    """
    Sends the key press event of 'key' (e.g. "right") to 'pwin'
    """
    # pylint: disable-next=protected-access
    KeyEvent("key_press_event", pwin.canvas, key)._process()

def enable_cursor(pwin: PlotWindow):
    """
    Enables the cursor tool of 'pwin'. Returns the tool
    """
    # pylint: disable=protected-access
    pwin.toolbar._actions["_cursor"].trigger()
    return pwin.toolbar._cursor_tool
