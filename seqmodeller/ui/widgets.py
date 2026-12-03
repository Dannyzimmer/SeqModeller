"""Small Qt helpers shared by the UI."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from PyQt6.QtCore import QModelIndex, QSignalBlocker, Qt
from PyQt6.QtGui import QPalette
from PyQt6.QtWidgets import (
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QMessageBox,
    QStyle,
    QStyledItemDelegate,
    QToolButton,
    QWidget,
)


@contextmanager
def block_signals(*widgets) -> Iterator[None]:
    blockers = [QSignalBlocker(widget) for widget in widgets]
    try:
        yield
    finally:
        del blockers


class InfoButton(QToolButton):
    """Small information button that opens an English help message."""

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
        self.setToolTip(description)
        self.setAccessibleName(f"About {title}")
        self.clicked.connect(self._show_help)

    def _show_help(self) -> None:
        QMessageBox.information(
            self.parentWidget() or self,
            self._title,
            self._description,
        )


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
