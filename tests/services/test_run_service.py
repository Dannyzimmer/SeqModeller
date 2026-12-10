from __future__ import annotations

import json
import sys
import threading

from seqmodeller.domain.fastq import FastqSpec
from seqmodeller.domain.models import (
    MODE_ALIGNMENT,
    SAMPLE_SEED_INDEPENDENT,
    AnnotationSpec,
    AppState,
    SampleSpec,
)
from seqmodeller.errors import GenerationCancelled
from seqmodeller.services.analytics import load_aligned_fasta
from seqmodeller.services.annotation_reader import read_annotations
from seqmodeller.services.cohort import read_samples_csv, write_samples_csv
from seqmodeller.services.exporter import (
    CohortExportOptions,
    ExportOptions,
    ExportService,
)
from seqmodeller.services.fastamodeller_cli import FastamodellerCli
from seqmodeller.services.fastq_analytics import analyze_fastq, iter_fastq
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
        cycles=25,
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
        cycles=20,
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
        {"cycles": 4, "quality": {"mode": "constant", "value": 30}},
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


def make_cohort_state() -> AppState:
    state = make_alignment_state()
    state.settings.seed = 11
    state.name = "Cohort"
    state.samples = [
        SampleSpec(
            "patient_01",
            {"G1": 4},
            metadata={"sample": "Patient A", "condition": "tumor"},
        ),
        SampleSpec(
            "patient_02",
            {"G1": 2},
            metadata={"sample": "Patient B", "condition": "normal"},
        ),
    ]
    return state


def test_cohort_reuses_reference_and_varies_counts(tmp_path):
    service = RunService(fastq_cli(), WorkspaceManager(tmp_path / "cache"))
    state = make_cohort_state()
    cohort = service.run_cohort(state)
    assert len(cohort.samples) == 2
    assert cohort.reference_path is not None and cohort.reference_path.exists()
    assert cohort.samples[0].genome_path == cohort.samples[1].genome_path
    assert cohort.samples[0].sample_id == "patient_01"
    assert cohort.samples[0].summary.total_sequences == 4
    assert cohort.samples[1].summary.total_sequences == 2
    assert cohort.reference_seed == 11
    assert cohort.config_path is not None and cohort.config_path.exists()
    assert cohort.manifest_path is not None and cohort.manifest_path.exists()
    manifest = json.loads(cohort.manifest_path.read_text(encoding="utf-8"))
    assert manifest["reference_seed"] == 11
    assert manifest["samples"][0]["sample_id"] == "patient_01"
    assert (cohort.workspace / "samples.csv").exists()


def test_cohort_independent_seeds_and_fastq(tmp_path):
    service = RunService(fastq_cli(), WorkspaceManager(tmp_path / "cache"))
    state = make_cohort_state()
    state.sample_seed_mode = SAMPLE_SEED_INDEPENDENT
    state.fastq = FastqSpec(enabled=True, cycles=20)
    cohort = service.run_cohort(state)
    assert cohort.samples[0].seed != cohort.samples[1].seed
    for result in cohort.samples:
        assert result.fastq_r1_path is not None
        assert result.fastq_r1_path.exists()
        assert result.fastq_stats is not None
        assert result.fastq_stats.read_count > 0


def test_cohort_export_writes_manifest_and_sample_configs(tmp_path):
    service = RunService(fastq_cli(), WorkspaceManager(tmp_path / "cache"))
    state = make_cohort_state()
    cohort = service.run_cohort(state)
    destination = tmp_path / "export"
    written = ExportService().export_cohort(
        cohort,
        state,
        CohortExportOptions(
            destination=destination,
            prefix="cohort",
            write_stats=True,
            write_checksums=True,
        ),
        engine_version="1.4.0",
    )
    root = destination / "cohort"
    assert (root / "reference.fasta").exists()
    assert (root / "samples.csv").exists()
    assert (root / "manifest.json").exists()
    assert (root / "cohort_config.json").exists()
    assert (root / "samples" / "patient_01" / "patient_01.fasta").exists()
    assert (root / "samples" / "patient_02" / "patient_02_report.txt").exists()
    config = json.loads(
        (root / "samples" / "patient_01" / "patient_01_config.json").read_text(
            encoding="utf-8"
        )
    )
    assert config["groups"][0]["count"] == 4
    assert config["seed"] == cohort.samples[0].seed
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["samples"][0]["counts"]["G1"] == 4
    assert manifest["samples"][1]["counts"]["G1"] == 2
    assert manifest["samples"][0]["checksums"]
    assert written


