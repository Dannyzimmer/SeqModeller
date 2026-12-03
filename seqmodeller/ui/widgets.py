"""Small Qt helpers shared by the UI."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from PyQt6.QtCore import QModelIndex, QPoint, QSignalBlocker, Qt, QTimer
from PyQt6.QtGui import QFont, QGuiApplication, QPalette
from PyQt6.QtWidgets import (
    QApplication,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


@contextmanager
def block_signals(*widgets) -> Iterator[None]:
    blockers = [QSignalBlocker(widget) for widget in widgets]
    try:
        yield
    finally:
        del blockers


class HintPopup(QFrame):
    """Frameless, wrapped help hint shown after hovering an InfoButton."""

    _current: HintPopup | None = None

    def __init__(self, title: str, description: str) -> None:
        super().__init__(
            None,
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFrameShape(QFrame.Shape.NoFrame)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(4)
        title_label = QLabel(title)
        title_font = QFont(title_label.font())
        title_font.setWeight(QFont.Weight.DemiBold)
        title_label.setFont(title_font)
        description_label = QLabel(description)
        description_label.setWordWrap(True)
        description_label.setTextFormat(Qt.TextFormat.PlainText)
        description_label.setMaximumWidth(360)
        layout.addWidget(title_label)
        layout.addWidget(description_label)
        palette = QApplication.instance().palette()
        background = palette.color(QPalette.ColorRole.ToolTipBase).name()
        foreground = palette.color(QPalette.ColorRole.ToolTipText).name()
        border = palette.color(QPalette.ColorRole.Mid).name()
        self.setStyleSheet(
            "QFrame {"
            f" background-color: {background}; color: {foreground};"
            f" border: 1px solid {border}; border-radius: 8px; }}"
            f" QLabel {{ color: {foreground}; background: transparent; }}"
        )
        self.adjustSize()

    @classmethod
    def show_for(cls, anchor: QWidget, title: str, description: str) -> None:
        if cls._current is not None:
            cls._current.close()
        popup = cls(title, description)
        position = anchor.mapToGlobal(QPoint(anchor.width() + 8, 0))
        screen = QGuiApplication.screenAt(position)
        if screen is not None:
            available = screen.availableGeometry()
            if position.x() + popup.width() > available.right():
                position.setX(anchor.mapToGlobal(QPoint(0, anchor.height() + 6)).x())
            if position.y() + popup.height() > available.bottom():
                position.setY(available.bottom() - popup.height())
        popup.move(position)
        popup.show()
        cls._current = popup

    @classmethod
    def hide_current(cls) -> None:
        if cls._current is not None:
            cls._current.close()
            cls._current = None

    def closeEvent(self, event) -> None:
        if HintPopup._current is self:
            HintPopup._current = None
        super().closeEvent(event)


class InfoButton(QToolButton):
    """Small information button that shows a wrapped hint after 500 ms."""

    def __init__(self, title: str, description: str, parent=None) -> None:
        super().__init__(parent)
        self._title = title
        self._description = description
        self.setIcon(
            self.style().standardIcon(
                QStyle.StandardPixmap.SP_MessageBoxInformation
            )
        )
        self.setAutoRaise(True)
        self.setFixedSize(20, 20)
        self.setCursor(Qt.CursorShape.WhatsThisCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(f"Help for {title}")
        self.setAccessibleDescription(description)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self._show_hint)

    def _show_hint(self) -> None:
        HintPopup.show_for(self, self._title, self._description)

    def enterEvent(self, event) -> None:
        self._timer.start()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._timer.stop()
        HintPopup.hide_current()
        super().leaveEvent(event)

    def focusOutEvent(self, event) -> None:
        self._timer.stop()
        HintPopup.hide_current()
        super().focusOutEvent(event)

    def mousePressEvent(self, event) -> None:
        self._timer.stop()
        self._show_hint()
        event.accept()

    def keyPressEvent(self, event) -> None:
        if event.key() in (
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
            Qt.Key.Key_Space,
        ):
            self._show_hint()
            event.accept()
            return
        super().keyPressEvent(event)


def with_info(widget: QWidget | QLayout, title: str, description: str) -> QWidget:
    """Wrap a field or layout with an information button."""
    container = QWidget()
    layout = QHBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(4)
    if isinstance(widget, QLayout):
        layout.addLayout(widget, 1)
    else:
        widget.setToolTip(description)
        layout.addWidget(widget, 1)
    layout.addWidget(InfoButton(title, description, container), 0)
    container.setToolTip(description)
    return container


def add_help_row(
    form: QFormLayout,
    label: str,
    widget: QWidget | QLayout,
    title: str,
    description: str,
) -> QWidget:
    """Add a form row with a tooltip and an information button."""
    container = with_info(widget, title, description)
    form.addRow(label, container)
    label_widget = form.labelForField(container)
    if label_widget is not None:
        label_widget.setToolTip(description)
    return container


class StatusChip(QLabel):
    """Non-interactive state label with a quiet chip appearance."""

    def __init__(self, text: str = "", parent=None) -> None:
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setContentsMargins(8, 2, 8, 2)
        palette = self.palette()
        background = palette.color(QPalette.ColorRole.AlternateBase).name()
        foreground = palette.color(QPalette.ColorRole.Text).name()
        border = palette.color(QPalette.ColorRole.Mid).name()
        self.setStyleSheet(
            "QLabel {"
            f" background-color: {background}; color: {foreground};"
            f" border: 1px solid {border}; border-radius: 8px;"
            " padding: 2px 8px; }"
        )


def style_primary_button(button: QPushButton) -> None:
    """Apply the theme accent to a primary action button."""
    palette = button.palette()
    accent = palette.color(QPalette.ColorRole.Highlight)
    text = palette.color(QPalette.ColorRole.HighlightedText)
    hover = accent.lighter(112)
    pressed = accent.darker(115)
    disabled = palette.color(QPalette.ColorRole.Mid)
    disabled_text = palette.color(QPalette.ColorRole.PlaceholderText)
    button.setStyleSheet(
        "QPushButton {"
        f" background-color: {accent.name()}; color: {text.name()};"
        f" border: 1px solid {accent.darker(120).name()}; border-radius: 7px;"
        " padding: 6px 16px; font-weight: 600; }"
        f" QPushButton:hover {{ background-color: {hover.name()}; }}"
        f" QPushButton:pressed {{ background-color: {pressed.name()}; }}"
        f" QPushButton:disabled {{ background-color: {disabled.name()};"
        f" color: {disabled_text.name()}; }}"
    )
    button.setMinimumHeight(32)
    button.setMinimumWidth(120)


def make_muted(widget) -> None:
    """Render a label with secondary text color."""
    palette = widget.palette()
    palette.setColor(
        QPalette.ColorRole.WindowText,
        palette.color(QPalette.ColorRole.PlaceholderText),
    )
    widget.setPalette(palette)


def add_help_fields_row(
    form: QFormLayout,
    label: str,
    fields: list[tuple[str, QWidget, str, str]],
) -> QWidget:
    """Add a row with several related fields, captions and help buttons."""
    container = QWidget()
    layout = QHBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(4)
    descriptions: list[str] = []
    for index, (caption, widget, title, description) in enumerate(fields):
        if index:
            layout.addSpacing(6)
        caption_label = QLabel(caption)
        make_muted(caption_label)
        caption_label.setToolTip(description)
        layout.addWidget(caption_label)
        widget.setToolTip(description)
        layout.addWidget(widget, 1)
        layout.addWidget(InfoButton(title, description, container), 0)
        descriptions.append(description)
    form.addRow(label, container)
    label_widget = form.labelForField(container)
    if label_widget is not None:
        label_widget.setToolTip("\n".join(descriptions))
    return container


def set_header_tooltips(table, descriptions: dict[int, str]) -> None:
    """Attach help text to table column headers."""
    for column, description in descriptions.items():
        item = table.horizontalHeaderItem(column)
        if item is not None:
            item.setToolTip(description)


class WeightDelegate(QStyledItemDelegate):
    """Editor for composition weights."""

    def createEditor(self, parent, option, index: QModelIndex):
        editor = QDoubleSpinBox(parent)
        editor.setDecimals(4)
        editor.setRange(0.0001, 1_000_000.0)
        editor.setSingleStep(0.05)
        editor.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return editor

    def setEditorData(self, editor, index: QModelIndex) -> None:
        try:
            value = float(index.data(Qt.ItemDataRole.EditRole))
        except (TypeError, ValueError):
            value = 1.0
        editor.setValue(value)

    def setModelData(self, editor, model, index: QModelIndex) -> None:
        model.setData(index, editor.value(), Qt.ItemDataRole.EditRole)
