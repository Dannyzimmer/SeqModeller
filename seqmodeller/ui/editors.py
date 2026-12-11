"""Editors for random batches, references and alignment groups."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..domain.fastq import DEFAULT_PROFILE, FastqSpec, quality_max
from ..domain.models import (
    SAMPLE_METADATA_KEYS,
    SAMPLE_SEED_INDEPENDENT,
    SAMPLE_SEED_SHARED,
    AlignmentGroup,
    AppState,
    InsertSpec,
    ReferenceSpec,
    RepeatSpec,
    SampleSpec,
    SequenceBatch,
)
from ..domain.molecules import Molecule, get_molecule
from ..services.cohort import read_samples_csv, write_samples_csv
from .help import (
    ALIGNMENT_HELP,
    ANNOTATION_HELP,
    BATCH_HELP,
    COMPOSITION_HELP,
    FASTQ_HELP,
    INSERT_HELP,
    REFERENCE_HELP,
    REPEAT_HELP,
    SAMPLE_HELP,
)
from .models import CompositionTableModel
from .widgets import (
    InfoButton,
    WeightDelegate,
    add_help_fields_row,
    add_help_row,
    set_header_tooltips,
)


class CompositionEditor(QWidget):
    changed = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._molecule = get_molecule("dna")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.model = CompositionTableModel()
        self.view = QTableView()
        self.view.setModel(self.model)
        self.view.setItemDelegateForColumn(1, WeightDelegate(self.view))
        self.view.verticalHeader().setVisible(False)
        self.view.horizontalHeader().setStretchLastSection(True)
        self.view.setMinimumHeight(130)
        layout.addWidget(self.view)
        buttons = QHBoxLayout()
        self.add_button = QPushButton("Add symbol")
        self.remove_button = QPushButton("Remove")
        self.uniform_button = QPushButton("Uniform")
        self.normalize_button = QPushButton("Normalize")
        for button in (
            self.add_button,
            self.remove_button,
            self.uniform_button,
            self.normalize_button,
        ):
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self.total = QLabel()
        self.total.setObjectName("Muted")
        info_row = QHBoxLayout()
        info_row.addWidget(self.total, 1)
        info_row.addWidget(InfoButton("Composition", COMPOSITION_HELP, self))
        layout.addLayout(info_row)
        self.view.setToolTip(COMPOSITION_HELP)
        self.add_button.setToolTip("Add another allowed symbol to the composition.")
        self.remove_button.setToolTip("Remove the selected symbol from the composition.")
        self.uniform_button.setToolTip("Set equal weights for all canonical symbols.")
        self.normalize_button.setToolTip("Scale the weights so they sum to 1.")
        self.add_button.clicked.connect(self._add_symbol)
        self.remove_button.clicked.connect(self._remove_symbol)
        self.uniform_button.clicked.connect(self._uniform)
        self.normalize_button.clicked.connect(self._normalize)
        self.model.dataChanged.connect(self._on_model_changed)

    def set_molecule(self, molecule: Molecule) -> None:
        self._molecule = molecule

    def set_composition(self, composition: dict[str, float], molecule: Molecule) -> None:
        self._molecule = molecule
        self.model.set_composition(composition, molecule.sorted_symbols())
        self._update_total()

    def composition(self) -> dict[str, float]:
        return self.model.composition()

    def _update_total(self) -> None:
        self.total.setText(
            f"Total weight: {self.model.sum_weights():.4f} (relative weights; the engine normalizes)"
        )

    def _on_model_changed(self, *_args) -> None:
        self._update_total()
        self.changed.emit()

    def _add_symbol(self) -> None:
        available = [
            symbol
            for symbol in self._molecule.sorted_symbols()
            if not self.model.has_symbol(symbol)
        ]
        if not available:
            return
        symbol, accepted = QInputDialog.getItem(
            self, "Add symbol", "Residue symbol:", available, 0, False
        )
        if accepted and symbol:
            self.model.add_symbol(symbol)
            self._on_model_changed()

    def _remove_symbol(self) -> None:
        row = self.view.currentIndex().row()
        if row >= 0 and self.model.rowCount() > 1:
            self.model.remove_row(row)
            self._on_model_changed()

    def _uniform(self) -> None:
        self.model.set_uniform(list(self._molecule.canonical))
        self._on_model_changed()

    def _normalize(self) -> None:
        if self.model.normalize():
            self._on_model_changed()


class RepeatTable(QWidget):
    changed = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._repeat: list[RepeatSpec] = []
        self._loading = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            ["Pattern", "Likelihood", "Min reps", "Max reps"]
        )
        set_header_tooltips(
            self.table,
            {
                0: REPEAT_HELP["pattern"],
                1: REPEAT_HELP["likelihood"],
                2: REPEAT_HELP["min_reps"],
                3: REPEAT_HELP["max_reps"],
            },
        )
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setVisible(False)
        layout.addWidget(self.table)
        buttons = QHBoxLayout()
        self.add_button = QPushButton("Add repeat")
        self.remove_button = QPushButton("Remove")
        buttons.addWidget(self.add_button)
        buttons.addWidget(self.remove_button)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self.add_button.setToolTip("Add a new repeat pattern.")
        self.remove_button.setToolTip("Remove the selected repeat pattern.")
        self.add_button.clicked.connect(self._add)
        self.remove_button.clicked.connect(self._remove)
        self.table.itemChanged.connect(self._table_changed)

    def set_repeats(self, repeats: list[RepeatSpec]) -> None:
        self._loading = True
        self._repeat = repeats
        self.table.setRowCount(len(repeats))
        for row, repeat in enumerate(repeats):
            self.table.setItem(row, 0, QTableWidgetItem(repeat.pattern))
            self.table.setItem(row, 1, QTableWidgetItem(f"{repeat.likelihood:g}"))
            self.table.setItem(row, 2, QTableWidgetItem(str(repeat.pattern_min_reps)))
            self.table.setItem(row, 3, QTableWidgetItem(str(repeat.pattern_max_reps)))
        self._loading = False

    def _add(self) -> None:
        self._repeat.append(RepeatSpec())
        self.set_repeats(self._repeat)
        self.changed.emit()

    def _remove(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self._repeat):
            del self._repeat[row]
            self.set_repeats(self._repeat)
            self.changed.emit()

    def _table_changed(self, item: QTableWidgetItem) -> None:
        if self._loading or not 0 <= item.row() < len(self._repeat):
            return
        repeat = self._repeat[item.row()]
        try:
            if item.column() == 0:
                repeat.pattern = item.text()
            elif item.column() == 1:
                repeat.likelihood = float(item.text())
            elif item.column() == 2:
                repeat.pattern_min_reps = int(item.text())
            elif item.column() == 3:
                repeat.pattern_max_reps = int(item.text())
        except ValueError:
            return
        self.changed.emit()


class InsertTable(QWidget):
    changed = pyqtSignal()

    HEADERS = [
        "Sequence",
        "Total",
        "Min split",
        "Max split",
        "Ave gap",
        "Sd gap",
        "Mutation rate",
    ]

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._inserts: list[InsertSpec] = []
        self._loading = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, len(self.HEADERS))
        self.table.setHorizontalHeaderLabels(self.HEADERS)
        set_header_tooltips(
            self.table,
            {
                0: INSERT_HELP["sequence"],
                1: INSERT_HELP["total"],
                2: INSERT_HELP["min_split"],
                3: INSERT_HELP["max_split"],
                4: INSERT_HELP["ave_gap"],
                5: INSERT_HELP["sd_gap"],
                6: INSERT_HELP["mutation_rate"],
            },
        )
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setVisible(False)
        layout.addWidget(self.table)
        buttons = QHBoxLayout()
        self.add_button = QPushButton("Add insert")
        self.remove_button = QPushButton("Remove")
        buttons.addWidget(self.add_button)
        buttons.addWidget(self.remove_button)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self.add_button.setToolTip("Add a new insert sequence.")
        self.remove_button.setToolTip("Remove the selected insert sequence.")
        self.add_button.clicked.connect(self._add)
        self.remove_button.clicked.connect(self._remove)
        self.table.itemChanged.connect(self._table_changed)

    def set_inserts(self, inserts: list[InsertSpec]) -> None:
        self._loading = True
        self._inserts = inserts
        self.table.setRowCount(len(inserts))
        for row, insert in enumerate(inserts):
            values = [
                insert.sequence,
                str(insert.total),
                str(insert.min_split),
                str(insert.max_split),
                f"{insert.ave_gap:g}",
                f"{insert.sd_gap:g}",
                f"{insert.mutation_rate:g}",
            ]
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(value))
        self._loading = False

    def _add(self) -> None:
        self._inserts.append(InsertSpec())
        self.set_inserts(self._inserts)
        self.changed.emit()

    def _remove(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self._inserts):
            del self._inserts[row]
            self.set_inserts(self._inserts)
            self.changed.emit()

    def _table_changed(self, item: QTableWidgetItem) -> None:
        if self._loading or not 0 <= item.row() < len(self._inserts):
            return
        insert = self._inserts[item.row()]
        try:
            if item.column() == 0:
                insert.sequence = item.text()
            elif item.column() == 1:
                insert.total = int(item.text())
            elif item.column() == 2:
                insert.min_split = int(item.text())
            elif item.column() == 3:
                insert.max_split = int(item.text())
            elif item.column() == 4:
                insert.ave_gap = float(item.text())
            elif item.column() == 5:
                insert.sd_gap = float(item.text())
            elif item.column() == 6:
                insert.mutation_rate = float(item.text())
        except ValueError:
            return
        self.changed.emit()


class BatchEditor(QWidget):
    changed = pyqtSignal()

    def __init__(self, parent=None, *, show_repeats: bool = True) -> None:
        super().__init__(parent)
        self._batch: SequenceBatch | None = None
        self._loading = False
        layout = QVBoxLayout(self)
        basic = QGroupBox("Sequence batch")
        form = QFormLayout(basic)
        self.base_id = QLineEdit()
        self.base_id.setReadOnly(True)
        self.base_id.setToolTip("Use Add in the sidebar to create a new batch ID")
        self.generate = QSpinBox()
        self.generate.setRange(0, 10_000_000)
        self.min_len = QSpinBox()
        self.max_len = QSpinBox()
        for spin in (self.min_len, self.max_len):
            spin.setRange(0, 10_000_000)
        add_help_row(form, "Base ID", self.base_id, "Base ID", BATCH_HELP["base_id"])
        add_help_row(form, "Sequences", self.generate, "Sequence count", BATCH_HELP["generate"])
        add_help_fields_row(
            form,
            "Length",
            [
                ("Min", self.min_len, "Minimum length", BATCH_HELP["min_len"]),
                ("Max", self.max_len, "Maximum length", BATCH_HELP["max_len"]),
            ],
        )
        layout.addWidget(basic)
        composition_box = QGroupBox("Composition")
        composition_layout = QVBoxLayout(composition_box)
        self.composition = CompositionEditor()
        composition_layout.addWidget(self.composition)
        layout.addWidget(composition_box)
        if show_repeats:
            repeats_box = QGroupBox("Tandem repeats")
            repeats_layout = QVBoxLayout(repeats_box)
            repeat_info = QHBoxLayout()
            repeat_info.addWidget(QLabel("Each row defines a tandem repeat."))
            repeat_info.addWidget(
                InfoButton(
                    "Repeat parameters",
                    "\n".join(
                        f"{key.replace('_', ' ').title()}: {value}"
                        for key, value in REPEAT_HELP.items()
                    ),
                    repeats_box,
                )
            )
            repeat_info.addStretch(1)
            repeats_layout.addLayout(repeat_info)
            self.repeats = RepeatTable()
            repeats_layout.addWidget(self.repeats)
            layout.addWidget(repeats_box)
            inserts_box = QGroupBox("Inserts")
            inserts_layout = QVBoxLayout(inserts_box)
            insert_info = QHBoxLayout()
            insert_info.addWidget(QLabel("Each row defines an inserted sequence."))
            insert_info.addWidget(
                InfoButton(
                    "Insert parameters",
                    "\n".join(
                        f"{key.replace('_', ' ').title()}: {value}"
                        for key, value in INSERT_HELP.items()
                    ),
                    inserts_box,
                )
            )
            insert_info.addStretch(1)
            inserts_layout.addLayout(insert_info)
            self.inserts = InsertTable()
            inserts_layout.addWidget(self.inserts)
            layout.addWidget(inserts_box)
        else:
            self.repeats = None
            self.inserts = None
        self.base_id.textChanged.connect(self._save)
        for spin in (self.generate, self.min_len, self.max_len):
            spin.valueChanged.connect(self._save)
        self.composition.changed.connect(self._save)
        if self.repeats is not None:
            self.repeats.changed.connect(self._save)
        if self.inserts is not None:
            self.inserts.changed.connect(self._save)

    def set_batch(self, batch: SequenceBatch, molecule: Molecule) -> None:
        self._loading = True
        self._batch = batch
        self.base_id.setText(batch.base_id)
        self.generate.setValue(batch.generate)
        self.min_len.setValue(batch.min_len)
        self.max_len.setValue(batch.max_len)
        self.composition.set_composition(batch.composition, molecule)
        if self.repeats is not None:
            self.repeats.set_repeats(batch.repeats)
        if self.inserts is not None:
            self.inserts.set_inserts(batch.inserts)
        self._loading = False

    def _save(self, *_args) -> None:
        if self._loading or self._batch is None:
            return
        self._batch.base_id = self.base_id.text().strip()
        self._batch.generate = self.generate.value()
        self._batch.min_len = self.min_len.value()
        self._batch.max_len = self.max_len.value()
        self._batch.composition = self.composition.composition()
        if self.repeats is not None:
            self._batch.repeats = list(self.repeats._repeat)
        if self.inserts is not None:
            self._batch.inserts = list(self.inserts._inserts)
        self.changed.emit()


class ReferenceEditor(QWidget):
    changed = pyqtSignal()
    catalog_requested = pyqtSignal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._reference = ReferenceSpec()
        self._molecule = get_molecule("dna")
        self._loading = False
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.source = QComboBox()
        self.source.addItem("Generate reference", "generate")
        self.source.addItem("Use existing FASTA", "fasta")
        add_help_row(form, "Source", self.source, "Reference source", REFERENCE_HELP["source"])
        self.path = QLineEdit()
        self.path.setToolTip(REFERENCE_HELP["path"])
        self.browse = QPushButton("Browse…")
        self.browse.setToolTip("Choose an existing reference FASTA file.")
        self.inspect = QPushButton("Inspect")
        self.inspect.setToolTip("Read the FASTA headers and list contig names and lengths.")
        path_row = QHBoxLayout()
        path_row.addWidget(self.path, 1)
        path_row.addWidget(self.browse)
        path_row.addWidget(self.inspect)
        self.path_container = add_help_row(
            form, "FASTA", path_row, "Reference FASTA", REFERENCE_HELP["path"]
        )
        self.path_label = form.labelForField(self.path_container)
        layout.addLayout(form)
        self.stack = QStackedWidget()
        generated = QWidget()
        generated_layout = QVBoxLayout(generated)
        batch_row = QHBoxLayout()
        self.batch_combo = QComboBox()
        self.add_batch = QPushButton("Add")
        self.remove_batch = QPushButton("Remove")
        batch_row.addWidget(QLabel("Reference batch"))
        batch_row.addWidget(self.batch_combo, 1)
        batch_row.addWidget(self.add_batch)
        batch_row.addWidget(self.remove_batch)
        batch_row.addWidget(InfoButton("Reference batch", REFERENCE_HELP["batch"], generated))
        self.batch_combo.setToolTip(REFERENCE_HELP["batch"])
        self.add_batch.setToolTip("Add another random reference batch.")
        self.remove_batch.setToolTip("Remove the selected reference batch.")
        generated_layout.addLayout(batch_row)
        self.batch_editor = BatchEditor(show_repeats=False)
        generated_layout.addWidget(self.batch_editor)
        self.stack.addWidget(generated)
        existing = QWidget()
        existing_layout = QVBoxLayout(existing)
        self.catalog_table = QTableWidget(0, 2)
        self.catalog_table.setHorizontalHeaderLabels(["Contig", "Length"])
        set_header_tooltips(
            self.catalog_table,
            {0: "Contig name from the selected reference FASTA.", 1: "Contig length in residues."},
        )
        self.catalog_table.setToolTip(REFERENCE_HELP["catalog"])
        self.catalog_table.horizontalHeader().setStretchLastSection(True)
        self.catalog_table.verticalHeader().setVisible(False)
        catalog_info = QHBoxLayout()
        catalog_info.addWidget(QLabel("Reference catalog"))
        catalog_info.addWidget(InfoButton("Reference catalog", REFERENCE_HELP["catalog"], existing))
        catalog_info.addStretch(1)
        existing_layout.addLayout(catalog_info)
        existing_layout.addWidget(self.catalog_table)
        self.stack.addWidget(existing)
        layout.addWidget(self.stack)
        self.source.currentIndexChanged.connect(self._source_changed)
        self.path.editingFinished.connect(self._path_changed)
        self.browse.clicked.connect(self._browse)
        self.inspect.clicked.connect(self._inspect)
        self.batch_combo.currentIndexChanged.connect(self._batch_changed)
        self.add_batch.clicked.connect(self._add_batch)
        self.remove_batch.clicked.connect(self._remove_batch)
        self.batch_editor.changed.connect(self._batch_saved)

    def set_reference(self, reference: ReferenceSpec, molecule: Molecule) -> None:
        self._loading = True
        self._reference = reference
        self._molecule = molecule
        index = self.source.findData(reference.source)
        self.source.setCurrentIndex(max(0, index))
        self.path.setText(reference.path)
        self._refresh_batches()
        self.stack.setCurrentIndex(0 if reference.source == "generate" else 1)
        self._update_source_visibility()
        self._loading = False

    def _refresh_batches(self) -> None:
        self.batch_combo.blockSignals(True)
        self.batch_combo.clear()
        for base_id in self._reference.batches:
            self.batch_combo.addItem(base_id)
        self.batch_combo.blockSignals(False)
        if self._reference.batches:
            self.batch_combo.setCurrentIndex(0)
            batch = self._reference.batches[next(iter(self._reference.batches))]
            self.batch_editor.set_batch(batch, self._molecule)

    def _source_changed(self) -> None:
        if self._loading:
            return
        self._reference.source = str(self.source.currentData())
        self.stack.setCurrentIndex(0 if self._reference.source == "generate" else 1)
        self._update_source_visibility()
        self.changed.emit()

    def _update_source_visibility(self) -> None:
        show_path = str(self.source.currentData()) == "fasta"
        self.path_container.setVisible(show_path)
        if self.path_label is not None:
            self.path_label.setVisible(show_path)

    def _path_changed(self) -> None:
        if self._loading:
            return
        path = self.path.text().strip()
        if path == self._reference.path:
            return
        self._reference.path = path
        self.changed.emit()

    def _browse(self) -> None:
        path, _selected = QFileDialog.getOpenFileName(
            self, "Select reference FASTA", self._reference.path or str(Path.home()),
            "FASTA files (*.fasta *.fa *.fas);;All files (*)",
        )
        if path:
            self.path.setText(path)
            self._path_changed()
            self._inspect()

    def _inspect(self) -> None:
        self.catalog_requested.emit(self.path.text().strip())

    def set_catalog(self, payload: dict) -> None:
        contigs = payload.get("contigs", [])
        self.catalog_table.setRowCount(len(contigs))
        for row, contig in enumerate(contigs):
            self.catalog_table.setItem(row, 0, QTableWidgetItem(str(contig.get("name", ""))))
            self.catalog_table.setItem(row, 1, QTableWidgetItem(str(contig.get("length", 0))))

    def _batch_changed(self) -> None:
        if self._loading:
            return
        base_id = self.batch_combo.currentText()
        batch = self._reference.batches.get(base_id)
        if batch is not None:
            self.batch_editor.set_batch(batch, self._molecule)

    def _batch_saved(self) -> None:
        if self._loading:
            return
        # BatchEditor mutates the object already stored in reference.batches.
        self.changed.emit()

    def _add_batch(self) -> None:
        name, accepted = QInputDialog.getText(self, "New reference batch", "Base ID:")
        if accepted and name.strip():
            base_id = name.strip()
            if base_id not in self._reference.batches:
                self._reference.batches[base_id] = SequenceBatch(
                    base_id=base_id,
                    composition=self._molecule.default_composition(),
                )
                self._refresh_batches()
                self.changed.emit()

    def _remove_batch(self) -> None:
        base_id = self.batch_combo.currentText()
        if base_id:
            self._reference.batches.pop(base_id, None)
            self._refresh_batches()
            self.changed.emit()


class GroupEditor(QWidget):
    changed = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._group: AlignmentGroup | None = None
        self._molecule = get_molecule("dna")
        self._loading = False
        layout = QVBoxLayout(self)
        basic = QGroupBox("Alignment group")
        form = QFormLayout(basic)
        self.group_id = QLineEdit()
        self.group_id.setReadOnly(True)
        self.group_id.setToolTip("Use Add in the sidebar to create a new group ID")
        self.count = QSpinBox()
        self.count.setRange(1, 1_000_000)
        add_help_row(form, "Group ID", self.group_id, "Group ID", ALIGNMENT_HELP["group_id"])
        self.count_row = add_help_row(
            form, "Sequences", self.count, "Sequence count", ALIGNMENT_HELP["count"]
        )
        self.count_label = form.labelForField(self.count_row)
        self.use_locus = QCheckBox("Use a specific locus")
        add_help_row(form, "", self.use_locus, "Specific locus", ALIGNMENT_HELP["use_locus"])
        self.region_min = QSpinBox()
        self.region_max = QSpinBox()
        for spin in (self.region_min, self.region_max):
            spin.setRange(1, 100_000_000)
        self.region_row = add_help_fields_row(
            form,
            "Region",
            [
                ("Min", self.region_min, "Region minimum", ALIGNMENT_HELP["region_min"]),
                ("Max", self.region_max, "Region maximum", ALIGNMENT_HELP["region_max"]),
            ],
        )
        self.region_label = form.labelForField(self.region_row)
        self.contig = QComboBox()
        self.contig.setEditable(True)
        self.locus_start = QSpinBox()
        self.locus_end = QSpinBox()
        for spin in (self.locus_start, self.locus_end):
            spin.setRange(1, 1_000_000_000)
        self.contig_row = add_help_row(
            form, "Contig", self.contig, "Contig", ALIGNMENT_HELP["contig"]
        )
        self.contig_label = form.labelForField(self.contig_row)
        self.locus_row = add_help_fields_row(
            form,
            "Locus",
            [
                ("Start", self.locus_start, "Locus start", ALIGNMENT_HELP["locus_start"]),
                ("End", self.locus_end, "Locus end", ALIGNMENT_HELP["locus_end"]),
            ],
        )
        self.locus_label = form.labelForField(self.locus_row)
        self.identity = QDoubleSpinBox()
        self.identity.setDecimals(4)
        self.identity.setRange(0, 1)
        self.identity.setSingleStep(0.01)
        self.gap_rate = QDoubleSpinBox()
        self.gap_rate.setDecimals(4)
        self.gap_rate.setRange(0, 1)
        self.gap_rate.setSingleStep(0.01)
        self.deletion_fraction = QDoubleSpinBox()
        self.deletion_fraction.setDecimals(4)
        self.deletion_fraction.setRange(0, 1)
        self.variable_positions = QDoubleSpinBox()
        self.variable_positions.setDecimals(4)
        self.variable_positions.setRange(0, 1)
        add_help_fields_row(
            form,
            "Targets",
            [
                ("Identity", self.identity, "Identity", ALIGNMENT_HELP["identity"]),
                ("Gap rate", self.gap_rate, "Gap rate", ALIGNMENT_HELP["gap_rate"]),
            ],
        )
        add_help_fields_row(
            form,
            "Variation",
            [
                (
                    "Deletions",
                    self.deletion_fraction,
                    "Deletion fraction",
                    ALIGNMENT_HELP["deletion_fraction"],
                ),
                (
                    "Variable",
                    self.variable_positions,
                    "Variable positions",
                    ALIGNMENT_HELP["variable_positions"],
                ),
            ],
        )
        self.gap_min = QSpinBox()
        self.gap_max = QSpinBox()
        for spin in (self.gap_min, self.gap_max):
            spin.setRange(1, 1_000_000)
        self.gap_mean = QDoubleSpinBox()
        self.gap_mean.setRange(1, 1_000_000)
        add_help_fields_row(
            form,
            "Gaps",
            [
                ("Min", self.gap_min, "Gap minimum", ALIGNMENT_HELP["gap_min"]),
                ("Max", self.gap_max, "Gap maximum", ALIGNMENT_HELP["gap_max"]),
                ("Mean", self.gap_mean, "Gap mean", ALIGNMENT_HELP["gap_mean"]),
            ],
        )
        self.cohort_note = QLabel(
            "Counts are defined per sample in the Samples editor. This value is "
            "the default used when a new sample is created."
        )
        self.cohort_note.setObjectName("Muted")
        self.cohort_note.setWordWrap(True)
        self.cohort_note.setVisible(False)
        form.addRow(self.cohort_note)
        layout.addWidget(basic)
        composition_box = QGroupBox("Group composition")
        composition_layout = QVBoxLayout(composition_box)
        self.composition = CompositionEditor()
        composition_layout.addWidget(self.composition)
        layout.addWidget(composition_box)
        for widget in (
            self.group_id,
            self.count,
            self.use_locus,
            self.region_min,
            self.region_max,
            self.contig,
            self.locus_start,
            self.locus_end,
            self.identity,
            self.gap_rate,
            self.deletion_fraction,
            self.variable_positions,
            self.gap_min,
            self.gap_max,
            self.gap_mean,
        ):
            if isinstance(widget, QLineEdit):
                widget.textChanged.connect(self._save)
            elif isinstance(widget, QCheckBox):
                widget.toggled.connect(self._save)
            elif isinstance(widget, QComboBox):
                widget.currentTextChanged.connect(self._save)
            else:
                widget.valueChanged.connect(self._save)
        self.composition.changed.connect(self._save)
        self.use_locus.toggled.connect(self._locus_toggled)

    def set_group(self, group: AlignmentGroup, molecule: Molecule, contigs: list[str] | None = None) -> None:
        self._loading = True
        self._group = group
        self._molecule = molecule
        self.group_id.setText(group.group_id)
        self.count.setValue(group.count)
        self.use_locus.setChecked(group.use_locus)
        self.region_min.setValue(group.region_min)
        self.region_max.setValue(group.region_max)
        self.contig.clear()
        self.contig.addItems(contigs or [])
        self.contig.setCurrentText(group.locus_contig)
        self.locus_start.setValue(group.locus_start)
        self.locus_end.setValue(group.locus_end)
        self.identity.setValue(group.identity)
        self.gap_rate.setValue(group.gap_rate)
        self.deletion_fraction.setValue(group.indel_deletion_fraction)
        self.variable_positions.setValue(group.variable_positions)
        self.gap_min.setValue(group.gap_min)
        self.gap_max.setValue(group.gap_max)
        self.gap_mean.setValue(group.gap_mean)
        self.composition.set_composition(group.composition, molecule)
        self._locus_toggled()
        self._loading = False

    def _locus_toggled(self) -> None:
        locus = self.use_locus.isChecked()
        self._set_row_visible(self.region_row, self.region_label, not locus)
        self._set_row_visible(self.contig_row, self.contig_label, locus)
        self._set_row_visible(self.locus_row, self.locus_label, locus)
        for widget in (self.region_min, self.region_max):
            widget.setEnabled(not locus)
        for widget in (self.contig, self.locus_start, self.locus_end):
            widget.setEnabled(locus)

    @staticmethod
    def _set_row_visible(widget: QWidget, label: QWidget | None, visible: bool) -> None:
        widget.setVisible(visible)
        if label is not None:
            label.setVisible(visible)

    def set_cohort_mode(self, enabled: bool) -> None:
        self.cohort_note.setVisible(enabled)
        if self.count_label is not None:
            self.count_label.setText("Default count" if enabled else "Sequences")
        self.count.setToolTip(
            "Default count for new samples; existing samples keep their own counts."
            if enabled
            else ALIGNMENT_HELP["count"]
        )

    def _save(self, *_args) -> None:
        if self._loading or self._group is None:
            return
        self._group.group_id = self.group_id.text().strip()
        self._group.count = self.count.value()
        self._group.use_locus = self.use_locus.isChecked()
        self._group.region_min = self.region_min.value()
        self._group.region_max = self.region_max.value()
        self._group.locus_contig = self.contig.currentText().strip()
        self._group.locus_start = self.locus_start.value()
        self._group.locus_end = self.locus_end.value()
        self._group.identity = self.identity.value()
        self._group.gap_rate = self.gap_rate.value()
        self._group.indel_deletion_fraction = self.deletion_fraction.value()
        self._group.variable_positions = self.variable_positions.value()
        self._group.gap_min = self.gap_min.value()
        self._group.gap_max = self.gap_max.value()
        self._group.gap_mean = self.gap_mean.value()
        self._group.composition = self.composition.composition()
        self.changed.emit()


class FastqEditor(QWidget):
    """Editor for the optional FASTQ sequencing layer."""

    changed = pyqtSignal()

    def __init__(self, parent=None, *, show_enable: bool = True) -> None:
        super().__init__(parent)
        self._spec: FastqSpec | None = None
        self._molecule = get_molecule("dna")
        self._loading = False

        layout = QVBoxLayout(self)
        box = QGroupBox("FASTQ output")
        form = QFormLayout(box)
        self.enable = QCheckBox("Enable FASTQ sequencing output")
        if show_enable:
            add_help_row(form, "", self.enable, "FASTQ output", FASTQ_HELP["enabled"])
        else:
            self.enable.setChecked(True)
            self.enable.setVisible(False)

        self.layout_combo = QComboBox()
        self.layout_combo.addItem("Single-end", "single")
        self.layout_combo.addItem("Paired-end", "paired")
        add_help_row(form, "Layout", self.layout_combo, "Read layout", FASTQ_HELP["layout"])

        self.body = QWidget()
        body_layout = QVBoxLayout(self.body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_form = QFormLayout()
        self.split = QCheckBox("Split into fixed-length reads (cycles)")
        add_help_row(body_form, "", self.split, "Split reads", FASTQ_HELP["split"])
        self.cycles = QSpinBox()
        self.cycles.setRange(1, 10_000_000)
        self.cycles.setValue(150)
        self.cycles_row = add_help_row(
            body_form, "Cycles", self.cycles, "Cycles", FASTQ_HELP["cycles"]
        )
        self.adapter = QLineEdit()
        self.adapter.setPlaceholderText("Optional, e.g. AGATCGGAAGAGC")
        self.adapter_row = add_help_row(
            body_form,
            "3′ adapter",
            self.adapter,
            "3′ adapter",
            FASTQ_HELP["adapter"],
        )
        self.adapter_label = body_form.labelForField(self.adapter_row)
        self.adapter_hint = QLabel("")
        self.adapter_hint.setObjectName("Muted")
        self.adapter_hint.setWordWrap(True)
        body_form.addRow("", self.adapter_hint)

        self.paired_container = QWidget()
        paired_form = QFormLayout(self.paired_container)
        paired_form.setContentsMargins(0, 0, 0, 0)
        self.pairs = QSpinBox()
        self.pairs.setRange(1, 1_000_000)
        add_help_row(paired_form, "Pairs per sequence", self.pairs, "Pairs per sequence", FASTQ_HELP["pairs"])
        self.insert_min = QSpinBox()
        self.insert_max = QSpinBox()
        for spin in (self.insert_min, self.insert_max):
            spin.setRange(1, 100_000_000)
        self.insert_mean = QDoubleSpinBox()
        self.insert_mean.setDecimals(1)
        self.insert_mean.setRange(1, 100_000_000)
        add_help_fields_row(
            paired_form,
            "Insert size",
            [
                ("Min", self.insert_min, "Insert minimum", FASTQ_HELP["insert_min"]),
                ("Max", self.insert_max, "Insert maximum", FASTQ_HELP["insert_max"]),
                ("Mean", self.insert_mean, "Insert mean", FASTQ_HELP["insert_mean"]),
            ],
        )
        body_form.addRow(self.paired_container)

        self.quality_mode = QComboBox()
        self.quality_mode.addItem("Constant", "constant")
        self.quality_mode.addItem("Profile", "profile")
        self.quality_mode.addItem("Uniform", "uniform")
        self.quality_mode.addItem("Normal", "normal")
        add_help_row(
            body_form,
            "Quality model",
            self.quality_mode,
            "Quality model",
            FASTQ_HELP["quality_mode"],
        )

        self.quality_stack = QStackedWidget()
        constant_page = QWidget()
        constant_form = QFormLayout(constant_page)
        constant_form.setContentsMargins(0, 0, 0, 0)
        self.quality_value = QSpinBox()
        self.quality_value.setRange(0, 93)
        self.quality_value.setValue(30)
        add_help_row(
            constant_form,
            "Score",
            self.quality_value,
            "Constant quality",
            FASTQ_HELP["quality_value"],
        )
        self.quality_stack.addWidget(constant_page)

        profile_page = QWidget()
        profile_form = QFormLayout(profile_page)
        profile_form.setContentsMargins(0, 0, 0, 0)
        self.quality_scores = QLineEdit()
        self.quality_scores.setPlaceholderText("40, 39, 38, 37, 36, 35")
        add_help_row(
            profile_form,
            "Scores",
            self.quality_scores,
            "Quality profile",
            FASTQ_HELP["quality_scores"],
        )
        self.quality_stack.addWidget(profile_page)

        uniform_page = QWidget()
        uniform_form = QFormLayout(uniform_page)
        uniform_form.setContentsMargins(0, 0, 0, 0)
        self.uniform_min = QSpinBox()
        self.uniform_max = QSpinBox()
        for spin in (self.uniform_min, self.uniform_max):
            spin.setRange(0, 93)
        self.uniform_max.setValue(40)
        add_help_fields_row(
            uniform_form,
            "Range",
            [
                ("Min", self.uniform_min, "Quality minimum", FASTQ_HELP["quality_min"]),
                ("Max", self.uniform_max, "Quality maximum", FASTQ_HELP["quality_max"]),
            ],
        )
        self.quality_stack.addWidget(uniform_page)

        normal_page = QWidget()
        normal_form = QFormLayout(normal_page)
        normal_form.setContentsMargins(0, 0, 0, 0)
        self.normal_mean = QDoubleSpinBox()
        self.normal_mean.setRange(0, 93)
        self.normal_mean.setDecimals(2)
        self.normal_mean.setValue(35.0)
        self.normal_sd = QDoubleSpinBox()
        self.normal_sd.setRange(0, 100)
        self.normal_sd.setDecimals(2)
        self.normal_sd.setValue(3.0)
        add_help_fields_row(
            normal_form,
            "Normal",
            [
                ("Mean", self.normal_mean, "Quality mean", FASTQ_HELP["quality_mean"]),
                ("SD", self.normal_sd, "Quality standard deviation", FASTQ_HELP["quality_sd"]),
            ],
        )
        self.normal_min = QSpinBox()
        self.normal_max = QSpinBox()
        for spin in (self.normal_min, self.normal_max):
            spin.setRange(0, 93)
        self.normal_max.setValue(40)
        add_help_fields_row(
            normal_form,
            "Clipping",
            [
                ("Min", self.normal_min, "Quality minimum", FASTQ_HELP["quality_min"]),
                ("Max", self.normal_max, "Quality maximum", FASTQ_HELP["quality_max"]),
            ],
        )
        self.quality_stack.addWidget(normal_page)
        body_form.addRow("Quality parameters", self.quality_stack)

        self.encoding = QComboBox()
        self.encoding.addItem("phred+33", "phred+33")
        self.encoding.addItem("phred+64", "phred+64")
        add_help_row(body_form, "Encoding", self.encoding, "Quality encoding", FASTQ_HELP["encoding"])

        self.simulate = QCheckBox("Simulate sequencing errors from quality scores")
        add_help_row(
            body_form,
            "",
            self.simulate,
            "Simulated errors",
            FASTQ_HELP["simulate_errors"],
        )
        self.error_note = QLabel(
            "Only FASTQ reads contain simulated errors; FASTA, genome and aligned "
            "outputs remain error-free."
        )
        self.error_note.setObjectName("Muted")
        self.error_note.setWordWrap(True)
        body_form.addRow("", self.error_note)

        self.compressed = QCheckBox("Compress output as .gz")
        add_help_row(
            body_form,
            "",
            self.compressed,
            "Gzip compression",
            FASTQ_HELP["compressed"],
        )

        body_layout.addLayout(body_form)
        form.addRow(self.body)

        self.protein_note = QLabel(
            "FASTQ output is only available for DNA and RNA. Switch the molecule to "
            "enable it."
        )
        self.protein_note.setObjectName("Muted")
        self.protein_note.setWordWrap(True)
        form.addRow(self.protein_note)
        layout.addWidget(box)
        layout.addStretch(1)

        self.enable.toggled.connect(self._visibility_changed)
        self.layout_combo.currentIndexChanged.connect(self._visibility_changed)
        self.split.toggled.connect(self._visibility_changed)
        self.cycles.valueChanged.connect(self._cycles_changed)
        self.adapter.textChanged.connect(self._adapter_changed)
        self.insert_min.valueChanged.connect(self._update_adapter_hint)
        self.quality_mode.currentIndexChanged.connect(self._quality_mode_changed)
        self.encoding.currentIndexChanged.connect(self._encoding_changed)
        for widget in (
            self.pairs,
            self.insert_min,
            self.insert_max,
            self.quality_value,
            self.uniform_min,
            self.uniform_max,
            self.normal_min,
            self.normal_max,
        ):
            widget.valueChanged.connect(self._save)
        for widget in (self.insert_mean, self.normal_mean, self.normal_sd):
            widget.valueChanged.connect(self._save)
        for widget in (self.split, self.compressed):
            widget.toggled.connect(self._save)
        self.simulate.toggled.connect(self._visibility_changed)
        self.quality_scores.textChanged.connect(self._save)
        self._update_visibility()

    def set_spec(self, spec: FastqSpec, molecule: Molecule) -> None:
        self._loading = True
        self._spec = spec
        self._molecule = molecule
        self.enable.setChecked(spec.enabled)
        self.layout_combo.setCurrentIndex(
            max(0, self.layout_combo.findData("paired" if spec.paired_end else "single"))
        )
        self.split.setChecked(spec.cycles is not None)
        self.cycles.setValue(spec.cycles or 150)
        self.adapter.setText(spec.adapter_3prime)
        self.pairs.setValue(max(1, spec.pairs_per_sequence))
        self.insert_min.setValue(max(1, spec.insert_min))
        self.insert_max.setValue(max(1, spec.insert_max))
        self.insert_mean.setValue(max(1.0, spec.insert_mean))
        self.quality_mode.setCurrentIndex(
            max(0, self.quality_mode.findData(spec.quality_mode))
        )
        self.quality_value.setValue(spec.quality_value)
        self.quality_scores.setText(
            ", ".join(str(score) for score in (spec.quality_scores or DEFAULT_PROFILE))
        )
        self.uniform_min.setValue(spec.quality_min)
        self.uniform_max.setValue(spec.quality_max)
        self.normal_min.setValue(spec.quality_min)
        self.normal_max.setValue(spec.quality_max)
        self.normal_mean.setValue(spec.quality_mean)
        self.normal_sd.setValue(spec.quality_sd)
        self.encoding.setCurrentIndex(
            max(0, self.encoding.findData(spec.encoding))
        )
        self.simulate.setChecked(spec.simulate_errors)
        self.compressed.setChecked(spec.compressed)
        self._apply_ranges(spec.encoding_limit)
        self._update_quality_stack()
        self._loading = False
        self._update_visibility()

    def _apply_ranges(self, limit: int) -> None:
        for spin in (
            self.quality_value,
            self.uniform_min,
            self.uniform_max,
            self.normal_min,
            self.normal_max,
        ):
            spin.setMaximum(limit)
        self.normal_mean.setMaximum(float(limit))
        if self.quality_value.value() > limit:
            self.quality_value.setValue(limit)
        if self.uniform_max.value() > limit:
            self.uniform_max.setValue(limit)
        if self.normal_max.value() > limit:
            self.normal_max.setValue(limit)

    def _update_quality_stack(self) -> None:
        mode = self.quality_mode.currentData() or "constant"
        index = {"constant": 0, "profile": 1, "uniform": 2, "normal": 3}.get(mode, 0)
        self.quality_stack.setCurrentIndex(index)

    def _quality_mode_changed(self, *_args) -> None:
        self._update_quality_stack()
        self._save()

    def _encoding_changed(self, *_args) -> None:
        encoding = self.encoding.currentData() or "phred+33"
        self._apply_ranges(quality_max(encoding))
        self._save()

    def _visibility_changed(self, *_args) -> None:
        self._adjust_insert_size()
        self._update_visibility()
        self._save()

    def _cycles_changed(self, *_args) -> None:
        if self._loading:
            return
        self._adjust_insert_size()
        self._update_visibility()
        self._save()

    def _adapter_changed(self, *_args) -> None:
        if self._loading:
            return
        self._adjust_insert_size()
        self._update_visibility()
        self._save()

    def _adjust_insert_size(self) -> None:
        if self._loading:
            return
        paired = (self.layout_combo.currentData() or "single") == "paired"
        if not paired or self.adapter.text().strip():
            return
        cycles = self.cycles.value()
        if self.insert_min.value() >= cycles:
            return
        self._loading = True
        self.insert_min.setValue(cycles)
        if self.insert_max.value() < cycles:
            self.insert_max.setValue(max(cycles * 2, cycles))
        self.insert_mean.setValue(
            (self.insert_min.value() + self.insert_max.value()) / 2
        )
        self._loading = False

    def _update_visibility(self) -> None:
        nucleic = self._molecule.nucleic
        self.protein_note.setVisible(not nucleic)
        self.enable.setEnabled(nucleic)
        self.body.setEnabled(nucleic and self.enable.isChecked())
        paired = (self.layout_combo.currentData() or "single") == "paired"
        cycles_enabled = paired or self.split.isChecked()
        self.paired_container.setVisible(paired)
        self.split.setVisible(not paired)
        self.cycles.setEnabled(cycles_enabled)
        self._set_row_visible(
            self.adapter_row, self.adapter_label, cycles_enabled
        )
        self._update_adapter_hint()
        self.error_note.setVisible(self.simulate.isChecked())

    def _update_adapter_hint(self, *_args) -> None:
        paired = (self.layout_combo.currentData() or "single") == "paired"
        cycles_enabled = paired or self.split.isChecked()
        if not cycles_enabled:
            self.adapter_hint.setVisible(False)
            return
        adapter = self.adapter.text().strip().upper()
        if not adapter:
            text = (
                "Optional. Requires cycles; short inserts or the final split "
                "segment are completed with it."
            )
        else:
            invalid = self._molecule.invalid_symbols(adapter)
            cycles = self.cycles.value()
            if invalid:
                text = (
                    f"Warning: adapter symbols outside the {self._molecule.label} "
                    f"alphabet: {', '.join(invalid)}."
                )
            elif paired and self.insert_min.value() < cycles:
                needed = cycles - self.insert_min.value()
                if len(adapter) < needed:
                    text = (
                        f"Warning: the adapter needs at least {needed} bases to "
                        f"cover the shortest insert; it has {len(adapter)}."
                    )
                else:
                    text = (
                        "Short inserts (< cycles) will be completed with the adapter."
                    )
            elif not paired and len(adapter) < cycles - 1:
                text = (
                    "Warning: the final split read may need up to "
                    f"{cycles - 1} adapter bases; the current adapter has "
                    f"{len(adapter)}."
                )
            elif not paired:
                text = "The final split read may be completed with the adapter."
            else:
                text = "Available for inserts shorter than cycles."
        self.adapter_hint.setText(text)
        self.adapter_hint.setVisible(True)

    @staticmethod
    def _set_row_visible(widget: QWidget, label: QWidget | None, visible: bool) -> None:
        widget.setVisible(visible)
        if label is not None:
            label.setVisible(visible)

    def _save(self, *_args) -> None:
        if self._loading or self._spec is None:
            return
        paired = (self.layout_combo.currentData() or "single") == "paired"
        cycles_enabled = paired or self.split.isChecked()
        adapter = (
            self.adapter.text().strip().upper() if cycles_enabled else ""
        )
        spec = FastqSpec(
            enabled=self.enable.isChecked() and self._molecule.nucleic,
            paired_end=paired,
            cycles=None,
            pairs_per_sequence=self.pairs.value(),
            insert_min=self.insert_min.value(),
            insert_max=self.insert_max.value(),
            insert_mean=self.insert_mean.value(),
            quality_mode=self.quality_mode.currentData() or "constant",
            quality_value=self.quality_value.value(),
            quality_scores=_parse_scores(self.quality_scores.text()),
            quality_min=(
                self.uniform_min.value()
                if (self.quality_mode.currentData() or "constant") == "uniform"
                else self.normal_min.value()
            ),
            quality_max=(
                self.uniform_max.value()
                if (self.quality_mode.currentData() or "constant") == "uniform"
                else self.normal_max.value()
            ),
            quality_mean=self.normal_mean.value(),
            quality_sd=self.normal_sd.value(),
            simulate_errors=self.simulate.isChecked(),
            adapter_3prime=adapter,
            encoding=self.encoding.currentData() or "phred+33",
            compressed=self.compressed.isChecked(),
        )
        if cycles_enabled:
            spec.cycles = self.cycles.value()
        # Copy into the shared object so the rest of the application sees it.
        for field_name in (
            "enabled",
            "paired_end",
            "cycles",
            "pairs_per_sequence",
            "insert_min",
            "insert_max",
            "insert_mean",
            "quality_mode",
            "quality_value",
            "quality_scores",
            "quality_min",
            "quality_max",
            "quality_mean",
            "quality_sd",
            "simulate_errors",
            "adapter_3prime",
            "encoding",
            "compressed",
        ):
            setattr(self._spec, field_name, getattr(spec, field_name))
        self.changed.emit()


def _parse_scores(text: str) -> list[int]:
    values: list[int] = []
    for chunk in text.replace(";", ",").replace(" ", ",").split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        try:
            values.append(int(chunk))
        except ValueError:
            continue
    return values or list(DEFAULT_PROFILE)


class SamplesEditor(QWidget):
    """Editor for cohort samples and their per-group counts."""

    changed = pyqtSignal()
    structure_changed = pyqtSignal()

    FIXED_COLUMNS = [
        "Sample ID",
        "Sample",
        "Condition",
        "Timepoint",
        "Replica",
        "Seed",
    ]

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._state: AppState | None = None
        self._loading = False
        layout = QVBoxLayout(self)
        box = QGroupBox("Cohort samples")
        box_layout = QVBoxLayout(box)
        intro = QLabel(SAMPLE_HELP["intro"])
        intro.setWordWrap(True)
        box_layout.addWidget(intro)
        seed_row = QHBoxLayout()
        seed_row.addWidget(QLabel("Sample seeds"))
        self.seed_mode = QComboBox()
        self.seed_mode.addItem("Shared base seed", SAMPLE_SEED_SHARED)
        self.seed_mode.addItem("Independent per sample", SAMPLE_SEED_INDEPENDENT)
        self.seed_mode.setToolTip(SAMPLE_HELP["seed_mode"])
        self.seed_mode.currentIndexChanged.connect(self._seed_mode_changed)
        seed_row.addWidget(self.seed_mode, 1)
        seed_row.addWidget(InfoButton("Sample seeds", SAMPLE_HELP["seed_mode"], self))
        box_layout.addLayout(seed_row)

        self.table = QTableWidget()
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.setToolTip(SAMPLE_HELP["table"])
        self.table.itemChanged.connect(self._table_changed)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        box_layout.addWidget(self.table, 1)

        buttons = QHBoxLayout()
        self.add_button = QPushButton("Add sample")
        self.duplicate_button = QPushButton("Duplicate")
        self.remove_button = QPushButton("Remove")
        self.import_button = QPushButton("Import CSV…")
        self.export_button = QPushButton("Export CSV…")
        for button, tooltip in (
            (self.add_button, SAMPLE_HELP["add"]),
            (self.duplicate_button, SAMPLE_HELP["duplicate"]),
            (self.remove_button, SAMPLE_HELP["remove"]),
            (self.import_button, SAMPLE_HELP["import"]),
            (self.export_button, SAMPLE_HELP["export"]),
        ):
            button.setToolTip(tooltip)
            buttons.addWidget(button)
        buttons.addStretch(1)
        box_layout.addLayout(buttons)
        self.add_button.clicked.connect(self._add_sample)
        self.duplicate_button.clicked.connect(self._duplicate_sample)
        self.remove_button.clicked.connect(self._remove_sample)
        self.import_button.clicked.connect(self._import_csv)
        self.export_button.clicked.connect(self._export_csv)

        self.note = QLabel(
            "A count of 0 omits the group for that sample. The reference genome "
            "is generated once and shared by every sample."
        )
        self.note.setObjectName("Muted")
        self.note.setWordWrap(True)
        box_layout.addWidget(self.note)
        layout.addWidget(box, 2)

        metadata_box = QGroupBox("Sample metadata")
        metadata_layout = QVBoxLayout(metadata_box)
        self.metadata_table = QTableWidget(0, 2)
        self.metadata_table.setHorizontalHeaderLabels(["Key", "Value"])
        self.metadata_table.verticalHeader().setVisible(False)
        self.metadata_table.horizontalHeader().setStretchLastSection(True)
        self.metadata_table.setToolTip(SAMPLE_HELP["metadata"])
        self.metadata_table.itemChanged.connect(self._metadata_changed)
        metadata_layout.addWidget(self.metadata_table)
        metadata_buttons = QHBoxLayout()
        self.add_metadata_button = QPushButton("Add metadata")
        self.remove_metadata_button = QPushButton("Remove")
        metadata_buttons.addWidget(self.add_metadata_button)
        metadata_buttons.addWidget(self.remove_metadata_button)
        metadata_buttons.addStretch(1)
        metadata_layout.addLayout(metadata_buttons)
        self.add_metadata_button.clicked.connect(self._add_metadata)
        self.remove_metadata_button.clicked.connect(self._remove_metadata)
        layout.addWidget(metadata_box, 1)

    def set_state(self, state: AppState) -> None:
        self._state = state
        self._loading = True
        self.seed_mode.setCurrentIndex(
            max(0, self.seed_mode.findData(state.sample_seed_mode))
        )
        self._rebuild_table()
        self._loading = False
        self._selection_changed()

    def current_sample_id(self) -> str:
        if self._state is None:
            return ""
        row = self.table.currentRow()
        if 0 <= row < len(self._state.samples):
            return self._state.samples[row].sample_id
        return ""

    def select_sample(self, sample_id: str) -> None:
        if self._state is None:
            return
        for row, sample in enumerate(self._state.samples):
            if sample.sample_id == sample_id:
                self.table.selectRow(row)
                return

    def _group_columns(self) -> list[str]:
        if self._state is None:
            return []
        return [group.group_id for group in self._state.groups]

    def _rebuild_table(self) -> None:
        if self._state is None:
            return
        columns = [*self.FIXED_COLUMNS, *self._group_columns()]
        self.table.blockSignals(True)
        self.table.clear()
        self.table.setColumnCount(len(columns))
        self.table.setHorizontalHeaderLabels(columns)
        self.table.setRowCount(len(self._state.samples))
        for row, sample in enumerate(self._state.samples):
            values = [
                sample.sample_id,
                sample.metadata.get("sample", ""),
                sample.metadata.get("condition", ""),
                sample.metadata.get("timepoint", ""),
                sample.metadata.get("replica", ""),
                sample.seed if sample.seed is not None else "",
            ]
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(str(value)))
            for offset, group in enumerate(self._state.groups, start=len(self.FIXED_COLUMNS)):
                item = QTableWidgetItem(str(sample.count_for(group.group_id)))
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                )
                item.setToolTip(SAMPLE_HELP["counts"])
                self.table.setItem(row, offset, item)
        set_header_tooltips(
            self.table,
            {
                len(self.FIXED_COLUMNS) + index: SAMPLE_HELP["counts"]
                for index in range(len(self._group_columns()))
            },
        )
        for column in range(len(self.FIXED_COLUMNS)):
            self.table.setColumnWidth(column, 110 if column else 130)
        self.table.blockSignals(False)

    def _selected_sample(self) -> SampleSpec | None:
        if self._state is None:
            return None
        row = self.table.currentRow()
        if 0 <= row < len(self._state.samples):
            return self._state.samples[row]
        return None

    def _table_changed(self, item: QTableWidgetItem) -> None:
        if self._loading or self._state is None:
            return
        row = item.row()
        if not 0 <= row < len(self._state.samples):
            return
        sample = self._state.samples[row]
        column = item.column()
        changed = False
        if column == 0:
            sample_id = item.text().strip()
            if sample_id != sample.sample_id:
                sample.sample_id = sample_id
                changed = True
        elif column in (1, 2, 3, 4):
            key = ("sample", "condition", "timepoint", "replica")[column - 1]
            value = item.text().strip()
            if sample.metadata.get(key, "") != value:
                sample.metadata[key] = value
                changed = True
        elif column == 5:
            text = item.text().strip()
            if text:
                try:
                    seed = int(text)
                except ValueError:
                    self._revert_item(
                        item, sample.seed if sample.seed is not None else ""
                    )
                    return
                if sample.seed != seed:
                    sample.seed = seed
                    changed = True
            elif sample.seed is not None:
                sample.seed = None
                changed = True
        else:
            groups = self._state.groups
            index = column - len(self.FIXED_COLUMNS)
            if not 0 <= index < len(groups):
                return
            group = groups[index]
            text = item.text().strip()
            try:
                count = int(text)
            except ValueError:
                self._revert_item(item, sample.count_for(group.group_id))
                return
            if count < 0:
                self._revert_item(item, sample.count_for(group.group_id))
                return
            if sample.group_counts.get(group.group_id) != count:
                sample.group_counts[group.group_id] = count
                changed = True
        if changed:
            self.changed.emit()

    def _revert_item(self, item: QTableWidgetItem, value: object) -> None:
        self._loading = True
        item.setText(str(value))
        self._loading = False

    def _selection_changed(self) -> None:
        sample = self._selected_sample()
        enabled = sample is not None
        self.metadata_table.setEnabled(enabled)
        self.add_metadata_button.setEnabled(enabled)
        self.remove_metadata_button.setEnabled(enabled)
        self._load_metadata(sample)

    def _load_metadata(self, sample: SampleSpec | None) -> None:
        self._loading = True
        self.metadata_table.setRowCount(0)
        if sample is not None:
            extras = [
                (key, value)
                for key, value in sample.metadata.items()
                if key not in SAMPLE_METADATA_KEYS
            ]
            self.metadata_table.setRowCount(len(extras))
            for row, (key, value) in enumerate(extras):
                self.metadata_table.setItem(row, 0, QTableWidgetItem(key))
                self.metadata_table.setItem(row, 1, QTableWidgetItem(value))
        self._loading = False

    def _metadata_changed(self, item: QTableWidgetItem) -> None:
        if self._loading:
            return
        sample = self._selected_sample()
        if sample is None:
            return
        row = item.row()
        key_item = self.metadata_table.item(row, 0)
        value_item = self.metadata_table.item(row, 1)
        if key_item is None:
            return
        key = key_item.text().strip()
        if not key or key in SAMPLE_METADATA_KEYS:
            return
        value = value_item.text() if value_item is not None else ""
        if sample.metadata.get(key, "") == value:
            return
        sample.metadata[key] = value
        self.changed.emit()

    def _add_metadata(self) -> None:
        sample = self._selected_sample()
        if sample is None:
            return
        key, accepted = QInputDialog.getText(self, "Metadata", "Key:")
        key = key.strip()
        if not accepted or not key or key in SAMPLE_METADATA_KEYS:
            return
        if key in sample.metadata:
            return
        sample.metadata[key] = ""
        self._load_metadata(sample)
        self.changed.emit()

    def _remove_metadata(self) -> None:
        sample = self._selected_sample()
        row = self.metadata_table.currentRow()
        if sample is None or row < 0:
            return
        key_item = self.metadata_table.item(row, 0)
        if key_item is None:
            return
        sample.metadata.pop(key_item.text().strip(), None)
        self._load_metadata(sample)
        self.changed.emit()

    def _seed_mode_changed(self, *_args) -> None:
        if self._loading or self._state is None:
            return
        self._state.sample_seed_mode = str(self.seed_mode.currentData())
        self.changed.emit()

    def _unique_id(self, base: str) -> str:
        if self._state is None:
            return base
        existing = {sample.sample_id for sample in self._state.samples}
        if base not in existing:
            return base
        index = 2
        while f"{base}_{index}" in existing:
            index += 1
        return f"{base}_{index}"

    def _add_sample(self) -> None:
        if self._state is None:
            return
        sample = self._state.new_sample(
            self._unique_id("sample"), default_counts=True
        )
        self._state.add_sample(sample)
        self._rebuild_table()
        self.select_sample(sample.sample_id)
        self.structure_changed.emit()
        self.changed.emit()

    def _duplicate_sample(self) -> None:
        if self._state is None:
            return
        source = self._selected_sample()
        if source is None:
            return
        copy = source.copy()
        copy.sample_id = self._unique_id(f"{source.sample_id}_copy")
        self._state.add_sample(copy)
        self._rebuild_table()
        self.select_sample(copy.sample_id)
        self.structure_changed.emit()
        self.changed.emit()

    def _remove_sample(self) -> None:
        if self._state is None:
            return
        sample = self._selected_sample()
        if sample is None:
            return
        reply = QMessageBox.question(
            self,
            "Remove sample",
            f"Remove sample '{sample.sample_id}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        self._state.remove_sample(sample.sample_id)
        self._rebuild_table()
        self.structure_changed.emit()
        self.changed.emit()

    def _import_csv(self) -> None:
        if self._state is None:
            return
        path, _selected = QFileDialog.getOpenFileName(
            self,
            "Import sample sheet",
            str(Path.home()),
            "CSV files (*.csv *.tsv);;All files (*)",
        )
        if not path:
            return
        samples, errors = read_samples_csv(
            path, [group.group_id for group in self._state.groups]
        )
        if errors:
            QMessageBox.warning(
                self, "Sample sheet", "\n".join(errors[:10])
            )
            return
        ids = [sample.sample_id for sample in samples]
        if len(ids) != len(set(ids)):
            QMessageBox.warning(
                self,
                "Sample sheet",
                "The sample sheet contains duplicate sample IDs.",
            )
            return
        if self._state.samples:
            reply = QMessageBox.question(
                self,
                "Replace samples",
                "Replace the current samples with the imported sheet?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        self._state.samples = samples
        self._rebuild_table()
        self.structure_changed.emit()
        self.changed.emit()

    def _export_csv(self) -> None:
        if self._state is None:
            return
        path, _selected = QFileDialog.getSaveFileName(
            self,
            "Export sample sheet",
            "samples.csv",
            "CSV files (*.csv)",
        )
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"
        write_samples_csv(self._state, path)


class AnnotationsEditor(QWidget):
    """Editor for reference-level GFF3/GTF annotation output."""

    changed = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._state: AppState | None = None
        self._loading = False
        layout = QVBoxLayout(self)
        box = QGroupBox("Reference annotations")
        box_layout = QVBoxLayout(box)
        intro = QLabel(ANNOTATION_HELP["intro"])
        intro.setWordWrap(True)
        box_layout.addWidget(intro)
        self.gff3 = QCheckBox("Write GFF3")
        self.gtf = QCheckBox("Write GTF")
        format_form = QFormLayout()
        add_help_row(format_form, "GFF3", self.gff3, "GFF3", ANNOTATION_HELP["gff3"])
        add_help_row(format_form, "GTF", self.gtf, "GTF", ANNOTATION_HELP["gtf"])
        self.gff3.toggled.connect(self._changed)
        self.gtf.toggled.connect(self._changed)
        box_layout.addLayout(format_form)
        self.warning = QLabel("")
        self.warning.setWordWrap(True)
        self.warning.setObjectName("Muted")
        box_layout.addWidget(self.warning)
        self.summary = QLabel("")
        self.summary.setObjectName("Muted")
        self.summary.setWordWrap(True)
        box_layout.addWidget(self.summary)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Group", "Contig / region", "Region length", "Features", "Coverage"]
        )
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        box_layout.addWidget(self.table, 1)
        layout.addWidget(box, 1)

    def set_state(self, state: AppState) -> None:
        self._state = state
        self._loading = True
        self.gff3.setChecked(state.annotations.gff3)
        self.gtf.setChecked(state.annotations.gtf)
        self._rebuild()
        self._loading = False

    def _changed(self, *_args) -> None:
        if self._loading or self._state is None:
            return
        self._state.annotations.gff3 = self.gff3.isChecked()
        self._state.annotations.gtf = self.gtf.isChecked()
        self._rebuild()
        self.changed.emit()

    def _rebuild(self) -> None:
        if self._state is None:
            return
        groups = self._state.groups
        self.table.setRowCount(len(groups))
        for row, group in enumerate(groups):
            if group.use_locus:
                contig = group.locus_contig or "—"
                region = f"{contig}:{group.locus_start}-{group.locus_end}"
                length = max(0, group.locus_end - group.locus_start + 1)
            else:
                region = f"random {group.region_min}-{group.region_max}"
                length = group.region_max - group.region_min + 1
            coverage = (
                "shared by all samples"
                if not (
                    self._state.sample_seed_mode == SAMPLE_SEED_INDEPENDENT
                    and not group.use_locus
                )
                else "base-seed loci; may differ per sample"
            )
            values = [group.group_id, region, str(length), "3", coverage]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column in (2, 3):
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                self.table.setItem(row, column, item)
        formats = self._state.annotations.summary
        self.summary.setText(
            f"{len(groups)} group(s) → {len(groups) * 3} feature(s). "
            f"Output: {formats}."
        )
        if (
            self._state.annotations.enabled
            and self._state.sample_seed_mode == SAMPLE_SEED_INDEPENDENT
            and any(not group.use_locus for group in groups)
        ):
            self.warning.setText(
                "Warning: reference annotations use the base seed. Independent "
                "sample seeds with random-region groups can resolve different loci "
                "per sample. Use fixed loci or shared sample seeds for a single "
                "reference annotation."
            )
            self.warning.setVisible(True)
        else:
            self.warning.setVisible(False)
