"""Application dialogs."""

from __future__ import annotations

from pathlib import Path

from PyQt6 import uic
from PyQt6.QtGui import QIntValidator
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from ..domain.fastq import FastqSpec
from ..domain.models import MODE_ALIGNMENT, AppState
from ..domain.molecules import get_molecule
from ..domain.results import CohortRunResult, RunResult
from ..domain.validation import format_issues, has_errors, validate_fastq_spec
from ..paths import resource_path
from ..services.exporter import CohortExportOptions, ExportOptions
from .editors import FastqEditor
from .help import CONVERT_HELP, EXPORT_HELP
from .widgets import add_help_row, with_info


class AboutDialog(QDialog):
    def __init__(
        self,
        app_version: str,
        fastamodeller_version: str,
        parent=None,
    ) -> None:
        super().__init__(parent)
        uic.loadUi(str(resource_path("about.ui")), self)
        self.label_fastamodeller_2.setText(
            "[SeqModeller](https://github.com/Dannyzimmer/SeqModeller.git) "
            f"*v{app_version}*"
        )
        self.label_fastamodeller.setText(
            "based on [fastaModeller](https://github.com/Dannyzimmer/fastaModeller.git) "
            f"*v{fastamodeller_version}*"
        )


class ExportDialog(QDialog):
    def __init__(
        self,
        result: RunResult,
        state: AppState,
        default_directory: str,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._result = result
        self._state = state
        self.setWindowTitle("Export experiment")
        self.resize(560, 420)
        layout = QVBoxLayout(self)
        intro = QLabel(
            "Export the generated dataset and its reproducibility metadata. "
            "Generation itself is already complete in the app cache."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        folder_row = QHBoxLayout()
        self.destination = QLineEdit(default_directory)
        browse = QPushButton("Choose…")
        browse.clicked.connect(self._choose_folder)
        folder_row.addWidget(self.destination, 1)
        folder_row.addWidget(browse)
        form.addRow("Folder", with_info(folder_row, "Export folder", EXPORT_HELP["folder"]))
        self.prefix = QLineEdit(state.name.replace(" ", "_") or "experiment")
        add_help_row(form, "File prefix", self.prefix, "File prefix", EXPORT_HELP["prefix"])
        self.destination.setToolTip(EXPORT_HELP["folder"])
        browse.setToolTip("Choose the export folder.")
        layout.addLayout(form)

        self.sequences = QCheckBox("Sequence FASTA")
        self.report = QCheckBox("Report")
        self.config = QCheckBox("Configuration JSON")
        self.aligned = QCheckBox("Aligned FASTA per group")
        self.stats = QCheckBox("Statistics CSV")
        self.reference = QCheckBox("Reference genome/proteome FASTA")
        self.fastq = QCheckBox("FASTQ reads (R1/R2)")
        self.gff3 = QCheckBox("GFF3 annotation")
        self.gtf = QCheckBox("GTF annotation")
        self.sequences.setChecked(True)
        self.report.setChecked(True)
        self.config.setChecked(True)
        self.aligned.setChecked(True)
        self.stats.setChecked(False)
        self.reference.setChecked(True)
        self.fastq.setChecked(True)
        self.gff3.setChecked(True)
        self.gtf.setChecked(True)
        layout.addWidget(with_info(self.sequences, "Sequence FASTA", EXPORT_HELP["sequences"]))
        if state.mode == MODE_ALIGNMENT:
            layout.addWidget(with_info(self.report, "Alignment report", EXPORT_HELP["report"]))
            layout.addWidget(with_info(self.reference, "Reference FASTA", EXPORT_HELP["reference"]))
            layout.addWidget(with_info(self.aligned, "Aligned FASTA", EXPORT_HELP["aligned"]))
            if result.gff_path is not None:
                layout.addWidget(with_info(self.gff3, "GFF3 annotation", EXPORT_HELP["gff3"]))
            if result.gtf_path is not None:
                layout.addWidget(with_info(self.gtf, "GTF annotation", EXPORT_HELP["gtf"]))
        else:
            layout.addWidget(with_info(self.report, "Generation report", EXPORT_HELP["report"]))
        layout.addWidget(with_info(self.config, "Configuration JSON", EXPORT_HELP["config"]))
        layout.addWidget(with_info(self.stats, "Statistics CSV", EXPORT_HELP["stats"]))
        if result.has_fastq:
            layout.addWidget(with_info(self.fastq, "FASTQ reads", EXPORT_HELP["fastq"]))

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.Save
        )
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Export")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _choose_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(
            self, "Choose export folder", self.destination.text()
        )
        if path:
            self.destination.setText(path)

    def options(self) -> ExportOptions:
        return ExportOptions(
            destination=Path(self.destination.text()).expanduser(),
            prefix=self.prefix.text().strip() or "experiment",
            write_sequences=self.sequences.isChecked(),
            write_report=self.report.isChecked(),
            write_config=self.config.isChecked(),
            write_aligned=self.aligned.isChecked(),
            write_reference=self.reference.isChecked(),
            write_stats=self.stats.isChecked(),
            write_fastq=self.fastq.isChecked(),
            write_gff3=self.gff3.isChecked(),
            write_gtf=self.gtf.isChecked(),
        )


