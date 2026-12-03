"""Small, accessible chart widgets drawn with QPainter."""

from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter
from PyQt6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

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
        self.setMinimumHeight(26)
        self.setAccessibleName("Sequence composition")

    def set_composition(self, composition: dict[str, float]) -> None:
        self._composition = dict(composition)
        total = sum(self._composition.values()) or 1.0
        parts = ", ".join(
            f"{symbol} {value / total:.0%}" for symbol, value in self._composition.items()
        )
        self.setAccessibleDescription(f"Composition: {parts}")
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
        label_width = 46.0
        value_width = 34.0
        bar_left = rect.left() + label_width
        bar_width = max(1.0, rect.width() - label_width - value_width - 6)
        for index, (label, value, color) in enumerate(self._data):
            y = rect.top() + index * row_height
            painter.setPen(self.palette().text().color())
            painter.drawText(
                QRectF(rect.left(), y, label_width - 4, row_height),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                label,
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
    def __init__(self, title: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("InsightCard")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setMinimumWidth(180)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(4)
        self.title = QLabel(title)
        self.title.setObjectName("Muted")
        self.value = QLabel("—")
        font = self.value.font()
        font.setPointSizeF(font.pointSizeF() + 4)
        font.setWeight(QFont.Weight.DemiBold)
        self.value.setFont(font)
        self.chart = QWidget()
        layout.addWidget(self.title)
        layout.addWidget(self.value)
        layout.addWidget(self.chart, 1)

    def set_chart(self, chart: QWidget) -> None:
        layout = self.layout()
        layout.replaceWidget(self.chart, chart)
        self.chart.deleteLater()
        self.chart = chart


class InsightStrip(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        from PyQt6.QtWidgets import QHBoxLayout

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(8)
        self.composition = InsightCard("Composition")
        self.composition.chart = CompositionBar()
        self.lengths = InsightCard("Lengths")
        self.lengths.chart = MiniHistogram()
        self.quality = InsightCard("Quality")
        self.quality.chart = MiniBars()
        self.groups = InsightCard("Groups")
        self.groups.chart = MiniBars()
        for card in (self.composition, self.lengths, self.quality, self.groups):
            card.layout().addWidget(card.chart)
            layout.addWidget(card, 1)
        self.setMinimumHeight(112)
        self.setAccessibleName("Generation insight")
        self._stale = False

    def set_stale(self, stale: bool) -> None:
        self._stale = stale
        suffix = " (out of date)" if stale else ""
        for card in (self.composition, self.lengths, self.quality, self.groups):
            card.setAccessibleDescription(card.accessibleDescription() + suffix)

    def set_result(self, result: RunResult) -> None:
        summary = result.summary
        self.composition.value.setText(f"{summary.total_sequences} seq")
        composition = CompositionBar()
        composition.set_composition(summary.composition)
        self._replace_chart(self.composition, composition)

        histogram = MiniHistogram()
        histogram.set_values([sequence.length for sequence in result.sequences])
        self.lengths.value.setText(f"{summary.mean_length:.0f} bp")
        self._replace_chart(self.lengths, histogram)

        if result.is_alignment and result.alignment_report and result.alignment_report.groups:
            groups = result.alignment_report.groups
            mean_identity = sum(group.identity_observed for group in groups) / len(groups)
            mean_gap = sum(group.gap_rate_observed for group in groups) / len(groups)
            bars = MiniBars()
            bars.set_data(
                [
                    ("identity", mean_identity, DATA_COLORS["observed"]),
                    ("gaps", mean_gap, DATA_COLORS["gap"]),
                ]
            )
            self.quality.title.setText("Identity / gaps")
            self.quality.value.setText(f"{mean_identity:.1%}")
            self._replace_chart(self.quality, bars)
            group_bars = MiniBars()
            group_bars.set_data(
                [
                    (
                        group.group_id,
                        float(group.sequence_count),
                        DATA_COLORS["accent"],
                    )
                    for group in groups[:6]
                ]
            )
            self.groups.title.setText("Sequences per group")
            self.groups.value.setText(f"{len(groups)} groups")
            self._replace_chart(self.groups, group_bars)
        else:
            gc = summary.gc or 0.0
            bars = MiniBars()
            bars.set_data(
                [
                    ("GC", gc, DATA_COLORS["observed"]),
                    ("ambiguous", summary.ambiguous_fraction, DATA_COLORS["gap"]),
                ]
            )
            self.quality.title.setText("GC / ambiguous")
            self.quality.value.setText(f"{gc:.1%} GC")
            self._replace_chart(self.quality, bars)
            batch_bars = MiniBars()
            counts = (
                [
                    (batch.base_id, float(batch.sequence_num), DATA_COLORS["accent"])
                    for batch in (result.random_report.batches if result.random_report else [])
                ]
                or [("all", float(summary.total_sequences), DATA_COLORS["accent"])]
            )
            self.groups.title.setText("Sequences per batch")
            self.groups.value.setText(f"{len(counts)} batches")
            self._replace_chart(self.groups, batch_bars)
            batch_bars.set_data(counts)

    def _replace_chart(self, card: InsightCard, chart: QWidget) -> None:
        layout = card.layout()
        layout.replaceWidget(card.chart, chart)
        card.chart.deleteLater()
        card.chart = chart
