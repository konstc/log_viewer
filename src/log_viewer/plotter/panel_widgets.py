""" Widgets of the signal panel of the plot window """

from dataclasses import dataclass

from matplotlib.colors import to_rgba
from PyQt6.QtCore import QItemSelectionModel, QModelIndex, QPointF, QSize, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPalette, QPen, QPixmap
from PyQt6.QtWidgets import QAbstractItemView, QHBoxLayout, QLabel, \
                            QTreeWidget, QWidget

# Size of the samples of plot lines
SAMPLE_SIZE = QSize(20, 10)

# Palette role of the secondary texts
SECONDARY = QPalette.ColorRole.PlaceholderText

_PEN_STYLES = {
    "-": Qt.PenStyle.SolidLine,
    "solid": Qt.PenStyle.SolidLine,
    "--": Qt.PenStyle.DashLine,
    "dashed": Qt.PenStyle.DashLine,
    "-.": Qt.PenStyle.DashDotLine,
    "dashdot": Qt.PenStyle.DashDotLine,
    ":": Qt.PenStyle.DotLine,
    "dotted": Qt.PenStyle.DotLine,
}

def line_pixmap(color, linestyle, width: float, ratio: float = 1.0) -> QPixmap:
    """
    Draws a sample of a plot line with matplotlib 'color', 'linestyle' and
    'width' on a transparent pixmap of SAMPLE_SIZE for the device pixel
    'ratio'
    """
    image = QImage(round(SAMPLE_SIZE.width() * ratio),
                   round(SAMPLE_SIZE.height() * ratio),
                   QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(ratio)
    image.fill(Qt.GlobalColor.transparent)

    pen = QPen(QColor.fromRgbF(*to_rgba(color)))
    pen.setStyle(_PEN_STYLES.get(linestyle, Qt.PenStyle.SolidLine))
    pen.setWidthF(min(max(width * 1.5, 1.5), 3.0))
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)

    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(pen)
    middle = SAMPLE_SIZE.height() / 2
    painter.drawLine(QPointF(0, middle), QPointF(SAMPLE_SIZE.width(), middle))
    painter.end()
    # The pixmap may get the format of the screen: the ratio is set after it
    pixmap = QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(ratio)
    return pixmap

def set_bold(label: QLabel, bold: bool) -> None:
    """
    Makes the font of 'label' bold or normal
    """
    font = label.font()
    if font.bold() != bold:
        font.setBold(bold)
        label.setFont(font)

def secondary_label(text: str = "") -> QLabel:
    """
    Gets a label with 'text' of the secondary color of the palette
    """
    label = QLabel(text)
    label.setForegroundRole(SECONDARY)
    return label

def _selectable(index: QModelIndex) -> bool:
    """
    Checks that the item 'index' can be selected
    """
    return bool(index.flags() & Qt.ItemFlag.ItemIsSelectable)

