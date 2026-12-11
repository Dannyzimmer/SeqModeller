from __future__ import annotations

import json

from PyQt6.QtWidgets import QMessageBox

from seqmodeller.domain.models import MODE_ALIGNMENT
from seqmodeller.domain.serialization import config_for_state
from seqmodeller.services.session import SessionStore
from seqmodeller.ui.main_window import MainWindow


class FakeCli:
    def version(self) -> str:
        return "1.3.0"

    def catalog(self, path: str) -> dict:
        return {
            "count": 1,
            "total_length": 100,
            "contigs": [{"name": "chr1", "length": 100}],
        }


class FakeService:
    cli = FakeCli()

    def validate(self, state) -> str:
        return "Configuration is valid"

    def run(self, state, sampled=False, preview_seed=None, cancel_event=None):
        raise AssertionError("Not used in these tests")


def _patch_questions(monkeypatch):
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args, **kwargs: QMessageBox.StandardButton.Yes,
    )
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        lambda *args, **kwargs: QMessageBox.StandardButton.Ok,
    )
    monkeypatch.setattr(
        QMessageBox,
        "information",
        lambda *args, **kwargs: QMessageBox.StandardButton.Ok,
    )
    monkeypatch.setattr(
        QMessageBox,
        "critical",
        lambda *args, **kwargs: QMessageBox.StandardButton.Ok,
    )


