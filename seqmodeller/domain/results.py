"""Result models shared by services and the UI."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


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
    random_report: RandomReport | None = None
    alignment_report: AlignmentReport | None = None
    sequences: list[SequenceInfo] = field(default_factory=list)
    summary: SummaryStats = field(default_factory=SummaryStats)

    @property
    def is_alignment(self) -> bool:
        return self.mode == "alignment"

    @property
    def sequences_file(self) -> Path | None:
        return self.queries_path or self.fasta_path