class ElidedLabel(QLabel):
    """
    Label showing its text elided in the middle if it does not fit
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._text = ""

    def full_text(self) -> str:
        """
        Gets the text which is not elided
        """
        return self._text

    def set_full_text(self, text: str) -> None:
        """
        Sets the text shown elided if it does not fit
        """
        self._text = text
        self.updateGeometry()
        self.__elide()

    def __elide(self) -> None:
        super().setText(self.fontMetrics().elidedText(
            self._text, Qt.TextElideMode.ElideMiddle,
            self.contentsRect().width()
        ))

    def sizeHint(self) -> QSize: # pylint: disable=invalid-name
        """
        Overrided sizeHint() from QLabel: the size of the full text
        """
        margins = self.contentsMargins()
        return QSize(self.fontMetrics().horizontalAdvance(self._text) +
                     margins.left() + margins.right() + 1,
                     super().sizeHint().height())

    def minimumSizeHint(self) -> QSize: # pylint: disable=invalid-name
        """
        Overrided minimumSizeHint() from QLabel: the text can be elided
        """
        return QSize(self.fontMetrics().horizontalAdvance("…"),
                     super().minimumSizeHint().height())

    def resizeEvent(self, event) -> None: # pylint: disable=invalid-name
        """
        Overrided resizeEvent() from QLabel: elides the text for the new size
        """
        super().resizeEvent(event)
        self.__elide()

class SectionHeader(QWidget):
    """
    Header of a section of the panel: the title and the selected signal with
    its line sample and unit or a note of the secondary color on the right
    """

    def __init__(self, title: str, parent=None) -> None:
        super().__init__(parent)
        self.title = secondary_label(title)
        self.sample = QLabel()
        self.name = ElidedLabel()
        self.name.setAlignment(Qt.AlignmentFlag.AlignRight |
                               Qt.AlignmentFlag.AlignVCenter)
        self.unit = secondary_label()
        self.note = secondary_label()
        self.sample.hide()
        self.unit.hide()
        self.note.hide()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 0, 6, 0)
        layout.addWidget(self.title)
        layout.addStretch(1)
        layout.addWidget(self.sample)
        layout.addWidget(self.name)
        layout.addWidget(self.unit)
        layout.addWidget(self.note)

    def set_note(self, note: str) -> None:
        """
        Shows the 'note' on the right, hides it if it is empty
        """
        self.note.setText(note)
        self.note.setVisible(bool(note))

    def set_signal(self,
                   sample: QPixmap | None,
                   name: str,
                   tooltip: str = "",
                   unit: str = "") -> None:
        """
        Shows the signal 'name' with its line 'sample' and 'unit' (if any)
        """
        self.sample.setPixmap(sample if sample is not None else QPixmap())
        self.sample.setVisible(sample is not None)
        self.name.set_full_text(name)
        self.name.setToolTip(tooltip)
        self.unit.setText(unit)
        self.unit.setVisible(bool(unit))

@dataclass
class CursorRow:
    """
    Labels of a row of the cursor readings
    """
    sample: QLabel
    name: QLabel
    x: QLabel
    y: QLabel

    def widgets(self) -> tuple[QLabel, QLabel, QLabel, QLabel]:
        """
        Gets the labels of the row in the order of the columns
        """
        return (self.sample, self.name, self.x, self.y)

    def set_visible(self, visible: bool) -> None:
        """
        Shows or hides the row
        """
        for widget in self.widgets():
            widget.setVisible(visible)

class SignalTree(QTreeWidget):
    """
    Tree of signals in which exactly one signal is selected. Group items can
    not be selected and are skipped by the keyboard navigation
    """

    # pylint: disable-next=invalid-name
    def moveCursor(self, cursorAction, modifiers) -> QModelIndex:
        """
        Overrided moveCursor() from QTreeWidget: groups are always expanded
        and are skipped
        """
        action = QAbstractItemView.CursorAction
        if cursorAction in (action.MoveLeft, action.MoveRight):
            return self.currentIndex()
        index = super().moveCursor(cursorAction, modifiers)
        steps = (self.indexBelow, self.indexAbove)
        if cursorAction in (action.MoveUp, action.MovePrevious,
                            action.MovePageUp):
            steps = (self.indexAbove, self.indexBelow)
        for step in steps:
            found = index
            while found.isValid() and not _selectable(found):
                found = step(found)
            if found.isValid():
                return found
        return self.currentIndex()

    # pylint: disable-next=invalid-name
    def selectionCommand(self, index, _event=None):
        """
        Overrided selectionCommand() from QTreeWidget: the selection is never
        cleared, e.g. by a click on an empty space or by Ctrl+click
        """
        if index.isValid() and _selectable(index):
            return (QItemSelectionModel.SelectionFlag.ClearAndSelect |
                    QItemSelectionModel.SelectionFlag.Rows)
        return QItemSelectionModel.SelectionFlag.NoUpdate