def test_sample_sheet_roundtrip(tmp_path):
    state = make_cohort_state()
    path = tmp_path / "samples.csv"
    write_samples_csv(state, path)
    samples, errors = read_samples_csv(path, ["G1"])
    assert not errors
    assert [sample.sample_id for sample in samples] == ["patient_01", "patient_02"]
    assert samples[0].group_counts["G1"] == 4
    assert samples[0].metadata["condition"] == "tumor"


def test_cohort_cancelled_before_start(tmp_path):
    service = RunService(fastq_cli(), WorkspaceManager(tmp_path / "cache"))
    state = make_cohort_state()
    cancel = threading.Event()
    cancel.set()
    try:
        service.run_cohort(state, cancel_event=cancel)
    except GenerationCancelled:
        pass
    else:
        raise AssertionError("run_cohort should honour a pre-set cancel event")


def test_cohort_document_pins_resolved_reference_seed(tmp_path):
    service = RunService(fastq_cli(), WorkspaceManager(tmp_path / "cache"))
    state = make_cohort_state()
    state.settings.seed = None
    cohort = service.run_cohort(state)
    assert cohort.reference_seed >= 0
    document = json.loads(cohort.config_path.read_text(encoding="utf-8"))
    assert document["config"]["seed"] == cohort.reference_seed
    manifest = json.loads(cohort.manifest_path.read_text(encoding="utf-8"))
    assert manifest["config"]["seed"] == cohort.reference_seed


def test_fastq_paired_adapter_read_through(tmp_path):
    service = RunService(fastq_cli(), WorkspaceManager(tmp_path / "cache"))
    state = make_random_state()
    state.batches["TEST"].generate = 1
    state.batches["TEST"].min_len = 20
    state.batches["TEST"].max_len = 20
    state.fastq = FastqSpec(
        enabled=True,
        paired_end=True,
        cycles=10,
        insert_min=6,
        insert_max=6,
        insert_mean=6,
        adapter_3prime="AGATCGGAAG",
    )
    result = service.run(state, sampled=False)
    stats = result.fastq_stats
    assert stats is not None
    assert stats.cycles == 10
    assert stats.adapter_3prime == "AGATCGGAAG"
    assert stats.adapter_readthrough_reads == 2
    assert result.fastq_r1_path is not None and result.fastq_r2_path is not None
    r1 = list(iter_fastq(result.fastq_r1_path))[0]
    r2 = list(iter_fastq(result.fastq_r2_path))[0]
    assert len(r1[1]) == 10 and len(r2[1]) == 10
    assert r1[1].endswith("AGAT")
    assert r2[1].endswith("CTTC")
    assert "[adapter_readthrough=true]" in r1[0]
    assert "[cycles=10]" in r1[0]
    assert result.fastq_stats.reads[0].adapter_readthrough is True
    assert result.fastq_stats.reads[0].cycles == 10


