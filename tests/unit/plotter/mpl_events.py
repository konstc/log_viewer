""" Helpers sending matplotlib events to plot windows in unit-tests """

from matplotlib.backend_bases import KeyEvent, MouseButton, MouseEvent

from plotter import PlotWindow

# pylint: disable-next=too-many-arguments
def mouse_event(pwin: PlotWindow, name: str, x: float, ax_index: int = 0,
                button: MouseButton | None = MouseButton.LEFT, *,
                modifiers: list[str] | None = None,
                offset_px: float = 0.0) -> None:
    """
    Sends the mouse event 'name' (e.g. "button_press_event") at the position
    'x' on the X axis shifted by 'offset_px' pixels in the middle of the axes
    'ax_index' of 'pwin' with the pressed 'modifiers' (e.g. ["shift"])
    """
    pwin.canvas.draw()
    ax = pwin.canvas.figure.axes[ax_index]
    y = sum(ax.get_ylim()) / 2
    pos_x, pos_y = ax.transData.transform((x, y))
    # pylint: disable-next=protected-access
    MouseEvent(name, pwin.canvas, pos_x + offset_px, pos_y, button=button,
               modifiers=modifiers)._process()

def drag_cursor(pwin: PlotWindow, positions: list[float],
                release: bool = True,
                button: MouseButton = MouseButton.LEFT, *,
                modifiers: list[str] | None = None) -> None:
    """
    Presses the mouse 'button' with 'modifiers' at the first of 'positions'
    on the X axis, moves it to the others and releases it if 'release'
    """
    mouse_event(pwin, "button_press_event", positions[0], button=button,
                modifiers=modifiers)
    for x in positions[1:]:
        mouse_event(pwin, "motion_notify_event", x, button=None)
    if release:
        mouse_event(pwin, "button_release_event", positions[-1],
                    button=button)

def key_event(pwin: PlotWindow, key: str) -> None:
    """
    Sends the key press event of 'key' (e.g. "right") to 'pwin'
    """
    # pylint: disable-next=protected-access
    KeyEvent("key_press_event", pwin.canvas, key)._process()

def toolbar_action(pwin: PlotWindow, callback: str):
    """
    Gets the action of the toolbar of 'pwin' by its 'callback', e.g. "_cursor"
    """
    # pylint: disable-next=protected-access
    return pwin.toolbar._actions[callback]

def enable_cursor(pwin: PlotWindow):
    """
    Enables the cursor mode of the toolbar of 'pwin'. Returns the cursor tool
    """
    toolbar_action(pwin, "_cursor").trigger()
    return pwin.toolbar.cursor_tool
