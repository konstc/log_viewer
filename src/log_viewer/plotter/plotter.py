""" Plotter main module """

from abc import ABC, abstractmethod
import enum
import logging
import os
import tempfile
from typing import Iterable, Literal

import can
import cantools
import numpy
import pandas as pd

from .computed import ComputedChannel, Resolution, resolve
from .exceptions import PlotterInitError, PlotterPlotError
from .expression import ExpressionError, evaluate
from .plot_window import PlotWindow, series_arrays
from .signal_info import SignalInfo, format_time
from .spectrum import SpectrumOptions, amplitude_spectrum, describe

# A signal: sample times and values
Signal = tuple[numpy.ndarray, numpy.ndarray]

class LogOpenProgress(enum.Enum):
    """
    Open progress states
    """
    OPEN_NOT_STARTED = enum.auto()
    OPEN_COMPLETED = enum.auto()
    OPEN_IN_PROGRESS = enum.auto()
    OPEN_FAILED = enum.auto()

# pylint: disable-next=too-many-instance-attributes
class BasePlotter(ABC):
    """
    Abstract base plotter
    """

    TIMESTAMP_DEFAULT = "timestamp"
    # Drawstyle used by plot() for drawstyle="auto"
    DEFAULT_DRAWSTYLE: Literal["steps", "lines"] = "lines"
    # Unit of the timestamps: "s" or None if it is unknown
    TIME_UNIT: str | None = None
    # Name of the time column of the plots of signals over seconds, the label
    # of their X axis
    TIME_COLUMN = "Time, s"

    def __init__(self,
                 filename: os.PathLike[str]) -> None:

        if not os.path.isfile(filename):
            raise PlotterInitError

        self._filename = filename
        self._opened = False
        self._df = pd.DataFrame()
        self._timestamp = self.TIMESTAMP_DEFAULT
        self._time_unit = self.TIME_UNIT
        self._computed: list[ComputedChannel] = []
        # Computed channels resolved against the signals of the file
        self._resolved: dict[str, Resolution] = {}
        # Signals of computed channels or their errors by (name, hold)
        self._cache: dict[tuple[str, bool], Signal | ExpressionError] = {}
        self._skipped: list[tuple[str, str]] = []

    @property
    def time_unit(self) -> str | None:
        """
        Returns the unit of the timestamps: "s" or None if it is unknown. It
        is TIME_UNIT of the plotter unless the opening converts the
        timestamps into seconds
        """
        return self._time_unit

    @property
    def plot_vars(self) -> list[str]:
        """
        Returns a list of plot vars labels: the signals of the file and the
        available computed channels
        """
        if self._opened:
            return self._source_vars() + [
                channel.name for channel in self._computed
                if self.is_computed(channel.name)
            ]
        return []

    def _source_vars(self) -> list[str]:
        """
        Returns the names of the signals of the opened file
        """
        pvars = list(self._df)
        if self._timestamp in pvars:
            pvars.remove(self._timestamp)
        return pvars

    @property
    def source_vars(self) -> list[str]:
        """
        Returns the names of the signals of the opened file without the
        computed channels, [] if the file is not opened
        """
        return self._source_vars() if self._opened else []

    @property
    def skipped(self) -> list[tuple[str, str]]:
        """
        Returns the plot vars skipped by the last plot() and the reasons:
        computed channels which cannot be computed and signals without a
        spectrum
        """
        return list(self._skipped)

    @property
    def is_opened(self) -> bool:
        """
        Returns the plotter open state (True if successfully opened)
        """
        return self._opened

    def signal_info(self, var: str) -> SignalInfo:
        """
        Returns the metadata (unit, comment, value table) of the plot var
        'var'. A computed channel has its unit and the comment "= <expression>"
        followed by its description. Signals of the plotters without metadata
        have an empty SignalInfo
        """
        if self.is_computed(var):
            channel = self._resolved[var].channel
            comment = "= " + channel.expression
            if channel.description:
                comment += "\n" + channel.description
            return SignalInfo(unit=channel.unit or None, comment=comment)
        return self._source_info(var)

    def _source_info(self, var: str) -> SignalInfo: # pylint: disable=unused-argument
        """
        Returns the metadata of the signal 'var' of the file. Plotters without
        metadata return an empty SignalInfo
        """
        return SignalInfo()

    def is_computed(self, var: str) -> bool:
        """
        Checks that 'var' is an available computed channel
        """
        resolution = self._resolved.get(var)
        return resolution is not None and resolution.error is None

    def set_computed(
            self,
            channels: Iterable[ComputedChannel]
    ) -> dict[str, str | None]:
        """
        Sets the computed channels and resolves them against the signals of
        the opened file: it is called after the opening. Returns the status
        of each channel by its name: None if it is available, otherwise why
        it is not. A channel named as a signal of the file is unavailable:
        the signal of the file is plotted
        """
        self._computed = list(channels)
        self._resolved = self.resolve_computed(self._computed)
        self._cache = {}
        statuses = {name: resolution.error
                    for name, resolution in self._resolved.items()}
        for name, error in statuses.items():
            if error is not None:
                logging.info("Computed channel %s is unavailable: %s", name,
                             error)
        return statuses

    def resolve_computed(
            self,
            channels: Iterable[ComputedChannel]
    ) -> dict[str, Resolution]:
        """
        Resolves the computed 'channels' against the signals of the opened
        file without setting them (see computed.resolve()). The name of the
        timestamp column is reserved
        """
        return resolve(channels, self.source_vars, reserved=[self._timestamp])

    def holds(self, drawstyle: str) -> bool:
        """
        Checks that the values are held between the samples with 'drawstyle':
        "steps", "lines" or "auto" for DEFAULT_DRAWSTYLE of the plotter
        """
        if drawstyle == "auto":
            drawstyle = self.DEFAULT_DRAWSTYLE
        return drawstyle == "steps"

    def __compute(self,
                  name: str,
                  hold: bool,
                  resolved: dict[str, Resolution],
                  cache: dict) -> Signal:
        """
        Gets the signal of the available computed channel 'name' of 'resolved'
        with 'hold': the channels it depends on are computed first. The
        signals and errors are kept in 'cache' by (name, hold). Raises
        ExpressionError if it cannot be computed
        """
        needed = {name}
        stack = [name]
        while stack:
            for dep in resolved[stack.pop()].deps:
                if dep not in needed:
                    needed.add(dep)
                    stack.append(dep)
        # Available channels are resolved in the order of computation
        for current, resolution in resolved.items():
            if current not in needed or (current, hold) in cache:
                continue
            signals = {}
            try:
                for ref in resolution.refs:
                    if ref in signals:
                        continue
                    if ref in resolution.deps:
                        signals[ref] = self.__cached(ref, hold, cache)
                    else:
                        signals[ref] = series_arrays(self._get_series(ref))
                cache[(current, hold)] = evaluate(
                    resolution.expression,
                    [signals[ref] for ref in resolution.refs], hold
                )
            except ExpressionError as err:
                cache[(current, hold)] = err
        return self.__cached(name, hold, cache)

    @staticmethod
    def __cached(name: str, hold: bool, cache: dict) -> Signal:
        """
        Gets the computed signal of 'name' from 'cache', raises its error
        """
        result = cache[(name, hold)]
        if isinstance(result, ExpressionError):
            raise ExpressionError(result.message, result.offset)
        return result

    def _series(self, var: str, hold: bool) -> pd.DataFrame:
        """
        Returns a DataFrame with timestamp and 'var' columns: the samples of
        a signal of the file without NaN values or the computed channel with
        'hold' (values held between the samples or interpolated). Raises
        ExpressionError if the computed channel cannot be computed
        """
        if not self.is_computed(var):
            return self._get_series(var)
        t, y = self.__compute(var, hold, self._resolved, self._cache)
        return pd.DataFrame({self._timestamp: t, var: y})

    def preview(self,
                channel: ComputedChannel,
                hold: bool,
                channels: Iterable[ComputedChannel] | None = None) -> str:
        """
        Computes the computed 'channel' (maybe not set yet) with 'hold'. It
        may refer to the other computed 'channels', to the set ones if None:
        a channel with its name is replaced. Returns the number of samples and
        the time range or the error
        """
        if not self._opened:
            return "Error: no file opened"
        channels = [other for other in
                    (self._computed if channels is None else channels)
                    if other.name != channel.name] + [channel]
        resolved = self.resolve_computed(channels)
        error = resolved[channel.name].error
        if error is not None:
            return "Error: " + error
        try:
            t, _ = self.__compute(channel.name, hold, resolved, {})
        except ExpressionError as err:
            return "Error: " + err.message
        return f"{t.size} samples from {format_time(t[0], self.time_unit)} " \
               f"to {format_time(t[-1], self.time_unit)}"

    @abstractmethod
    def open(self) -> LogOpenProgress:
        """
        Performs an opening process. Should be overriden by the child classes.
        """
        return LogOpenProgress.OPEN_FAILED

    def _get_series(self, var: str) -> pd.DataFrame:
        """
        Returns a DataFrame with timestamp and 'var' columns without NaN values
        of 'var'
        """
        return self._df.filter([self._timestamp, var]).dropna(subset=var)

    def _plot_series(self, var: str, hold: bool) -> pd.DataFrame:
        """
        Returns the series of 'var' plotted over time with 'hold': the
        timestamp column is TIME_COLUMN if the timestamps are in seconds, the
        label of the X axis. Otherwise it keeps its name
        """
        series = self._series(var, hold)
        if self.time_unit == "s":
            series = series.rename(columns={self._timestamp: self.TIME_COLUMN})
        return series

    def _frequency_column(self) -> str:
        """
        Gets the name of the frequency column of spectra, the label of their X
        axis: in Hz if the timestamps are in seconds, in 1/unit of the
        timestamps otherwise
        """
        return "Frequency, Hz" if self.time_unit == "s" else "Frequency"

    def _spectrum(self,
                  var: str,
                  hold: bool,
                  options: SpectrumOptions) -> tuple[pd.DataFrame, SignalInfo]:
        """
        Gets the amplitude spectrum of the plot var 'var' with 'options' as a
        DataFrame with the frequency and 'var' columns and its metadata: the
        unit of the amplitude ("dB" for the dB scale) and the comment of the
        signal followed by the description of the spectrum. Irregular samples
        are resampled with 'hold'. Raises ValueError if the spectrum cannot be
        computed: less than two samples, zero duration or a computed channel
        which cannot be computed
        """
        t, y = series_arrays(self._series(var, hold))
        freqs, values, info = amplitude_spectrum(t, y, hold, options)
        signal = self.signal_info(var)
        description = describe(info, signal.unit, self.time_unit)
        # The value table does not apply to amplitudes
        return pd.DataFrame({self._frequency_column(): freqs, var: values}), \
            SignalInfo(
                unit="dB" if options.scale == "db" else signal.unit,
                comment=f"{signal.comment}\n{description}" if signal.comment
                        else description
            )

    # pylint: disable-next=too-many-locals,too-many-arguments,too-many-positional-arguments
    def plot(self,
             vars_set: list[list[str]],
             spectrum: bool,
             plotstyle: str = "default",
             linestyle: str = "solid",
             linewidth: float = 1.0,
             marker: str = "none",
             cursor_style: str = "dashed",
             cursor_width: float = 0.5,
             cursor_color: str = "red",
             drawstyle: Literal["auto", "steps", "lines"] = "auto",
             panel_visible: bool = True,
             metrics: list[str] | None = None,
             spectrum_options: SpectrumOptions | None = None
             ) -> PlotWindow:
        """
        Performs plotting

        :param spectrum: Amplitude spectra of the signals are plotted. Signals
            without a spectrum (less than two samples or zero duration) are
            skipped, as well as computed channels which cannot be computed.
            The skipped signals are kept in 'skipped'
        :param drawstyle: "steps", "lines" or "auto" for DEFAULT_DRAWSTYLE of
            the plotter. Spectrum is always drawn with lines, but irregularly
            sampled signals are resampled for it as their curves of this
            drawstyle: the values are held with "steps" and interpolated with
            "lines"
        :param panel_visible: The signal panel of the window is shown
        :param metrics: Ids of the metrics shown in the statistics of the
            panel, the default ones if None
        :param spectrum_options: Options of the spectrum, the default ones if
            None
        """
        if not self._opened:
            raise PlotterPlotError

        hold = self.holds(drawstyle)
        if drawstyle == "auto":
            drawstyle = self.DEFAULT_DRAWSTYLE
        options = spectrum_options or SpectrumOptions()

        self._skipped = []
        signal_info = {}
        plot_set = []
        for pvars in vars_set:
            if not any(x in self.plot_vars for x in pvars):
                raise PlotterPlotError
            plots = []
            for var in pvars:
                try:
                    if spectrum:
                        frame, signal_info[var] = self._spectrum(var, hold,
                                                                 options)
                    else:
                        frame = self._plot_series(var, hold)
                        signal_info[var] = self.signal_info(var)
                except ValueError as err:
                    logging.warning("%s of %s is skipped: %s",
                                    "Spectrum" if spectrum else "Plot", var,
                                    err)
                    self._skipped.append((var, str(err)))
                    continue
                plots.append(frame)
            if plots:
                plot_set.append(plots)
        if not plot_set:
            raise PlotterPlotError

        return PlotWindow(
            plot_set=plot_set,
            # A spectrum does not replace the plot of the same signals
            title=("Spectrum: " if spectrum else "Plot: ") + str(vars_set),
            cursor_style=cursor_style,
            cursor_width=cursor_width,
            cursor_color=cursor_color,
            plotstyle=plotstyle,
            linestyle=linestyle,
            linewidth=linewidth,
            marker=marker,
            drawstyle="lines" if spectrum else drawstyle,
            signal_info=signal_info,
            time_unit=self.time_unit,
            spectrum=spectrum,
            panel_visible=panel_visible,
            metrics=metrics
        )

