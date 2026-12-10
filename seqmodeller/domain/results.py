"""Result models shared by services and the UI."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .fastq import FastqSpec


@dataclass
class RandomBatchStats:
    base_id: str
    sequence_num: int = 0
    ave_len: float = 0.0
    sd_len: float = 0.0
    ambiguous_fraction: float = 0.0
    gc: float | None = None
    composition: dict[str, float] = field(default_factory=dict)
    inserts: list[tuple] = field(default_factory=list)
    repeats: list[tuple] = field(default_factory=list)


@dataclass
class RandomReport:
    seed: int = 0
    batches: list[RandomBatchStats] = field(default_factory=list)


@dataclass
class AlignmentSequenceStats:
    identifier: str
    group: str
    locus: str
    length: int = 0
    aligned_length: int = 0
    identity: float = 0.0
    gap_rate: float = 0.0
    deletions: int = 0
    insertions: int = 0
    gap_runs: int = 0
    gap_min: int = 0
    gap_mean: float = 0.0
    gap_max: int = 0


@dataclass
class AlignmentGroupStats:
    group_id: str
    locus: str = ""
    sequence_count: int = 0
    region_length: int = 0
    alignment_length: int = 0
    identity_target: float = 0.0
    identity_observed: float = 0.0
    gap_rate_target: float = 0.0
    gap_rate_observed: float = 0.0
    variable_positions_target: float = 0.0
    variable_positions_observed: float = 0.0
    gap_runs: int = 0
    deletions: int = 0
    insertions: int = 0
    gap_min: int = 0
    gap_mean: float = 0.0
    gap_max: int = 0
    sequences: list[AlignmentSequenceStats] = field(default_factory=list)


@dataclass
class AlignmentReport:
    seed: int = 0
    groups: list[AlignmentGroupStats] = field(default_factory=list)

    def group(self, group_id: str) -> AlignmentGroupStats | None:
        for group in self.groups:
            if group.group_id == group_id:
                return group
        return None


@dataclass
class SequenceInfo:
    identifier: str
    description: str
    length: int
    group: str = ""
    locus: str = ""
    gc: float | None = None
    offset: int = 0
    header_offset: int = 0


@dataclass
class SummaryStats:
    total_sequences: int = 0
    total_bases: int = 0
    mean_length: float = 0.0
    sd_length: float = 0.0
    composition: dict[str, float] = field(default_factory=dict)
    gc: float | None = None
    ambiguous_fraction: float = 0.0


@dataclass
class FastqReadInfo:
    """A single FASTQ record kept for the read inspector."""

    identifier: str
    description: str = ""
    sequence: str = ""
    quality: str = ""
    read_number: int = 1
    mean_quality: float = 0.0
    min_quality: int = 0
    simulated_errors: bool = False
    pair_index: int = 0
    fragment_start: int | None = None
    fragment_end: int | None = None
    group: str = ""
    cycles: int | None = None
    adapter_readthrough: bool = False


@dataclass
class FastqStats:
    """Aggregated, streaming statistics for a FASTQ run."""

    read_count: int = 0
    read_count_r1: int = 0
    read_count_r2: int = 0
    paired: bool = False
    encoding: str = "phred+33"
    quality_offset: int = 33
    simulated_error_reads: int = 0
    mean_quality: float = 0.0
    min_quality: int = 0
    max_quality: int = 0
    cycles: int | None = None
    adapter_3prime: str = ""
    adapter_readthrough_reads: int = 0
    length_counts: dict[int, int] = field(default_factory=dict)
    quality_counts: dict[int, int] = field(default_factory=dict)
    quality_by_position: list[float] = field(default_factory=list)
    insert_sizes: list[int] = field(default_factory=list)
    reads: list[FastqReadInfo] = field(default_factory=list)
    truncated: bool = False

    @property
    def mean_length(self) -> float:
        total = sum(self.length_counts.values())
        if not total:
            return 0.0
        return sum(length * count for length, count in self.length_counts.items()) / total

    @property
    def mean_insert_size(self) -> float | None:
        if not self.insert_sizes:
            return None
        return sum(self.insert_sizes) / len(self.insert_sizes)


@dataclass
class AnnotationFeatureInfo:
    seqid: str
    feature_type: str
    start: int
    end: int
    strand: str = "+"
    group: str = ""
    locus: str = ""
    source: str = ""
    score: str = "."
    phase: str = "."
    attributes: dict[str, str] = field(default_factory=dict)


@dataclass
class RunResult:
    seed: int
    mode: str
    molecule: str
    sampled: bool
    workspace: Path
    queries_path: Path | None = None
    fasta_path: Path | None = None
    report_path: Path | None = None
    genome_path: Path | None = None
    aligned_dir: Path | None = None
    config_path: Path | None = None
    aligned_files: dict[str, Path] = field(default_factory=dict)
    gff_path: Path | None = None
    gtf_path: Path | None = None
    random_report: RandomReport | None = None
    alignment_report: AlignmentReport | None = None
    sequences: list[SequenceInfo] = field(default_factory=list)
    summary: SummaryStats = field(default_factory=SummaryStats)
    fastq_r1_path: Path | None = None
    fastq_r2_path: Path | None = None
    fastq: FastqSpec | None = None
    fastq_stats: FastqStats | None = None
    sample_id: str = ""
    sample_name: str = ""
    sample_metadata: dict[str, str] = field(default_factory=dict)
    sample_group_counts: dict[str, int] = field(default_factory=dict)

    @property
    def has_fastq(self) -> bool:
        return self.fastq_stats is not None

    @property
    def is_alignment(self) -> bool:
        return self.mode == "alignment"

    @property
    def sequences_file(self) -> Path | None:
        return self.queries_path or self.fasta_path


@dataclass
class CohortRunResult:
    """Result of generating every enabled sample of an alignment cohort."""

    reference_seed: int
    reference_path: Path | None
    workspace: Path
    samples: list[RunResult] = field(default_factory=list)
    config_path: Path | None = None
    manifest_path: Path | None = None
    gff_path: Path | None = None
    gtf_path: Path | None = None
    sampled: bool = False
    sample_seed_mode: str = "shared"

    @property
    def is_cohort(self) -> bool:
        return True

    @property
    def total_sequences(self) -> int:
        return sum(result.summary.total_sequences for result in self.samples)

    @property
    def total_reads(self) -> int:
        return sum(
            result.fastq_stats.read_count
            for result in self.samples
            if result.fastq_stats is not None
        )

    def sample(self, sample_id: str) -> RunResult | None:
        for result in self.samples:
            if result.sample_id == sample_id:
                return result
        return None
