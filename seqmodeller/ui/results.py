"""Result exploration views: summary, charts, sequences and alignments."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QAbstractTableModel, QEvent, QModelIndex, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QGuiApplication, QKeySequence, QPainter, QShortcut
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..domain.fastq import quality_max
from ..domain.models import AlignmentGroup
from ..domain.results import (
    AlignmentSequenceStats,
    CohortRunResult,
    FastqReadInfo,
    FastqStats,
    RunResult,
)
from ..services.analytics import load_aligned_fasta, read_sequence
from ..services.annotation_reader import read_annotations
from .charts import (
    DATA_COLORS,
    CompositionBar,
    MiniBars,
    PairedBars,
    ScatterPlot,
    ValueHistogram,
    sequence_cell_colors,
)
from .help import READS_HELP, VIEWER_HELP
from .widgets import InfoButton

_INVALID_INDEX = QModelIndex()


class StatCard(QFrame):
    def __init__(self, title: str, parent=None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(2)
        self.title = QLabel(title)
        self.title.setObjectName("Muted")
        self.value = QLabel("—")
        font = self.value.font()
        font.setPointSizeF(font.pointSizeF() + 7)
        font.setWeight(QFont.Weight.DemiBold)
        self.value.setFont(font)
        layout.addWidget(self.title)
        layout.addWidget(self.value)

    def set_value(self, value: str) -> None:
        self.value.setText(value)


class OverviewView(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        self.seed_card = StatCard("Seed")
        self.sequences_card = StatCard("Sequences")
        self.bases_card = StatCard("Total bases")
        self.mean_card = StatCard("Mean length")
        self.quality_card = StatCard("GC / identity")
        grid = QGridLayout()
        for index, card in enumerate(
            (
                self.seed_card,
                self.sequences_card,
                self.bases_card,
                self.mean_card,
                self.quality_card,
            )
        ):
            grid.addWidget(card, index // 3, index % 3)
        layout.addLayout(grid)
        self.summary = QLabel("Generate a preview or a full run to explore results.")
        self.summary.setWordWrap(True)
        self.summary.setObjectName("Muted")
        layout.addWidget(self.summary)
        layout.addStretch(1)

    def clear(self) -> None:
        for card in (
            self.seed_card,
            self.sequences_card,
            self.bases_card,
            self.mean_card,
            self.quality_card,
        ):
            card.set_value("—")
        self.quality_card.title.setText("GC / identity")
        self.summary.setText("Generate a preview or a full run to explore results.")

    def set_result(self, result: RunResult) -> None:
        self.seed_card.set_value(str(result.seed))
        self.sequences_card.set_value(str(result.summary.total_sequences))
        self.bases_card.set_value(f"{result.summary.total_bases:,}")
        self.mean_card.set_value(f"{result.summary.mean_length:.1f} bp")
        if result.is_alignment and result.alignment_report and result.alignment_report.groups:
            groups = result.alignment_report.groups
            identity = sum(group.identity_observed for group in groups) / len(groups)
            gap = sum(group.gap_rate_observed for group in groups) / len(groups)
            self.quality_card.title.setText("Identity / gaps")
            self.quality_card.set_value(f"{identity:.1%} / {gap:.1%}")
            self.summary.setText(
                f"{len(groups)} alignment group(s). "
                f"Seed {result.seed}. "
                + ("Sampled preview." if result.sampled else "Full generation.")
            )
        else:
            gc = result.summary.gc or 0.0
            self.quality_card.title.setText("GC content")
            self.quality_card.set_value(f"{gc:.1%}")
            self.summary.setText(
                f"{len(result.random_report.batches) if result.random_report else 0} batch(es). "
                f"Seed {result.seed}. "
                + ("Sampled preview." if result.sampled else "Full generation.")
            )


class ChartsStatsView(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        grid = QGridLayout()
        self.composition = CompositionBar()
        self.histogram_title = QLabel("Distribution")
        self.histogram = ValueHistogram()
        self.scatter_title = QLabel("Length vs quality")
        self.scatter = ScatterPlot()
        self.comparison_title = QLabel("Comparison")
        self.paired = PairedBars()
        self.bars = MiniBars()
        self.comparison_stack = QStackedWidget()
        self.comparison_stack.addWidget(self.paired)
        self.comparison_stack.addWidget(self.bars)
        for chart in (self.composition, self.histogram, self.scatter, self.comparison_stack):
            chart.setMinimumHeight(160)
            chart.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        grid.addLayout(self._chart_box("Composition", self.composition), 0, 0)
        grid.addLayout(self._chart_box(self.histogram_title, self.histogram), 0, 1)
        grid.addLayout(self._chart_box(self.scatter_title, self.scatter), 1, 0)
        grid.addLayout(self._chart_box(self.comparison_title, self.comparison_stack), 1, 1)
        layout.addLayout(grid, 1)
        self.table = QTableWidget()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, 1)

        self.fastq_box = QGroupBox("FASTQ reads")
        fastq_grid = QGridLayout(self.fastq_box)
        self.fastq_summary = QLabel("")
        self.fastq_summary.setObjectName("Muted")
        self.fastq_summary.setWordWrap(True)
        fastq_grid.addWidget(self.fastq_summary, 0, 0, 1, 3)
        self.fastq_quality = ValueHistogram()
        self.fastq_length = ValueHistogram()
        self.fastq_insert = ValueHistogram()
        fastq_grid.addWidget(QLabel("Read quality"), 1, 0)
        fastq_grid.addWidget(self.fastq_quality, 2, 0)
        fastq_grid.addWidget(QLabel("Read length"), 1, 1)
        fastq_grid.addWidget(self.fastq_length, 2, 1)
        fastq_grid.addWidget(QLabel("Insert size"), 1, 2)
        fastq_grid.addWidget(self.fastq_insert, 2, 2)
        self.fastq_box.setVisible(False)
        layout.addWidget(self.fastq_box)

    @staticmethod
    def _chart_box(title, chart) -> QVBoxLayout:
        box = QVBoxLayout()
        if isinstance(title, QLabel):
            box.addWidget(title)
        else:
            box.addWidget(QLabel(title))
        box.addWidget(chart, 1)
        return box

    def clear(self) -> None:
        self.composition.set_composition({}, "dna")
        self.histogram_title.setText("Distribution")
        self.histogram.set_values([])
        self.scatter_title.setText("Length vs quality")
        self.scatter.set_points([])
        self.comparison_title.setText("Comparison")
        self.paired.set_data([])
        self.bars.set_data([])
        self.fastq_box.setVisible(False)
        self.fastq_summary.setText("")
        self.fastq_quality.set_values([])
        self.fastq_length.set_values([])
        self.fastq_insert.set_values([])
        self.table.setRowCount(0)
        self.table.setColumnCount(0)

    def set_result(self, result: RunResult) -> None:
        self.composition.set_composition(result.summary.composition, result.molecule)
        if result.is_alignment and result.alignment_report and result.alignment_report.groups:
            groups = result.alignment_report.groups
            sequences = [sequence for group in groups for sequence in group.sequences]
            self.histogram_title.setText("Identity distribution")
            self.histogram.set_values(
                [sequence.identity for sequence in sequences], minimum=0.0, maximum=1.0
            )
            self.scatter_title.setText("Length vs identity")
            self.scatter.set_points(
                [(sequence.length, sequence.identity) for sequence in sequences]
            )
            self.comparison_title.setText("Identity: target (grey) vs observed (blue)")
            self.paired.set_data(
                [
                    (group.group_id, group.identity_target, group.identity_observed)
                    for group in groups
                ]
            )
            self.comparison_stack.setCurrentWidget(self.paired)
            headers = [
                "Group",
                "Locus",
                "N",
                "Identity target",
                "Identity observed",
                "Gap target",
                "Gap observed",
                "Variable target",
                "Variable observed",
            ]
            self.table.setColumnCount(len(headers))
            self.table.setHorizontalHeaderLabels(headers)
            self.table.setRowCount(len(groups))
            for row, group in enumerate(groups):
                values = [
                    group.group_id,
                    group.locus,
                    str(group.sequence_count),
                    f"{group.identity_target:.4f}",
                    f"{group.identity_observed:.4f}",
                    f"{group.gap_rate_target:.4f}",
                    f"{group.gap_rate_observed:.4f}",
                    f"{group.variable_positions_target:.4f}",
                    f"{group.variable_positions_observed:.4f}",
                ]
                for column, value in enumerate(values):
                    self.table.setItem(row, column, QTableWidgetItem(value))
        else:
            batches = result.random_report.batches if result.random_report else []
            gc_values = [
                sequence.gc for sequence in result.sequences if sequence.gc is not None
            ]
            if gc_values:
                self.histogram_title.setText("GC distribution")
                self.histogram.set_values(gc_values, minimum=0.0, maximum=1.0)
                self.scatter_title.setText("Length vs GC")
                self.scatter.set_points(
                    [
                        (sequence.length, sequence.gc)
                        for sequence in result.sequences
                        if sequence.gc is not None
                    ]
                )
                self.comparison_title.setText("GC by batch")
                self.bars.set_data(
                    [
                        (batch.base_id, batch.gc or 0.0, DATA_COLORS["observed"])
                        for batch in batches
                    ]
                )
            else:
                self.histogram_title.setText("Length distribution")
                self.histogram.set_values(
                    [sequence.length for sequence in result.sequences]
                )
                self.scatter_title.setText("Length by sequence")
                self.scatter.set_points(
                    [
                        (float(index), float(sequence.length))
                        for index, sequence in enumerate(result.sequences)
                    ]
                )
                self.comparison_title.setText("Mean length by batch")
                self.bars.set_data(
                    [
                        (batch.base_id, batch.ave_len, DATA_COLORS["observed"])
                        for batch in batches
                    ]
                )
            self.comparison_stack.setCurrentWidget(self.bars)
            headers = ["Batch", "N", "Mean length", "SD", "GC", "Ambiguous"]
            self.table.setColumnCount(len(headers))
            self.table.setHorizontalHeaderLabels(headers)
            self.table.setRowCount(len(batches))
            for row, batch in enumerate(batches):
                values = [
                    batch.base_id,
                    str(batch.sequence_num),
                    f"{batch.ave_len:.1f}",
                    f"{batch.sd_len:.1f}",
                    f"{batch.gc:.4f}" if batch.gc is not None else "—",
                    f"{batch.ambiguous_fraction:.4f}",
                ]
                for column, value in enumerate(values):
                    self.table.setItem(row, column, QTableWidgetItem(value))

        stats = result.fastq_stats
        if stats is not None:
            self.fastq_box.setVisible(True)
            cycles = (
                f"{stats.cycles} cycles"
                if stats.cycles is not None
                else "per-sequence reads"
            )
            text = (
                f"{stats.read_count:,} reads · {cycles} · "
                f"mean Q {stats.mean_quality:.1f}"
            )
            if stats.adapter_readthrough_reads:
                fraction = (
                    stats.adapter_readthrough_reads / stats.read_count
                    if stats.read_count
                    else 0.0
                )
                text += (
                    f" · {stats.adapter_readthrough_reads:,} adapter read-through "
                    f"({fraction:.1%})"
                )
            if stats.adapter_3prime:
                text += f" · adapter {stats.adapter_3prime}"
            self.fastq_summary.setText(text)
            self.fastq_quality.set_counts(
                stats.quality_counts, minimum=0, maximum=quality_max(stats.encoding)
            )
            self.fastq_length.set_counts(stats.length_counts)
            if stats.insert_sizes:
                insert_counts: dict[float, int] = {}
                for size in stats.insert_sizes:
                    insert_counts[size] = insert_counts.get(size, 0) + 1
                self.fastq_insert.set_counts(insert_counts)
            else:
                self.fastq_insert.set_values([])
        else:
            self.fastq_box.setVisible(False)


class SequenceTableModel(QAbstractTableModel):
    HEADERS = ["ID", "Group", "Length", "Identity", "Gaps", "Locus"]

    def __init__(self) -> None:
        super().__init__()
        self._result: RunResult | None = None
        self._stats: dict[str, AlignmentSequenceStats] = {}

    def clear(self) -> None:
        self.beginResetModel()
        self._result = None
        self._stats = {}
        self.endResetModel()

    def set_result(self, result: RunResult) -> None:
        self.beginResetModel()
        self._result = result
        self._stats = {}
        if result.alignment_report:
            for group in result.alignment_report.groups:
                for sequence in group.sequences:
                    self._stats[sequence.identifier] = sequence
        self.endResetModel()

    def rowCount(self, parent: QModelIndex = _INVALID_INDEX) -> int:
        if parent.isValid() or self._result is None:
            return 0
        return len(self._result.sequences)

    def columnCount(self, parent: QModelIndex = _INVALID_INDEX) -> int:
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.HEADERS[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or self._result is None:
            return None
        sequence = self._result.sequences[index.row()]
        stats = self._stats.get(sequence.identifier)
        if role == Qt.ItemDataRole.DisplayRole:
            return [
                sequence.identifier,
                sequence.group or "—",
                str(sequence.length),
                f"{stats.identity:.4f}" if stats else "—",
                f"{stats.gap_rate:.4f}" if stats else "—",
                sequence.locus or "—",
            ][index.column()]
        if role == Qt.ItemDataRole.TextAlignmentRole and index.column() in (2, 3, 4):
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        return None


class SequencesView(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        self.model = SequenceTableModel()
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        font = QFont("Monospace")
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPointSizeF(9.5)
        self.detail.setFont(font)
        self.detail.setPlaceholderText("Select a sequence to inspect it.")
        self.copy_button = QPushButton("Copy sequence")
        self.copy_button.clicked.connect(self._copy_current)
        self.table.selectionModel().selectionChanged.connect(self._show_selected)
        layout.addWidget(self.table, 2)
        bottom = QHBoxLayout()
        bottom.addWidget(self.detail, 1)
        side = QVBoxLayout()
        side.addWidget(self.copy_button)
        side.addStretch(1)
        bottom.addLayout(side)
        layout.addLayout(bottom, 1)
        self._result: RunResult | None = None

    def clear(self) -> None:
        self._result = None
        self.model.clear()
        self.detail.clear()

    def set_result(self, result: RunResult) -> None:
        self._result = result
        self.model.set_result(result)
        self.detail.clear()
        if result.sequences:
            self.table.selectRow(0)

    def _show_selected(self) -> None:
        if self._result is None or self._result.sequences_file is None:
            return
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        sequence = self._result.sequences[rows[0].row()]
        text = read_sequence(self._result.sequences_file, sequence)
        self.detail.setPlainText(
            f">{sequence.identifier} {sequence.description}\n{text}"
        )

    def _copy_current(self) -> None:
        QGuiApplication.clipboard().setText(self.detail.toPlainText())


class AlignmentModel(QAbstractTableModel):
    def __init__(self) -> None:
        super().__init__()
        self._rows: list[tuple[str, str, str]] = []
        self._reference = ""
        self._reference_index: int | None = None
        self.molecule = "dna"

    def set_rows(self, rows: list[tuple[str, str, str]]) -> None:
        self.beginResetModel()
        self._rows = rows
        self._reference = ""
        self._reference_index = None
        for index, (_identifier, description, sequence) in enumerate(rows):
            if "[reference=true]" in description:
                self._reference = sequence
                self._reference_index = index
                break
        self.endResetModel()

    def rowCount(self, parent: QModelIndex = _INVALID_INDEX) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = _INVALID_INDEX) -> int:
        if parent.isValid() or not self._rows:
            return 0
        return max(len(sequence) for _identifier, _description, sequence in self._rows)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Vertical:
            return self._rows[section][0]
        return str(section + 1)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        sequence = self._rows[index.row()][2]
        symbol = sequence[index.column()] if index.column() < len(sequence) else ""
        if role == Qt.ItemDataRole.DisplayRole:
            return symbol
        if role == Qt.ItemDataRole.ToolTipRole:
            reference_symbol = (
                self._reference[index.column()]
                if self._reference and index.column() < len(self._reference)
                else ""
            )
            return (
                f"{self._rows[index.row()][0]} · position {index.column() + 1}\n"
                f"Reference: {reference_symbol}\nObserved: {symbol}"
            )
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return Qt.AlignmentFlag.AlignCenter
        return None

    def is_reference(self, row: int) -> bool:
        return self._reference_index == row

    def reference_symbol(self, column: int) -> str:
        return self._reference[column] if column < len(self._reference) else ""

    def reference_sequence(self) -> str:
        return self._reference


class AlignmentDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index: QModelIndex) -> None:
        symbol = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        model = index.model()
        reference = model.reference_symbol(index.column()) if hasattr(model, "reference_symbol") else ""
        is_reference = model.is_reference(index.row()) if hasattr(model, "is_reference") else False
        compact = option.rect.width() < 10
        molecule = getattr(model, "molecule", "dna")
        mismatch = bool(symbol and reference and not is_reference and symbol != reference)
        painter.save()
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(option.rect, option.palette.highlight())
            text_color = option.palette.highlightedText().color()
        elif symbol == "-":
            painter.fillRect(option.rect, option.palette.alternateBase())
            text_color = option.palette.placeholderText().color()
        elif symbol:
            background, text_color = sequence_cell_colors(
                symbol, molecule, option.palette, compact=compact
            )
            if mismatch and compact:
                background = QColor("#D32F2F")
                text_color = QColor("#FFFFFF")
            painter.fillRect(option.rect, background)
        else:
            text_color = option.palette.text().color()
        if not compact:
            painter.setPen(text_color)
            painter.drawText(option.rect, Qt.AlignmentFlag.AlignCenter, symbol)
            if mismatch:
                painter.setPen(QColor("#D32F2F"))
                painter.drawLine(
                    option.rect.left() + 2,
                    option.rect.bottom() - 2,
                    option.rect.right() - 2,
                    option.rect.bottom() - 2,
                )
        painter.restore()




class ConservationOverview(QWidget):
    """Compressed overview of an alignment, with a draggable viewport."""

    seeked = pyqtSignal(float)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._rows: list[tuple[str, str, str]] = []
        self._conservation: list[float] = []
        self._gap_fraction: list[float] = []
        self._value = 0
        self._maximum = 0
        self._page = 0
        self.setMinimumHeight(28)
        self.setMaximumHeight(34)
        self.setAccessibleName("Alignment conservation overview")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_rows(self, rows: list[tuple[str, str, str]]) -> None:
        self._rows = rows
        columns = max((len(sequence) for _identifier, _description, sequence in rows), default=0)
        conservation: list[float] = []
        gaps: list[float] = []
        for column in range(columns):
            values = [
                sequence[column]
                for _identifier, _description, sequence in rows
                if column < len(sequence)
            ]
            gap_count = sum(1 for value in values if value == "-")
            non_gap = [value for value in values if value != "-"]
            if non_gap:
                counts: dict[str, int] = {}
                for value in non_gap:
                    counts[value] = counts.get(value, 0) + 1
                conservation.append(max(counts.values()) / len(non_gap))
            else:
                conservation.append(0.0)
            gaps.append(gap_count / len(values) if values else 0.0)
        self._conservation = conservation
        self._gap_fraction = gaps
        self.setAccessibleDescription(
            f"{len(rows)} rows, {columns} columns"
        )
        self.update()

    def set_viewport(self, value: int, maximum: int, page: int) -> None:
        self._value = value
        self._maximum = maximum
        self._page = page
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        rect = self.rect()
        painter.fillRect(rect, self.palette().base())
        if not self._conservation:
            painter.setPen(self.palette().placeholderText().color())
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "No alignment loaded")
            return
        width = rect.width()
        count = len(self._conservation)
        for pixel in range(width):
            start = int(pixel * count / max(1, width))
            end = max(start + 1, int((pixel + 1) * count / max(1, width)))
            values = self._conservation[start:end]
            gaps = self._gap_fraction[start:end]
            if not values:
                continue
            consensus = sum(values) / len(values)
            gap = sum(gaps) / len(gaps)
            if gap > 0.5:
                color = QColor(self.palette().placeholderText().color())
                color.setAlpha(90)
            else:
                color = QColor("#0072B2")
                color.setAlpha(int(45 + 170 * consensus))
            painter.setPen(color)
            painter.drawLine(pixel, 4, pixel, rect.height() - 4)
        if self._maximum > 0:
            viewport_x = width * self._value / self._maximum
            viewport_w = max(8.0, width * self._page / (self._maximum + self._page))
            painter.setPen(self.palette().highlight().color())
            painter.drawRect(
                int(viewport_x), 1, int(viewport_w), rect.height() - 2
            )

    def mousePressEvent(self, event) -> None:
        self._seek(event.position().x())

    def mouseMoveEvent(self, event) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._seek(event.position().x())

    def _seek(self, x: float) -> None:
        if self.width() <= 0:
            return
        self.seeked.emit(max(0.0, min(1.0, x / self.width())))


class AlignmentView(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        controls_top = QHBoxLayout()
        controls_top.addWidget(QLabel("Group"))
        self.group_combo = QComboBox()
        self.group_combo.setToolTip(VIEWER_HELP["group"])
        self.group_combo.currentIndexChanged.connect(self._load_group)
        controls_top.addWidget(self.group_combo)
        controls_top.addWidget(InfoButton("Alignment group", VIEWER_HELP["group"], self))
        controls_top.addWidget(QLabel("Zoom"))
        self.zoom_out_button = QPushButton("−")
        self.zoom_out_button.setFixedSize(32, 28)
        self.zoom_out_button.setToolTip("Zoom out (Ctrl+mouse wheel also works).")
        self.zoom_out_button.clicked.connect(self._zoom_out)
        controls_top.addWidget(self.zoom_out_button)
        self.zoom = QSpinBox()
        self.zoom.setRange(2, 48)
        self.zoom.setValue(16)
        self.zoom.setToolTip(VIEWER_HELP["column_width"])
        self.zoom.valueChanged.connect(self._set_column_width)
        controls_top.addWidget(self.zoom)
        self.zoom_in_button = QPushButton("+")
        self.zoom_in_button.setFixedSize(32, 28)
        self.zoom_in_button.setToolTip("Zoom in (Ctrl+mouse wheel also works).")
        self.zoom_in_button.clicked.connect(self._zoom_in)
        controls_top.addWidget(self.zoom_in_button)
        self.fit_button = QPushButton("Fit")
        self.fit_button.setToolTip("Fit the entire alignment into the visible width.")
        self.fit_button.clicked.connect(self._fit_to_width)
        controls_top.addWidget(self.fit_button)
        controls_top.addWidget(InfoButton("Zoom", VIEWER_HELP["column_width"], self))
        controls_top.addWidget(QLabel("Go to"))
        self.position = QSpinBox()
        self.position.setRange(1, 1)
        self.position.setToolTip(VIEWER_HELP["go_to"])
        self.position.valueChanged.connect(self._go_to_position)
        controls_top.addWidget(self.position)
        controls_top.addWidget(InfoButton("Go to position", VIEWER_HELP["go_to"], self))
        controls_top.addStretch(1)
        layout.addLayout(controls_top)

        controls_bottom = QHBoxLayout()
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("Find motif")
        self.find_edit.setMinimumWidth(260)
        self.find_edit.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.find_edit.setToolTip(VIEWER_HELP["find"])
        self.find_edit.returnPressed.connect(self._find_motif)
        controls_bottom.addWidget(self.find_edit, 1)
        self.find_button = QPushButton("Find")
        self.find_button.setToolTip(VIEWER_HELP["find"])
        self.find_button.clicked.connect(self._find_motif)
        controls_bottom.addWidget(self.find_button)
        controls_bottom.addWidget(InfoButton("Find motif", VIEWER_HELP["find"], self))
        self.copy_button = QPushButton("Copy aligned FASTA")
        self.copy_button.setToolTip(VIEWER_HELP["copy"])
        self.copy_button.clicked.connect(self._copy_fasta)
        controls_bottom.addWidget(self.copy_button)
        controls_bottom.addWidget(InfoButton("Copy aligned FASTA", VIEWER_HELP["copy"], self))
        layout.addLayout(controls_bottom)
        self.conservation = ConservationOverview()
        self.conservation.seeked.connect(self._seek_alignment)
        layout.addWidget(self.conservation)
        self.empty_label = QLabel(
            "Generate a synthetic alignment to inspect its gapped alignment here."
        )
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)
        self.empty_label.setObjectName("Muted")
        layout.addWidget(self.empty_label, 1)
        self.model = AlignmentModel()
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setItemDelegate(AlignmentDelegate(self.table))
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.verticalHeader().setDefaultSectionSize(20)
        self.table.verticalHeader().setMinimumWidth(140)
        self.table.horizontalHeader().setDefaultSectionSize(16)
        self.table.horizontalHeader().setMinimumSectionSize(2)
        layout.addWidget(self.table, 1)
        self.legend = QLabel("Reference row (when present) · '-' gap · red underline mismatch")
        self.legend.setObjectName("Muted")
        layout.addWidget(self.legend)
        self.table.horizontalScrollBar().valueChanged.connect(
            self._update_conservation_viewport
        )
        self.table.installEventFilter(self)
        self.table.viewport().installEventFilter(self)
        self.conservation.installEventFilter(self)
        self._result: RunResult | None = None
        self._shortcut_out = QShortcut(QKeySequence("Ctrl+-"), self)
        self._shortcut_out.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._shortcut_out.activated.connect(self._zoom_out)
        self._shortcut_in = QShortcut(QKeySequence("Ctrl+="), self)
        self._shortcut_in.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._shortcut_in.activated.connect(self._zoom_in)
        self.clear()

    def clear(self) -> None:
        self._result = None
        self.group_combo.blockSignals(True)
        self.group_combo.clear()
        self.group_combo.blockSignals(False)
        self.model.set_rows([])
        self.conservation.set_rows([])
        self.empty_label.setVisible(True)
        self.table.setVisible(False)
        self.legend.setVisible(False)

    def set_result(self, result: RunResult) -> None:
        self._result = result
        self.model.molecule = result.molecule
        self.group_combo.blockSignals(True)
        self.group_combo.clear()
        keys = sorted(result.aligned_files)
        for key in keys:
            self.group_combo.addItem(key)
        self.group_combo.blockSignals(False)
        if keys:
            self.empty_label.setVisible(False)
            self.table.setVisible(True)
            self.legend.setVisible(True)
            self.group_combo.setCurrentIndex(0)
            self._load_group()
        else:
            self.clear()
            if result.is_alignment:
                self.empty_label.setText(
                    "The run did not produce aligned FASTA files for any group."
                )

    def _load_group(self) -> None:
        if self._result is None:
            return
        group = self.group_combo.currentText()
        path = self._result.aligned_files.get(group)
        if path is None or not path.exists():
            self.model.set_rows([])
            self.empty_label.setVisible(True)
            return
        rows = load_aligned_fasta(path)
        self.model.set_rows(rows)
        self.conservation.set_rows(rows)
        self._set_column_width(self.zoom.value())
        self._update_conservation_viewport()
        maximum = max((len(sequence) for _id, _desc, sequence in rows), default=1)
        self.position.blockSignals(True)
        self.position.setRange(1, max(1, maximum))
        self.position.setValue(1)
        self.position.blockSignals(False)

    def _set_column_width(self, width: int) -> None:
        self.table.horizontalHeader().setDefaultSectionSize(width)
        self._update_conservation_viewport()

    def _zoom_out(self) -> None:
        self.zoom.setValue(max(self.zoom.minimum(), self.zoom.value() - 4))

    def _zoom_in(self) -> None:
        self.zoom.setValue(min(self.zoom.maximum(), self.zoom.value() + 4))

    def _fit_to_width(self) -> None:
        columns = self.model.columnCount()
        if columns <= 0:
            return
        available = max(1, self.table.viewport().width())
        width = max(2, min(48, available // columns))
        self.zoom.setValue(width)

    def eventFilter(self, obj, event) -> bool:
        if (
            event.type() == QEvent.Type.Wheel
            and event.modifiers() & Qt.KeyboardModifier.ControlModifier
        ):
            delta = event.angleDelta().y()
            if delta > 0:
                self._zoom_in()
            elif delta < 0:
                self._zoom_out()
            return True
        return super().eventFilter(obj, event)

    def _seek_alignment(self, fraction: float) -> None:
        bar = self.table.horizontalScrollBar()
        bar.setValue(int(fraction * bar.maximum()))

    def _update_conservation_viewport(self, *_args) -> None:
        bar = self.table.horizontalScrollBar()
        self.conservation.set_viewport(
            bar.value(), bar.maximum(), bar.pageStep()
        )

    def _find_motif(self) -> None:
        motif = self.find_edit.text().strip().upper()
        if not motif:
            return
        reference = self.model.reference_sequence()
        position = reference.find(motif)
        if position < 0:
            self.legend.setText("Motif not found in the reference row")
            return
        self.legend.setText(
            "Reference row (when present) · '-' gap · red underline mismatch"
        )
        self.table.setCurrentIndex(self.model.index(0, position))
        self._go_to_position(position + 1)

    def _go_to_position(self, position: int) -> None:
        if self.model.columnCount() == 0:
            return
        self.table.scrollTo(
            self.model.index(0, max(0, min(position - 1, self.model.columnCount() - 1))),
            QAbstractItemView.ScrollHint.PositionAtCenter,
        )

    def _copy_fasta(self) -> None:
        if self._result is None:
            return
        group = self.group_combo.currentText()
        path = self._result.aligned_files.get(group)
        if path is None:
            return
        QGuiApplication.clipboard().setText(path.read_text(encoding="utf-8"))


class ReadTableModel(QAbstractTableModel):
    HEADERS = [
        "ID",
        "Read",
        "Length",
        "Cycles",
        "Mean Q",
        "Min Q",
        "Errors",
        "Adapter",
        "Pair",
        "Group",
    ]

    def __init__(self) -> None:
        super().__init__()
        self._reads: list[FastqReadInfo] = []

    def set_reads(self, reads: list[FastqReadInfo]) -> None:
        self.beginResetModel()
        self._reads = reads
        self.endResetModel()

    def read_at(self, row: int) -> FastqReadInfo | None:
        if 0 <= row < len(self._reads):
            return self._reads[row]
        return None

    def rowCount(self, parent: QModelIndex = _INVALID_INDEX) -> int:
        return 0 if parent.isValid() else len(self._reads)

    def columnCount(self, parent: QModelIndex = _INVALID_INDEX) -> int:
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.HEADERS[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._reads):
            return None
        read = self._reads[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return [
                read.identifier,
                f"R{read.read_number}",
                str(len(read.sequence)),
                str(read.cycles) if read.cycles is not None else "—",
                f"{read.mean_quality:.1f}",
                str(read.min_quality),
                "yes" if read.simulated_errors else "—",
                "yes" if read.adapter_readthrough else "—",
                str(read.pair_index) if read.pair_index else "—",
                read.group or "—",
            ][index.column()]
        if role == Qt.ItemDataRole.TextAlignmentRole and index.column() in (2, 3, 4, 5):
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        return None


class ReadsView(QWidget):
    """FASTQ read inspector with quality charts."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._stats: FastqStats | None = None
        layout = QVBoxLayout(self)
        filters = QHBoxLayout()
        filters.addWidget(QLabel("Reads"))
        self.type_combo = QComboBox()
        self.type_combo.addItem("All reads", 0)
        self.type_combo.addItem("R1 only", 1)
        self.type_combo.addItem("R2 only", 2)
        self.type_combo.setToolTip(READS_HELP["filter"])
        self.type_combo.currentIndexChanged.connect(self._apply_filter)
        filters.addWidget(self.type_combo)
        filters.addWidget(QLabel("Group"))
        self.group_combo = QComboBox()
        self.group_combo.setToolTip(READS_HELP["filter"])
        self.group_combo.currentIndexChanged.connect(self._apply_filter)
        filters.addWidget(self.group_combo)
        self.adapter_only = QCheckBox("Adapter read-through only")
        self.adapter_only.setToolTip(READS_HELP["adapter_filter"])
        self.adapter_only.toggled.connect(self._apply_filter)
        filters.addWidget(self.adapter_only)
        filters.addWidget(InfoButton("Read filters", READS_HELP["filter"], self))
        filters.addStretch(1)
        layout.addLayout(filters)

        charts = QGridLayout()
        self.quality_chart = ValueHistogram()
        self.length_chart = ValueHistogram()
        self.insert_chart = ValueHistogram()
        charts.addLayout(self._chart_box("Read quality", self.quality_chart, READS_HELP["quality_chart"]), 0, 0)
        charts.addLayout(self._chart_box("Read length", self.length_chart, READS_HELP["length_chart"]), 0, 1)
        charts.addLayout(self._chart_box("Insert size", self.insert_chart, READS_HELP["insert_chart"]), 0, 2)
        layout.addLayout(charts)

        self.model = ReadTableModel()
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setToolTip(READS_HELP["table"])
        self.table.selectionModel().selectionChanged.connect(self._show_selected)
        layout.addWidget(self.table, 2)

        bottom = QHBoxLayout()
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        font = QFont("Monospace")
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPointSizeF(9.5)
        self.detail.setFont(font)
        self.detail.setPlaceholderText("Select a read to inspect it.")
        self.detail.setToolTip(READS_HELP["detail"])
        bottom.addWidget(self.detail, 1)
        side = QVBoxLayout()
        self.copy_button = QPushButton("Copy FASTQ record")
        self.copy_button.setToolTip(READS_HELP["copy"])
        self.copy_button.clicked.connect(self._copy_current)
        side.addWidget(self.copy_button)
        side.addStretch(1)
        bottom.addLayout(side)
        layout.addLayout(bottom, 1)
        self._read_at_row: dict[int, FastqReadInfo] = {}

    @staticmethod
    def _chart_box(title: str, chart: ValueHistogram, help_text: str) -> QVBoxLayout:
        box = QVBoxLayout()
        title_row = QHBoxLayout()
        title_row.addWidget(QLabel(title))
        title_row.addWidget(InfoButton(title, help_text, chart))
        title_row.addStretch(1)
        box.addLayout(title_row)
        box.addWidget(chart, 1)
        return box

    def clear(self) -> None:
        self._stats = None
        self.model.set_reads([])
        self.detail.clear()
        self.group_combo.blockSignals(True)
        self.group_combo.clear()
        self.group_combo.addItem("All groups", "")
        self.group_combo.blockSignals(False)
        self.adapter_only.blockSignals(True)
        self.adapter_only.setChecked(False)
        self.adapter_only.blockSignals(False)
        self.quality_chart.set_counts({})
        self.length_chart.set_counts({})
        self.insert_chart.set_counts({})

    def set_result(self, result: RunResult) -> None:
        stats = result.fastq_stats
        if stats is None:
            self.clear()
            return
        self._stats = stats
        groups = sorted({read.group for read in stats.reads if read.group})
        self.group_combo.blockSignals(True)
        self.group_combo.clear()
        self.group_combo.addItem("All groups", "")
        for group in groups:
            self.group_combo.addItem(group, group)
        self.group_combo.blockSignals(False)
        self.quality_chart.set_counts(
            stats.quality_counts, minimum=0, maximum=quality_max(stats.encoding)
        )
        self.length_chart.set_counts(stats.length_counts)
        if stats.insert_sizes:
            insert_counts: dict[float, int] = {}
            for size in stats.insert_sizes:
                insert_counts[size] = insert_counts.get(size, 0) + 1
            self.insert_chart.set_counts(insert_counts)
        else:
            self.insert_chart.set_values([])
        self._apply_filter()

    def _apply_filter(self, *_args) -> None:
        if self._stats is None:
            self.model.set_reads([])
            return
        read_filter = int(self.type_combo.currentData() or 0)
        group_filter = self.group_combo.currentData() or ""
        adapter_only = self.adapter_only.isChecked()
        reads = [
            read
            for read in self._stats.reads
            if (read_filter == 0 or read.read_number == read_filter)
            and (not group_filter or read.group == group_filter)
            and (not adapter_only or read.adapter_readthrough)
        ]
        self.model.set_reads(reads)
        self.detail.clear()
        if reads:
            self.table.selectRow(0)
            self._show_selected()

    def _show_selected(self, *_args) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        read = self.model.read_at(rows[0].row())
        if read is None:
            return
        scores = [ord(character) - self._offset() for character in read.quality]
        details = [
            f"@{read.identifier} {read.description}".rstrip(),
            read.sequence,
            "+",
            read.quality,
            "",
            "Phred scores: " + " ".join(str(score) for score in scores),
        ]
        if read.fragment_start is not None and read.fragment_end is not None:
            details.append(
                f"Fragment: {read.fragment_start}–{read.fragment_end} "
                f"({read.fragment_end - read.fragment_start} bp)"
            )
        if read.cycles is not None:
            details.append(f"Cycles: {read.cycles}")
        if read.adapter_readthrough:
            details.append("Adapter read-through: yes")
        if self._stats is not None and self._stats.adapter_3prime:
            details.append(f"3′ adapter: {self._stats.adapter_3prime}")
        if read.group:
            details.append(f"Group: {read.group}")
        self.detail.setPlainText("\n".join(details))

    def _offset(self) -> int:
        if self._stats is not None:
            return self._stats.quality_offset
        return 33

    def _copy_current(self) -> None:
        QGuiApplication.clipboard().setText(self.detail.toPlainText())


