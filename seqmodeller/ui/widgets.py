"""Small Qt helpers shared by the UI."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from PyQt6.QtCore import QModelIndex, QSignalBlocker, Qt
from PyQt6.QtWidgets import QDoubleSpinBox, QStyledItemDelegate


@contextmanager
def block_signals(*widgets) -> Iterator[None]:
    blockers = [QSignalBlocker(widget) for widget in widgets]
    try:
        yield
    finally:
        del blockers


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
