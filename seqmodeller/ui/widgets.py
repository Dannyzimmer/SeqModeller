"""Small Qt helpers shared by the UI."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from PyQt6.QtCore import QElapsedTimer, QModelIndex, QPoint, QSignalBlocker, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont, QGuiApplication, QPalette
from PyQt6.QtWidgets import (
    QApplication,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QProgressBar,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QToolButton,
    QToolTip,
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
        QToolTip.hideText()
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
        QToolTip.hideText()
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



class GenerationProgressOverlay(QFrame):
    """Non-modal progress card that floats without moving the main layout."""

    cancel_requested = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setObjectName("GenerationProgress")
        self.setFixedWidth(390)
        self.setFixedHeight(142)
        palette = self.palette()
        background = palette.color(QPalette.ColorRole.AlternateBase).name()
        border = palette.color(QPalette.ColorRole.Mid).name()
        self.setStyleSheet(
            "QFrame#GenerationProgress {"
            f" background-color: {background}; border: 1px solid {border};"
            " border-radius: 10px; }"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)
        self.title = QLabel("Generating")
        title_font = QFont(self.title.font())
        title_font.setWeight(QFont.Weight.DemiBold)
        self.title.setFont(title_font)
        self.phase = QLabel("Preparing…")
        make_muted(self.phase)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 0)
        self.bar.setMinimumHeight(22)
        self.elapsed = QLabel("0.0 s")
        make_muted(self.elapsed)
        self.cancel = QPushButton("Cancel generation")
        self.cancel.setToolTip("Stop the running generation and keep the current results.")
        self.cancel.clicked.connect(self._request_cancel)
        layout.addWidget(self.title)
        layout.addWidget(self.phase)
        layout.addWidget(self.bar)
        bottom = QHBoxLayout()
        bottom.addWidget(self.elapsed, 1)
        bottom.addWidget(self.cancel)
        layout.addLayout(bottom)
        self._clock = QElapsedTimer()
        self._ticker = QTimer(self)
        self._ticker.setInterval(250)
        self._ticker.timeout.connect(self._update_elapsed)
        self.hide()

    def start(self, title: str = "Generating") -> None:
        self.title.setText(title)
        self.phase.setText("Preparing…")
        self.bar.setRange(0, 0)
        self.cancel.setEnabled(True)
        self.cancel.setText("Cancel generation")
        self._clock.start()
        self._ticker.start()
        self._update_elapsed()
        self.adjustSize()
        self.setFixedWidth(390)
        self.show()
        self.raise_()

    def set_phase(self, phase: str) -> None:
        labels = {
            "preparing_reference": "Preparing reference…",
            "generating_queries": "Generating queries…",
            "generating_sequences": "Generating sequences…",
            "generating_annotations": "Generating reference annotations…",
        }
        if phase:
            if " · " in phase:
                self.phase.setText(phase.replace("_", " "))
            else:
                self.phase.setText(labels.get(phase, phase.replace("_", " ").title()))

    def set_progress(self, done: int, total: int, phase: str = "") -> None:
        self.set_phase(phase)
        if total > 0:
            self.bar.setRange(0, total)
            self.bar.setValue(min(done, total))
            self.phase.setText(f"{self.phase.text()} · {done} of {total}")
        else:
            self.bar.setRange(0, 0)

    def set_cancelling(self) -> None:
        self.phase.setText("Cancelling generation…")
        self.cancel.setEnabled(False)
        self.cancel.setText("Cancelling…")
        self.bar.setRange(0, 0)

    def finish(self) -> None:
        self._ticker.stop()
        self.hide()

    def _request_cancel(self) -> None:
        self.cancel_requested.emit()

    def _update_elapsed(self) -> None:
        if self._clock.isValid():
            self.elapsed.setText(f"{self._clock.elapsed() / 1000.0:.1f} s")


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