class SimpleCsvPlotter(BasePlotter):
    """
    Plotter to plot CSV data
    """

    # CSV columns are usually sampled values of continuous signals
    DEFAULT_DRAWSTYLE = "lines"
    # The timestamp column may be in any units or just a row number, unless
    # its unit is given
    TIME_UNIT = None
    # Units of the timestamp column: their scales to seconds, None for an
    # unknown unit
    TIMESTAMP_UNITS = {"none": None, "s": 1.0, "ms": 1e-3, "us": 1e-6,
                       "ns": 1e-9}

    # pylint: disable-next=too-many-arguments,too-many-positional-arguments
    def __init__(self,
                 filename: os.PathLike[str],
                 delimiter: str,
                 timestamp: str,
                 scales: dict[str, float],
                 timestamp_unit: str = "none") -> None:
        """
        :param timestamp: Name of the timestamp column. Rows are numbered if
            there is no such column
        :param scales: Scales of the columns by their names
        :param timestamp_unit: Unit of the timestamp column: "none" if it is
            unknown, "s", "ms", "us" or "ns" to convert the timestamps into
            seconds
        """
        super().__init__(filename)

        if not delimiter or not timestamp or \
           timestamp_unit not in self.TIMESTAMP_UNITS:
            raise PlotterInitError

        self._timestamp = timestamp
        self._delimiter = delimiter
        self._scales = scales
        self._timestamp_unit = timestamp_unit

    def __convert_timestamps(self) -> None:
        """
        Converts the timestamp column of the given unit into float seconds.
        Raises ValueError for timestamps which are not numbers
        """
        scale = self.TIMESTAMP_UNITS[self._timestamp_unit]
        if scale is None:
            return
        self._df[self._timestamp] = pd.to_numeric(
            self._df[self._timestamp]
        ).astype(numpy.float64) * scale
        self._time_unit = "s"
        if self._timestamp in self._scales:
            logging.warning("The scale of the timestamp column %s is applied "
                            "to the seconds converted from %s: the time may "
                            "be converted twice", self._timestamp,
                            self._timestamp_unit)

    def open(self) -> LogOpenProgress:
        """
        Performs an opening process
        """
        self._df = pd.read_csv(self._filename, delimiter=self._delimiter)
        self._time_unit = self.TIME_UNIT
        columns = list(self._df.columns)
        if self._timestamp in columns:
            self.__convert_timestamps()
            self._df = self._df.sort_values(by=[self._timestamp])
        else:
            if self._timestamp_unit != "none":
                logging.warning("No timestamp column %s: rows are numbered, "
                                "the timestamp unit %s is ignored",
                                self._timestamp, self._timestamp_unit)
            self._df[self._timestamp] = range(0, len(self._df))

        # Apply scales
        for var, scale in self._scales.items():
            if var in columns:
                # pylint: disable-next=cell-var-from-loop
                self._df[var] = self._df[var].apply(lambda x: x * scale)

        self._opened = True
        return LogOpenProgress.OPEN_COMPLETED

