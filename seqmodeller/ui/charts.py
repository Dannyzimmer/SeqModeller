"""Small, accessible chart widgets drawn with QPainter."""

from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PyQt6.QtWidgets import QFrame, QLabel, QSizePolicy, QVBoxLayout, QWidget

from ..domain.results import RunResult

DATA_COLORS = {
    "A": QColor("#0072B2"),
    "C": QColor("#009E73"),
    "G": QColor("#E69F00"),
    "T": QColor("#CC79A7"),
    "U": QColor("#56B4E9"),
    "gap": QColor("#8E8E93"),
    "accent": QColor("#0066CC"),
    "target": QColor("#8E8E93"),
    "observed": QColor("#0072B2"),
}

SEQUENCE_COLORS = {
    "A": QColor("#0072B2"),
    "C": QColor("#009E73"),
    "G": QColor("#E69F00"),
    "T": QColor("#CC79A7"),
    "U": QColor("#56B4E9"),
}


def sequence_color(symbol: str) -> QColor:
    return SEQUENCE_COLORS.get(symbol.upper(), QColor("#8E8E93"))


class CompositionBar(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._composition: dict[str, float] = {}
        self.setMinimumHeight(30)
        self.setAccessibleName("Sequence composition")

    def set_composition(self, composition: dict[str, float]) -> None:
        self._composition = dict(composition)
        total = sum(self._composition.values()) or 1.0
        parts = ", ".join(
            f"{symbol} {value / total:.0%}" for symbol, value in self._composition.items()
        )
        self.setAccessibleDescription(f"Composition: {parts}" if parts else "No data")
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0, 3, 0, -3)
        if not self._composition:
            painter.setPen(self.palette().placeholderText().color())
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "No data")
            return
        total = sum(self._composition.values()) or 1.0
        x = rect.left()
        painter.setFont(self.font())
        for symbol, value in self._composition.items():
            width = rect.width() * (value / total)
            if width <= 0:
                continue
            segment = QRectF(x, rect.top(), width, rect.height())
            painter.fillRect(segment, sequence_color(symbol))
            if width > 14:
                painter.setPen(Qt.GlobalColor.white)
                painter.drawText(segment, Qt.AlignmentFlag.AlignCenter, symbol)
            x += width


class MiniBars(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._data: list[tuple[str, float, QColor]] = []
        self.setMinimumHeight(56)
        self.setAccessibleName("Bar chart")

    def set_data(self, data: list[tuple[str, float, QColor]]) -> None:
        self._data = data
        self.setAccessibleDescription(
            "; ".join(f"{label}: {value:.2f}" for label, value, _color in data)
            or "No data"
        )
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        if not self._data:
            painter.setPen(self.palette().placeholderText().color())
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "No data")
            return
        count = len(self._data)
        row_height = rect.height() / max(1, count)
        max_value = max((value for _label, value, _color in self._data), default=1.0) or 1.0
        font = QFont(self.font())
        font.setPointSizeF(max(7.0, font.pointSizeF() - 1))
        painter.setFont(font)
        metrics = QFontMetrics(font)
        label_width = min(
            max(46.0, max(metrics.horizontalAdvance(label) for label, _v, _c in self._data) + 8),
            max(46.0, rect.width() * 0.45),
        )
        value_width = 38.0
        bar_left = rect.left() + label_width
        bar_width = max(1.0, rect.width() - label_width - value_width - 6)
        for index, (label, value, color) in enumerate(self._data):
            y = rect.top() + index * row_height
            painter.setPen(self.palette().text().color())
            elided = metrics.elidedText(
                label, Qt.TextElideMode.ElideRight, max(10, int(label_width - 6))
            )
            painter.drawText(
                QRectF(rect.left(), y, label_width - 6, row_height),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                elided,
            )
            painter.fillRect(
                QRectF(bar_left, y + 2, bar_width * value / max_value, row_height - 4),
                color,
            )
            painter.drawText(
                QRectF(rect.right() - value_width, y, value_width, row_height),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                f"{value:.2f}",
            )