class CohortView(QWidget):
    """Summary table for a multi-sample cohort run."""

    sample_selected = pyqtSignal(str)

    HEADERS = [
        "Sample",
        "Label",
        "Condition",
        "Timepoint",
        "Replica",
        "Seed",
        "Groups",
        "Sequences",
        "Reads",
        "Adapter",
        "Mean Q",
    ]

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        self.summary = QLabel("No cohort generated.")
        self.summary.setObjectName("Muted")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.table = QTableWidget(0, len(self.HEADERS))
        self.table.setHorizontalHeaderLabels(self.HEADERS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.cellDoubleClicked.connect(lambda *_args: self._view_selected())
        layout.addWidget(self.table, 1)
        buttons = QHBoxLayout()
        self.view_button = QPushButton("View selected sample")
        self.view_button.clicked.connect(self._view_selected)
        buttons.addWidget(self.view_button)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self._cohort: CohortRunResult | None = None

    def clear(self) -> None:
        self._cohort = None
        self.summary.setText("No cohort generated.")
        self.table.setRowCount(0)

    def set_cohort(self, cohort: CohortRunResult) -> None:
        self._cohort = cohort
        self.summary.setText(
            f"{len(cohort.samples)} sample(s) · reference seed "
            f"{cohort.reference_seed} · {cohort.total_sequences:,} sequences · "
            f"{cohort.total_reads:,} reads"
        )
        self.table.setRowCount(len(cohort.samples))
        for row, result in enumerate(cohort.samples):
            groups = ", ".join(
                f"{group_id}={count}"
                for group_id, count in result.sample_group_counts.items()
                if count > 0
            )
            mean_quality = (
                f"{result.fastq_stats.mean_quality:.1f}"
                if result.fastq_stats is not None
                else "—"
            )
            values = [
                result.sample_id,
                result.sample_name or "—",
                result.sample_metadata.get("condition", "") or "—",
                result.sample_metadata.get("timepoint", "") or "—",
                result.sample_metadata.get("replica", "") or "—",
                str(result.seed),
                groups or "—",
                str(result.summary.total_sequences),
                str(result.fastq_stats.read_count if result.fastq_stats else "—"),
                str(
                    result.fastq_stats.adapter_readthrough_reads
                    if result.fastq_stats
                    else "—"
                ),
                mean_quality,
            ]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column >= 7:
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                self.table.setItem(row, column, item)
        if cohort.samples:
            self.table.selectRow(0)

    def select_sample(self, sample_id: str) -> None:
        if self._cohort is None:
            return
        for row, result in enumerate(self._cohort.samples):
            if result.sample_id == sample_id:
                self.table.blockSignals(True)
                self.table.selectRow(row)
                self.table.blockSignals(False)
                return

    def _view_selected(self) -> None:
        if self._cohort is None:
            return
        row = self.table.currentRow()
        if 0 <= row < len(self._cohort.samples):
            self.sample_selected.emit(self._cohort.samples[row].sample_id)


class AnnotationView(QWidget):
    """Reference-level gene models generated for the alignment loci."""

    HEADERS = [
        "Contig",
        "Type",
        "Start",
        "End",
        "Strand",
        "Group",
        "Locus",
        "Identity",
        "Gap rate",
        "Variable",
        "Default count",
    ]

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        self.summary = QLabel("No reference annotations generated.")
        self.summary.setObjectName("Muted")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.table = QTableWidget(0, len(self.HEADERS))
        self.table.setHorizontalHeaderLabels(self.HEADERS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, 1)
        self._features = 0

    def clear(self) -> None:
        self._features = 0
        self.summary.setText("No reference annotations generated.")
        self.table.setRowCount(0)

    def set_reference(
        self,
        gff_path,
        gtf_path,
        seed: int,
        groups: list[AlignmentGroup],
    ) -> None:
        features = read_annotations(gff_path, gtf_path)
        if not features:
            self.clear()
            return
        group_map = {group.group_id: group for group in groups}
        genes = sum(1 for feature in features if feature.feature_type == "gene")
        transcripts = sum(
            1
            for feature in features
            if feature.feature_type in ("mRNA", "transcript")
        )
        exons = sum(1 for feature in features if feature.feature_type == "exon")
        contigs = len({feature.seqid for feature in features})
        formats = []
        if gff_path is not None and Path(gff_path).exists():
            formats.append("GFF3")
        if gtf_path is not None and Path(gtf_path).exists():
            formats.append("GTF")
        self.summary.setText(
            f"{genes} gene(s), {transcripts} transcript(s), {exons} exon(s) "
            f"across {contigs} contig(s) · annotation seed {seed} · "
            f"{' + '.join(formats) or 'no file'}"
        )
        self.table.setRowCount(len(features))
        for row, feature in enumerate(features):
            group = group_map.get(feature.group)
            values = [
                feature.seqid,
                feature.feature_type,
                str(feature.start),
                str(feature.end),
                feature.strand,
                feature.group or "—",
                feature.locus or "—",
                f"{group.identity:.4f}" if group is not None else "—",
                f"{group.gap_rate:.4f}" if group is not None else "—",
                f"{group.variable_positions:.4f}" if group is not None else "—",
                str(group.count) if group is not None else "—",
            ]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column in (2, 3, 7, 8, 9, 10):
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                self.table.setItem(row, column, item)
        self._features = len(features)


class ResultsPanel(QTabWidget):
    sample_selected = pyqtSignal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.overview = OverviewView()
        self.charts = ChartsStatsView()
        self.sequences = SequencesView()
        self.reads = ReadsView()
        self.alignments = AlignmentView()
        self.cohort = CohortView()
        self.annotations = AnnotationView()
        self.addTab(self.overview, "Overview")
        self.addTab(self.charts, "Analysis")
        self.addTab(self.sequences, "Sequences")
        self.addTab(self.reads, "Reads")
        self.addTab(self.alignments, "Alignments")
        self.addTab(self.cohort, "Cohort")
        self.addTab(self.annotations, "Annotations")
        self.setTabToolTip(1, "Distributions, comparisons and per-sequence diagnostics")
        self.setTabToolTip(2, "Generated sequences")
        self.setTabToolTip(3, "FASTQ read inspector and read quality charts")
        self.setTabToolTip(4, "Gapped alignment viewer")
        self.setTabToolTip(5, "Cohort samples and per-sample profiles")
        self.setTabToolTip(6, "Reference GFF3/GTF gene models for the alignment loci")
        self.tabBar().setUsesScrollButtons(False)
        self.tabBar().setElideMode(Qt.TextElideMode.ElideNone)
        self.reads_index = self.indexOf(self.reads)
        self.alignment_index = self.indexOf(self.alignments)
        self.cohort_index = self.indexOf(self.cohort)
        self.annotations_index = self.indexOf(self.annotations)
        self.setTabVisible(self.reads_index, False)
        self.setTabVisible(self.alignment_index, False)
        self.setTabVisible(self.cohort_index, False)
        self.setTabVisible(self.annotations_index, False)
        self.cohort.sample_selected.connect(self.sample_selected.emit)
        self._result: RunResult | None = None

    def set_alignment_mode(self, enabled: bool) -> None:
        self.setTabVisible(self.alignment_index, enabled)
        if not enabled and self.currentIndex() == self.alignment_index:
            self.setCurrentWidget(self.overview)

    def set_result(self, result: RunResult) -> None:
        self._result = result
        self.setTabVisible(self.cohort_index, False)
        self.cohort.clear()
        self.setTabVisible(self.annotations_index, False)
        self.annotations.clear()
        self._set_sample_views(result)

    def set_cohort(self, cohort: CohortRunResult) -> None:
        self.setTabVisible(self.cohort_index, True)
        self.cohort.set_cohort(cohort)
        self.setTabVisible(self.annotations_index, False)
        self.annotations.clear()
        if cohort.samples:
            self._set_sample_views(cohort.samples[0])
        self.setCurrentWidget(self.cohort)

    def set_annotations(
        self,
        gff_path,
        gtf_path,
        seed: int,
        groups: list[AlignmentGroup],
    ) -> None:
        if gff_path is None and gtf_path is None:
            self.setTabVisible(self.annotations_index, False)
            self.annotations.clear()
            return
        self.annotations.set_reference(gff_path, gtf_path, seed, groups)
        self.setTabVisible(self.annotations_index, True)

    def select_sample(self, result: RunResult) -> None:
        self._set_sample_views(result)

    def _set_sample_views(self, result: RunResult) -> None:
        self._result = result
        self.set_alignment_mode(result.is_alignment)
        if result.fastq_stats is None and self.currentWidget() is self.reads:
            self.setCurrentWidget(self.overview)
        self.setTabVisible(self.reads_index, result.fastq_stats is not None)
        self.overview.set_result(result)
        self.charts.set_result(result)
        self.sequences.set_result(result)
        self.reads.set_result(result)
        self.alignments.set_result(result)

    def clear(self) -> None:
        self._result = None
        if self.currentWidget() in (self.reads, self.cohort):
            self.setCurrentWidget(self.overview)
        self.setTabVisible(self.reads_index, False)
        self.setTabVisible(self.cohort_index, False)
        self.setTabVisible(self.annotations_index, False)
        self.overview.clear()
        self.charts.clear()
        self.sequences.clear()
        self.reads.clear()
        self.alignments.clear()
        self.cohort.clear()
        self.annotations.clear()