_INT_DTYPES = [numpy.dtype(x) for x in ("int8", "uint8", "int16", "uint16",
                                        "int32", "uint32", "int64", "uint64")]

def _signal_dtype(signal) -> numpy.dtype:
    """
    Returns the smallest dtype which holds all decoded values of the given
    cantools 'signal'. Multiplexed signals may be absent in a message, so they
    always get a float dtype to be able to store NaN.
    """
    scale, offset = signal.scale, signal.offset
    if signal.is_float:
        if signal.length == 32 and scale == 1 and offset == 0:
            return numpy.dtype(numpy.float32)
        return numpy.dtype(numpy.float64)

    if signal.is_signed:
        raw_min = -(1 << (signal.length - 1))
        raw_max = (1 << (signal.length - 1)) - 1
    else:
        raw_min, raw_max = 0, (1 << signal.length) - 1
    val_min, val_max = sorted((raw_min * scale + offset,
                               raw_max * scale + offset))

    if (signal.multiplexer_ids is None and float(scale).is_integer()
            and float(offset).is_integer()):
        for dtype in _INT_DTYPES:
            info = numpy.iinfo(dtype)
            if info.min <= val_min and val_max <= info.max:
                return dtype

    # float32 keeps every step of the signal distinguishable if the number of
    # steps from zero fits into its 24-bit mantissa
    if scale and max(abs(val_min), abs(val_max)) / abs(scale) < (1 << 24):
        return numpy.dtype(numpy.float32)
    return numpy.dtype(numpy.float64)

