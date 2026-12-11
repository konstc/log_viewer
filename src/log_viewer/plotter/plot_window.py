""" Plot window module """

import math
from typing import Literal

import matplotlib.pyplot as plt
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg
from matplotlib.figure import Figure
import numpy as np
import pandas as pd
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, pyqtSlot
from PyQt6.QtWidgets import QSplitter, QVBoxLayout, QWidget

from .distribution_window import DistributionOptions, DistributionWindow
from .exceptions import PlotterInvalidData
from .signal_info import SignalInfo, format_value
from .signal_panel import PanelOptions, PanelSignal, SignalPanel
from .signal_stats import DEFAULT_METRICS
from .toolbar import PlotterToolbar

# Drawstyles of the plot window: matplotlib drawstyle and whether the value
# between samples is held (True) or linearly interpolated (False)
DRAWSTYLES = {
    "steps": ("steps-post", True),
    "lines": ("default", False),
}

# The Y axis of a single signal is labeled with the names of its values if
# its value table is not longer than this
MAX_ENUM_TICKS = 16

# The line of the selected signal is this times wider than its base width
HIGHLIGHT_WIDTH = 1.5

# The statistics of the visible range are updated this long after the last
# change of the view
VIEW_UPDATE_MS = 100

# The legend of a saved figure is placed where it covers the fewest samples
# if its axes have at most this many samples. Searching for this place takes
# about 1 s per million samples, so other legends are placed in the upper
# right corner
LEGEND_BEST_MAX_SAMPLES = 1_000_000

def _legend_label(name: str, info: SignalInfo) -> str:
    """
    Gets the legend label of the signal 'name': "name [unit]" if it has a unit
    """
    return f"{name} [{info.unit}]" if info.unit else name

def _setup_y_axis(ax, infos: list[SignalInfo]) -> None:
    """
    Labels the Y axis 'ax' with the unique units of its signals 'infos'. The
    axis of a single signal with a short value table gets ticks at the values
    with their names
    """
    units = dict.fromkeys(info.unit for info in infos if info.unit)
    ax.set_ylabel(", ".join(units))
    if len(infos) == 1 and infos[0].choices and \
       len(infos[0].choices) <= MAX_ENUM_TICKS:
        values = sorted(infos[0].choices)
        ax.set_yticks(values, labels=[format_value(value, infos[0])
                                      for value in values])

