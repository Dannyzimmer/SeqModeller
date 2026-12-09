from __future__ import annotations

import sys

from seqmodeller.domain.fastq import FastqSpec
from seqmodeller.domain.models import MODE_ALIGNMENT, AppState
from seqmodeller.services.analytics import load_aligned_fasta
from seqmodeller.services.exporter import ExportOptions, ExportService
from seqmodeller.services.fastamodeller_cli import FastamodellerCli
from seqmodeller.services.fastq_analytics import analyze_fastq
from seqmodeller.services.report_parser import parse_report
from seqmodeller.services.run_service import RunService
from seqmodeller.services.workspace import WorkspaceManager


def fastq_cli() -> FastamodellerCli:
    """Use the local module so the FASTQ CLI options are available in tests."""
    return FastamodellerCli(command=[sys.executable, "-m", "fastamodeller"])


def make_random_state() -> AppState:
    state = AppState()
    state.settings.seed = 7
    batch = state.new_batch("TEST")
    batch.generate = 3
    batch.min_len = 10
    batch.max_len = 20
    state.add_batch(batch)
    return state


def make_alignment_state() -> AppState:
    state = AppState(mode=MODE_ALIGNMENT)
    state.settings.seed = 11
    reference = state.new_batch("chr1")
    reference.generate = 1
    reference.min_len = 3000
    reference.max_len = 3000
    state.reference.batches[reference.base_id] = reference
    group = state.new_group("G1")
    group.count = 2
    group.region_min = 100
    group.region_max = 150
    group.identity = 0.9
    group.gap_rate = 0.02
    group.gap_min = 1
    group.gap_max = 4
    group.gap_mean = 2.0
    group.variable_positions = 0.05
    state.add_group(group)
    return state


def test_random_run_and_export(tmp_path):
    service = RunService(FastamodellerCli(), WorkspaceManager(tmp_path / "cache"))
    result = service.run(make_random_state(), sampled=False)
    assert result.seed == 7
    assert result.summary.total_sequences == 3
    assert result.report_path is not None
    report = parse_report(result.report_path)
    assert getattr(report, "batches", [])
    destination = tmp_path / "export"
    written = ExportService().export(
        result,
        make_random_state(),
        ExportOptions(destination=destination, prefix="run", write_stats=True),
    )
    assert (destination / "run.fasta").exists()
    assert (destination / "run_report.txt").exists()
    assert (destination / "run_config.json").exists()
    assert (destination / "run_stats.csv").exists()
    assert written


def test_alignment_run_creates_report_and_alignment(tmp_path):
    service = RunService(FastamodellerCli(), WorkspaceManager(tmp_path / "cache"))
    state = make_alignment_state()
    result = service.run(state, sampled=False)
    assert result.is_alignment
    assert result.alignment_report is not None
    assert result.alignment_report.groups[0].group_id == "G1"
    assert "G1" in result.aligned_files
    rows = load_aligned_fasta(result.aligned_files["G1"])
    assert rows
    assert len({len(sequence) for _identifier, _description, sequence in rows}) == 1
    assert any("[reference=true]" in description for _id, description, _seq in rows)

    destination = tmp_path / "export_alignment"
    written = ExportService().export(
        result,
        state,
        ExportOptions(destination=destination, prefix="alignment"),
    )
    assert (destination / "alignment.fasta").exists()
    assert (destination / "alignment_report.txt").exists()
    assert (destination / "alignment_reference.fasta").exists()
    assert (destination / "alignment_config.json").exists()
    assert (destination / "aligned" / "G1.aligned.fa").exists()
    assert written


def test_catalog_cli(tmp_path):
    genome = tmp_path / "genome.fa"
    genome.write_text(">chr1\nACGT\n>chr2\nTTTT\n", encoding="utf-8")
    payload = FastamodellerCli().catalog(genome)
    assert payload["count"] == 2
    assert payload["contigs"][0] == {"name": "chr1", "length": 4}


def test_preview_seed_and_reference_cache(tmp_path):
    service = RunService(FastamodellerCli(), WorkspaceManager(tmp_path / "cache"))
    random_state = make_random_state()
    random_state.settings.seed = None
    random_result = service.run(random_state, sampled=True, preview_seed=99)
    assert random_result.seed == 99
    assert random_result.sampled

    alignment_state = make_alignment_state()
    alignment_state.settings.seed = None
    first = service.run(alignment_state, sampled=True, preview_seed=123)
    second = service.run(alignment_state, sampled=True, preview_seed=123)
    assert first.seed == 123
    assert second.seed == 123
    assert first.genome_path == second.genome_path
    assert first.genome_path is not None and first.genome_path.exists()