def test_fastq_single_end_adapter_read_through(tmp_path):
    service = RunService(fastq_cli(), WorkspaceManager(tmp_path / "cache"))
    state = make_random_state()
    state.batches["TEST"].generate = 1
    state.batches["TEST"].min_len = 8
    state.batches["TEST"].max_len = 8
    state.fastq = FastqSpec(
        enabled=True,
        cycles=10,
        adapter_3prime="AGATCGGAAG",
    )
    result = service.run(state, sampled=False)
    stats = result.fastq_stats
    assert stats is not None
    assert stats.adapter_readthrough_reads == 1
    assert result.fastq_r1_path is not None
    record = list(iter_fastq(result.fastq_r1_path))[0]
    assert len(record[1]) == 10
    assert record[1].endswith("AG")
    assert "[adapter_readthrough=true]" in record[0]


def test_fastq_conversion_with_cycles_and_adapter(tmp_path):
    cli = fastq_cli()
    source = tmp_path / "input.fasta"
    source.write_text(">SEQ1\nACGTAC\n", encoding="utf-8")
    output = tmp_path / "converted.fastq"
    cli.convert_fastq(
        source,
        output,
        {
            "cycles": 10,
            "adapter_3prime": "AGATCGGAAG",
            "quality": {"mode": "constant", "value": 30},
        },
        molecule="dna",
        seed=1,
    )
    stats = analyze_fastq(output, cycles=10, adapter_3prime="AGATCGGAAG")
    assert stats.adapter_readthrough_reads == 1
    record = list(iter_fastq(output))[0]
    assert len(record[1]) == 10
    assert record[1].endswith("AGAT")


def test_alignment_run_generates_reference_annotations(tmp_path):
    service = RunService(fastq_cli(), WorkspaceManager(tmp_path / "cache"))
    state = make_alignment_state()
    state.annotations = AnnotationSpec(gff3=True, gtf=True)
    result = service.run(state, sampled=False)
    assert result.gff_path is not None and result.gff_path.exists()
    assert result.gtf_path is not None and result.gtf_path.exists()
    gff_text = result.gff_path.read_text(encoding="utf-8")
    assert gff_text.startswith("##gff-version 3")
    assert "ID=gene:G1" in gff_text
    assert "n_queries" not in gff_text
    assert "sequence-region chr10001" in gff_text
    features = read_annotations(result.gff_path, result.gtf_path)
    assert len(features) == 3
    assert {feature.feature_type for feature in features} == {
        "gene",
        "mRNA",
        "exon",
    }


def test_cohort_generates_one_reference_annotation(tmp_path):
    service = RunService(fastq_cli(), WorkspaceManager(tmp_path / "cache"))
    state = make_cohort_state()
    state.annotations = AnnotationSpec(gff3=True, gtf=True)
    cohort = service.run_cohort(state)
    assert cohort.gff_path is not None and cohort.gff_path.exists()
    assert cohort.gtf_path is not None and cohort.gtf_path.exists()
    assert "n_queries" not in cohort.gff_path.read_text(encoding="utf-8")
    for result in cohort.samples:
        assert result.gff_path is None
        assert result.gtf_path is None
        assert not list(result.workspace.rglob("*.gff3"))
        assert not list(result.workspace.rglob("*.gtf"))
    assert len(read_annotations(cohort.gff_path, cohort.gtf_path)) == 3


def test_cohort_export_writes_reference_annotation_once(tmp_path):
    service = RunService(fastq_cli(), WorkspaceManager(tmp_path / "cache"))
    state = make_cohort_state()
    state.annotations = AnnotationSpec(gff3=True, gtf=True)
    cohort = service.run_cohort(state)
    destination = tmp_path / "export_annotations"
    ExportService().export_cohort(
        cohort,
        state,
        CohortExportOptions(destination=destination, prefix="cohort"),
        engine_version=service.cli.version(),
    )
    root = destination / "cohort"
    assert (root / "reference.gff3").exists()
    assert (root / "reference.gtf").exists()
    assert not list((root / "samples").rglob("*.gff3"))
    assert not list((root / "samples").rglob("*.gtf"))
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["annotations"]["gff3"] == "reference.gff3"
    assert manifest["annotations"]["gtf"] == "reference.gtf"
    assert manifest["annotations"]["seed"] == cohort.reference_seed