def series_arrays(plot: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """
    Gets the sample times (the 1st column of 'plot') and the values (the 2nd
    one) as float64 arrays sorted by time. Samples with a time or a value
    which is not a number are dropped
    """
    t = pd.to_numeric(plot.iloc[:, 0], errors="coerce").to_numpy(np.float64)
    y = pd.to_numeric(plot.iloc[:, 1], errors="coerce").to_numpy(np.float64)
    invalid = np.isnan(t) | np.isnan(y)
    if invalid.any():
        t, y = t[~invalid], y[~invalid]
    if np.any(t[1:] < t[:-1]):
        order = np.argsort(t, kind="stable")
        t, y = t[order], y[order]
    return t, y

# pylint: disable-next=too-many-instance-attributes
class PlotWindow(QWidget):
    """
    Class of separate window with a plot
    """

    closed = pyqtSignal(str)
    # Settings of the panel changed by the user: {"visible": bool,
    # "metrics": list of metric ids}
    panel_settings_changed = pyqtSignal(dict)

    # pylint: disable-next=too-many-locals,too-many-arguments,too-many-positional-arguments
    def __init__(self,
                 plot_set: list[list[pd.DataFrame]],
                 title: str,
                 cursor_style: str = "dashed",
                 cursor_width: float = 0.5,
                 cursor_color: str = "red",
                 plotstyle: str = "default",
                 linestyle: str = "solid",
                 linewidth: float = 1.0,
                 marker: str = "none",
                 drawstyle: Literal["steps", "lines"] = "lines",
                 signal_info: dict[str, SignalInfo] | None = None,
                 time_unit: str | None = None,
                 spectrum: bool = False,
                 panel_visible: bool = True,
                 metrics: list[str] | None = None) -> None:
        """
        :param plot_set: Set of plot dataframes grouped by axes, e.g.
            [[df1, df2, df3]] - set of 3 dataframes on single axes,
            [[df1], [df2], [df3]] - set of 3 dataframes on separate axes,
            [[df1, df2], [df3]] - set of 3 dataframes, 2 on one axes, 1 on
            another one.
        :param title: Window title
        :param cursor_style: Linestyle for cursor line
        :param cursor_width: Width of cursor line in px
        :param cursor_color: Color for cursor line
        :param plotstyle: Matplotlib style for current plot
        :param linestyle: Linestyle for plot lines
        :param linewidth: Width of plot lines
        :param marker: Marker style
        :param drawstyle: "steps" to hold each sample until the next one
            (markers stay at the samples), "lines" to connect samples with
            straight lines
        :param signal_info: Metadata of the signals by their names: units are
            shown on the Y axes and in the panel, names of values - on the Y
            axes and in the panel
        :param time_unit: Unit of the time of the signals ("s" or None if it
            is unknown). The X axis of spectra is in Hz if the time is in
            seconds
        :param spectrum: Signals are spectra: the X axis is a frequency
        :param panel_visible: The signal panel is shown
        :param metrics: Ids of the metrics shown in the statistics of the
            panel, DEFAULT_METRICS if None
        """

        if drawstyle not in DRAWSTYLES:
            raise ValueError(f"Unknown drawstyle: {drawstyle}")
        mpl_drawstyle, hold = DRAWSTYLES[drawstyle]

        super().__init__()

        self._signal_info = signal_info or {}
        self._distribution_options = DistributionOptions(hold, time_unit,
                                                         plotstyle)
        # The window of the distribution of the selected signal if it is open
        self.distribution: DistributionWindow | None = None

        plt.style.use(plotstyle)

        fig = Figure(layout="tight")
        self.signals = self.__plot(fig, plot_set, {
            "lw": linewidth,
            "linestyle": linestyle,
            "drawstyle": mpl_drawstyle,
            "marker": marker,
        })

        self.canvas = FigureCanvasQTAgg(fig)
        self.canvas.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.canvas.setFocus()

        # The highlighted line with its base width and zorder
        self._highlighted = None
        # Lines are highlighted over all of them
        self._top_zorder = max((signal.line.get_zorder()
                                for signal in self.signals), default=2) + 1
        self._view_timer = QTimer(self)
        self._view_timer.setSingleShot(True)
        self._view_timer.setInterval(VIEW_UPDATE_MS)

        self.panel = SignalPanel(self.signals, PanelOptions(
            hold=hold,
            time_unit=time_unit,
            spectrum=spectrum,
            metrics=DEFAULT_METRICS if metrics is None else metrics,
            cursor_color=cursor_color,
            cursor_style=cursor_style,
            cursor_width=cursor_width,
        ))
        self.toolbar = PlotterToolbar(self.canvas,
                                      self.__snap_points(),
                                      cursor_style=cursor_style,
                                      cursor_width=cursor_width,
                                      cursor_color=cursor_color,
                                      x_bounds=self.__x_bounds(),
                                      panel_visible=panel_visible,
                                      # Spectra have no distribution
                                      distribution=not spectrum,
                                      save_figure=self.save_figure,
                                      parent=self)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.addWidget(self.canvas)
        self.splitter.addWidget(self.panel)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)
        self.splitter.setCollapsible(0, False)
        self.splitter.setCollapsible(1, False)
        # Shown after it is placed into the window: a widget without a parent
        # would be shown as a separate window
        self.panel.setVisible(panel_visible)

        # pylint: disable-next=invalid-name
        self.verticalLayout = QVBoxLayout(self)
        self.verticalLayout.addWidget(self.toolbar)
        self.verticalLayout.addWidget(self.splitter)
        self.__connect_panel()

        self.setWindowTitle(title)
        self.__fit_toolbar()
        self.show()

    @property
    def panel_settings(self) -> dict:
        """
        Gets the settings of the panel: {"visible": bool, "metrics": list of
        metric ids}
        """
        return {"visible": not self.panel.isHidden(),
                "metrics": self.panel.metrics}

    def save_figure(self, path: str) -> None:
        """
        Saves the figure into the file 'path' with the legends of the
        signals. The window shows no legends: the panel shows which line is
        which signal, but the saved figure has no panel. The selected signal
        is not highlighted in the saved figure. The cursors are not saved
        """
        # Before the legends: they copy the widths of the lines
        self.__show_highlight(False)
        legends = [self.__add_legend(ax) for ax in self.canvas.figure.axes]
        try:
            self.canvas.figure.savefig(path)
        finally:
            for legend in legends:
                if legend is not None:
                    legend.remove()
            self.__show_highlight(True)
            # Saving changes the layout for the legends and the background of
            # the cursors
            self.canvas.draw_idle()

    def __add_legend(self, ax):
        """
        Adds the legend of the signals of the axes 'ax' with their full names
        and units. Returns the legend, None if the axes have no signals
        """
        signals = [signal for signal in self.signals if signal.ax is ax]
        if not signals:
            return None
        samples = sum(signal.t.size for signal in signals)
        return ax.legend(
            [signal.line for signal in signals],
            [_legend_label(signal.name, signal.info) for signal in signals],
            loc="best" if samples <= LEGEND_BEST_MAX_SAMPLES else "upper right"
        )

    def __info(self, signal: str) -> SignalInfo:
        """
        Gets the metadata of the signal 'signal' (empty if it is unknown)
        """
        return self._signal_info.get(signal, SignalInfo())

    def __plot(self,
               fig: Figure,
               plot_set: list[list[pd.DataFrame]],
               line_kwargs: dict) -> list[PanelSignal]:
        """
        Plots 'plot_set' on the axes of 'fig' with lines of 'line_kwargs'.
        Returns the plotted signals
        """
        signals = []
        fig_rows = len(plot_set)
        ax1 = fig.add_subplot(fig_rows, 1, 1)
        for plots_idx, plots in enumerate(plot_set):
            if plots_idx > 0:
                ax = fig.add_subplot(fig_rows, 1, plots_idx + 1, sharex=ax1)
            else:
                ax = ax1
            for plot in plots:
                if len(plot.columns) != 2:
                    raise PlotterInvalidData("Plot data is invalid")
                name = plot.columns[1]
                plot.plot(
                    plot.columns[0],
                    name,
                    ax=ax,
                    label=name,
                    legend=False,
                    grid=True,
                    **line_kwargs
                )
                t, y = series_arrays(plot)
                signals.append(PanelSignal(str(name), t, y,
                                           ax.get_lines()[-1],
                                           self.__info(name), plots_idx))
            _setup_y_axis(ax, [self.__info(plot.columns[1])
                               for plot in plots])
        return signals

    def __fit_toolbar(self) -> None:
        """
        Sets the default size of the window wide enough for the whole
        toolbar: Qt limits the default size to 2/3 of the screen, which hides
        the last buttons of the toolbar. The window stays within the
        available width of the screen
        """
        self.adjustSize()
        margins = self.verticalLayout.contentsMargins()
        toolbar = self.toolbar.sizeHint().width() + margins.left() + \
                  margins.right()
        available = self.screen().availableGeometry().width()
        self.resize(min(max(self.width(), toolbar), available), self.height())

    def __x_bounds(self) -> tuple[float, float]:
        """
        Gets the range of the data on the X axis: from the first sample to
        the last one of all signals
        """
        signals = [signal for signal in self.signals if signal.t.size]
        if not signals:
            return -math.inf, math.inf
        return (min(float(signal.t[0]) for signal in signals),
                max(float(signal.t[-1]) for signal in signals))

    def __snap_points(self) -> np.ndarray:
        """
        Gets the sample times of the selected signal: the cursors snap to
        them
        """
        if self.panel.selected is None:
            return np.empty(0)
        return self.signals[self.panel.selected].t

    def __connect_panel(self) -> None:
        """
        Connects the panel with the toolbar and the canvas and shows the
        selected signal on the plot
        """
        self.toolbar.cursors_changed.connect(self.panel.set_cursors)
        self.toolbar.cursors_changed.connect(self.__cursors_changed)
        self.toolbar.panel_toggled.connect(self.__panel_toggled)
        self.toolbar.distribution_toggled.connect(self.__distribution_toggled)
        self.panel.selection_changed.connect(self.__signal_selected)
        self.panel.metrics_changed.connect(self.__emit_panel_settings)
        if self.panel.selected is not None:
            self.__highlight(self.panel.selected)

        # Reading the limits autoscales the axes, so their change is
        # connected later
        self.panel.set_view_range(*self.canvas.figure.axes[0].get_xlim())
        self._view_timer.timeout.connect(self.__update_view)
        for ax in self.canvas.figure.axes:
            ax.callbacks.connect("xlim_changed", self.__view_changed)

    def __highlight(self, index: int) -> None:
        """
        Draws the line of the signal 'index' wider and over the other lines,
        restores the previously highlighted line
        """
        self.__show_highlight(False)
        line = self.signals[index].line
        self._highlighted = (line, line.get_linewidth(), line.get_zorder())
        self.__show_highlight(True)
        self.canvas.draw_idle()

    def __show_highlight(self, shown: bool) -> None:
        """
        Draws the highlighted line wider and over the other lines ('shown')
        or with its base width and zorder
        """
        if self._highlighted is None:
            return
        line, width, zorder = self._highlighted
        line.set_linewidth(width * HIGHLIGHT_WIDTH if shown else width)
        line.set_zorder(self._top_zorder if shown else zorder)

    @pyqtSlot(int)
    def __signal_selected(self, index: int) -> None:
        """
        Highlights the selected signal 'index' and snaps the cursors to its
        samples

        Slot for processing "selection_changed" signal from self.panel
        """
        self.__highlight(index)
        self.toolbar.set_snap_points(self.signals[index].t)
        if self.distribution is not None:
            self.distribution.set_signal(index)

    @pyqtSlot(float, float, int, bool)
    def __cursors_changed(self,
                          pos1: float,
                          pos2: float,
                          _active: int,
                          dragging: bool) -> None:
        """
        Passes the positions of the cursors to the distribution window

        Slot for processing "cursors_changed" signal from self.toolbar
        """
        if self.distribution is not None:
            self.distribution.set_cursors(pos1, pos2, dragging)

    def __view_changed(self, _ax) -> None:
        """
        Restarts the delay of the update of the view statistics

        Callback of "xlim_changed" event of the axes
        """
        self._view_timer.start()

    @pyqtSlot()
    def __update_view(self) -> None:
        """
        Updates the statistics of the visible range in the panel and the
        distribution window

        Slot for processing "timeout" signal from self._view_timer
        """
        view = self.canvas.figure.axes[0].get_xlim()
        self.panel.set_view_range(*view)
        if self.distribution is not None:
            self.distribution.set_view_range(*view)

    @pyqtSlot(bool)
    def __panel_toggled(self, visible: bool) -> None:
        """
        Shows or hides the panel

        Slot for processing "panel_toggled" signal from self.toolbar
        """
        self.panel.setVisible(visible)
        self.__emit_panel_settings()

    @pyqtSlot(bool)
    def __distribution_toggled(self, shown: bool) -> None:
        """
        Opens the distribution window of the selected signal or closes it

        Slot for processing "distribution_toggled" signal from self.toolbar
        """
        if shown and self.distribution is None:
            self.distribution = DistributionWindow(
                self.signals, self._distribution_options,
                index=self.panel.selected,
                view=self.canvas.figure.axes[0].get_xlim(),
                cursors=self.panel.cursors, parent=self
            )
            self.distribution.closed.connect(self.__distribution_closed)
            self.distribution.show()
        elif not shown and self.distribution is not None:
            self.distribution.close()

    @pyqtSlot()
    def __distribution_closed(self) -> None:
        """
        Forgets the closed distribution window and unchecks its button

        Slot for processing "closed" signal from self.distribution
        """
        self.distribution = None
        self.toolbar.set_distribution_checked(False)

    @pyqtSlot()
    def __emit_panel_settings(self) -> None:
        """
        Emits the changed settings of the panel
        """
        self.panel_settings_changed.emit(self.panel_settings)

    # pylint: disable-next=invalid-name
    def closeEvent(self, _) -> None:
        """
        Overriden closeEvent() from QWidget for emitting closed() signal
        with window title. The distribution window is closed with it
        """
        if self.distribution is not None:
            self.distribution.close()
        self.closed.emit(self.windowTitle())
