"""Application state models.

The GUI keeps a single :class:`AppState` instance.  The state supports both
random sequence batches and synthetic alignments while keeping the presentation
layer free of business rules.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from .fastq import FastqSpec
from .molecules import DEFAULT_MOLECULE, Molecule, get_molecule

MODE_RANDOM = "random"
MODE_ALIGNMENT = "alignment"

SAMPLE_SEED_SHARED = "shared"
SAMPLE_SEED_INDEPENDENT = "independent"
SAMPLE_METADATA_KEYS = ("sample", "condition", "timepoint", "replica")


def derive_sample_seed(base_seed: int, sample_id: str) -> int:
    """Derive a stable, non-negative sample seed from a base seed."""
    digest = hashlib.sha256(f"{base_seed}:{sample_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big") % 2_147_483_647



@dataclass
class InsertSpec:
    total: int = 0
    min_split: int = 0
    max_split: int = 0
    ave_gap: float = 0.0
    sd_gap: float = 0.0
    mutation_rate: float = 0.0
    sequence: str = ""

    def copy(self) -> InsertSpec:
        return InsertSpec(
            total=self.total,
            min_split=self.min_split,
            max_split=self.max_split,
            ave_gap=self.ave_gap,
            sd_gap=self.sd_gap,
            mutation_rate=self.mutation_rate,
            sequence=self.sequence,
        )


@dataclass
class RepeatSpec:
    likelihood: float = 0.0
    pattern: str = ""
    pattern_min_reps: int = 1
    pattern_max_reps: int = 1

    def copy(self) -> RepeatSpec:
        return RepeatSpec(
            likelihood=self.likelihood,
            pattern=self.pattern,
            pattern_min_reps=self.pattern_min_reps,
            pattern_max_reps=self.pattern_max_reps,
        )


@dataclass
class SequenceBatch:
    base_id: str
    generate: int = 1
    min_len: int = 500
    max_len: int = 1000
    composition: dict[str, float] = field(default_factory=dict)
    repeats: list[RepeatSpec] = field(default_factory=list)
    inserts: list[InsertSpec] = field(default_factory=list)

    def copy(self) -> SequenceBatch:
        return SequenceBatch(
            base_id=self.base_id,
            generate=self.generate,
            min_len=self.min_len,
            max_len=self.max_len,
            composition=dict(self.composition),
            repeats=[repeat.copy() for repeat in self.repeats],
            inserts=[insert.copy() for insert in self.inserts],
        )


@dataclass
class AlignmentGroup:
    group_id: str
    count: int = 5
    region_min: int = 1000
    region_max: int = 2000
    use_locus: bool = False
    locus_contig: str = ""
    locus_start: int = 1
    locus_end: int = 1000
    identity: float = 0.95
    gap_rate: float = 0.0
    indel_deletion_fraction: float = 0.5
    gap_min: int = 1
    gap_max: int = 10
    gap_mean: float = 3.0
    variable_positions: float = 0.0
    composition: dict[str, float] = field(default_factory=dict)

    def copy(self) -> AlignmentGroup:
        return AlignmentGroup(
            group_id=self.group_id,
            count=self.count,
            region_min=self.region_min,
            region_max=self.region_max,
            use_locus=self.use_locus,
            locus_contig=self.locus_contig,
            locus_start=self.locus_start,
            locus_end=self.locus_end,
            identity=self.identity,
            gap_rate=self.gap_rate,
            indel_deletion_fraction=self.indel_deletion_fraction,
            gap_min=self.gap_min,
            gap_max=self.gap_max,
            gap_mean=self.gap_mean,
            variable_positions=self.variable_positions,
            composition=dict(self.composition),
        )


@dataclass
class ReferenceSpec:
    source: str = "generate"
    path: str = ""
    batches: dict[str, SequenceBatch] = field(default_factory=dict)

    def copy(self) -> ReferenceSpec:
        return ReferenceSpec(
            source=self.source,
            path=self.path,
            batches={key: batch.copy() for key, batch in self.batches.items()},
        )


@dataclass
class AnnotationSpec:
    """Reference-level GFF3/GTF annotation preferences."""

    gff3: bool = False
    gtf: bool = False

    @property
    def enabled(self) -> bool:
        return self.gff3 or self.gtf

    @property
    def summary(self) -> str:
        formats = [name for name, value in (("GFF3", self.gff3), ("GTF", self.gtf)) if value]
        return "+".join(formats) if formats else "off"

    def copy(self) -> AnnotationSpec:
        return AnnotationSpec(gff3=self.gff3, gtf=self.gtf)


@dataclass
class SampleSpec:
    """One synthetic sample (cohort member) with per-group counts."""

    sample_id: str
    group_counts: dict[str, int] = field(default_factory=dict)
    seed: int | None = None
    metadata: dict[str, str] = field(default_factory=dict)
    enabled: bool = True

    @property
    def label(self) -> str:
        return self.metadata.get("sample", "").strip() or self.sample_id

    def count_for(self, group_id: str) -> int:
        return int(self.group_counts.get(group_id, 0))

    def copy(self) -> SampleSpec:
        return SampleSpec(
            sample_id=self.sample_id,
            group_counts=dict(self.group_counts),
            seed=self.seed,
            metadata=dict(self.metadata),
            enabled=self.enabled,
        )


@dataclass
class GeneralSettings:
    molecule: str = DEFAULT_MOLECULE.key
    id_padding: int = 4
    seq_wrap: int | None = 70
    seed: int | None = None
    auto_preview: bool = True

    @property
    def molecule_info(self) -> Molecule:
        return get_molecule(self.molecule)


@dataclass
class OutputPaths:
    fasta: str = ""
    report: str = ""
    config: str = ""

    def as_dict(self) -> dict[str, str]:
        return {
            "fasta_path": self.fasta,
            "report_path": self.report,
            "config_json_path": self.config,
        }


@dataclass
class AppState:
    name: str = "Untitled experiment"
    mode: str = MODE_RANDOM
    settings: GeneralSettings = field(default_factory=GeneralSettings)
    batches: dict[str, SequenceBatch] = field(default_factory=dict)
    reference: ReferenceSpec = field(default_factory=ReferenceSpec)
    groups: list[AlignmentGroup] = field(default_factory=list)
    fastq: FastqSpec = field(default_factory=FastqSpec)
    samples: list[SampleSpec] = field(default_factory=list)
    annotations: AnnotationSpec = field(default_factory=AnnotationSpec)
    metadata: dict[str, str] = field(default_factory=dict)
    sample_seed_mode: str = SAMPLE_SEED_SHARED
    output: OutputPaths = field(default_factory=OutputPaths)
    current_config_path: str | None = None
    dirty: bool = False

    @property
    def is_alignment(self) -> bool:
        return self.mode == MODE_ALIGNMENT

    @property
    def is_cohort(self) -> bool:
        return self.mode == MODE_ALIGNMENT and bool(self.samples)

    def new_batch(self, base_id: str, *, reference: bool = False) -> SequenceBatch:
        molecule = self.settings.molecule_info
        return SequenceBatch(
            base_id=base_id,
            composition=molecule.default_composition(),
        )

    def new_group(self, group_id: str) -> AlignmentGroup:
        molecule = self.settings.molecule_info
        return AlignmentGroup(
            group_id=group_id,
            composition=molecule.default_composition(),
        )

    def new_sample(self, sample_id: str, *, default_counts: bool = True) -> SampleSpec:
        counts = (
            {group.group_id: group.count for group in self.groups}
            if default_counts
            else {}
        )
        return SampleSpec(sample_id=sample_id, group_counts=counts)

    def add_sample(self, sample: SampleSpec) -> None:
        if any(item.sample_id == sample.sample_id for item in self.samples):
            raise ValueError(f"Duplicate sample id: {sample.sample_id}")
        self.samples.append(sample)

    def remove_sample(self, sample_id: str) -> SampleSpec | None:
        for index, sample in enumerate(self.samples):
            if sample.sample_id == sample_id:
                return self.samples.pop(index)
        return None

    def sample_by_id(self, sample_id: str) -> SampleSpec | None:
        for sample in self.samples:
            if sample.sample_id == sample_id:
                return sample
        return None

    def effective_sample_seed(self, sample: SampleSpec, base_seed: int) -> int:
        if sample.seed is not None:
            return sample.seed
        if self.sample_seed_mode == SAMPLE_SEED_INDEPENDENT:
            return derive_sample_seed(base_seed, sample.sample_id)
        return base_seed

    def sample_counts(self, sample: SampleSpec) -> dict[str, int]:
        """Return a count for every current group, defaulting to zero."""
        return {
            group.group_id: sample.count_for(group.group_id) for group in self.groups
        }

    def generated_reference_contigs(self) -> list[str]:
        """Return the FASTA identifiers produced for a generated reference."""
        padding = max(0, self.settings.id_padding)
        names: list[str] = []
        for batch in self.reference.batches.values():
            for index in range(1, max(0, batch.generate) + 1):
                names.append(f"{batch.base_id}{str(index).rjust(padding, '0')}")
        return names

    def remap_generated_locus_contig(self, contig: str) -> str:
        """Map a batch base ID or stale padding to the current contig ID."""
        if self.reference.source != "generate" or not contig:
            return contig
        available = self.generated_reference_contigs()
        if contig in available:
            return contig
        padding = max(0, self.settings.id_padding)
        best: tuple[int, str] | None = None
        for base_id, batch in self.reference.batches.items():
            if contig == base_id:
                if batch.generate == 1:
                    candidate = f"{base_id}{str(1).rjust(padding, '0')}"
                    if best is None or len(base_id) > best[0]:
                        best = (len(base_id), candidate)
                continue
            if not contig.startswith(base_id):
                continue
            suffix = contig[len(base_id) :]
            if not suffix.isdigit():
                continue
            index = int(suffix)
            if not 1 <= index <= batch.generate:
                continue
            candidate = f"{base_id}{str(index).rjust(padding, '0')}"
            if best is None or len(base_id) > best[0]:
                best = (len(base_id), candidate)
        return best[1] if best is not None else contig

    def add_batch(self, batch: SequenceBatch, *, reference: bool = False) -> None:
        target = self.reference.batches if reference else self.batches
        if batch.base_id in target:
            raise ValueError(f"Duplicate base_id: {batch.base_id}")
        target[batch.base_id] = batch

    def remove_batch(
        self, base_id: str, *, reference: bool = False
    ) -> SequenceBatch | None:
        target = self.reference.batches if reference else self.batches
        return target.pop(base_id, None)

    def rename_batch(
        self, old_id: str, new_id: str, *, reference: bool = False
    ) -> None:
        target = self.reference.batches if reference else self.batches
        if old_id not in target:
            raise KeyError(old_id)
        if new_id in target:
            raise ValueError(f"Duplicate base_id: {new_id}")
        items = list(target.items())
        target.clear()
        for key, batch in items:
            if key == old_id:
                batch.base_id = new_id
                target[new_id] = batch
            else:
                target[key] = batch

    def add_group(self, group: AlignmentGroup) -> None:
        if any(item.group_id == group.group_id for item in self.groups):
            raise ValueError(f"Duplicate group id: {group.group_id}")
        self.groups.append(group)

    def remove_group(self, group_id: str) -> AlignmentGroup | None:
        for index, group in enumerate(self.groups):
            if group.group_id == group_id:
                return self.groups.pop(index)
        return None

    def rename_group(self, old_id: str, new_id: str) -> None:
        if any(group.group_id == new_id for group in self.groups):
            raise ValueError(f"Duplicate group id: {new_id}")
        for group in self.groups:
            if group.group_id == old_id:
                group.group_id = new_id
                return
        raise KeyError(old_id)

    def replace_with(self, other: AppState) -> None:
        self.name = other.name
        self.mode = other.mode
        self.settings = other.settings
        self.batches = other.batches
        self.reference = other.reference
        self.groups = other.groups
        self.fastq = other.fastq
        self.samples = other.samples
        self.annotations = other.annotations
        self.metadata = other.metadata
        self.sample_seed_mode = other.sample_seed_mode
        self.output = other.output
        self.current_config_path = other.current_config_path
        self.dirty = other.dirty