class _MessageStore:
    """
    Temporary on-disk storage of decoded rows of one J1939 message instance.
    Rows are collected in a fixed-size buffer and appended to a raw binary
    file when the buffer is full.
    """

    def __init__(self, path: str, signals: list, buffer_rows: int) -> None:
        """
        :param signals: list of cantools signals of the message
        """
        self._path = path
        self.signals = [sig.name for sig in signals]
        # Field 0 is a timestamp, the rest are signals in the DBC order
        self._dtype = numpy.dtype(
            [("f0", numpy.float64)] +
            [(f"f{idx + 1}", _signal_dtype(sig))
             for idx, sig in enumerate(signals)]
        )
        self._buffer = numpy.empty(buffer_rows, dtype=self._dtype)
        self._count = 0

    def append(self, timestamp: float, values: dict) -> None:
        """
        Appends a row with the given 'timestamp' and decoded signal 'values'.
        Signals absent in 'values' (e.g. multiplexed ones) are stored as NaN.
        """
        self._buffer[self._count] = (timestamp, *(
            values.get(sig, numpy.nan) for sig in self.signals
        ))
        self._count += 1
        if self._count == len(self._buffer):
            self.flush()

    def flush(self) -> None:
        """
        Appends buffered rows to the file
        """
        if self._count:
            with open(self._path, "ab") as file:
                self._buffer[:self._count].tofile(file)
            self._count = 0

    def load(self, timestamp: str) -> pd.DataFrame:
        """
        Returns all stored rows as a DataFrame with 'timestamp' column and
        signal columns. Signals which have no values are dropped.
        """
        self.flush()
        data = numpy.fromfile(self._path, dtype=self._dtype)
        df = pd.DataFrame({
            name: data[field] for name, field
            in zip([timestamp] + self.signals, self._dtype.names)
        })
        return df.dropna(axis="columns", how="all")

