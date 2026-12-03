"""Qt models used by the result and composition views."""

from __future__ import annotations

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt

_INVALID_INDEX = QModelIndex()


class CompositionTableModel(QAbstractTableModel):
    """Two-column table with residue weights."""

    def __init__(self) -> None:
        super().__init__()
        self._items: list[tuple[str, float]] = []

    def set_composition(
        self, composition: dict[str, float], order: list[str] | None = None
    ) -> None:
        self.beginResetModel()
        ordered: list[tuple[str, float]] = []
        for symbol in order or []:
            if symbol in composition:
                ordered.append((symbol, float(composition[symbol])))
        seen = {symbol for symbol, _weight in ordered}
        for symbol, weight in composition.items():
            if symbol not in seen:
                ordered.append((symbol, float(weight)))
        self._items = ordered
        self.endResetModel()

    def composition(self) -> dict[str, float]:
        return {symbol: float(weight) for symbol, weight in self._items}

    def sum_weights(self) -> float:
        return sum(weight for _symbol, weight in self._items)

    def rowCount(self, parent: QModelIndex = _INVALID_INDEX) -> int:
        return 0 if parent.isValid() else len(self._items)

    def columnCount(self, parent: QModelIndex = _INVALID_INDEX) -> int:
        return 0 if parent.isValid() else 2

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ):
        if orientation == Qt.Orientation.Horizontal:
            if role == Qt.ItemDataRole.DisplayRole:
                return {0: "Symbol", 1: "Weight"}.get(section)
            if role == Qt.ItemDataRole.ToolTipRole:
                return {
                    0: "Residue symbol included in the composition.",
                    1: "Relative weight for this symbol; the engine normalizes all weights.",
                }.get(section)
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._items):
            return None
        symbol, weight = self._items[index.row()]
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            return symbol if index.column() == 0 else float(weight)
        if role == Qt.ItemDataRole.TextAlignmentRole and index.column() == 1:
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        return None

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if index.column() == 1:
            flags |= Qt.ItemFlag.ItemIsEditable
        return flags

    def setData(
        self, index: QModelIndex, value, role: int = Qt.ItemDataRole.EditRole
    ) -> bool:
        if (
            not index.isValid()
            or role != Qt.ItemDataRole.EditRole
            or index.column() != 1
        ):
            return False
        try:
            weight = float(value)
        except (TypeError, ValueError):
            return False
        if weight <= 0:
            return False
        symbol, _old_weight = self._items[index.row()]
        self._items[index.row()] = (symbol, weight)
        self.dataChanged.emit(index, index, [Qt.ItemDataRole.DisplayRole])
        return True

    def symbols(self) -> list[str]:
        return [symbol for symbol, _weight in self._items]

    def has_symbol(self, symbol: str) -> bool:
        return symbol in self.symbols()

    def add_symbol(self, symbol: str, weight: float = 1.0) -> bool:
        if not symbol or self.has_symbol(symbol):
            return False
        row = len(self._items)
        self.beginInsertRows(QModelIndex(), row, row)
        self._items.append((symbol, float(weight)))
        self.endInsertRows()
        return True

    def remove_row(self, row: int) -> bool:
        if len(self._items) <= 1 or not 0 <= row < len(self._items):
            return False
        self.beginRemoveRows(QModelIndex(), row, row)
        self._items.pop(row)
        self.endRemoveRows()
        return True

    def set_uniform(self, symbols: list[str]) -> None:
        self.beginResetModel()
        self._items = [(symbol, 1.0) for symbol in symbols]
        self.endResetModel()

    def normalize(self) -> bool:
        total = self.sum_weights()
        if total <= 0:
            return False
        self.beginResetModel()
        self._items = [(symbol, weight / total) for symbol, weight in self._items]
        self.endResetModel()
        return True
