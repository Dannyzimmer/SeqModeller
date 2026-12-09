from __future__ import annotations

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
        "G1 · 5 seq",
        "FASTQ · off",
    ]
    window.sidebar.setCurrentRow(1)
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
