"""Application dialogs."""

from __future__ import annotations

from pathlib import Path

from PyQt6 import uic
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from ..domain.models import MODE_ALIGNMENT, AppState
from ..domain.results import RunResult
from ..paths import resource_path
from ..services.exporter import ExportOptions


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
        form.addRow("Folder", folder_row)
        self.prefix = QLineEdit(state.name.replace(" ", "_") or "experiment")
        form.addRow("File prefix", self.prefix)
        layout.addLayout(form)

        self.sequences = QCheckBox("Sequence FASTA")
        self.report = QCheckBox("Report")
        self.config = QCheckBox("Configuration JSON")
        self.aligned = QCheckBox("Aligned FASTA per group")
        self.stats = QCheckBox("Statistics CSV")
        self.reference = QCheckBox("Reference genome/proteome FASTA")
        self.sequences.setChecked(True)
        self.report.setChecked(True)
        self.config.setChecked(True)
        self.aligned.setChecked(True)
        self.stats.setChecked(False)
        self.reference.setChecked(True)
        layout.addWidget(self.sequences)
        if state.mode == MODE_ALIGNMENT:
            layout.addWidget(self.report)
            layout.addWidget(self.reference)
            layout.addWidget(self.aligned)
        else:
            layout.addWidget(self.report)
        layout.addWidget(self.config)
        layout.addWidget(self.stats)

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
        )