def test_random_editor_updates_state(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    batch = window.state.batches["SEQ"]
    window.batch_editor.generate.setValue(25_000)
    window.batch_editor.min_len.setValue(10)
    window.batch_editor.max_len.setValue(30_000)
    assert batch.generate == 25_000
    assert batch.min_len == 10
    assert batch.max_len == 30_000
    window.state.dirty = False
    window.close()


def test_alignment_editor_and_sidebar(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    window.state = window._new_alignment_state()
    window._refresh_all()
    assert window.state.mode == MODE_ALIGNMENT
    assert [window.sidebar.item(i).text() for i in range(window.sidebar.count())] == [
        "Reference",
        "Samples · 0",
        "G1 · 5 seq",
        "Annotations · off",
        "FASTQ · off",
    ]
    window.sidebar.setCurrentRow(2)
    assert window.editor_stack.currentWidget() is window.group_editor
    window.group_editor.count.setValue(2)
    assert window.state.groups[0].count == 2
    window.state.dirty = False
    window.close()


def test_save_and_reload_config(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    window.batch_editor.generate.setValue(7)
    path = tmp_path / "saved.json"
    window.state.current_config_path = str(path)
    assert window._save_config()
    assert path.exists()
    saved = config_for_state(window.state)
    assert saved["sequences"][0]["generate"] == 7

    window.state.dirty = True
    window._load_config(path, None)
    assert list(window.state.batches) == ["SEQ"]
    assert window.state.batches["SEQ"].generate == 7
    window.state.dirty = False
    window.close()


def test_remove_batch(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    assert len(window.state.batches) == 1
    window._current_sidebar = ("batch", "SEQ")
    window._remove_item()
    assert window.state.batches == {}
    window.state.dirty = False
    window.close()


def test_molecule_change_resets_composition(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    window.molecule_combo.setCurrentIndex(window.molecule_combo.findData("rna"))
    composition = window.state.batches["SEQ"].composition
    assert window.state.settings.molecule == "rna"
    assert set(composition) == {"A", "C", "G", "U"}
    assert "T" not in composition

    window.molecule_combo.setCurrentIndex(window.molecule_combo.findData("protein"))
    composition = window.state.batches["SEQ"].composition
    from seqmodeller.domain.molecules import PROTEIN

    assert set(composition) == set(PROTEIN.canonical)
    window.state.dirty = False
    window.close()


def test_alignment_tab_is_visible_only_for_alignment_mode(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    assert not window.results.isTabVisible(window.results.alignment_index)
    window._start_new_experiment("alignment", force=True)
    assert window.results.isTabVisible(window.results.alignment_index)
    window.state.dirty = False
    window.close()


def test_insight_strip_keeps_fixed_height(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    height = window.insight.height()
    window.insight.clear()
    assert window.insight.height() == height
    assert window.stale_banner.height() == 20
    window.state.dirty = False
    window.close()


def test_generation_parameters_have_help(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    from seqmodeller.ui.widgets import InfoButton

    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    assert "alphabet" in window.molecule_combo.toolTip().lower()
    assert window.batch_editor.generate.toolTip()
    assert window.batch_editor.min_len.toolTip()
    assert window.seed_edit.toolTip()
    assert len(window.findChildren(InfoButton)) >= 8
    window.state.dirty = False
    window.close()


def test_reference_fasta_row_is_hidden_when_generating(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    window.state = window._new_alignment_state()
    window._refresh_all()
    window.sidebar.setCurrentRow(0)
    editor = window.reference_editor
    editor.source.setCurrentIndex(editor.source.findData("generate"))
    assert editor.path_container.isHidden()
    editor.source.setCurrentIndex(editor.source.findData("fasta"))
    assert not editor.path_container.isHidden()
    window.state.dirty = False
    window.close()


def test_fastq_editor_toggles_state(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    labels = [window.sidebar.item(i).text() for i in range(window.sidebar.count())]
    row = labels.index("FASTQ · off")
    window.sidebar.setCurrentRow(row)
    assert window.editor_stack.currentWidget() is window.fastq_editor
    window.fastq_editor.enable.setChecked(True)
    assert window.state.fastq.enabled
    assert window.fastq_badge.text() == "FASTQ R1"
    window.fastq_editor.layout_combo.setCurrentIndex(
        window.fastq_editor.layout_combo.findData("paired")
    )
    assert window.state.fastq.paired_end
    assert not window.fastq_editor.paired_container.isHidden()
    assert window.fastq_badge.text() == "FASTQ R1/R2"
    window.molecule_combo.setCurrentIndex(window.molecule_combo.findData("protein"))
    assert not window.state.fastq.enabled
    assert window.fastq_badge.text() == "No FASTQ"
    window.state.dirty = False
    window.close()


def test_reads_tab_is_visible_with_fastq_stats(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    from seqmodeller.domain.results import FastqStats, RunResult

    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    result = RunResult(
        seed=1,
        mode="random",
        molecule="dna",
        sampled=False,
        workspace=tmp_path,
        fastq_stats=FastqStats(read_count=2, read_count_r1=2, mean_quality=30.0),
    )
    window.results.set_result(result)
    assert window.results.isTabVisible(window.results.reads_index)
    window.results.clear()
    assert not window.results.isTabVisible(window.results.reads_index)
    window.state.dirty = False
    window.close()


def test_generated_reference_contigs_fill_locus(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    window.state = window._new_alignment_state()
    window.state.rename_batch("chr1", "synthetic_genome", reference=True)
    window.state.reference.batches["synthetic_genome"].generate = 2
    window.state.groups[0].use_locus = True
    window._refresh_all()
    labels = [window.sidebar.item(i).text() for i in range(window.sidebar.count())]
    row = next(i for i, label in enumerate(labels) if label.startswith("G1"))
    window.sidebar.setCurrentRow(row)
    combo = window.group_editor.contig
    items = [combo.itemText(i) for i in range(combo.count())]
    assert "synthetic_genome0001" in items
    assert "synthetic_genome0002" in items
    assert "synthetic_genome" not in items

    combo.setCurrentText("synthetic_genome0002")
    assert window.state.groups[0].locus_contig == "synthetic_genome0002"
    window.id_padding.setValue(2)
    assert window.state.groups[0].locus_contig == "synthetic_genome02"
    window.state.dirty = False
    window.close()


def test_locus_fields_hide_when_irrelevant(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    window.state = window._new_alignment_state()
    window._refresh_all()
    labels = [window.sidebar.item(i).text() for i in range(window.sidebar.count())]
    row = next(i for i, label in enumerate(labels) if label.startswith("G1"))
    window.sidebar.setCurrentRow(row)
    editor = window.group_editor

    editor.use_locus.setChecked(False)
    assert not editor.region_row.isHidden()
    assert editor.region_label.isHidden() is False
    assert editor.contig_row.isHidden()
    assert editor.contig_label.isHidden()
    assert editor.locus_row.isHidden()
    assert editor.locus_label.isHidden()

    editor.use_locus.setChecked(True)
    assert editor.region_row.isHidden()
    assert editor.region_label.isHidden()
    assert not editor.contig_row.isHidden()
    assert not editor.contig_label.isHidden()
    assert not editor.locus_row.isHidden()
    assert not editor.locus_label.isHidden()
    window.state.dirty = False
    window.close()


def test_samples_editor_edits_counts_and_updates_cohort(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    window.state = window._new_alignment_state()
    window._refresh_all()
    labels = [window.sidebar.item(i).text() for i in range(window.sidebar.count())]
    window.sidebar.setCurrentRow(labels.index("Samples · 0"))
    assert window.editor_stack.currentWidget() is window.samples_editor
    editor = window.samples_editor
    editor._add_sample()
    assert len(window.state.samples) == 1
    assert window.sidebar.item(1).text() == "Samples · 1"
    assert window.generate_button.text() == "Generate cohort"
    assert not window.cohort_badge.isHidden()
    column = len(editor.FIXED_COLUMNS)
    item = editor.table.item(0, column)
    item.setText("7")
    assert window.state.samples[0].group_counts["G1"] == 7

    window.sidebar.setCurrentRow(labels.index("G1 · 5 seq"))
    assert window.editor_stack.currentWidget() is window.group_editor
    assert not window.group_editor.cohort_note.isHidden()
    assert window.group_editor.count_label.text() == "Default count"
    window.state.dirty = False
    window.close()


def test_cohort_results_tab_and_sample_switch(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    from seqmodeller.domain.results import CohortRunResult, RunResult, SummaryStats

    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    result_a = RunResult(
        seed=11,
        mode="alignment",
        molecule="dna",
        sampled=False,
        workspace=tmp_path,
        sample_id="sample_a",
        sample_name="Sample A",
        sample_metadata={"condition": "tumor"},
        sample_group_counts={"G1": 4},
        summary=SummaryStats(total_sequences=4),
    )
    result_b = RunResult(
        seed=11,
        mode="alignment",
        molecule="dna",
        sampled=False,
        workspace=tmp_path,
        sample_id="sample_b",
        sample_name="Sample B",
        sample_metadata={"condition": "normal"},
        sample_group_counts={"G1": 2},
        summary=SummaryStats(total_sequences=2),
    )
    cohort = CohortRunResult(
        reference_seed=11,
        reference_path=None,
        workspace=tmp_path,
        samples=[result_a, result_b],
    )
    window._on_cohort_finished(cohort)
    assert window.results.isTabVisible(window.results.cohort_index)
    assert window.results.cohort.table.rowCount() == 2
    assert window.result is result_a
    window._select_sample("sample_b")
    assert window.result is result_b
    assert window._current_sample_id == "sample_b"
    window.state.dirty = False
    window.close()


def test_save_and_reload_cohort_config(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    window.state = window._new_alignment_state()
    window.state.samples = [window.state.new_sample("patient_01")]
    window.state.samples[0].metadata["condition"] = "tumor"
    window.state.samples[0].group_counts["G1"] = 4
    window._refresh_all()
    path = tmp_path / "cohort.json"
    window.state.current_config_path = str(path)
    assert window._save_config()
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["seqmodeller"]["samples"][0]["sample_id"] == "patient_01"

    window.state = window._new_random_state()
    window._refresh_all()
    window._load_config(path, None)
    assert window.state.is_cohort
    assert window.state.samples[0].sample_id == "patient_01"
    assert window.state.samples[0].metadata["condition"] == "tumor"
    assert window.state.samples[0].group_counts["G1"] == 4
    assert not window.cohort_badge.isHidden()
    window.state.dirty = False
    window.close()


def test_open_cohort_document_wrapper(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    from seqmodeller.domain.serialization import state_to_document

    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    state = window._new_alignment_state()
    state.samples = [state.new_sample("cohort_sample")]
    state.metadata = {"project": "demo"}
    path = tmp_path / "cohort_config.json"
    path.write_text(json.dumps(state_to_document(state)), encoding="utf-8")
    window._load_config(path, None)
    assert window.state.is_cohort
    assert window.state.samples[0].sample_id == "cohort_sample"
    assert window.state.metadata == {"project": "demo"}
    assert not window.cohort_badge.isHidden()
    window.state.dirty = False
    window.close()


def test_fastq_editor_cycles_and_adapter(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    labels = [window.sidebar.item(i).text() for i in range(window.sidebar.count())]
    window.sidebar.setCurrentRow(labels.index("FASTQ · off"))
    editor = window.fastq_editor
    editor.enable.setChecked(True)
    assert editor.adapter_row.isHidden()

    editor.split.setChecked(True)
    assert not editor.adapter_row.isHidden()
    editor.cycles.setValue(150)
    assert window.state.fastq.cycles == 150

    editor.insert_min.setValue(50)
    editor.layout_combo.setCurrentIndex(editor.layout_combo.findData("paired"))
    assert editor.insert_min.value() >= 150
    assert window.state.fastq.insert_min >= 150

    editor.adapter.setText("AGATCGGAAG")
    assert window.state.fastq.adapter_3prime == "AGATCGGAAG"
    editor.insert_min.setValue(100)
    assert window.state.fastq.insert_min == 100

    editor.adapter.setText("")
    assert window.state.fastq.adapter_3prime == ""
    assert editor.insert_min.value() >= 150

    editor.layout_combo.setCurrentIndex(editor.layout_combo.findData("single"))
    editor.split.setChecked(False)
    assert window.state.fastq.cycles is None
    assert window.state.fastq.adapter_3prime == ""
    assert editor.adapter_row.isHidden()
    window.state.dirty = False
    window.close()


def test_annotations_editor_toggles_formats(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    window.state = window._new_alignment_state()
    window._refresh_all()
    labels = [window.sidebar.item(i).text() for i in range(window.sidebar.count())]
    row = labels.index("Annotations · off")
    window.sidebar.setCurrentRow(row)
    editor = window.annotations_editor
    assert window.editor_stack.currentWidget() is editor
    assert editor.table.rowCount() == 1
    editor.gff3.setChecked(True)
    assert window.state.annotations.gff3 is True
    assert window.sidebar.item(row).text() == "Annotations · GFF3"
    editor.gtf.setChecked(True)
    assert window.state.annotations.gtf is True
    assert window.sidebar.item(row).text() == "Annotations · GFF3+GTF"
    window.state.dirty = False
    window.close()


def test_annotations_tab_shows_reference_features(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    window.state = window._new_alignment_state()
    gff = tmp_path / "reference.gff3"
    gff.write_text(
        "##gff-version 3\n"
        "##sequence-region chr10001 1 1000\n"
        "chr10001\tfastaModeller\tgene\t10\t30\t.\t+\t.\t"
        "ID=gene:G1;Name=G1;group=G1;locus=chr10001:10-30\n"
        "chr10001\tfastaModeller\tmRNA\t10\t30\t.\t+\t.\t"
        "ID=transcript:G1;Parent=gene:G1;group=G1\n"
        "chr10001\tfastaModeller\texon\t10\t30\t.\t+\t.\t"
        "ID=exon:G1;Parent=transcript:G1;group=G1\n",
        encoding="utf-8",
    )
    window.results.set_annotations(gff, None, 7, window.state.groups)
    assert window.results.isTabVisible(window.results.annotations_index)
    assert window.results.annotations.table.rowCount() == 3
    assert "3 gene" not in window.results.annotations.summary.text()
    assert "1 gene" in window.results.annotations.summary.text()
    window.state.dirty = False
    window.close()


def test_cohort_annotations_tab_uses_reference_file(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    from seqmodeller.domain.results import CohortRunResult, RunResult

    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    window.state = window._new_alignment_state()
    gff = tmp_path / "reference.gff3"
    gff.write_text(
        "##gff-version 3\n"
        "chr10001\tfastaModeller\tgene\t10\t30\t.\t+\t.\t"
        "ID=gene:G1;group=G1;locus=chr10001:10-30\n",
        encoding="utf-8",
    )
    result = RunResult(
        seed=7,
        mode="alignment",
        molecule="dna",
        sampled=False,
        workspace=tmp_path,
        sample_id="s1",
    )
    cohort = CohortRunResult(
        reference_seed=7,
        reference_path=None,
        workspace=tmp_path,
        samples=[result],
        gff_path=gff,
    )
    window._on_cohort_finished(cohort)
    assert window.results.isTabVisible(window.results.annotations_index)
    assert window.results.annotations.table.rowCount() == 1
    window.state.dirty = False
    window.close()


def test_cohort_completion_waits_for_thread_cleanup(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    from seqmodeller.domain.results import CohortRunResult, RunResult, SummaryStats

    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    window.state = window._new_alignment_state()
    sample = RunResult(
        seed=7,
        mode="alignment",
        molecule="dna",
        sampled=False,
        workspace=tmp_path,
        sample_id="s1",
        summary=SummaryStats(total_sequences=1),
    )
    cohort = CohortRunResult(
        reference_seed=7,
        reference_path=None,
        workspace=tmp_path,
        samples=[sample],
    )
    window._running = True
    window._current_run_sampled = False
    window.progress_overlay.start("test")
    window._on_cohort_finished(cohort)
    assert window.cohort_result is cohort
    assert not window.export_button.isEnabled()
    assert not window.progress_overlay.isHidden()

    window._on_thread_finished()
    assert window.export_button.isEnabled()
    assert window.progress_overlay.isHidden()
    assert window.statusBar().currentMessage().startswith("Cohort complete")
    window.state.dirty = False
    window.close()


def test_generate_button_is_available_during_preview(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    window._running = True
    window._current_run_sampled = True
    window._update_actions()
    assert window.generate_button.isEnabled()
    window._current_run_sampled = False
    window._update_actions()
    assert not window.generate_button.isEnabled()
    window.state.dirty = False
    window.close()


def test_generate_during_preview_queues_full_run(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    import threading

    from PyQt6.QtTest import QTest

    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    window._running = True
    window._current_run_sampled = True
    window._cancel_event = threading.Event()
    window._generate()
    assert window._pending_full_run is True
    assert window._cancel_event.is_set()

    scheduled = []
    monkeypatch.setattr(window, "_generate", lambda: scheduled.append(True))
    window._on_thread_finished()
    QTest.qWait(50)
    assert scheduled == [True]
    window.state.dirty = False
    window.close()


def test_export_is_ignored_while_running(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    window._running = True
    window.cohort_result = object()
    called = []
    monkeypatch.setattr(
        "seqmodeller.ui.main_window.CohortExportDialog",
        lambda *args, **kwargs: called.append(True),
    )
    window._export()
    assert not called
    assert "still finishing" in window.statusBar().currentMessage()
    window._running = False
    window.cohort_result = None
    window.state.dirty = False
    window.close()


def test_noop_name_and_seed_do_not_invalidate_results(qapp, tmp_path, monkeypatch):
    _patch_questions(monkeypatch)
    window = MainWindow(FakeService(), SessionStore(tmp_path / "session.json"), draft_path=tmp_path / "draft.json")
    window.auto_preview.setChecked(False)
    window.state.name = "Same name"
    window.name_edit.setText("Same name")
    revision = window._revision
    window._name_changed()
    assert window._revision == revision

    window.random_seed.setChecked(False)
    window.state.settings.seed = 5
    window.seed_edit.setText("5")
    revision = window._revision
    window._seed_value_changed()
    assert window._revision == revision
    window.state.dirty = False
    window.close()
