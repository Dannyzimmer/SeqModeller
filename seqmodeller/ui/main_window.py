"""Main application window for the experiment-oriented SeqModeller UI."""

from __future__ import annotations

import copy
import random
import threading
from pathlib import Path

from PyQt6.QtCore import QObject, Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QAction, QDesktopServices, QIcon, QIntValidator, QKeySequence
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from ..domain.models import (
    MODE_ALIGNMENT,
    MODE_RANDOM,
    AppState,
)
from ..domain.molecules import MOLECULES, get_molecule
from ..domain.results import CohortRunResult
from ..domain.serialization import (
    config_to_state,
    state_from_document,
    state_to_document,
    state_to_saved_config,
)
from ..domain.validation import (
    format_issues,
    has_errors,
    validate_experiment,
)
from ..errors import ConfigFormatError, GenerationCancelled, OutputError, SeqModellerError
from ..paths import app_data_dir, app_version, resource_path
from ..services.exporter import ExportService, safe_prefix
from ..services.files import atomic_write_json, read_json
from ..services.run_service import RunService
from ..services.session import RecentFile, SessionStore
from .charts import InsightStrip
from .dialogs import (
    AboutDialog,
    CohortExportDialog,
    ConvertFastqDialog,
    ExportDialog,
)
from .editors import (
    AnnotationsEditor,
    BatchEditor,
    FastqEditor,
    GroupEditor,
    ReferenceEditor,
    SamplesEditor,
)
from .help import GLOBAL_HELP
from .results import ResultsPanel
from .widgets import (
    GenerationProgressOverlay,
    InfoButton,
    StatusChip,
    add_help_fields_row,
    add_help_row,
    block_signals,
    style_primary_button,
    with_info,
)


class RunWorker(QObject):
    finished = pyqtSignal(object)
    failed = pyqtSignal(str)
    cancelled = pyqtSignal()
    progress = pyqtSignal(int, int, str)

    def __init__(
        self,
        service: RunService,
        state: AppState,
        sampled: bool,
        preview_seed: int | None,
        cancel_event: threading.Event,
        *,
        cohort: bool = False,
        sample_ids: list[str] | None = None,
    ) -> None:
        super().__init__()
        self._service = service
        self._state = state
        self._sampled = sampled
        self._preview_seed = preview_seed
        self._cancel_event = cancel_event
        self._cohort = cohort
        self._sample_ids = sample_ids

    def run(self) -> None:
        def report_progress(done: int, total: int, phase: str) -> None:
            self.progress.emit(done, total, phase)

        try:
            if self._cohort:
                result = self._service.run_cohort(
                    self._state,
                    sampled=self._sampled,
                    preview_seed=self._preview_seed,
                    sample_ids=self._sample_ids,
                    cancel_event=self._cancel_event,
                    progress_callback=report_progress,
                )
            else:
                result = self._service.run(
                    self._state,
                    sampled=self._sampled,
                    preview_seed=self._preview_seed,
                    cancel_event=self._cancel_event,
                    progress_callback=report_progress,
                )
        except GenerationCancelled:
            self.cancelled.emit()
        except SeqModellerError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # defensive process boundary
            self.failed.emit(str(exc))
        else:
            if self._cancel_event.is_set():
                self.cancelled.emit()
            else:
                self.finished.emit(result)


class ConvertWorker(QObject):
    finished = pyqtSignal(str)
    failed = pyqtSignal(str)
    cancelled = pyqtSignal()

    def __init__(
        self,
        cli,
        input_path: Path,
        output_path: Path,
        settings: dict,
        molecule: str,
        r2_path: Path | None,
        seed: int | None,
        cancel_event: threading.Event,
    ) -> None:
        super().__init__()
        self._cli = cli
        self._input_path = input_path
        self._output_path = output_path
        self._settings = settings
        self._molecule = molecule
        self._r2_path = r2_path
        self._seed = seed
        self._cancel_event = cancel_event

    def run(self) -> None:
        try:
            self._cli.convert_fastq(
                self._input_path,
                self._output_path,
                self._settings,
                molecule=self._molecule,
                r2_path=self._r2_path,
                seed=self._seed,
                cancel_event=self._cancel_event,
            )
        except GenerationCancelled:
            self.cancelled.emit()
        except SeqModellerError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # defensive process boundary
            self.failed.emit(str(exc))
        else:
            if self._cancel_event.is_set():
                self.cancelled.emit()
            else:
                self.finished.emit(str(self._output_path))


