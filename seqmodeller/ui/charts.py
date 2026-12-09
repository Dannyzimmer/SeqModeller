"""Small, accessible chart widgets drawn with QPainter."""

from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPalette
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

NUCLEOTIDE_COLORS = {
    "A": QColor("#0072B2"),
    "C": QColor("#009E73"),
    "G": QColor("#E69F00"),
    "T": QColor("#CC79A7"),
    "U": QColor("#56B4E9"),
    "N": QColor("#8E8E93"),
}

# A qualitative 20-colour palette for amino acids. The letter is always shown
# at normal zoom, so nearby hues are acceptable; the smallest zoom uses solid
# blocks and still benefits from the full categorical palette.
PROTEIN_COLORS = {
    "A": QColor("#4E79A7"),
    "C": QColor("#F28E2B"),
    "D": QColor("#E15759"),
    "E": QColor("#76B7B2"),
    "F": QColor("#59A14F"),
    "G": QColor("#EDC948"),
    "H": QColor("#B07AA1"),
    "I": QColor("#FF9DA7"),
    "K": QColor("#9C755F"),
    "L": QColor("#BAB0AC"),
    "M": QColor("#86BCB6"),
    "N": QColor("#FABFD2"),
    "P": QColor("#D4A6C8"),
    "Q": QColor("#8CD17D"),
    "R": QColor("#B6992D"),
    "S": QColor("#499894"),
    "T": QColor("#A0CBE8"),
    "V": QColor("#FFBE7D"),
    "W": QColor("#D37295"),
    "Y": QColor("#79706E"),
    "B": QColor("#7F7F7F"),
    "Z": QColor("#BCBD22"),
    "X": QColor("#17BECF"),
    "J": QColor("#9467BD"),
    "U": QColor("#56B4E9"),
    "O": QColor("#E377C2"),
}

SEQUENCE_COLORS = NUCLEOTIDE_COLORS


def sequence_color(symbol: str, molecule: str = "dna") -> QColor:
    if molecule == "protein":
        return PROTEIN_COLORS.get(symbol.upper(), QColor("#8E8E93"))
    return NUCLEOTIDE_COLORS.get(symbol.upper(), QColor("#8E8E93"))


def _luminance(color: QColor) -> float:
    def channel(value: int) -> float:
        value = value / 255.0
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    return (
        0.2126 * channel(color.red())
        + 0.7152 * channel(color.green())
        + 0.0722 * channel(color.blue())
    )


def contrasting_text(color: QColor) -> QColor:
    return QColor("#FFFFFF") if _luminance(color) < 0.42 else QColor("#111111")


def sequence_cell_colors(
    symbol: str,
    molecule: str,
    palette: QPalette,
    *,
    compact: bool,
) -> tuple[QColor, QColor]:
    base = sequence_color(symbol, molecule)
    dark = palette.window().color().lightness() < 128
    if compact:
        return base, contrasting_text(base)
    background = base.darker(170) if dark else base.lighter(185)
    return background, contrasting_text(background)


