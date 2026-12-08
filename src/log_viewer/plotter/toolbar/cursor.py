""" Toolbar cursor tool module: two vertical cursors C1 and C2 """

import math

import numpy as np

from matplotlib.backend_bases import MouseButton
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg
from matplotlib.cbook import Stack
from matplotlib.transforms import offset_copy

from PyQt6.QtCore import pyqtSignal

from .base_tool import PlotterBaseTool

# Numbers of the cursors
C1, C2 = 1, 2
CURSORS = (C1, C2)

# A press closer than this to the line of a placed cursor grabs the cursor,
# in logical pixels
GRAB_DISTANCE = 6

# Margin of the range between the cursors zoomed by zoom_range() on each side,
# a fraction of the distance between the cursors
ZOOM_RANGE_MARGIN = 0.05

def second_cursor_style(style: str) -> str:
    """
    Gets the matplotlib linestyle of C2 for the linestyle 'style' of C1:
    dash-dotted, dashed if C1 is dash-dotted
    """
    return "dashed" if style in ("dashdot", "-.") else "dashdot"

def _other(cursor: int) -> int:
    """
    Gets the number of the other cursor
    """
    return C2 if cursor == C1 else C1

def _button_cursor(event) -> int | None:
    """
    Gets the cursor placed by the mouse 'event': C1 by the left button, C2 by
    the right one or by Shift+left, None for other buttons
    """
    shift = "shift" in (getattr(event, "modifiers", None) or ()) or \
            event.key == "shift"
    if event.button == MouseButton.LEFT:
        return C2 if shift else C1
    if event.button == MouseButton.RIGHT:
        return C2
    return None