class MainWindow(QMainWindow):
    def __init__(
        self,
        service: RunService,
        session: SessionStore,
        parent=None,
        draft_path: str | Path | None = None,
    ) -> None:
        super().__init__(parent)
        self.service = service
        self.session = session
        self._draft_path_override = Path(draft_path) if draft_path is not None else None
        self.state = self._load_draft() or self._new_random_state()
        self.result = None
        self.cohort_result: CohortRunResult | None = None
        self._current_sample_id = ""
        self._stale = True
        self._running = False
        self._thread: QThread | None = None
        self._worker: RunWorker | None = None
        self._cancel_event: threading.Event | None = None
        self._convert_running = False
        self._convert_thread: QThread | None = None
        self._convert_worker: ConvertWorker | None = None
        self._preview_seed = random.randrange(1, 2_000_000_000)
        self._revision = 0
        self._run_revision = 0
        self._current_run_sampled = False
        self._current_run_cohort = False
        self._pending_full_run = False
        self._pending_status_message: str | None = None
        self._contigs: list[str] = []
        self._catalog_path = ""
        self._recent_actions: list[QAction] = []
        self._current_sidebar: tuple[str, str] | None = None

        self._set_window_icon()
        self._build_actions()
        self._build_toolbar()
        self._build_menus()
        self._build_central()
        self.progress_overlay = GenerationProgressOverlay(self.centralWidget())
        self.progress_overlay.cancel_requested.connect(self._cancel_run)
        self._position_progress_overlay()
        self._pending_close = False
        self._connect_editors()
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.timeout.connect(self._auto_preview)
        self._draft_timer = QTimer(self)
        self._draft_timer.setSingleShot(True)
        self._draft_timer.timeout.connect(self._save_draft)
        self._load_session()
        self._refresh_all()
        self._update_title()
        self.statusBar().showMessage("Ready")
        if self.state.settings.auto_preview:
            QTimer.singleShot(300, self._auto_preview)

    # ------------------------------------------------------------------
    # Bootstrap
    # ------------------------------------------------------------------
    def _set_window_icon(self) -> None:
        icon_path = resource_path("images", "icon.ico")
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

    def _new_random_state(self) -> AppState:
        state = AppState(name="Random experiment")
        batch = state.new_batch("SEQ")
        batch.generate = 10
        batch.min_len = 500
        batch.max_len = 1000
        state.add_batch(batch)
        return state

    def _new_alignment_state(self) -> AppState:
        state = AppState(name="Alignment experiment", mode=MODE_ALIGNMENT)
        batch = state.new_batch("chr1")
        batch.generate = 1
        batch.min_len = 100_000
        batch.max_len = 100_000
        state.reference.batches[batch.base_id] = batch
        group = state.new_group("G1")
        group.count = 5
        group.region_min = 1000
        group.region_max = 2000
        group.identity = 0.95
        group.gap_rate = 0.02
        group.gap_min = 1
        group.gap_max = 10
        group.gap_mean = 3.0
        group.variable_positions = 0.01
        state.add_group(group)
        return state

    def _build_actions(self) -> None:
        self.action_new = QAction("New Experiment…", self)
        self.action_new.setShortcut(QKeySequence.StandardKey.New)
        self.action_new_random = QAction("New Random Experiment", self)
        self.action_new_random.setToolTip("Start a new experiment that generates random sequence batches.")
        self.action_new_alignment = QAction("New Synthetic Alignment Experiment", self)
        self.action_new_alignment.setToolTip("Start a new experiment that generates queries against a reference genome or proteome.")
        self.action_open = QAction("Open Config…", self)
        self.action_open.setShortcut(QKeySequence.StandardKey.Open)
        self.action_save = QAction("Save Config", self)
        self.action_save.setShortcut(QKeySequence.StandardKey.Save)
        self.action_save_as = QAction("Save Config As…", self)
        self.action_save_as.setShortcut(QKeySequence.StandardKey.SaveAs)
        self.action_save_as.setToolTip("Save the current experiment JSON under a new path.")
        self.action_export = QAction("Export…", self)
        self.action_export.setShortcut(QKeySequence("Ctrl+Shift+E"))
        self.action_convert_fastq = QAction("Convert FASTA to FASTQ…", self)
        self.action_convert_fastq.setToolTip(
            "Convert an existing FASTA file to single-end or paired-end FASTQ."
        )
        self.action_validate = QAction("Validate", self)
        self.action_validate.setShortcut(QKeySequence("Ctrl+Shift+V"))
        self.action_generate = QAction("Generate", self)
        self.action_generate.setShortcut(QKeySequence("Ctrl+Return"))
        self.action_generate.setToolTip("Run the full generation with the current parameters.")
        self.action_validate.setToolTip("Check the configuration with the GUI and fastamodeller validators.")
        self.action_export.setToolTip("Export a completed full run.")
        self.action_new.setToolTip("Start a new random or synthetic-alignment experiment.")
        self.action_open.setToolTip("Open an existing fastamodeller or SeqModeller JSON configuration.")
        self.action_save.setToolTip("Save the current experiment as a JSON configuration.")
        self.action_cancel = QAction("Cancel", self)
        self.action_cancel.setShortcut(QKeySequence.StandardKey.Cancel)
        self.action_cancel.setToolTip("Cancel the running generation.")
        self.action_pin_seed = QAction("Pin Last Seed", self)
        self.action_pin_seed.setToolTip("Use the last resolved seed as a fixed seed for future runs.")
        self.action_about = QAction("About SeqModeller", self)
        self.action_exit = QAction("Exit", self)
        self.action_exit.setShortcut(QKeySequence.StandardKey.Quit)
        self.action_toggle_sidebar = QAction("Show/Hide Sidebar", self)
        self.action_toggle_sidebar.setShortcut(QKeySequence("Ctrl+0"))

        self.action_new.triggered.connect(self._new_experiment)
        self.action_new_random.triggered.connect(
            lambda: self._start_new_experiment(MODE_RANDOM)
        )
        self.action_new_alignment.triggered.connect(
            lambda: self._start_new_experiment(MODE_ALIGNMENT)
        )
        self.action_open.triggered.connect(self._open_config)
        self.action_save.triggered.connect(self._save_config)
        self.action_save_as.triggered.connect(lambda: self._save_config(force_dialog=True))
        self.action_export.triggered.connect(self._export)
        self.action_convert_fastq.triggered.connect(self._convert_fastq)
        self.action_validate.triggered.connect(self._validate)
        self.action_generate.triggered.connect(self._generate)
        self.action_cancel.triggered.connect(self._cancel_run)
        self.action_pin_seed.triggered.connect(self._pin_seed)
        self.action_about.triggered.connect(self._about)
        self.action_exit.triggered.connect(self.close)
        self.action_toggle_sidebar.triggered.connect(self._toggle_sidebar)

    def _build_toolbar(self) -> None:
        toolbar = QToolBar("Main", self)
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.addToolBar(toolbar)
        toolbar.addWidget(QLabel("  Seed "))
        self.random_seed = QCheckBox("Random")
        self.random_seed.setChecked(True)
        self.random_seed.setToolTip(GLOBAL_HELP["seed"])
        self.random_seed.toggled.connect(self._seed_mode_changed)
        toolbar.addWidget(self.random_seed)
        self.seed_edit = QLineEdit()
        self.seed_edit.setValidator(QIntValidator(0, 2_147_483_647, self))
        self.seed_edit.setFixedWidth(130)
        self.seed_edit.setEnabled(False)
        self.seed_edit.setToolTip(GLOBAL_HELP["seed"])
        self.seed_edit.editingFinished.connect(self._seed_value_changed)
        toolbar.addWidget(self.seed_edit)
        self.pin_button = QPushButton("Pin")
        self.pin_button.setToolTip("Pin the last resolved seed for reproducible runs.")
        self.pin_button.clicked.connect(self._pin_seed)
        toolbar.addWidget(self.pin_button)
        toolbar.addWidget(InfoButton("Seed", GLOBAL_HELP["seed"], self))
        self.last_seed_label = QLabel("")
        self.last_seed_label.setObjectName("Muted")
        self.statusBar().addPermanentWidget(self.last_seed_label)

        toolbar.addSeparator()
        self.molecule_badge = StatusChip("DNA")
        self.molecule_badge.setToolTip("Active molecule")
        self.molecule_badge.setMinimumWidth(62)
        toolbar.addWidget(self.molecule_badge)
        self.mode_badge = StatusChip("Random")
        self.mode_badge.setToolTip("Experiment type")
        self.mode_badge.setMinimumWidth(86)
        toolbar.addWidget(self.mode_badge)
        self.fastq_badge = StatusChip("No FASTQ")
        self.fastq_badge.setToolTip("FASTQ sequencing output")
        self.fastq_badge.setMinimumWidth(96)
        toolbar.addWidget(self.fastq_badge)
        self.cohort_badge = StatusChip("Cohort")
        self.cohort_badge.setToolTip("Multi-sample cohort generation")
        self.cohort_badge.setMinimumWidth(96)
        self.cohort_badge.setVisible(False)
        toolbar.addWidget(self.cohort_badge)
        self.state_label = StatusChip("Ready")
        self.state_label.setMinimumWidth(130)
        toolbar.addWidget(self.state_label)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        toolbar.addWidget(spacer)
        self.validate_button = QPushButton("Validate")
        self.validate_button.setToolTip("Check the configuration with the GUI and fastamodeller validators.")
        self.validate_button.clicked.connect(self.action_validate.trigger)
        toolbar.addWidget(self.validate_button)
        self.generate_button = QPushButton("Generate")
        self.generate_button.setToolTip("Run the full generation with the current parameters.")
        self.generate_button.clicked.connect(self.action_generate.trigger)
        style_primary_button(self.generate_button)
        toolbar.addWidget(self.generate_button)
        self.export_button = QPushButton("Export…")
        self.export_button.setToolTip("Export a completed full run.")
        self.export_button.clicked.connect(self.action_export.trigger)
        toolbar.addWidget(self.export_button)

    def _build_menus(self) -> None:
        menu = self.menuBar()
        file_menu = menu.addMenu("File")
        file_menu.addAction(self.action_new)
        file_menu.addAction(self.action_open)
        file_menu.addSeparator()
        file_menu.addAction(self.action_save)
        file_menu.addAction(self.action_save_as)
        file_menu.addAction(self.action_export)
        file_menu.addAction(self.action_convert_fastq)
        file_menu.addSeparator()
        self.recent_menu = file_menu.addMenu("Recent Configs")
        self.recent_menu.addAction("No recent configs").setEnabled(False)
        file_menu.addSeparator()
        file_menu.addAction(self.action_exit)

        experiment_menu = menu.addMenu("Experiment")
        experiment_menu.addAction(self.action_new_random)
        experiment_menu.addAction(self.action_new_alignment)
        experiment_menu.addSeparator()
        experiment_menu.addAction(self.action_generate)
        experiment_menu.addAction(self.action_cancel)
        experiment_menu.addAction(self.action_validate)
        experiment_menu.addSeparator()
        experiment_menu.addAction(self.action_pin_seed)

        view_menu = menu.addMenu("View")
        view_menu.addAction(self.action_toggle_sidebar)

        help_menu = menu.addMenu("Help")
        help_menu.addAction(self.action_about)

    def _build_central(self) -> None:
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(8, 4, 8, 8)
        layout.setSpacing(6)
        self.insight = InsightStrip()
        layout.addWidget(self.insight)
        self.stale_banner = QLabel("")
        self.stale_banner.setObjectName("Muted")
        self.stale_banner.setFixedHeight(20)
        layout.addWidget(self.stale_banner)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.sidebar_frame = self._build_sidebar()
        editor_scroll = QScrollArea()
        editor_scroll.setWidgetResizable(True)
        editor_scroll.setMinimumWidth(360)
        editor_scroll.setWidget(self._build_editor())
        self.results = ResultsPanel()
        self.results.setMinimumWidth(420)
        self.splitter.addWidget(self.sidebar_frame)
        self.splitter.addWidget(editor_scroll)
        self.splitter.addWidget(self.results)
        self.splitter.setSizes([230, 430, 720])
        layout.addWidget(self.splitter, 1)
        self.setCentralWidget(central)

    def _build_sidebar(self) -> QWidget:
        frame = QFrame()
        frame.setFrameShape(QFrame.Shape.StyledPanel)
        frame.setMinimumWidth(190)
        layout = QVBoxLayout(frame)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Experiment name")
        self.name_edit.setToolTip(GLOBAL_HELP["experiment_name"])
        self.name_edit.editingFinished.connect(self._name_changed)
        layout.addWidget(
            with_info(self.name_edit, "Experiment name", GLOBAL_HELP["experiment_name"])
        )
        layout.addWidget(QLabel("Experiment type"))
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Random sequences", MODE_RANDOM)
        self.mode_combo.addItem("Synthetic alignments", MODE_ALIGNMENT)
        self.mode_combo.setToolTip(GLOBAL_HELP["experiment_type"])
        self.mode_combo.currentIndexChanged.connect(self._mode_combo_changed)
        layout.addWidget(
            with_info(
                self.mode_combo,
                "Experiment type",
                GLOBAL_HELP["experiment_type"],
            )
        )
        layout.addWidget(QLabel("Structure"))
        self.sidebar = QListWidget()
        self.sidebar.currentItemChanged.connect(self._sidebar_changed)
        layout.addWidget(self.sidebar, 1)
        buttons = QHBoxLayout()
        self.add_button = QPushButton("Add")
        self.remove_button = QPushButton("Remove")
        buttons.addWidget(self.add_button)
        buttons.addWidget(self.remove_button)
        layout.addLayout(buttons)
        self.add_button.clicked.connect(self._add_item)
        self.remove_button.clicked.connect(self._remove_item)
        return frame

    def _build_editor(self) -> QWidget:
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        global_box = QGroupBox("Experiment")
        form = QFormLayout(global_box)
        self.molecule_combo = QComboBox()
        for key, molecule in MOLECULES.items():
            self.molecule_combo.addItem(molecule.label, key)
        self.id_padding = QSpinBox()
        self.id_padding.setRange(0, 20)
        self.seq_wrap = QSpinBox()
        self.seq_wrap.setRange(0, 1_000_000)
        self.seq_wrap.setSpecialValueText("No wrap")
        self.auto_preview = QCheckBox("Live preview while editing")
        add_help_row(form, "Molecule", self.molecule_combo, "Molecule", GLOBAL_HELP["molecule"])
        add_help_fields_row(
            form,
            "Output",
            [
                ("ID padding", self.id_padding, "ID padding", GLOBAL_HELP["id_padding"]),
                ("Wrap", self.seq_wrap, "Sequence wrap", GLOBAL_HELP["seq_wrap"]),
            ],
        )
        add_help_row(form, "", self.auto_preview, "Live preview", GLOBAL_HELP["auto_preview"])
        layout.addWidget(global_box)
        self.editor_stack = QStackedWidget()
        self.editor_stack.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding
        )
        self.batch_editor = BatchEditor()
        self.reference_editor = ReferenceEditor()
        self.group_editor = GroupEditor()
        self.fastq_editor = FastqEditor()
        self.samples_editor = SamplesEditor()
        self.annotations_editor = AnnotationsEditor()
        self.empty_editor = QLabel(
            "Select an item in the sidebar, or use Add to create one."
        )
        self.empty_editor.setWordWrap(True)
        self.empty_editor.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.editor_stack.addWidget(self.empty_editor)
        self.editor_stack.addWidget(self.batch_editor)
        self.editor_stack.addWidget(self.reference_editor)
        self.editor_stack.addWidget(self.group_editor)
        self.editor_stack.addWidget(self.fastq_editor)
        self.editor_stack.addWidget(self.samples_editor)
        self.editor_stack.addWidget(self.annotations_editor)
        layout.addWidget(self.editor_stack, 1)
        self.molecule_combo.currentIndexChanged.connect(self._global_changed)
        self.id_padding.valueChanged.connect(self._global_changed)
        self.seq_wrap.valueChanged.connect(self._global_changed)
        self.auto_preview.toggled.connect(self._global_changed)
        return container

    def _connect_editors(self) -> None:
        self.batch_editor.changed.connect(self._on_editor_changed)
        self.reference_editor.changed.connect(self._on_editor_changed)
        self.reference_editor.catalog_requested.connect(self._catalog_reference)
        self.group_editor.changed.connect(self._on_editor_changed)
        self.fastq_editor.changed.connect(self._on_fastq_changed)
        self.samples_editor.changed.connect(self._on_samples_changed)
        self.samples_editor.structure_changed.connect(
            self._on_samples_structure_changed
        )
        self.annotations_editor.changed.connect(self._on_annotations_changed)
        self.results.sample_selected.connect(self._select_sample)

    # ------------------------------------------------------------------
    # Draft and session
    # ------------------------------------------------------------------
    def _draft_path(self) -> Path:
        return self._draft_path_override or app_data_dir() / "draft.json"

    def _load_draft(self) -> AppState | None:
        path = self._draft_path()
        if not path.exists():
            return None
        try:
            state, _issues = state_from_document(read_json(path))
            if (
                state.is_alignment
                and state.reference.source == "fasta"
                and state.reference.path
                and not Path(state.reference.path).expanduser().is_absolute()
            ):
                state.reference.path = str(
                    (path.parent / state.reference.path).expanduser().resolve()
                )
            return state
        except (OSError, ValueError, SeqModellerError):
            return None

    def _save_draft(self) -> None:
        try:
            atomic_write_json(self._draft_path(), state_to_document(self.state))
        except OSError:
            pass

    def _load_session(self) -> None:
        self.session.load()
        self._update_recent_menu()

    def _update_recent_menu(self) -> None:
        self.recent_menu.clear()
        self._recent_actions.clear()
        for entry in self.session.recent_files:
            action = QAction(Path(entry.config_path).name, self)
            action.setToolTip(entry.config_path)
            action.triggered.connect(
                lambda _checked=False, path=entry.config_path: self._open_recent(path)
            )
            self.recent_menu.addAction(action)
            self._recent_actions.append(action)
        if not self._recent_actions:
            self.recent_menu.addAction("No recent configs").setEnabled(False)

    # ------------------------------------------------------------------
    # State synchronisation
    # ------------------------------------------------------------------
    def _refresh_all(self, select: tuple[str, str] | None = None) -> None:
        with block_signals(
            self.molecule_combo,
            self.id_padding,
            self.seq_wrap,
            self.auto_preview,
            self.name_edit,
            self.random_seed,
            self.seed_edit,
            self.mode_combo,
        ):
            index = self.molecule_combo.findData(self.state.settings.molecule)
            self.molecule_combo.setCurrentIndex(max(0, index))
            self.id_padding.setValue(self.state.settings.id_padding)
            self.seq_wrap.setValue(self.state.settings.seq_wrap or 0)
            self.auto_preview.setChecked(self.state.settings.auto_preview)
            self.name_edit.setText(self.state.name)
            self.random_seed.setChecked(self.state.settings.seed is None)
            self.seed_edit.setEnabled(self.state.settings.seed is not None)
            if self.state.settings.seed is not None:
                self.seed_edit.setText(str(self.state.settings.seed))
            mode_index = self.mode_combo.findData(self.state.mode)
            self.mode_combo.setCurrentIndex(max(0, mode_index))
        self.molecule_badge.setText(self.state.settings.molecule_info.label.upper())
        self.mode_badge.setText(
            "Alignment" if self.state.is_alignment else "Random"
        )
        if not self.state.settings.molecule_info.nucleic and self.state.fastq.enabled:
            self.state.fastq.enabled = False
        self._update_fastq_badge()
        self._update_cohort_ui()
        self.stale_banner.setText("")
        self.results.set_alignment_mode(self.state.is_alignment)
        self._sync_generated_contigs()
        self._refresh_sidebar(select)
        self.splitter.setCollapsible(0, True)
        self._update_title()
        self._update_actions()
        if (
            self.state.is_alignment
            and self.state.reference.source == "fasta"
            and self.state.reference.path
            and Path(self.state.reference.path).expanduser().exists()
        ):
            path = self.state.reference.path
            QTimer.singleShot(0, lambda: self._catalog_reference(path))

    def _refresh_sidebar(self, select: tuple[str, str] | None = None) -> None:
        self.sidebar.blockSignals(True)
        self.sidebar.clear()
        entries: list[tuple[str, str, str]] = []
        if self.state.is_alignment:
            entries.append(("reference", "", "Reference"))
            entries.append(("samples", "", f"Samples · {len(self.state.samples)}"))
            entries.extend(
                ("group", group.group_id, f"{group.group_id} · {group.count} seq")
                for group in self.state.groups
            )
            entries.append(
                (
                    "annotations",
                    "",
                    f"Annotations · {self.state.annotations.summary}",
                )
            )
        else:
            entries.extend(
                ("batch", base_id, f"{base_id} · {batch.generate} seq")
                for base_id, batch in self.state.batches.items()
            )
        entries.append(("fastq", "", f"FASTQ · {self.state.fastq.summary}"))
        target_row = 0
        for row, (kind, key, label) in enumerate(entries):
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, (kind, key))
            self.sidebar.addItem(item)
            if select and select == (kind, key):
                target_row = row
        if entries:
            self.sidebar.setCurrentRow(target_row)
            self._current_sidebar = (entries[target_row][0], entries[target_row][1])
            self.remove_button.setEnabled(
                entries[target_row][0] not in ("reference", "samples", "annotations", "fastq")
            )
            self._load_selected_editor()
        else:
            self._current_sidebar = None
            self.remove_button.setEnabled(False)
            self.editor_stack.setCurrentWidget(self.empty_editor)
        self.sidebar.blockSignals(False)

    def _sidebar_changed(self, current: QListWidgetItem | None, _previous=None) -> None:
        if current is None:
            self._current_sidebar = None
            self.remove_button.setEnabled(False)
            self.editor_stack.setCurrentWidget(self.empty_editor)
            return
        kind, key = current.data(Qt.ItemDataRole.UserRole)
        self._current_sidebar = (kind, key)
        self.remove_button.setEnabled(kind not in ("reference", "samples", "annotations", "fastq"))
        self._load_selected_editor()

    def _load_selected_editor(self) -> None:
        if self._current_sidebar is None:
            self.editor_stack.setCurrentWidget(self.empty_editor)
            return
        kind, key = self._current_sidebar
        molecule = self.state.settings.molecule_info
        if kind == "batch":
            batch = self.state.batches.get(key)
            if batch is None:
                return
            self.batch_editor.set_batch(batch, molecule)
            self.editor_stack.setCurrentWidget(self.batch_editor)
        elif kind == "reference":
            self.reference_editor.set_reference(self.state.reference, molecule)
            self.editor_stack.setCurrentWidget(self.reference_editor)
        elif kind == "group":
            group = next(
                (item for item in self.state.groups if item.group_id == key), None
            )
            if group is None:
                return
            self.group_editor.set_cohort_mode(self.state.is_cohort)
            self.group_editor.set_group(group, molecule, self._contigs)
            self.editor_stack.setCurrentWidget(self.group_editor)
        elif kind == "samples":
            self.samples_editor.set_state(self.state)
            self.editor_stack.setCurrentWidget(self.samples_editor)
        elif kind == "annotations":
            self.annotations_editor.set_state(self.state)
            self.editor_stack.setCurrentWidget(self.annotations_editor)
        elif kind == "fastq":
            self.fastq_editor.set_spec(self.state.fastq, molecule)
            self.editor_stack.setCurrentWidget(self.fastq_editor)

    def _global_changed(self, *_args) -> None:
        old_molecule = self.state.settings.molecule
        old_padding = self.state.settings.id_padding
        new_molecule = str(self.molecule_combo.currentData() or "dna")
        molecule_changed = old_molecule != new_molecule
        if molecule_changed and (
            self.state.batches
            or self.state.reference.batches
            or self.state.groups
            or self.result is not None
        ):
            molecule = get_molecule(new_molecule)
            reply = QMessageBox.question(
                self,
                "Change molecule",
                f"Changing to {molecule.label} resets every composition to a "
                "uniform distribution over the new alphabet. Continue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                with block_signals(self.molecule_combo):
                    index = self.molecule_combo.findData(old_molecule)
                    self.molecule_combo.setCurrentIndex(max(0, index))
                return
        self.state.settings.molecule = new_molecule
        self.state.settings.id_padding = self.id_padding.value()
        padding_changed = old_padding != self.state.settings.id_padding
        self.state.settings.seq_wrap = self.seq_wrap.value() or None
        self.state.settings.auto_preview = self.auto_preview.isChecked()
        self._sync_generated_contigs(refresh_group=padding_changed)
        if molecule_changed:
            self._reset_compositions_for_molecule()
            if not molecule.nucleic and self.state.fastq.enabled:
                self.state.fastq.enabled = False
                self._warn(
                    "FASTQ output is only available for DNA or RNA. "
                    "FASTQ has been disabled for the protein molecule."
                )
            self.result = None
            self.cohort_result = None
            self._current_sample_id = ""
            self.last_seed_label.setText("")
            self.insight.clear("Molecule changed — generating preview…")
            self.results.clear()
            self.stale_banner.setText("Molecule changed — preview will update.")
            self._load_selected_editor()
            self._molecule_badge_update()
            self._update_fastq_badge()
        self._mark_changed()

    def _molecule_badge_update(self) -> None:
        self.molecule_badge.setText(self.state.settings.molecule_info.label.upper())

    def _update_fastq_badge(self) -> None:
        spec = self.state.fastq
        if not spec.enabled:
            self.fastq_badge.setText("No FASTQ")
        elif spec.paired_end:
            self.fastq_badge.setText("FASTQ R1/R2")
        else:
            self.fastq_badge.setText("FASTQ R1")

    def _update_cohort_ui(self) -> None:
        cohort = self.state.is_cohort
        self.cohort_badge.setVisible(cohort)
        if cohort:
            self.cohort_badge.setText(f"Cohort · {len(self.state.samples)}")
        text = "Generate cohort" if cohort else "Generate"
        self.generate_button.setText(text)
        self.action_generate.setText(text)
        self.generate_button.setToolTip(
            "Generate one dataset per enabled sample."
            if cohort
            else "Run the full generation with the current parameters."
        )

    def _reset_compositions_for_molecule(self) -> None:
        molecule = self.state.settings.molecule_info
        composition = molecule.default_composition()
        for batch in list(self.state.batches.values()) + list(
            self.state.reference.batches.values()
        ):
            batch.composition = dict(composition)
        for group in self.state.groups:
            group.composition = dict(composition)

    def _sync_generated_contigs(self, *, refresh_group: bool = False) -> None:
        """Keep the locus dropdown in sync with the generated FASTA IDs."""
        generated = (
            self.state.is_alignment
            and self.state.reference.source == "generate"
        )
        if not generated:
            if (
                self.state.is_alignment
                and self.state.reference.source == "fasta"
                and self.state.reference.path != self._catalog_path
            ):
                self._contigs = []
            return
        for group in self.state.groups:
            if group.use_locus:
                group.locus_contig = self.state.remap_generated_locus_contig(
                    group.locus_contig
                )
        self._contigs = self.state.generated_reference_contigs()
        if (
            refresh_group
            and self._current_sidebar is not None
            and self._current_sidebar[0] == "group"
        ):
            self._load_selected_editor()

    def _on_editor_changed(self) -> None:
        self._update_sidebar_labels()
        self._sync_generated_contigs()
        reference_path = self.state.reference.path
        if (
            self.state.is_alignment
            and self.state.reference.source == "fasta"
            and reference_path
            and Path(reference_path).expanduser().exists()
            and reference_path != self._catalog_path
        ):
            self._catalog_reference(reference_path)
        self._mark_changed()

    def _on_fastq_changed(self) -> None:
        self._update_sidebar_labels()
        self._update_fastq_badge()
        self._mark_changed()

    def _on_samples_changed(self) -> None:
        self._update_sidebar_labels()
        self._update_cohort_ui()
        self._mark_changed()

    def _on_samples_structure_changed(self) -> None:
        self._update_sidebar_labels()
        self._update_cohort_ui()
        self._mark_changed()

    def _on_annotations_changed(self) -> None:
        self._update_sidebar_labels()
        self._mark_changed()

    def _sync_samples_groups(self) -> None:
        group_ids = [group.group_id for group in self.state.groups]
        for sample in self.state.samples:
            for key in list(sample.group_counts):
                if key not in group_ids:
                    sample.group_counts.pop(key)
            for group in self.state.groups:
                sample.group_counts.setdefault(group.group_id, group.count)
        if self._current_sidebar and self._current_sidebar[0] == "samples":
            self.samples_editor.set_state(self.state)

    def _update_sidebar_labels(self) -> None:
        for index in range(self.sidebar.count()):
            item = self.sidebar.item(index)
            kind, key = item.data(Qt.ItemDataRole.UserRole)
            if kind == "batch":
                batch = self.state.batches.get(key)
                if batch is not None:
                    item.setText(f"{key} · {batch.generate} seq")
            elif kind == "group":
                group = next(
                    (entry for entry in self.state.groups if entry.group_id == key),
                    None,
                )
                if group is not None:
                    item.setText(f"{key} · {group.count} seq")
            elif kind == "samples":
                item.setText(f"Samples · {len(self.state.samples)}")
            elif kind == "annotations":
                item.setText(f"Annotations · {self.state.annotations.summary}")
            elif kind == "fastq":
                item.setText(f"FASTQ · {self.state.fastq.summary}")

    def _mark_changed(self) -> None:
        self._stale = True
        self._revision += 1
        self.state.dirty = True
        self.insight.set_stale(True)
        self.state_label.setText("Out of date")
        if self._running and self._current_run_sampled and self._cancel_event is not None:
            self._cancel_event.set()
            self.state_label.setText("Updating preview…")
        if self.result is not None:
            self.stale_banner.setText(
                "Parameters changed — Generate to refresh the results."
            )
        elif self.state.settings.auto_preview:
            self.stale_banner.setText("Updating preview…")
        else:
            self.stale_banner.setText("Ready to generate.")
        self._update_actions()
        self._update_title()
        self._draft_timer.start(500)
        if self.state.settings.auto_preview:
            self._preview_timer.start(450)

    def _update_title(self) -> None:
        title = f"SeqModeller v{app_version()} — {self.state.name or 'Untitled experiment'}"
        if self.state.dirty:
            title += " *"
        self.setWindowTitle(title)

    def _update_actions(self) -> None:
        preview_active = self._running and self._current_run_sampled
        generate_enabled = not self._running or preview_active
        self.action_generate.setEnabled(generate_enabled)
        self.action_validate.setEnabled(not self._running)
        self.action_cancel.setEnabled(self._running)
        self.generate_button.setEnabled(generate_enabled)
        self.validate_button.setEnabled(not self._running)
        self.action_convert_fastq.setEnabled(
            not self._running and not self._convert_running
        )
        if self.cohort_result is not None:
            export_enabled = (
                not self.cohort_result.sampled
                and not self._running
                and not self._stale
            )
        else:
            export_enabled = (
                self.result is not None
                and not self.result.sampled
                and not self._running
                and not self._stale
            )
        self.action_export.setEnabled(export_enabled)
        self.export_button.setEnabled(export_enabled)
        self.pin_button.setEnabled(self.result is not None)

    # ------------------------------------------------------------------
    # Sidebar operations
    # ------------------------------------------------------------------
    def _add_item(self) -> None:
        if self.state.is_alignment:
            self._add_group()
        else:
            self._add_batch()

    def _add_batch(self) -> None:
        name, accepted = QInputDialog.getText(self, "New batch", "Base ID:")
        if not accepted or not name.strip():
            return
        base_id = name.strip()
        if base_id in self.state.batches:
            self._warn(f"Base ID '{base_id}' already exists")
            return
        batch = self.state.new_batch(base_id)
        self.state.add_batch(batch)
        self._mark_changed()
        self._refresh_sidebar(("batch", base_id))

    def _add_group(self) -> None:
        name, accepted = QInputDialog.getText(self, "New alignment group", "Group ID:")
        if not accepted or not name.strip():
            return
        group_id = name.strip()
        if any(group.group_id == group_id for group in self.state.groups):
            self._warn(f"Group '{group_id}' already exists")
            return
        group = self.state.new_group(group_id)
        self.state.add_group(group)
        self._sync_samples_groups()
        self._mark_changed()
        self._refresh_sidebar(("group", group_id))

    def _remove_item(self) -> None:
        if self._current_sidebar is None:
            return
        kind, key = self._current_sidebar
        if kind == "batch":
            reply = QMessageBox.question(
                self, "Remove batch", f"Remove batch '{key}'?"
            )
            if reply == QMessageBox.StandardButton.Yes:
                self.state.remove_batch(key)
                self._mark_changed()
                self._refresh_sidebar()
        elif kind == "group":
            reply = QMessageBox.question(
                self, "Remove group", f"Remove alignment group '{key}'?"
            )
            if reply == QMessageBox.StandardButton.Yes:
                self.state.remove_group(key)
                self._sync_samples_groups()
                self._mark_changed()
                self._refresh_sidebar()
        elif kind == "fastq":
            self._warn(
                "FASTQ output cannot be removed. Disable it in the FASTQ editor "
                "instead."
            )
        else:
            self._warn("The reference cannot be removed from the experiment")

    def _name_changed(self) -> None:
        name = self.name_edit.text().strip() or "Untitled experiment"
        if name == self.state.name:
            return
        self.state.name = name
        self._mark_changed()

    def _toggle_sidebar(self) -> None:
        self.sidebar_frame.setVisible(not self.sidebar_frame.isVisible())

    # ------------------------------------------------------------------
    # Seed
    # ------------------------------------------------------------------
    def _seed_mode_changed(self, random_mode: bool) -> None:
        self.seed_edit.setEnabled(not random_mode)
        if random_mode:
            new_seed = None
        else:
            text = self.seed_edit.text().strip()
            new_seed = int(text) if text.isdigit() else 0
        if new_seed == self.state.settings.seed:
            return
        self.state.settings.seed = new_seed
        self._mark_changed()

    def _seed_value_changed(self) -> None:
        if self.random_seed.isChecked():
            return
        text = self.seed_edit.text().strip()
        new_seed = int(text) if text.isdigit() else 0
        if new_seed == self.state.settings.seed:
            return
        self.state.settings.seed = new_seed
        self._mark_changed()

    def _pin_seed(self) -> None:
        if self.cohort_result is not None:
            seed = self.cohort_result.reference_seed
        elif self.result is not None:
            seed = self.result.seed
        else:
            return
        self.random_seed.setChecked(False)
        self.seed_edit.setText(str(seed))
        self.state.settings.seed = seed
        self._mark_changed()

    # ------------------------------------------------------------------
    # Reference catalog
    # ------------------------------------------------------------------
    def _catalog_reference(self, path: str) -> None:
        if not path:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            payload = self.service.cli.catalog(path)
            self._catalog_path = path
            self.reference_editor.set_catalog(payload)
            self._contigs = [
                str(contig.get("name", ""))
                for contig in payload.get("contigs", [])
                if int(contig.get("length", 0)) > 0
            ]
            if self._current_sidebar and self._current_sidebar[0] == "group":
                self._load_selected_editor()
            self.statusBar().showMessage(
                f"Reference catalog: {payload.get('count', 0)} contig(s)"
            )
        except SeqModellerError as exc:
            self._show_error(str(exc))
        finally:
            QApplication.restoreOverrideCursor()

    # ------------------------------------------------------------------
    # Generation
    # ------------------------------------------------------------------
    def _auto_preview(self) -> None:
        if not self.state.settings.auto_preview or self._running:
            return
        sample_ids = self._preview_sample_ids()
        preview_sample = sample_ids[0] if sample_ids else None
        if self._domain_issues(preview_sample_id=preview_sample):
            return
        self._start_run(
            sampled=True,
            cohort=self.state.is_cohort,
            sample_ids=sample_ids,
        )

    def _preview_sample_ids(self) -> list[str] | None:
        if not self.state.is_cohort:
            return None
        sample_id = self.samples_editor.current_sample_id()
        if not sample_id:
            enabled = [sample for sample in self.state.samples if sample.enabled]
            sample_id = enabled[0].sample_id if enabled else ""
        return [sample_id] if sample_id else None

    def _generate(self) -> None:
        if self._running:
            if self._current_run_sampled:
                self._pending_full_run = True
                if self._cancel_event is not None:
                    self._cancel_event.set()
                self.state_label.setText("Preparing full generation…")
                self.progress_overlay.set_phase("Preparing full generation…")
            return
        issues = self._domain_issues()
        if issues:
            self._show_issues(issues, "Cannot generate")
            return
        self._start_run(sampled=False, cohort=self.state.is_cohort)

    def _domain_issues(self, *, preview_sample_id: str | None = None):
        state = self.state
        if preview_sample_id and self.state.is_cohort:
            state = copy.deepcopy(self.state)
            selected = [
                sample
                for sample in state.samples
                if sample.sample_id == preview_sample_id
            ]
            state.samples = selected or state.samples[:1]
        issues = validate_experiment(state)
        if has_errors(issues):
            self.state_label.setText("Fix configuration issues")
            return issues
        return []

    def _start_run(
        self,
        sampled: bool,
        *,
        cohort: bool = False,
        sample_ids: list[str] | None = None,
    ) -> None:
        if self._running:
            return
        self._preview_timer.stop()
        self._running = True
        self._stale = False
        self._current_run_sampled = sampled
        self._current_run_cohort = cohort
        self._run_revision = self._revision
        self.stale_banner.setText("")
        if cohort:
            title = "Generating cohort preview" if sampled else "Generating cohort"
            self.state_label.setText(
                "Generating cohort preview…" if sampled else "Generating cohort…"
            )
        else:
            title = "Generating preview" if sampled else "Generating full run"
            self.state_label.setText(
                "Generating preview…" if sampled else "Generating…"
            )
        self.progress_overlay.start(title)
        self._update_actions()
        state = copy.deepcopy(self.state)
        self._cancel_event = threading.Event()
        seed = self.state.settings.seed
        preview_seed = self._preview_seed if sampled and seed is None else None
        self._thread = QThread(self)
        self._worker = RunWorker(
            self.service,
            state,
            sampled,
            preview_seed,
            self._cancel_event,
            cohort=cohort,
            sample_ids=sample_ids,
        )
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_run_finished)
        self._worker.failed.connect(self._on_run_failed)
        self._worker.cancelled.connect(self._on_run_cancelled)
        self._worker.finished.connect(self._thread.quit)
        self._worker.failed.connect(self._thread.quit)
        self._worker.cancelled.connect(self._thread.quit)
        self._thread.finished.connect(self._on_thread_finished)
        self._thread.finished.connect(self._worker.deleteLater)
        self._thread.finished.connect(self._thread.deleteLater)
        self._thread.start()

    def _cancel_run(self) -> None:
        if self._cancel_event is not None:
            self._cancel_event.set()
            self.state_label.setText("Cancelling…")
            self.progress_overlay.set_cancelling()

    def _on_progress(self, done: int, total: int, phase: str) -> None:
        if self._cancel_event is not None and self._cancel_event.is_set():
            return
        self.progress_overlay.set_progress(done, total, phase)

    def _on_run_finished(self, result) -> None:
        if self._run_revision != self._revision:
            self._stale = True
            self.state_label.setText("Out of date")
            self.stale_banner.setText(
                "Parameters changed while running — discarding the outdated result."
            )
            return
        if isinstance(result, CohortRunResult):
            self._on_cohort_finished(result)
            return
        self.cohort_result = None
        self.result = result
        self._stale = False
        self.last_seed_label.setText(f"Last seed: {result.seed}")
        if self._stale:
            self.state_label.setText("Result out of date")
        elif result.sampled:
            self.state_label.setText("Preview")
        else:
            self.state_label.setText("Full run")
        self.insight.set_result(result)
        self.insight.set_stale(self._stale)
        self.results.set_result(result)
        self._refresh_annotations_view()
        self.stale_banner.setText("")
        self._pending_status_message = (
            f"{'Preview' if result.sampled else 'Generation'} complete · seed {result.seed}"
        )

    def _on_cohort_finished(self, result: CohortRunResult) -> None:
        self.cohort_result = result
        self._stale = False
        preferred = self._current_sample_id or self.samples_editor.current_sample_id()
        sample = result.sample(preferred) or (
            result.samples[0] if result.samples else None
        )
        if sample is None:
            self.state_label.setText("Cohort produced no samples")
            self.progress_overlay.finish()
            return
        self._current_sample_id = sample.sample_id
        self.result = sample
        self.last_seed_label.setText(f"Reference seed: {result.reference_seed}")
        if result.sampled:
            self.state_label.setText("Preview")
        else:
            self.state_label.setText(f"Cohort · {len(result.samples)} samples")
        self.insight.set_result(sample)
        self.insight.set_stale(self._stale)
        self.results.set_cohort(result)
        self.results.select_sample(sample)
        self.results.cohort.select_sample(sample.sample_id)
        self._refresh_annotations_view()
        self.stale_banner.setText("")
        self._pending_status_message = (
            f"{'Preview' if result.sampled else 'Cohort'} complete · "
            f"{len(result.samples)} sample(s) · reference seed {result.reference_seed}"
        )

    def _select_sample(self, sample_id: str) -> None:
        if self.cohort_result is None:
            return
        result = self.cohort_result.sample(sample_id)
        if result is None:
            return
        self._current_sample_id = sample_id
        self.result = result
        self.insight.set_result(result)
        self.insight.set_stale(self._stale)
        self.results.select_sample(result)
        self.results.setCurrentWidget(self.results.overview)
        self.statusBar().showMessage(
            f"Sample {sample_id} · seed {result.seed}"
        )

    def _refresh_annotations_view(self) -> None:
        if self.cohort_result is not None:
            gff_path = self.cohort_result.gff_path
            gtf_path = self.cohort_result.gtf_path
            seed = self.cohort_result.reference_seed
        elif self.result is not None:
            gff_path = self.result.gff_path
            gtf_path = self.result.gtf_path
            seed = self.result.seed
        else:
            gff_path = gtf_path = None
            seed = 0
        self.results.set_annotations(
            gff_path, gtf_path, seed, self.state.groups
        )

    def _on_run_failed(self, message: str) -> None:
        self._pending_full_run = False
        self.state_label.setText("Generation failed")
        self.progress_overlay.finish()
        self._show_error(message)

    def _on_run_cancelled(self) -> None:
        self.state_label.setText("Cancelled")
        self.progress_overlay.finish()

    def _on_thread_finished(self) -> None:
        self._running = False
        self._thread = None
        self._worker = None
        self._cancel_event = None
        self._current_run_sampled = False
        self._current_run_cohort = False
        self._update_actions()
        self.progress_overlay.finish()
        if self._pending_status_message:
            self.statusBar().showMessage(self._pending_status_message)
            self._pending_status_message = None
        if self._pending_close:
            self._pending_close = False
            QTimer.singleShot(0, self.close)
            return
        if self._pending_full_run:
            self._pending_full_run = False
            QTimer.singleShot(0, self._generate)
            return
        if self.state.settings.auto_preview and self._stale:
            self._preview_timer.start(350)

    # ------------------------------------------------------------------
    # Validation and export
    # ------------------------------------------------------------------
    def _validate(self) -> None:
        issues = self._domain_issues()
        if issues:
            self._show_issues(issues, "Configuration issues")
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            message = self.service.validate(self.state)
        except SeqModellerError as exc:
            self._show_error(str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()
        QMessageBox.information(self, "Validation", message or "Configuration is valid.")
        self.state_label.setText("Validated")

    def _export(self) -> None:
        if self._running:
            self.statusBar().showMessage(
                "Generation is still finishing; try Export again in a moment."
            )
            return
        if self._stale:
            self._warn("Results are out of date. Generate again before exporting.")
            return
        if self.cohort_result is not None:
            if self.cohort_result.sampled:
                self._warn("Run a full cohort generation before exporting")
                return
            dialog = CohortExportDialog(
                self.cohort_result,
                self.state,
                self.session.last_directory,
                self,
            )
            if dialog.exec() != dialog.DialogCode.Accepted:
                return
            options = dialog.options()
            self.session.last_directory = str(options.destination)
            self.session.save()
            base_folder = options.destination / safe_prefix(options.prefix)
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                written = ExportService().export_cohort(
                    self.cohort_result,
                    self.state,
                    options,
                    engine_version=self.service.cli.version(),
                )
            except SeqModellerError as exc:
                self._show_error(str(exc))
                return
            finally:
                QApplication.restoreOverrideCursor()
        else:
            if self.result is None or self.result.sampled:
                self._warn("Run a full generation before exporting")
                return
            dialog = ExportDialog(
                self.result, self.state, self.session.last_directory, self
            )
            if dialog.exec() != dialog.DialogCode.Accepted:
                return
            self.session.last_directory = dialog.destination.text()
            self.session.save()
            base_folder = Path(dialog.destination.text()).expanduser()
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                written = ExportService().export(
                    self.result, self.state, dialog.options()
                )
            except SeqModellerError as exc:
                self._show_error(str(exc))
                return
            finally:
                QApplication.restoreOverrideCursor()

        self.statusBar().showMessage(f"Exported {len(written)} file(s)")
        message = QMessageBox(self)
        message.setIcon(QMessageBox.Icon.Information)
        message.setText("Export complete")
        message.setInformativeText(f"{len(written)} file(s) written.")
        if written:
            open_button = message.addButton(
                "Open folder", QMessageBox.ButtonRole.ActionRole
            )
            message.addButton(QMessageBox.StandardButton.Ok)
            message.exec()
            if message.clickedButton() is open_button:
                QDesktopServices.openUrl(
                    QUrl.fromLocalFile(str(base_folder))
                )
        else:
            message.exec()

    # ------------------------------------------------------------------
    # FASTA to FASTQ conversion
    # ------------------------------------------------------------------
    def _convert_fastq(self) -> None:
        if self._convert_running or self._running:
            return
        dialog = ConvertFastqDialog(self.session.last_directory, self)
        if dialog.exec() != dialog.DialogCode.Accepted:
            return
        self._convert_running = True
        self._update_actions()
        self.progress_overlay.start("Converting FASTA to FASTQ")
        self.progress_overlay.set_phase("Converting reads…")
        self._cancel_event = threading.Event()
        self._convert_thread = QThread(self)
        self._convert_worker = ConvertWorker(
            self.service.cli,
            dialog.input_path(),
            dialog.output_path(),
            dialog.spec().to_config(),
            dialog.molecule_key(),
            dialog.r2_path(),
            dialog.seed_value(),
            self._cancel_event,
        )
        self._convert_worker.moveToThread(self._convert_thread)
        self._convert_thread.started.connect(self._convert_worker.run)
        self._convert_worker.finished.connect(self._on_convert_finished)
        self._convert_worker.failed.connect(self._on_convert_failed)
        self._convert_worker.cancelled.connect(self._on_convert_cancelled)
        self._convert_worker.finished.connect(self._convert_thread.quit)
        self._convert_worker.failed.connect(self._convert_thread.quit)
        self._convert_worker.cancelled.connect(self._convert_thread.quit)
        self._convert_thread.finished.connect(self._on_convert_thread_finished)
        self._convert_thread.finished.connect(self._convert_worker.deleteLater)
        self._convert_thread.finished.connect(self._convert_thread.deleteLater)
        self._convert_thread.start()

    def _on_convert_finished(self, path: str) -> None:
        self.progress_overlay.finish()
        self.statusBar().showMessage(f"FASTQ written to {path}")
        message = QMessageBox(self)
        message.setIcon(QMessageBox.Icon.Information)
        message.setText("FASTQ conversion complete")
        message.setInformativeText(path)
        open_button = message.addButton(
            "Open folder", QMessageBox.ButtonRole.ActionRole
        )
        message.addButton(QMessageBox.StandardButton.Ok)
        message.exec()
        if message.clickedButton() is open_button:
            QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(Path(path).expanduser().parent))
            )

    def _on_convert_failed(self, message: str) -> None:
        self.progress_overlay.finish()
        self._show_error(message)

    def _on_convert_cancelled(self) -> None:
        self.progress_overlay.finish()
        self.statusBar().showMessage("FASTQ conversion cancelled")

    def _on_convert_thread_finished(self) -> None:
        self._convert_running = False
        self._convert_thread = None
        self._convert_worker = None
        self._cancel_event = None
        self._update_actions()

    # ------------------------------------------------------------------
    # Config files
    # ------------------------------------------------------------------
    def _sync_mode_combo(self) -> None:
        with block_signals(self.mode_combo):
            index = self.mode_combo.findData(self.state.mode)
            self.mode_combo.setCurrentIndex(max(0, index))

    def _mode_combo_changed(self, *_args) -> None:
        mode = str(self.mode_combo.currentData() or MODE_RANDOM)
        if mode == self.state.mode:
            return
        self._start_new_experiment(mode, force=False)

    def _start_new_experiment(self, mode: str, *, force: bool = True) -> None:
        if mode == self.state.mode and not force:
            return
        has_content = bool(
            self.state.batches
            or self.state.reference.batches
            or self.state.groups
            or self.state.dirty
            or self.result is not None
        )
        if has_content:
            label = (
                "synthetic alignment"
                if mode == MODE_ALIGNMENT
                else "random sequence"
            )
            reply = QMessageBox.question(
                self,
                "Start new experiment",
                f"Start a new {label} experiment? The current experiment will be replaced.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                self._sync_mode_combo()
                return
        settings = copy.deepcopy(self.state.settings)
        new_state = (
            self._new_alignment_state() if mode == MODE_ALIGNMENT else self._new_random_state()
        )
        new_state.settings = settings
        self.state = new_state
        self._reset_compositions_for_molecule()
        self.result = None
        self.cohort_result = None
        self._current_sample_id = ""
        self._stale = True
        self._revision += 1
        self._preview_seed = random.randrange(1, 2_000_000_000)
        self.last_seed_label.setText("")
        self.insight.clear("Generate a preview to explore results.")
        self.results.clear()
        self.stale_banner.setText("")
        self._refresh_all()
        if self.state.settings.auto_preview:
            self._preview_timer.start(300)

    def _new_experiment(self) -> None:
        item, accepted = QInputDialog.getItem(
            self,
            "New experiment",
            "Experiment type:",
            ["Random sequences", "Synthetic alignments"],
            0,
            False,
        )
        if not accepted:
            return
        self._start_new_experiment(
            MODE_ALIGNMENT if item == "Synthetic alignments" else MODE_RANDOM,
            force=True,
        )

    def _open_config(self) -> None:
        if not self._confirm_discard():
            return
        path, _selected = QFileDialog.getOpenFileName(
            self,
            "Open configuration",
            self.session.last_directory,
            "JSON files (*.json);;All files (*)",
        )
        if path:
            self._load_config(Path(path), None)

    def _open_recent(self, path: str) -> None:
        if not self._confirm_discard():
            return
        entry = self.session.find(path)
        self._load_config(Path(path), entry)

    def _load_config(self, path: Path, entry: RecentFile | None) -> None:
        try:
            raw = read_json(path)
            is_document = (
                isinstance(raw, dict) and "config" in raw and "mode" in raw
            )
            if is_document:
                state, _issues = state_from_document(raw)
            else:
                state, _issues = config_to_state(raw)
        except (ConfigFormatError, OutputError, SeqModellerError) as exc:
            self._show_error(str(exc))
            return
        if not is_document or not state.name or state.name == "Untitled experiment":
            state.name = Path(path).stem
        if (
            state.is_alignment
            and state.reference.source == "fasta"
            and state.reference.path
            and not Path(state.reference.path).expanduser().is_absolute()
        ):
            state.reference.path = str(
                (path.parent / state.reference.path).expanduser().resolve()
            )
        state.current_config_path = str(path.resolve())
        state.dirty = False
        self.state = state
        self.session.last_directory = str(path.parent)
        self.session.add_recent(path)
        self._update_recent_menu()
        self.result = None
        self.cohort_result = None
        self._current_sample_id = ""
        self.last_seed_label.setText("")
        self.insight.clear("Generate a preview to explore results.")
        self.stale_banner.setText("")
        self.results.clear()
        self._refresh_all()
        self.statusBar().showMessage(f"Opened {path}")

    def _save_config(self, force_dialog: bool = False) -> bool:
        issues = validate_experiment(self.state)
        if has_errors(issues):
            self._show_issues(issues, "Cannot save invalid configuration")
            return False
        path_text = self.state.current_config_path or ""
        if force_dialog or not path_text:
            suggested = str(
                Path(self.session.last_directory)
                / f"{self.state.name.replace(' ', '_') or 'experiment'}_config.json"
            )
            path_text, _selected = QFileDialog.getSaveFileName(
                self, "Save configuration", suggested, "JSON files (*.json)"
            )
            if not path_text:
                return False
        path = Path(path_text)
        if path.suffix.lower() != ".json":
            path = path.with_suffix(".json")
        try:
            atomic_write_json(path, state_to_saved_config(self.state))
        except OutputError as exc:
            self._show_error(str(exc))
            return False
        self.state.current_config_path = str(path.resolve())
        self.state.dirty = False
        self.session.last_directory = str(path.parent)
        self.session.add_recent(path)
        self._update_recent_menu()
        self._update_title()
        self.statusBar().showMessage(f"Saved {path}")
        return True

    def _confirm_discard(self) -> bool:
        if not self.state.dirty:
            return True
        reply = QMessageBox.question(
            self,
            "Unsaved changes",
            "Save the current experiment before continuing?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if reply == QMessageBox.StandardButton.Save:
            return self._save_config()
        return reply == QMessageBox.StandardButton.Discard

    # ------------------------------------------------------------------
    # Misc
    # ------------------------------------------------------------------
    def _about(self) -> None:
        try:
            version = self.service.cli.version()
        except SeqModellerError:
            version = "not available"
        AboutDialog(app_version(), version, self).exec()

    def _show_issues(self, issues, title: str) -> None:
        QMessageBox.warning(self, title, format_issues(issues))

    def _show_error(self, message: str) -> None:
        QMessageBox.critical(self, "Error", message)

    def _warn(self, message: str) -> None:
        QMessageBox.warning(self, "Warning", message)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._position_progress_overlay()

    def _position_progress_overlay(self) -> None:
        if not hasattr(self, "progress_overlay"):
            return
        central = self.centralWidget()
        if central is None:
            return
        x = max(8, central.width() - self.progress_overlay.width() - 16)
        y = self.insight.height() + self.stale_banner.height() + 12
        self.progress_overlay.move(x, y)
        self.progress_overlay.raise_()

    def closeEvent(self, event) -> None:
        if self._running:
            reply = QMessageBox.question(
                self,
                "Generation in progress",
                "A generation is running. Cancel it and exit?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._pending_close = True
            self._cancel_run()
            event.ignore()
            return
        if not self._confirm_discard():
            event.ignore()
            return
        self._save_draft()
        self.session.save()
        event.accept()