class CompositionBar(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._composition: dict[str, float] = {}
        self._molecule = "dna"
        self.setMinimumHeight(30)
        self.setAccessibleName("Sequence composition")

    def set_composition(self, composition: dict[str, float], molecule: str = "dna") -> None:
        self._composition = dict(composition)
        self._molecule = molecule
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
            color = sequence_color(symbol, self._molecule)
            painter.fillRect(segment, color)
            if width > 14:
                painter.setPen(contrasting_text(color))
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
        self.reads = InsightCard("Reads", MiniBars())
        for card in (
            self.composition,
            self.lengths,
            self.quality,
            self.groups,
            self.reads,
        ):
            layout.addWidget(card, 1)
        self.reads.setVisible(False)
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
        self.reads.title.setText("Reads")
        self.reads.setVisible(False)
        self.composition.value.setText("—")
        self.lengths.value.setText("—")
        self.quality.value.setText("—")
        self.groups.value.setText("—")
        self.reads.value.setText("—")
        self.composition.chart.set_composition({})
        self.lengths.chart.set_values([])
        self.quality.chart.set_data([])
        self.groups.chart.set_data([])
        self.reads.chart.set_data([])
        self.setAccessibleDescription(message)

    def set_result(self, result: RunResult) -> None:
        summary = result.summary
        self.composition.value.setText(f"{summary.total_sequences} seq")
        self.composition.chart.set_composition(summary.composition, result.molecule)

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

        stats = result.fastq_stats
        if stats is not None:
            self.reads.setVisible(True)
            self.reads.title.setText("Reads")
            self.reads.value.setText(f"{stats.read_count:,} reads")
            reads_data = [
                ("R1", float(stats.read_count_r1), DATA_COLORS["observed"])
            ]
            if stats.paired:
                reads_data.append(
                    ("R2", float(stats.read_count_r2), DATA_COLORS["accent"])
                )
            self.reads.chart.set_data(reads_data)
        else:
            self.reads.setVisible(False)


class ValueHistogram(QWidget):
    """Histogram for continuous values in a 0..1 or data-derived range."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._values: list[float] = []
        self._counts: dict[float, int] = {}
        self._minimum: float | None = None
        self._maximum: float | None = None
        self._color = DATA_COLORS["observed"]
        self.setMinimumHeight(140)
        self.setAccessibleName("Continuous distribution")

    def set_values(
        self,
        values: list[float],
        *,
        minimum: float | None = None,
        maximum: float | None = None,
        color: QColor | None = None,
    ) -> None:
        self._values = list(values)
        self._counts = {}
        self._minimum = minimum
        self._maximum = maximum
        if color is not None:
            self._color = color
        if values:
            self.setAccessibleDescription(
                f"{len(values)} values; min {min(values):.3f}, max {max(values):.3f}"
            )
        else:
            self.setAccessibleDescription("No data")
        self.update()

    def set_counts(
        self,
        counts: dict[float, int],
        *,
        minimum: float | None = None,
        maximum: float | None = None,
        color: QColor | None = None,
    ) -> None:
        """Set a weighted histogram without expanding every sample."""
        self._values = []
        self._counts = {float(key): int(value) for key, value in counts.items()}
        self._minimum = minimum
        self._maximum = maximum
        if color is not None:
            self._color = color
        total = sum(self._counts.values())
        if total:
            keys = list(self._counts)
            self.setAccessibleDescription(
                f"{total} values; min {min(keys):.3f}, max {max(keys):.3f}"
            )
        else:
            self.setAccessibleDescription("No data")
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(6, 6, -6, -6)
        if not self._values and not self._counts:
            painter.setPen(self.palette().placeholderText().color())
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "No data")
            return
        if self._counts:
            keys = self._counts
            minimum = self._minimum if self._minimum is not None else min(keys)
            maximum = self._maximum if self._maximum is not None else max(keys)
        else:
            keys = {value: 1 for value in self._values}
            minimum = self._minimum if self._minimum is not None else min(self._values)
            maximum = self._maximum if self._maximum is not None else max(self._values)
        if maximum <= minimum:
            maximum = minimum + 1.0
        bins = 20
        counts = [0] * bins
        for value, weight in keys.items():
            ratio = (value - minimum) / (maximum - minimum)
            index = min(bins - 1, max(0, int(ratio * bins)))
            counts[index] += weight
        max_count = max(counts) or 1
        width = rect.width() / bins
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._color)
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


class ScatterPlot(QWidget):
    """Simple point plot for per-sequence diagnostics."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._points: list[tuple[float, float]] = []
        self.setMinimumHeight(140)
        self.setAccessibleName("Scatter plot")

    def set_points(self, points: list[tuple[float, float]]) -> None:
        self._points = list(points)
        self.setAccessibleDescription(
            f"{len(points)} points" if points else "No data"
        )
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(12, 8, -12, -12)
        if not self._points:
            painter.setPen(self.palette().placeholderText().color())
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "No data")
            return
        xs = [point[0] for point in self._points]
        ys = [point[1] for point in self._points]
        x_min, x_max = min(xs), max(xs)
        y_min, y_max = min(ys), max(ys)
        if x_max <= x_min:
            x_max = x_min + 1.0
        if y_max <= y_min:
            y_max = y_min + 1.0
        painter.setPen(self.palette().mid().color())
        painter.drawLine(
            int(rect.left()), int(rect.bottom()), int(rect.right()), int(rect.bottom())
        )
        painter.drawLine(
            int(rect.left()), int(rect.top()), int(rect.left()), int(rect.bottom())
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(DATA_COLORS["observed"])
        for x, y in self._points:
            px = rect.left() + (x - x_min) / (x_max - x_min) * rect.width()
            py = rect.bottom() - (y - y_min) / (y_max - y_min) * rect.height()
            painter.drawEllipse(QRectF(px - 2.5, py - 2.5, 5, 5))


class PairedBars(QWidget):
    """Two bars per row, used for target vs observed comparisons."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._rows: list[tuple[str, float, float]] = []
        self.setMinimumHeight(140)
        self.setAccessibleName("Target versus observed comparison")

    def set_data(self, rows: list[tuple[str, float, float]]) -> None:
        self._rows = list(rows)
        self.setAccessibleDescription(
            "; ".join(
                f"{label}: target {target:.3f}, observed {observed:.3f}"
                for label, target, observed in rows
            )
            or "No data"
        )
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(6, 6, -6, -6)
        if not self._rows:
            painter.setPen(self.palette().placeholderText().color())
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "No data")
            return
        font = QFont(self.font())
        font.setPointSizeF(max(7.0, font.pointSizeF() - 1))
        painter.setFont(font)
        metrics = QFontMetrics(font)
        label_width = min(
            max(34.0, max(metrics.horizontalAdvance(row[0]) for row in self._rows) + 8),
            max(34.0, rect.width() * 0.32),
        )
        row_height = rect.height() / len(self._rows)
        bar_area = max(1.0, rect.width() - label_width - 4)
        bar_width = bar_area / 2 - 2
        max_value = max(
            max(target, observed) for _label, target, observed in self._rows
        ) or 1.0
        for index, (label, target, observed) in enumerate(self._rows):
            y = rect.top() + index * row_height
            painter.setPen(self.palette().text().color())
            painter.drawText(
                QRectF(rect.left(), y, label_width - 4, row_height),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                metrics.elidedText(
                    label, Qt.TextElideMode.ElideRight, max(10, int(label_width - 6))
                ),
            )
            for offset, value, color in (
                (0.0, target, DATA_COLORS["target"]),
                (bar_width + 4, observed, DATA_COLORS["observed"]),
            ):
                painter.fillRect(
                    QRectF(
                        rect.left() + label_width + offset,
                        y + 3,
                        max(1.0, bar_width * value / max_value),
                        row_height - 6,
                    ),
                    color,
                )