def test_alignment_preview_limit_is_ten():
    from seqmodeller.services.run_service import _sampled_alignment_config

    config = {
        "groups": [
            {
                "count": 50,
                "identity": 0.9,
                "variable_positions": 0.0,
            }
        ]
    }
    sampled = _sampled_alignment_config(config)
    assert sampled["groups"][0]["count"] == 10


def test_run_service_reports_progress(tmp_path):
    service = RunService(FastamodellerCli(), WorkspaceManager(tmp_path / "cache"))
    events = []
    service.run(
        make_random_state(),
        sampled=False,
        progress_callback=lambda done, total, phase: events.append((done, total, phase)),
    )
    assert events
    assert events[-1][0] == events[-1][1] == 3

    alignment_events = []
    service.run(
        make_alignment_state(),
        sampled=False,
        progress_callback=lambda done, total, phase: alignment_events.append(
            (done, total, phase)
        ),
    )
    phases = {phase for _done, _total, phase in alignment_events}
    assert "preparing_reference" in phases
    assert "generating_queries" in phases
    assert alignment_events[-1][0] == alignment_events[-1][1] == 2


def test_fastq_random_run_and_export(tmp_path):
    service = RunService(fastq_cli(), WorkspaceManager(tmp_path / "cache"))
    state = make_random_state()
    state.batches["TEST"].min_len = 60
    state.batches["TEST"].max_len = 60
    state.fastq = FastqSpec(
        enabled=True,
        read_length=25,
        quality_mode="constant",
        quality_value=30,
    )
    result = service.run(state, sampled=False)
    assert result.has_fastq
    assert result.fastq_r1_path is not None and result.fastq_r1_path.exists()
    assert result.fastq_r2_path is None
    stats = result.fastq_stats
    assert stats is not None
    assert stats.read_count_r1 > 0
    assert stats.read_count_r2 == 0
    assert stats.mean_quality == 30.0

    destination = tmp_path / "fastq_export"
    written = ExportService().export(
        result,
        state,
        ExportOptions(destination=destination, prefix="reads"),
    )
    assert (destination / "reads_R1.fastq").exists()
    assert not (destination / "reads_R2.fastq").exists()
    assert written


def test_fastq_alignment_paired_run(tmp_path):
    service = RunService(fastq_cli(), WorkspaceManager(tmp_path / "cache"))
    state = make_alignment_state()
    state.fastq = FastqSpec(
        enabled=True,
        paired_end=True,
        read_length=20,
        insert_min=40,
        insert_max=80,
        insert_mean=60.0,
        quality_mode="uniform",
        quality_min=20,
        quality_max=40,
    )
    result = service.run(state, sampled=False)
    assert result.has_fastq
    assert result.fastq_r1_path is not None and result.fastq_r2_path is not None
    assert result.fastq_r2_path.exists()
    stats = result.fastq_stats
    assert stats is not None
    assert stats.paired
    assert stats.read_count_r1 > 0
    assert stats.read_count_r2 == stats.read_count_r1
    assert stats.insert_sizes
    assert all(read.group == "G1" for read in stats.reads if read.group)


def test_fastq_conversion_from_fasta(tmp_path):
    cli = fastq_cli()
    source = tmp_path / "input.fasta"
    source.write_text(">SEQ1\nACGTACGTACGT\n", encoding="utf-8")
    output = tmp_path / "converted.fastq"
    cli.convert_fastq(
        source,
        output,
        {"read_length": 4, "quality": {"mode": "constant", "value": 30}},
        molecule="dna",
        seed=1,
    )
    assert output.exists()
    stats = analyze_fastq(output)
    assert stats.read_count == 3
    assert stats.length_counts == {4: 3}


def test_generated_reference_locus_uses_padded_contig(tmp_path):
    service = RunService(fastq_cli(), WorkspaceManager(tmp_path / "cache"))
    state = make_alignment_state()
    contig = state.generated_reference_contigs()[0]
    assert contig == "chr10001"
    group = state.groups[0]
    group.use_locus = True
    group.locus_contig = contig
    group.locus_start = 1
    group.locus_end = 100
    group.count = 1
    group.variable_positions = 0.0
    result = service.run(state, sampled=False)
    assert result.is_alignment
    assert result.alignment_report is not None
    assert result.alignment_report.groups[0].locus.startswith("chr10001:")
