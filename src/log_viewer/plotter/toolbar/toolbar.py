""" Toolbar module """

from dataclasses import dataclass
from enum import Enum
import math
import os
from typing import Callable

import numpy as np

from PyQt6.QtWidgets import QFileDialog, QMessageBox, QToolBar
from PyQt6.QtCore import Qt, pyqtSignal, pyqtSlot

import matplotlib as mpl
from matplotlib.cbook import Stack
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg

from .cursor import C1, C2, PlotterToolbarCursor
from .zoomer import PlotterToolbarRectZoomer

class _PlotterToolbarMode(str, Enum):
    NONE = ""
    ZOOM_RECT = "zoom_rect"
    CURSOR = "cursor"

    def __str__(self):
        return self.value

@dataclass
class PlotterTooldata:
    """ General tool data """
    # Positions of the cursors, NaN if a cursor is not placed
    cursor1_pos: float = np.nan
    cursor2_pos: float = np.nan
    # The active cursor: 1 or 2
    active_cursor: int = C1
    view_xlim_left: float = 0.0
    view_xlim_right: float = 0.0
    view_ylim_top: float = 0.0
    view_ylim_bot: float = 0.0

# pylint: disable-next=too-many-instance-attributes
class PlotterToolbar(QToolBar):
    """
    Toolbar for the plot window
    """

    tooldata_updated = pyqtSignal()
    # Positions of C1 and C2 (NaN if a cursor is not placed), the active
    # cursor (1 or 2) and whether a cursor is being dragged. Emitted on every
    # change of the cursors
    cursors_changed = pyqtSignal(float, float, int, bool)
    # The signal panel is shown (True) or hidden (False) by the user
    panel_toggled = pyqtSignal(bool)
    # The distribution window is opened (True) or closed (False) by the user
    distribution_toggled = pyqtSignal(bool)

    toolitems = (
        ("Home", "Reset original view", "_home"),
        ("Back", "Back to previous view", "_back"),
        ("Forward", "Forwared to next view", "_forward"),
        (None, None, None),
        ("Zoom Rect", "Zoom to rectangle\nx/y fixes axis", "_zoom_rect"),
        (None, None, None),
        ("Cursor", "Place the cursors with the mouse:\n"
         "left button - C1, right button or Shift+left button - C2,\n"
         "press near a cursor line and drag it to move the cursor.\n"
         "Keys on the plot in any mode: 1/2 - make C1/C2 active,\n"
         "Left/Right - move the active cursor, Esc - remove the cursors",
         "_cursor"),
        ("ZoomX+", "Zoom+ x2 on X axis around the active cursor",
         "_cursor_zoom_plus"),
        ("ZoomX-", "Zoom- x2 on X axis around the active cursor",
         "_cursor_zoom_minus"),
        ("ZoomY Auto", "Autozoom on Y axis around the active cursor",
         "_cursor_zoom_auto"),
        ("Move Forward", "Move the active cursor forward to the next sample "
         "of the selected signal (Right key on the plot)",
         "_cursor_move_forward"),
        ("Move Back", "Move the active cursor back to the previous sample "
         "of the selected signal (Left key on the plot)",
         "_cursor_move_back"),
        ("Zoom C1–C2", "Zoom X axis to the range between the cursors",
         "_cursor_zoom_range"),
        ("Lock Δt", "Move the cursors together keeping the distance "
         "between them", "_cursor_lock"),
        ("Clear Cursors", "Remove both cursors (Esc key on the plot)",
         "_cursor_clear"),
        (None, None, None),
        ("Save", "Save the plot into file", "_save_figure"),
        (None, None, None),
        ("Distribution", "Open or close the window with the distribution "
         "of the values of the selected signal over time", "_distribution"),
        ("Signals", "Show or hide the panel with signals, cursor readings "
         "and statistics", "_panel"),
    )

    # pylint: disable-next=too-many-arguments
    def __init__(self,
                 canvas: FigureCanvasQTAgg,
                 snap_points: np.ndarray,
                 *,
                 cursor_style: str = "dashed",
                 cursor_width: float = 0.5,
                 cursor_color: str = "red",
                 x_bounds: tuple[float, float] = (-math.inf, math.inf),
                 panel_visible: bool = True,
                 distribution: bool = True,
                 save_figure: Callable[[str], None] | None = None,
                 parent = None):
        """
        :param snap_points: Sorted positions on the X axis the cursors snap
            to, e.g. the samples of the selected signal
        :param x_bounds: The cursors locked together stop at these positions
            on the X axis, e.g. the first and the last samples of the plot
        :param panel_visible: Initial state of the "Signals" button
        :param distribution: The toolbar has the "Distribution" button
        :param save_figure: Saves the figure into the file chosen by the
            "Save" button, savefig() of the figure if None
        """

        super().__init__(parent)

        self.setAllowedAreas(
            Qt.ToolBarArea.TopToolBarArea | Qt.ToolBarArea.BottomToolBarArea
        )

        self._actions = {}
        for text, tooltip, callback in self.toolitems:
            if callback == "_distribution" and not distribution:
                continue
            if text is None:
                self.addSeparator()
            else:
                act = self.addAction(text, getattr(self, callback))
                self._actions[callback] = act
                if callback in ["_zoom_rect", "_cursor", "_cursor_lock",
                                "_panel", "_distribution"]:
                    act.setCheckable(True)
                if tooltip:
                    act.setToolTip(tooltip)

        self._parent = parent
        self._canvas = canvas
        self._axes = canvas.figure.get_axes()
        self._nav_stack = Stack()
        self._zoom_rect_tool = None
        self._save = save_figure or canvas.figure.savefig
        self._tooldata = PlotterTooldata()

        self._mode = _PlotterToolbarMode.NONE

        # The cursors stay on the plot in all modes: the mode of the toolbar
        # enables the mouse for them only
        self._cursor_tool = PlotterToolbarCursor(canvas,
                                                 self._nav_stack,
                                                 snap_points,
                                                 linestyle=cursor_style,
                                                 lw=cursor_width,
                                                 color=cursor_color,
                                                 bounds=x_bounds)
        self._cursor_tool.cursors_changed.connect(self._update_cursors)
        self._cursor_tool.nav_updated.connect(self._update_history_buttons)
        self._cursor_tool.nav_updated.connect(self._update_view_lims)

        self._actions["_panel"].setChecked(panel_visible)
        self._update_history_buttons()
        self._update_cursor_buttons()
        self._update_view_lims()

    @property
    def tooldata(self) -> PlotterTooldata:
        """
        Returns current toolbar data
        """
        return self._tooldata

    @property
    def cursor_tool(self) -> PlotterToolbarCursor:
        """
        Gets the tool of the cursors
        """
        return self._cursor_tool

    def set_distribution_checked(self, checked: bool) -> None:
        """
        Checks or unchecks the "Distribution" button if there is one, e.g.
        when the window is closed by itself
        """
        if "_distribution" in self._actions:
            self._actions["_distribution"].setChecked(checked)

    def set_snap_points(self, points: np.ndarray) -> None:
        """
        Sets the sorted positions on the X axis the cursors snap to
        """
        self._cursor_tool.set_snap_points(points)

    # pylint: disable-next=unused-argument
    def _home(self, *args):
        self._switch_mode(_PlotterToolbarMode.NONE)
        self._nav_stack.home()
        self._update_history_buttons()
        self._update_checkable_buttons()
        self._update_view()
        self._update_view_lims()

    # pylint: disable-next=unused-argument
    def _back(self, *args):
        self._switch_mode(_PlotterToolbarMode.NONE)
        self._nav_stack.back()
        self._update_history_buttons()
        self._update_checkable_buttons()
        self._update_view()
        self._update_view_lims()

    # pylint: disable-next=unused-argument
    def _forward(self, *args):
        self._switch_mode(_PlotterToolbarMode.NONE)
        self._nav_stack.forward()
        self._update_history_buttons()
        self._update_checkable_buttons()
        self._update_view()
        self._update_view_lims()

    def _switch_mode(self, new_mode: _PlotterToolbarMode):
        if new_mode != _PlotterToolbarMode.ZOOM_RECT and self._zoom_rect_tool:
            self._zoom_rect_tool.disconnect()
            self._zoom_rect_tool.nav_updated.disconnect()
            self._zoom_rect_tool = None
        elif new_mode == _PlotterToolbarMode.ZOOM_RECT and \
             not self._zoom_rect_tool:
            self._zoom_rect_tool = PlotterToolbarRectZoomer(self._canvas,
                                                            self._nav_stack)
            self._zoom_rect_tool.nav_updated.connect(
                self._update_history_buttons
            )
            self._zoom_rect_tool.nav_updated.connect(
                self._update_view_lims
            )
        # Out of the cursor mode the mouse does not touch the cursors, e.g.
        # the clicks of the zoom mode only zoom
        self._cursor_tool.set_mouse_enabled(
            new_mode == _PlotterToolbarMode.CURSOR
        )
        self._mode = new_mode

    # pylint: disable-next=unused-argument
    def _zoom_rect(self, *args):
        if self._mode != _PlotterToolbarMode.ZOOM_RECT:
            self._switch_mode(_PlotterToolbarMode.ZOOM_RECT)
        else:
            self._switch_mode(_PlotterToolbarMode.NONE)
        self._update_checkable_buttons()

    # pylint: disable-next=unused-argument
    def _cursor(self, *args):
        if self._mode != _PlotterToolbarMode.CURSOR:
            self._switch_mode(_PlotterToolbarMode.CURSOR)
        else:
            self._switch_mode(_PlotterToolbarMode.NONE)
        self._update_checkable_buttons()

    # pylint: disable-next=unused-argument
    def _cursor_zoom_plus(self, *args):
        self._cursor_tool.zoom_plus()

    # pylint: disable-next=unused-argument
    def _cursor_zoom_minus(self, *args):
        self._cursor_tool.zoom_minus()

    # pylint: disable-next=unused-argument
    def _cursor_zoom_auto(self, *args):
        self._cursor_tool.zoom_auto()

    # pylint: disable-next=unused-argument
    def _cursor_move_forward(self, *args):
        self._cursor_tool.move_forward()

    # pylint: disable-next=unused-argument
    def _cursor_move_back(self, *args):
        self._cursor_tool.move_back()

    # pylint: disable-next=unused-argument
    def _cursor_zoom_range(self, *args):
        self._cursor_tool.zoom_range()

    # pylint: disable-next=unused-argument
    def _cursor_lock(self, *args):
        self._cursor_tool.set_locked(self._actions["_cursor_lock"].isChecked())

    # pylint: disable-next=unused-argument
    def _cursor_clear(self, *args):
        self._cursor_tool.clear()

    # pylint: disable-next=unused-argument
    def _panel(self, *args):
        self.panel_toggled.emit(self._actions["_panel"].isChecked())

    # pylint: disable-next=unused-argument
    def _distribution(self, *args):
        self.distribution_toggled.emit(
            self._actions["_distribution"].isChecked()
        )

    # pylint: disable-next=unused-argument
    def _save_figure(self, *args):
        filetypes = self._canvas.get_supported_filetypes_grouped()
        sorted_filetypes = sorted(filetypes.items())
        default_filetype = self._canvas.get_default_filetype()

        startpath = os.path.expanduser(mpl.rcParams['savefig.directory'])
        start = os.path.join(startpath, self._canvas.get_default_filename())
        filters = []
        selected_filter = None
        for name, exts in sorted_filetypes:
            exts_list = " ".join([f"*.{ext}" for ext in exts])
            filt = f"{name} ({exts_list})"
            if default_filetype in exts:
                selected_filter = filt
            filters.append(filt)
        filters = ';;'.join(filters)

        fname, filt = QFileDialog.getSaveFileName(
            self._canvas.parent(), "Choose a filename to save to", start,
            filters, selected_filter)
        if fname:
            # Save dir for next time, unless empty str (i.e., use cwd).
            if startpath != "":
                mpl.rcParams['savefig.directory'] = os.path.dirname(fname)
            try:
                self._save(fname)
            # pylint: disable-next=broad-exception-caught
            except Exception as exc:
                QMessageBox.critical(
                    self, "Error saving file", str(exc),
                    QMessageBox.StandardButton.Ok,
                    QMessageBox.StandardButton.NoButton)

    def _update_view(self) -> None:
        """
        """
        nav_info = self._nav_stack()
        if nav_info:
            items = list(nav_info.items())
            for ax, (view, (pos_orig, pos_active)) in items:
                # pylint: disable=protected-access
                ax._set_view(view)
                ax._set_position(pos_orig, "original")
                ax._set_position(pos_active, "active")
                # pylint: enable=protected-access
            self._canvas.draw_idle()

    def _update_checkable_buttons(self):
        """
        """
        if "_zoom_rect" in self._actions:
            self._actions["_zoom_rect"].setChecked(
                self._mode == _PlotterToolbarMode.ZOOM_RECT
            )
        if "_cursor" in self._actions:
            self._actions["_cursor"].setChecked(
                self._mode == _PlotterToolbarMode.CURSOR
            )

    @pyqtSlot()
    def _update_history_buttons(self):
        """
        """
        # pylint: disable=protected-access
        can_back = self._nav_stack._pos > 0
        can_forw = self._nav_stack._pos < len(self._nav_stack._elements) - 1
        # pylint: enable=protected-access
        if "_back" in self._actions:
            self._actions["_back"].setEnabled(can_back)
        if "_forward" in self._actions:
            self._actions["_forward"].setEnabled(can_forw)

    def _update_cursor_buttons(self) -> None:
        """
        Enables the buttons of the active cursor if it is placed, the buttons
        of the pair if both cursors are placed and "Clear Cursors" if any of
        them is placed. Checks "Lock Δt" if the cursors are locked
        """
        tool = self._cursor_tool
        active = tool.placed(tool.active_cursor)
        both = tool.placed(C1) and tool.placed(C2)
        enabled = {
            "_cursor_zoom_plus": active,
            "_cursor_zoom_minus": active,
            "_cursor_zoom_auto": active,
            "_cursor_move_forward": active,
            "_cursor_move_back": active,
            "_cursor_zoom_range": both,
            "_cursor_lock": both,
            "_cursor_clear": tool.placed(C1) or tool.placed(C2),
        }
        for callback, value in enabled.items():
            self._actions[callback].setEnabled(value)
        self._actions["_cursor_lock"].setChecked(tool.locked)

    @pyqtSlot(float, float, int, bool)
    def _update_cursors(self, pos1: float, pos2: float, active: int,
                        dragging: bool) -> None:
        """
        Updates the buttons and the data of the cursors and passes their
        change on

        Slot for processing "cursors_changed" signal from self._cursor_tool
        """
        self._tooldata.cursor1_pos = pos1
        self._tooldata.cursor2_pos = pos2
        self._tooldata.active_cursor = active
        self._update_cursor_buttons()
        self.cursors_changed.emit(pos1, pos2, active, dragging)
        self.tooldata_updated.emit()

    @pyqtSlot()
    def _update_view_lims(self) -> None:
        """
        """
        self._tooldata.view_xlim_left, self._tooldata.view_xlim_right = \
            self._axes[-1].get_xlim()
        self._tooldata.view_ylim_bot, self._tooldata.view_ylim_top = \
            self._axes[-1].get_ylim()
        self.tooldata_updated.emit()