class ConvertFastqDialog(QDialog):
    """Standalone FASTA -> FASTQ conversion dialog."""

    def __init__(self, default_directory: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Convert FASTA to FASTQ")
        self.resize(620, 640)
        self._spec = FastqSpec(enabled=True, paired_end=False, cycles=None)
        layout = QVBoxLayout(self)
        intro = QLabel(
            "Convert an existing FASTA file to single-end or paired-end FASTQ "
            "reads. The source FASTA is not modified."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        self.input = QLineEdit()
        input_browse = QPushButton("Browse…")
        input_browse.clicked.connect(self._choose_input)
        input_row = QHBoxLayout()
        input_row.addWidget(self.input, 1)
        input_row.addWidget(input_browse)
        add_help_row(form, "Input FASTA", input_row, "Input FASTA", CONVERT_HELP["input"])

        self.molecule = QComboBox()
        self.molecule.addItem("DNA", "dna")
        self.molecule.addItem("RNA", "rna")
        self.molecule.currentIndexChanged.connect(self._molecule_changed)
        add_help_row(form, "Molecule", self.molecule, "Molecule", CONVERT_HELP["molecule"])

        self.output = QLineEdit(str(Path(default_directory) / "reads_R1.fastq"))
        output_browse = QPushButton("Save…")
        output_browse.clicked.connect(lambda: self._choose_output(self.output))
        output_row = QHBoxLayout()
        output_row.addWidget(self.output, 1)
        output_row.addWidget(output_browse)
        add_help_row(form, "FASTQ output", output_row, "FASTQ output", CONVERT_HELP["output"])

        self.output_r2 = QLineEdit(str(Path(default_directory) / "reads_R2.fastq"))
        output_r2_browse = QPushButton("Save…")
        output_r2_browse.clicked.connect(lambda: self._choose_output(self.output_r2))
        self.output_r2_row = QHBoxLayout()
        self.output_r2_row.addWidget(self.output_r2, 1)
        self.output_r2_row.addWidget(output_r2_browse)
        self.output_r2_label = form.rowCount()
        add_help_row(
            form,
            "R2 output",
            self.output_r2_row,
            "R2 output",
            CONVERT_HELP["output_r2"],
        )
        self.output_r2_container = form.itemAt(
            self.output_r2_label, QFormLayout.ItemRole.FieldRole
        ).widget()

        self.seed = QLineEdit()
        self.seed.setValidator(QIntValidator(0, 2_147_483_647, self))
        self.seed.setPlaceholderText("Random")
        add_help_row(form, "Seed", self.seed, "Seed", CONVERT_HELP["seed"])
        layout.addLayout(form)

        self.editor = FastqEditor(show_enable=False)
        self.editor.set_spec(self._spec, get_molecule("dna"))
        self.editor.changed.connect(self._spec_changed)
        self.editor.layout_combo.currentIndexChanged.connect(self._update_r2_visibility)
        layout.addWidget(self.editor)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.Save
        )
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Convert")
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._update_r2_visibility()

    def _choose_input(self) -> None:
        path, _selected = QFileDialog.getOpenFileName(
            self,
            "Select FASTA",
            self.input.text() or str(Path.home()),
            "FASTA files (*.fasta *.fa *.fas *.fna);;All files (*)",
        )
        if path:
            self.input.setText(path)
            stem = Path(path).stem
            directory = Path(path).parent
            if self.output.text().endswith("reads_R1.fastq"):
                self.output.setText(str(directory / f"{stem}_R1.fastq"))
            if self.output_r2.text().endswith("reads_R2.fastq"):
                self.output_r2.setText(str(directory / f"{stem}_R2.fastq"))

    def _choose_output(self, field: QLineEdit) -> None:
        path, _selected = QFileDialog.getSaveFileName(
            self,
            "FASTQ output",
            field.text() or str(Path.home() / "reads.fastq"),
            "FASTQ files (*.fastq *.fq *.fastq.gz *.fq.gz);;All files (*)",
        )
        if path:
            field.setText(path)

    def _molecule_changed(self, *_args) -> None:
        self.editor.set_spec(self._spec, get_molecule(self.molecule.currentData()))

    def _spec_changed(self) -> None:
        self._update_r2_visibility()

    def _update_r2_visibility(self) -> None:
        paired = bool(self._spec.paired_end)
        self.output_r2_container.setVisible(paired)

    def _accept(self) -> None:
        molecule = self.molecule.currentData() or "dna"
        issues = validate_fastq_spec(self._spec, molecule)
        if has_errors(issues):
            QMessageBox.warning(self, "Invalid FASTQ settings", format_issues(issues))
            return
        input_path = Path(self.input.text().strip()).expanduser()
        output_path = Path(self.output.text().strip()).expanduser()
        if not input_path.is_file():
            QMessageBox.warning(self, "Invalid input", "Select an existing FASTA file.")
            return
        if not self.output.text().strip():
            QMessageBox.warning(self, "Invalid output", "Select an output FASTQ file.")
            return
        r2_path = None
        if self._spec.paired_end:
            if not self.output_r2.text().strip():
                QMessageBox.warning(
                    self, "Invalid output", "Paired-end conversion requires an R2 file."
                )
                return
            r2_path = Path(self.output_r2.text().strip()).expanduser()
            if r2_path == output_path:
                QMessageBox.warning(
                    self, "Invalid output", "R1 and R2 outputs must be different files."
                )
                return
        if output_path == input_path or r2_path == input_path:
            QMessageBox.warning(
                self, "Invalid output", "FASTQ output cannot overwrite the input FASTA."
            )
            return
        self.accept()

    def spec(self) -> FastqSpec:
        return self._spec

    def molecule_key(self) -> str:
        return str(self.molecule.currentData() or "dna")

    def input_path(self) -> Path:
        return Path(self.input.text().strip()).expanduser()

    def output_path(self) -> Path:
        return Path(self.output.text().strip()).expanduser()

    def r2_path(self) -> Path | None:
        if not self._spec.paired_end:
            return None
        return Path(self.output_r2.text().strip()).expanduser()

    def seed_value(self) -> int | None:
        text = self.seed.text().strip()
        return int(text) if text.isdigit() else None


class CohortExportDialog(QDialog):
    """Export a multi-sample cohort with its reproducibility manifests."""

    def __init__(
        self,
        cohort: CohortRunResult,
        state: AppState,
        default_directory: str,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._cohort = cohort
        self._state = state
        self.setWindowTitle("Export cohort")
        self.resize(600, 560)
        layout = QVBoxLayout(self)
        intro = QLabel(
            "Export one folder per sample plus the shared reference, the sample "
            "sheet and the reproducibility manifest."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        folder_row = QHBoxLayout()
        self.destination = QLineEdit(default_directory)
        browse = QPushButton("Choose…")
        browse.clicked.connect(self._choose_folder)
        folder_row.addWidget(self.destination, 1)
        folder_row.addWidget(browse)
        form.addRow("Folder", with_info(folder_row, "Export folder", EXPORT_HELP["folder"]))
        self.prefix = QLineEdit(
            f"{state.name.replace(' ', '_') or 'cohort'}_cohort"
        )
        add_help_row(form, "Folder name", self.prefix, "Cohort folder", EXPORT_HELP["prefix"])
        self.destination.setToolTip(EXPORT_HELP["folder"])
        layout.addLayout(form)

        self.sequences = QCheckBox("Sequence FASTA")
        self.report = QCheckBox("Alignment report")
        self.config = QCheckBox("Configuration JSON")
        self.aligned = QCheckBox("Aligned FASTA per group")
        self.reference = QCheckBox("Reference FASTA")
        self.fastq = QCheckBox("FASTQ reads (R1/R2)")
        self.gff3 = QCheckBox("Reference GFF3")
        self.gtf = QCheckBox("Reference GTF")
        self.stats = QCheckBox("Statistics CSV")
        self.samples_csv = QCheckBox("Sample sheet CSV")
        self.manifest = QCheckBox("Manifest JSON")
        self.checksums = QCheckBox("SHA-256 checksums in manifest")
        for widget in (
            self.sequences,
            self.report,
            self.config,
            self.aligned,
            self.reference,
            self.fastq,
            self.gff3,
            self.gtf,
            self.samples_csv,
            self.manifest,
        ):
            widget.setChecked(True)
        self.stats.setChecked(False)
        self.checksums.setChecked(False)
        layout.addWidget(with_info(self.sequences, "Sequence FASTA", EXPORT_HELP["sequences"]))
        layout.addWidget(with_info(self.report, "Alignment report", EXPORT_HELP["report"]))
        layout.addWidget(with_info(self.reference, "Reference FASTA", EXPORT_HELP["reference"]))
        layout.addWidget(with_info(self.aligned, "Aligned FASTA", EXPORT_HELP["aligned"]))
        layout.addWidget(with_info(self.fastq, "FASTQ reads", EXPORT_HELP["fastq"]))
        if cohort.gff_path is not None:
            layout.addWidget(with_info(self.gff3, "Reference GFF3", EXPORT_HELP["gff3"]))
        if cohort.gtf_path is not None:
            layout.addWidget(with_info(self.gtf, "Reference GTF", EXPORT_HELP["gtf"]))
        layout.addWidget(with_info(self.config, "Configuration JSON", EXPORT_HELP["config"]))
        layout.addWidget(with_info(self.stats, "Statistics CSV", EXPORT_HELP["stats"]))
        layout.addWidget(with_info(self.samples_csv, "Sample sheet", EXPORT_HELP["samples_csv"]))
        layout.addWidget(with_info(self.manifest, "Manifest", EXPORT_HELP["manifest"]))
        layout.addWidget(
            with_info(self.checksums, "Checksums", EXPORT_HELP["checksums"])
        )

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.Save
        )
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Export cohort")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _choose_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(
            self, "Choose export folder", self.destination.text()
        )
        if path:
            self.destination.setText(path)

    def options(self) -> CohortExportOptions:
        return CohortExportOptions(
            destination=Path(self.destination.text()).expanduser(),
            prefix=self.prefix.text().strip() or "cohort",
            write_sequences=self.sequences.isChecked(),
            write_report=self.report.isChecked(),
            write_config=self.config.isChecked(),
            write_aligned=self.aligned.isChecked(),
            write_reference=self.reference.isChecked(),
            write_stats=self.stats.isChecked(),
            write_fastq=self.fastq.isChecked(),
            write_gff3=self.gff3.isChecked(),
            write_gtf=self.gtf.isChecked(),
            write_samples_csv=self.samples_csv.isChecked(),
            write_manifest=self.manifest.isChecked(),
            write_checksums=self.checksums.isChecked(),
        )