# pylint: disable-next=too-many-instance-attributes,too-many-public-methods
class PlotterToolbarCursor(PlotterBaseTool):
    """
    Toolbar cursor tool: two vertical cursors C1 and C2 on all axes. The
    cursors snap to the nearest of the snap points (e.g. the samples of the
    selected signal).

    The tool is connected to the canvas all the time, so the cursors stay
    where they are whatever the mode of the toolbar is. The mouse places and
    drags them only if it is enabled: the left button places C1, the right
    one or Shift+left places C2, a press of any button near the line of a
    placed cursor grabs it. The keys work while a cursor is placed:
    Left/Right move the active cursor by the snap points, 1/2 make C1/C2
    active, Esc removes both cursors.

    The active cursor is the last placed, grabbed or chosen one: the steps
    and the zooms work with it. With Lock the cursors move together keeping
    the distance between them: the active cursor snaps, the other one follows
    it at the locked distance and the pair stops at the bounds of the data
    """

    # Positions of C1 and C2 (NaN if a cursor is not placed), the active
    # cursor (1 or 2) and whether a cursor is being dragged. Emitted on every
    # change of the cursors
    cursors_changed = pyqtSignal(float, float, int, bool)

    # pylint: disable-next=too-many-arguments
    def __init__(self,
                 canvas: FigureCanvasQTAgg,
                 nav_stack: Stack,
                 snap_points: np.ndarray,
                 *,
                 linestyle: str = "dashed",
                 lw: float = 0.8,
                 color: str = "r",
                 bounds: tuple[float, float] = (-math.inf, math.inf)):
        """
        :param snap_points: Sorted positions on the X axis the cursors snap to
        :param linestyle: Matplotlib linestyle of C1, C2 gets
            second_cursor_style() of it
        :param lw: Width of the cursor lines
        :param color: Matplotlib color of the cursors
        :param bounds: The cursors locked together stop at these positions
            on the X axis, e.g. the first and the last samples of the plot
        """

        super().__init__(canvas, nav_stack)

        self._snap_points = np.asarray(snap_points, dtype=np.float64)
        self._bounds = bounds
        self._pos = {C1: math.nan, C2: math.nan}
        self._active_cursor = C1
        # The dragged cursor
        self._dragged: int | None = None
        self._mouse_enabled = False
        # Distance C2 - C1 kept by Lock, NaN if the cursors are not locked
        self._lock_distance = math.nan
        self._background = None
        self._cids: list[int] = []

        xmin, xmax = self._axes[-1].get_xlim()
        xmid = 0.5 * (xmin + xmax)
        styles = {C1: linestyle, C2: second_cursor_style(linestyle)}
        # The artists are made visible only while they are blitted, so that
        # a full redraw, e.g. saving the figure, skips them
        self._lines = {
            cursor: [ax.axvline(xmid, visible=False, linestyle=styles[cursor],
                                lw=lw, color=color, animated=True)
                     for ax in self._axes]
            for cursor in CURSORS
        }
        top = self._axes[0]
        # Under the top edge of the top axes, to the right of the line
        transform = offset_copy(top.get_xaxis_transform(), fig=canvas.figure,
                                x=3, y=-2, units="points")
        self._labels = {
            cursor: top.text(xmid, 1.0, str(cursor), transform=transform,
                             color=color, ha="left", va="top",
                             fontsize="small", visible=False, animated=True)
            for cursor in CURSORS
        }

        self.connect()

    @property
    def positions(self) -> tuple[float, float]:
        """
        Gets the positions of C1 and C2, NaN for a cursor which is not placed
        """
        return self._pos[C1], self._pos[C2]

    @property
    def active_cursor(self) -> int:
        """
        Gets the number of the active cursor: 1 or 2
        """
        return self._active_cursor

    @property
    def locked(self) -> bool:
        """
        Checks that the cursors move together (Lock)
        """
        return not math.isnan(self._lock_distance)

    @property
    def dragging(self) -> bool:
        """
        Checks that a cursor is being dragged
        """
        return self._dragged is not None

    @property
    def mouse_enabled(self) -> bool:
        """
        Checks that the mouse places and drags the cursors
        """
        return self._mouse_enabled

    def placed(self, cursor: int) -> bool:
        """
        Checks that the cursor 'cursor' (1 or 2) is placed
        """
        return not math.isnan(self._pos[cursor])

    def set_mouse_enabled(self, enabled: bool) -> None:
        """
        Enables or disables placing and dragging the cursors by the mouse.
        Disabling finishes the dragging
        """
        self._mouse_enabled = enabled
        if not enabled and self._dragged is not None:
            self._dragged = None
            self.__emit()

    def set_snap_points(self, points: np.ndarray) -> None:
        """
        Sets the sorted positions on the X axis the cursors snap to. The
        placed cursors stay where they are, the next step goes to the
        neighbouring point of 'points'
        """
        self._snap_points = np.asarray(points, dtype=np.float64)

    def set_active_cursor(self, cursor: int) -> None:
        """
        Makes the cursor 'cursor' (1 or 2) active if it is placed
        """
        if cursor in CURSORS and self.placed(cursor) and \
           cursor != self._active_cursor:
            self._active_cursor = cursor
            self.__update()
            self.__emit()

    def set_locked(self, locked: bool) -> None:
        """
        Locks the cursors together ('locked') keeping the current distance
        between them or unlocks them. They are locked only if both are placed
        """
        if locked and self.placed(C1) and self.placed(C2):
            self._lock_distance = self._pos[C2] - self._pos[C1]
        else:
            self._lock_distance = math.nan
        self.__emit()

    def clear(self) -> None:
        """
        Removes both cursors and unlocks them
        """
        self._pos = {C1: math.nan, C2: math.nan}
        self._active_cursor = C1
        self._dragged = None
        self._lock_distance = math.nan
        self.__update()
        self.__emit()

    def connect(self):
        self._cids = [
            self._canvas.mpl_connect(name, handler) for name, handler in (
                ("button_press_event", self._button_press_handler),
                ("button_release_event", self._button_release_handler),
                ("motion_notify_event", self._move_handler),
                ("draw_event", self._draw_handler),
                ("key_press_event", self._key_handler),
            )
        ]

    def disconnect(self):
        for cid in self._cids:
            self._canvas.mpl_disconnect(cid)
        self._cids.clear()

    def zoom_plus(self):
        """
        Zooms in the current view along the active cursor
        """
        if self.placed(self._active_cursor):
            xmin, xmax = self._axes[-1].get_xlim()
            lenx = (xmax - xmin) / 4.0
            pos = self._pos[self._active_cursor]
            self.__set_xlim(pos - lenx, pos + lenx)

    def zoom_minus(self):
        """
        Zooms out the current view along the active cursor
        """
        if self.placed(self._active_cursor):
            xmin, xmax = self._axes[-1].get_xlim()
            lenx = xmax - xmin
            pos = self._pos[self._active_cursor]
            self.__set_xlim(pos - lenx, pos + lenx)

    def zoom_auto(self):
        """
        Autozooms the current view along the Y axis
        """
        if self.placed(self._active_cursor):
            if self._nav_stack() is None:
                self.push_view()
            for ax in self._axes:
                autozoomy_ax(ax)
            self._canvas.draw_idle()
            self.push_view()

    def zoom_range(self):
        """
        Zooms the X axis to the range between the cursors with the margins of
        ZOOM_RANGE_MARGIN on each side
        """
        if self.placed(C1) and self.placed(C2):
            left, right = sorted(self.positions)
            margin = ZOOM_RANGE_MARGIN * (right - left)
            if margin > 0:
                self.__set_xlim(left - margin, right + margin)

    def move_forward(self):
        """
        Moves the active cursor to the next snap point
        """
        cursor = self._active_cursor
        if self.placed(cursor):
            idx = int(np.searchsorted(self._snap_points, self._pos[cursor],
                                      side="right"))
            if idx < self._snap_points.size:
                self.__step(cursor, float(self._snap_points[idx]))

    def move_back(self):
        """
        Moves the active cursor to the previous snap point
        """
        cursor = self._active_cursor
        if self.placed(cursor):
            idx = int(np.searchsorted(self._snap_points, self._pos[cursor],
                                      side="left")) - 1
            if idx >= 0:
                self.__step(cursor, float(self._snap_points[idx]))

    def __emit(self) -> None:
        """
        Emits the changed state of the cursors
        """
        self.cursors_changed.emit(self._pos[C1], self._pos[C2],
                                  self._active_cursor, self.dragging)

    def __set_xlim(self, left: float, right: float) -> None:
        """
        Sets the limits of the X axis and saves the view in the history
        """
        if self._nav_stack() is None:
            self.push_view()
        for ax in self._axes:
            ax.set_xlim(left, right)
        self._canvas.draw_idle()
        self.push_view()

    def __step(self, cursor: int, xdata: float) -> None:
        """
        Moves the placed 'cursor' to 'xdata' unless the locked pair would
        cross the bounds and scrolls the view if 'xdata' is out of it
        """
        low, high = self.__range(cursor)
        if not low <= xdata <= high:
            return
        self.__set_pos(cursor, xdata)
        self.__emit()
        l, r = self._axes[-1].get_xlim()
        if xdata > r:
            shift = 2.1 * (xdata - r)
        elif xdata < l:
            shift = 2.1 * (xdata - l)
        else:
            self.__update()
            return
        self.__set_xlim(l + shift, r + shift)

    def __offset(self, cursor: int) -> float:
        """
        Gets the locked position of the other cursor relative to 'cursor',
        NaN if the cursors are not locked
        """
        return self._lock_distance if cursor == C1 else -self._lock_distance

    def __range(self, cursor: int) -> tuple[float, float]:
        """
        Gets the range of the positions of 'cursor': with Lock both cursors
        stay within the bounds, otherwise the range is not limited
        """
        if not self.locked:
            return -math.inf, math.inf
        offset = self.__offset(cursor)
        low, high = self._bounds
        return max(low, low - offset), min(high, high - offset)

    def __nearest(self, xdata: float, low: float, high: float) -> float:
        """
        Gets the snap point at [low, high] nearest to 'xdata', 'xdata'
        clipped to [low, high] if there are no snap points there
        """
        points = self._snap_points
        points = points[int(np.searchsorted(points, low, side="left")):
                        int(np.searchsorted(points, high, side="right"))]
        if points.size == 0:
            return float(min(max(xdata, low), high))
        idx = int(np.searchsorted(points, xdata))
        if idx == 0:
            return float(points[0])
        if idx == points.size:
            return float(points[-1])
        before, after = points[idx - 1], points[idx]
        return float(before if xdata - before <= after - xdata else after)

    def __set_pos(self, cursor: int, xdata: float) -> None:
        """
        Sets the position of 'cursor' without drawing it. With Lock the other
        cursor is moved by the same distance
        """
        self._pos[cursor] = xdata
        if self.locked:
            self._pos[_other(cursor)] = xdata + self.__offset(cursor)
        for num in CURSORS:
            pos = self._pos[num]
            if not math.isnan(pos):
                for line in self._lines[num]:
                    line.set_xdata((pos, pos))
                self._labels[num].set_x(pos)

    def __move(self, cursor: int, xdata: float) -> bool:
        """
        Moves 'cursor' to the snap point nearest to 'xdata' (with Lock the
        other cursor follows it within the bounds). Returns True if it moved
        """
        low, high = self.__range(cursor)
        if low > high:
            return False
        pos = self.__nearest(xdata, low, high)
        if pos == self._pos[cursor]:
            return False
        self.__set_pos(cursor, pos)
        return True

    def __grabbed(self, event) -> int | None:
        """
        Gets the placed cursor nearest to the mouse 'event' if it is closer
        than GRAB_DISTANCE, the active one of equally near cursors
        """
        ax = event.inaxes
        limit = GRAB_DISTANCE * self._canvas.device_pixel_ratio
        near = []
        for cursor in CURSORS:
            if self.placed(cursor):
                x = ax.transData.transform((self._pos[cursor], event.ydata))[0]
                distance = abs(x - event.x)
                if distance < limit:
                    near.append((distance, cursor != self._active_cursor,
                                 cursor))
        return min(near)[2] if near else None

    def _button_press_handler(self, event):
        if (not self._mouse_enabled or
            self._dragged is not None or
            self.ignore(event) or
            event.inaxes not in self._axes or
            not event.canvas.widgetlock.available(self)):
            return
        cursor = self.__grabbed(event)
        if cursor is None:
            cursor = _button_cursor(event)
            if cursor is None:
                return
            self.__move(cursor, event.xdata)
        self._dragged = cursor
        self._active_cursor = cursor
        self.__update()
        self.__emit()

    def _button_release_handler(self, event):
        if self.ignore(event) or self._dragged is None:
            return
        self._dragged = None
        self.__emit()

    def _move_handler(self, event):
        if (self._dragged is None or
            self.ignore(event) or
            event.inaxes not in self._axes or
            not event.canvas.widgetlock.available(self)):
            return
        if self.__move(self._dragged, event.xdata):
            self.__update()
            self.__emit()

    def _draw_handler(self, event):
        """
        Handler for 'draw_event' event: saves the background for blitting and
        draws the cursors, since a full redraw skips animated artists. Saving
        the figure is skipped: the cursors are not saved
        """
        if self.ignore(event) or event.canvas.is_saving():
            return
        self._background = self._canvas.copy_from_bbox(
            self._canvas.figure.bbox
        )
        self.__draw_cursors()

    def _key_handler(self, event):
        """
        Handler for 'key_press_event' event: the keys work while a cursor is
        placed
        """
        if self.ignore(event) or not (self.placed(C1) or self.placed(C2)):
            return
        if event.key == "right":
            self.move_forward()
        elif event.key == "left":
            self.move_back()
        elif event.key in ("1", "2"):
            self.set_active_cursor(int(event.key))
        elif event.key == "escape":
            self.clear()

    def __update(self):
        """
        Redraws the cursors over the saved background
        """
        if self._background is None:
            # The cursors are drawn by the first draw of the canvas
            return
        self._canvas.restore_region(self._background)
        self.__draw_cursors()
        self._canvas.blit()

    def __draw_cursors(self):
        """
        Draws the placed cursors with their labels, the active one over the
        other one with the bold label
        """
        for cursor in sorted(CURSORS,
                             key=lambda num: num == self._active_cursor):
            if not self.placed(cursor):
                continue
            label = self._labels[cursor]
            label.set_fontweight("bold" if cursor == self._active_cursor
                                 else "normal")
            artists = list(zip(self._axes, self._lines[cursor]))
            artists.append((self._axes[0], label))
            for ax, artist in artists:
                artist.set_visible(True)
                ax.draw_artist(artist)
                artist.set_visible(False)

def autozoomy_ax(ax, margin: float = 0.05):
    """
    https://stackoverflow.com/questions/29461608/fixing-x-axis-scale-and-autoscale-y-axis
    """
    lines = ax.get_lines()
    bot, top = np.inf, -np.inf

    def get_bottom_top(line):
        xd = line.get_xdata()
        yd = line.get_ydata()
        l, h = ax.get_xlim()
        y_dis = yd[((xd > l) & (xd < h))]
        if y_dis.size == 0:
            return np.inf, -np.inf
        t = np.max(y_dis) - np.min(y_dis)
        bot = np.min(y_dis) - margin * t
        top = np.max(y_dis) + margin * t
        return bot, top

    for line in lines:
        if line.get_animated():
            continue
        new_bot, new_top = get_bottom_top(line)
        bot = min(bot, new_bot)
        top = max(top, new_top)

    if bot < top:
        ax.set_ylim(bot, top)