class MiniHistogram(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._values: list[int] = []
        self.setMinimumHeight(56)
        self.setAccessibleName("Length distribution")

    def set_values(self, values: list[int]) -> None:
        self._values = list(values)
        if values:
            self.setAccessibleDescription(
                f"{len(values)} sequences; min {min(values)}, max {max(values)}"
            )
        else:
            self.setAccessibleDescription("No data")
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        if not self._values:
            painter.setPen(self.palette().placeholderText().color())
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "No data")
            return
        bins = 24
        minimum = min(self._values)
        maximum = max(self._values)
        span = max(1, maximum - minimum + 1)
        counts = [0] * bins
        for value in self._values:
            index = min(bins - 1, int((value - minimum) / span * bins))
            counts[index] += 1
        max_count = max(counts) or 1
        width = rect.width() / bins
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(DATA_COLORS["observed"])
        for index, count in enumerate(counts):
            height = rect.height() * count / max_count
            painter.drawRect(
                QRectF(
                    rect.left() + index * width,
                    rect.bottom() - height,
                    max(1.0, width - 1),
                    height,
                )
            )


class InsightCard(QFrame):
    def __init__(self, title: str, chart: QWidget, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("InsightCard")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setMinimumWidth(170)
        self.setFixedHeight(116)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(3)
        self.title = QLabel(title)
        self.title.setObjectName("Muted")
        self.title.setFixedHeight(16)
        self.value = QLabel("—")
        self.value.setFixedHeight(26)
        font = self.value.font()
        font.setPointSizeF(font.pointSizeF() + 4)
        font.setWeight(QFont.Weight.DemiBold)
        self.value.setFont(font)
        self.chart = chart
        self.chart.setFixedHeight(52)
        layout.addWidget(self.title)
        layout.addWidget(self.value)
        layout.addWidget(self.chart, 1)


class InsightStrip(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        from PyQt6.QtWidgets import QHBoxLayout

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(8)
        self.composition = InsightCard("Composition", CompositionBar())
        self.lengths = InsightCard("Lengths", MiniHistogram())
        self.quality = InsightCard("Quality", MiniBars())
        self.groups = InsightCard("Groups", MiniBars())
        for card in (self.composition, self.lengths, self.quality, self.groups):
            layout.addWidget(card, 1)
        self.setFixedHeight(126)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName("Generation insight")
        self._stale = False

    def set_stale(self, stale: bool) -> None:
        self._stale = stale
        self.setAccessibleDescription(
            "Generation insight (out of date)" if stale else "Generation insight"
        )

    def clear(self, message: str = "No data") -> None:
        self.quality.title.setText("Quality")
        self.groups.title.setText("Groups")
        self.composition.value.setText("—")
        self.lengths.value.setText("—")
        self.quality.value.setText("—")
        self.groups.value.setText("—")
        self.composition.chart.set_composition({})
        self.lengths.chart.set_values([])
        self.quality.chart.set_data([])
        self.groups.chart.set_data([])
        self.setAccessibleDescription(message)

    def set_result(self, result: RunResult) -> None:
        summary = result.summary
        self.composition.value.setText(f"{summary.total_sequences} seq")
        self.composition.chart.set_composition(summary.composition)

        self.lengths.value.setText(f"{summary.mean_length:.0f} bp")
        self.lengths.chart.set_values([sequence.length for sequence in result.sequences])

        if result.is_alignment and result.alignment_report and result.alignment_report.groups:
            groups = result.alignment_report.groups
            mean_identity = sum(group.identity_observed for group in groups) / len(groups)
            mean_gap = sum(group.gap_rate_observed for group in groups) / len(groups)
            self.quality.title.setText("Identity / gaps")
            self.quality.value.setText(f"{mean_identity:.1%}")
            self.quality.chart.set_data(
                [
                    ("identity", mean_identity, DATA_COLORS["observed"]),
                    ("gaps", mean_gap, DATA_COLORS["gap"]),
                ]
            )
            self.groups.title.setText("Sequences per group")
            self.groups.value.setText(f"{len(groups)} group" + ("s" if len(groups) != 1 else ""))
            self.groups.chart.set_data(
                [
                    (group.group_id, float(group.sequence_count), DATA_COLORS["accent"])
                    for group in groups[:6]
                ]
            )
        else:
            gc = summary.gc or 0.0
            self.quality.title.setText("GC / ambiguous")
            self.quality.value.setText(f"{gc:.1%} GC")
            self.quality.chart.set_data(
                [
                    ("GC", gc, DATA_COLORS["observed"]),
                    ("Amb.", summary.ambiguous_fraction, DATA_COLORS["gap"]),
                ]
            )
            counts = (
                [
                    (batch.base_id, float(batch.sequence_num), DATA_COLORS["accent"])
                    for batch in (result.random_report.batches if result.random_report else [])
                ]
                or [("all", float(summary.total_sequences), DATA_COLORS["accent"])]
            )
            self.groups.title.setText("Sequences per batch")
            self.groups.value.setText(f"{len(counts)} batch" + ("es" if len(counts) != 1 else ""))
            self.groups.chart.set_data(counts)