# pylint: disable-next=too-many-instance-attributes
class J1939DumpPlotter(BasePlotter):
    """
    Plotter to plot various J1939 dump data
    """

    MASK_WO_SA = 0xffffff00
    PDU1_TEMPLATE = "{can}SA{sa}.PDU1.DA{da}.{msg}"
    PDU2_TEMPLATE = "{can}SA{sa}.PDU2.GE{ge}.{msg}"
    BUFFER_ROWS = 1024
    BATCH_FRAMES = 1000
    DEFAULT_DRAWSTYLE = "steps"
    TIME_UNIT = "s"

    def __init__(self,
                 filename: os.PathLike[str],
                 dbc_files: list[str],
                 asc_base: str = "hex",
                 asc_rel_timestamp: bool = True) -> None:
        super().__init__(filename)

        if not dbc_files:
            raise PlotterInitError

        if not any(os.path.isfile(x) for x in dbc_files):
            raise PlotterInitError

        self._db = cantools.db.Database(frame_id_mask=self.MASK_WO_SA)
        for dbc_file_path in dbc_files:
            self._db.add_dbc_file(dbc_file_path)
        for msg in self._db._messages:
            msg._frame_id &= self.MASK_WO_SA
        self._db.refresh()

        self._asc_base = asc_base
        self._asc_rel_timestamp = asc_rel_timestamp

        self._open_progress = LogOpenProgress.OPEN_NOT_STARTED
        self._processed = 0
        self._reader = None
        self._msg_iterator = None
        self._temp_dir = None
        self._stores: dict[str, _MessageStore] = {}
        # Message instance name -> DataFrame with timestamp and its signals
        self._frames: dict[str, pd.DataFrame] = {}
        # Plot var -> (message instance name, signal name)
        self._vars: dict[str, tuple[str, str]] = {}
        # Message instance name -> signal name -> cantools signal
        self._db_signals: dict[str, dict[str, cantools.db.Signal]] = {}

    @property
    def processed(self) -> int:
        """
        Returns a number of currently processed messages while opening
        """
        return self._processed

    def _source_vars(self) -> list[str]:
        """
        Returns the names of the decoded signals
        """
        return list(self._vars)

    def _source_info(self, var: str) -> SignalInfo:
        """
        Returns the metadata of the decoded signal 'var' from the database
        """
        if var not in self._vars:
            return SignalInfo()
        key, sig = self._vars[var]
        signal = self._db_signals[key][sig]
        choices = None
        if signal.choices:
            # Names are NamedSignalValue objects in cantools
            choices = {int(value): str(name)
                       for value, name in signal.choices.items()}
        return SignalInfo(unit=signal.unit or None,
                          comment=signal.comment or None,
                          choices=choices)

    def _get_series(self, var: str) -> pd.DataFrame:
        key, sig = self._vars[var]
        # Signals are stored in compact dtypes, but the plot window (e.g. RMS)
        # expects float values to avoid integer overflows
        return self._frames[key][[self._timestamp, sig]].dropna(
            subset=sig
        ).astype({sig: numpy.float64}).rename(columns={sig: var})

    def close(self) -> None:
        """
        Removes temporary files of the opening process
        """
        self._stores = {}
        if self._temp_dir:
            self._temp_dir.cleanup()
            self._temp_dir = None

    def __decode_message(self, msg: can.Message) -> tuple:
        """
        Returns a tuple of cantools message and decoded message data for the
        given CAN message 'msg'
        """
        frame_id = msg.arbitration_id & self.MASK_WO_SA
        try:
            _msg = self._db.get_message_by_frame_id(frame_id)
        except KeyError:
            return (None, None)
        return (_msg, _msg.decode(msg.data, decode_choices=False))

    def __get_store(self, key: str, db_msg) -> _MessageStore:
        """
        Returns a store for the message instance 'key', creates it if needed
        """
        store = self._stores.get(key)
        if store is None:
            path = os.path.join(self._temp_dir.name,
                                str(len(self._stores)) + ".bin")
            store = _MessageStore(path, db_msg.signals, self.BUFFER_ROWS)
            self._stores[key] = store
            self._db_signals[key] = {sig.name: sig for sig in db_msg.signals}
        return store

    def __load_frames(self) -> None:
        """
        Loads all stored message instances to DataFrames
        """
        self._frames = {}
        self._vars = {}
        for key, store in self._stores.items():
            df = store.load(self._timestamp)
            self._frames[key] = df
            for sig in df.columns[1:]:
                self._vars[key + "." + sig] = (key, sig)

    def __store_message(self, msg: can.Message) -> None:
        """
        Decodes the given CAN message 'msg' and stores it to a store of its
        message instance. Messages absent in the database are skipped.
        """
        db_msg, decoded = self.__decode_message(msg)
        if not db_msg:
            return
        if msg.channel:
            if isinstance(msg.channel, str):
                can_ch = msg.channel + "."
            else:
                can_ch = "CAN" + str(msg.channel) + "."
        else:
            can_ch = ""
        frame_unp = cantools.j1939.frame_id_unpack(msg.arbitration_id)
        if cantools.j1939.is_pdu_format_1(frame_unp.pdu_format):
            data_key = self.PDU1_TEMPLATE.format(
                can=can_ch,
                sa=str(frame_unp.source_address),
                da=str(frame_unp.pdu_specific),
                msg=db_msg.name
            )
        else:
            data_key = self.PDU2_TEMPLATE.format(
                can=can_ch,
                sa=str(frame_unp.source_address),
                ge=str(frame_unp.pdu_specific),
                msg=db_msg.name
            )
        self.__get_store(data_key, db_msg).append(msg.timestamp, decoded)

    # pylint: disable-next=too-many-branches
    def open(self) -> LogOpenProgress:
        """
        Performs an opening step: processes up to BATCH_FRAMES messages
        """

        if self._open_progress == LogOpenProgress.OPEN_FAILED:
            self._open_progress = LogOpenProgress.OPEN_NOT_STARTED
        elif self._open_progress == LogOpenProgress.OPEN_COMPLETED:
            return self._open_progress

        if self._open_progress == LogOpenProgress.OPEN_NOT_STARTED:
            # Select the reader
            _, ext = os.path.splitext(self._filename)
            ext = ext.lower()
            if ext == ".log":
                self._reader = can.CanutilsLogReader(self._filename)
            elif ext == ".asc":
                self._reader = can.ASCReader(self._filename,
                                             self._asc_base,
                                             self._asc_rel_timestamp)
            elif ext == ".blf":
                self._reader = can.BLFReader(self._filename)
            elif ext == ".csv":
                self._reader = can.CSVReader(self._filename)
            else:
                raise ImportError("Format is not supported",
                                  path=self._filename)

            # Generate an iterator
            self._msg_iterator = iter(self._reader)

            self._processed = 0
            self._open_progress = LogOpenProgress.OPEN_IN_PROGRESS
            self.close()
            self._db_signals = {}
            self._temp_dir = tempfile.TemporaryDirectory()

        for _ in range(self.BATCH_FRAMES):
            try:
                msg = next(self._msg_iterator)
            except StopIteration as exc:
                try:
                    self.__load_frames()
                finally:
                    self.close()
                if self._vars:
                    self._opened = True
                    self._open_progress = LogOpenProgress.OPEN_COMPLETED
                else:
                    self._open_progress = LogOpenProgress.OPEN_FAILED
                    raise ImportError("No data to plot in the given file",
                                      path=self._filename) from exc
                break
            self.__store_message(msg)
            self._processed += 1

        return self._open_progress
