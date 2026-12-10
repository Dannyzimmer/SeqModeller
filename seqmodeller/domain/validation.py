"""Pure validation rules shared by the GUI and the generation service."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from .fastq import ENCODINGS, FastqSpec, quality_max
from .models import (
    SAMPLE_SEED_INDEPENDENT,
    AppState,
    InsertSpec,
    RepeatSpec,
    SequenceBatch,
)
from .molecules import MOLECULES, get_molecule

ERROR = "error"
WARNING = "warning"


@dataclass(frozen=True)
class ValidationIssue:
    path: str
    message: str
    severity: str = ERROR

    def __str__(self) -> str:
        prefix = "Error" if self.severity == ERROR else "Warning"
        return f"{prefix} in {self.path}: {self.message}"


def has_errors(issues: list[ValidationIssue]) -> bool:
    return any(issue.severity == ERROR for issue in issues)


def format_issues(issues: list[ValidationIssue], limit: int = 12) -> str:
    lines = [str(issue) for issue in issues[:limit]]
    if len(issues) > limit:
        lines.append(f"... and {len(issues) - limit} more issue(s)")
    return "\n".join(lines)


def _validate_composition(
    molecule_key: str, composition: dict[str, float], path: str
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    molecule = get_molecule(molecule_key)
    if not composition:
        return [ValidationIssue(path, "the composition cannot be empty")]
    for symbol, weight in composition.items():
        if symbol not in molecule.allowed:
            issues.append(
                ValidationIssue(
                    f"{path}.{symbol}",
                    f"symbol '{symbol}' is not valid for the {molecule.label} alphabet",
                )
            )
        try:
            numeric_weight = float(weight)
        except (TypeError, ValueError):
            issues.append(
                ValidationIssue(f"{path}.{symbol}", "the weight must be a number")
            )
            continue
        if numeric_weight <= 0:
            issues.append(
                ValidationIssue(
                    f"{path}.{symbol}", "the weight must be greater than zero"
                )
            )
    return issues


def _validate_repeat(
    repeat: RepeatSpec, molecule_key: str, path: str
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    molecule = get_molecule(molecule_key)
    if not 0 <= repeat.likelihood <= 1:
        issues.append(
            ValidationIssue(f"{path}.likelihood", "must be between 0 and 1")
        )
    if repeat.pattern_min_reps < 0:
        issues.append(
            ValidationIssue(f"{path}.pattern_min_reps", "must be zero or greater")
        )
    if repeat.pattern_max_reps < 0:
        issues.append(
            ValidationIssue(f"{path}.pattern_max_reps", "must be zero or greater")
        )
    if repeat.pattern_min_reps > repeat.pattern_max_reps:
        issues.append(
            ValidationIssue(
                f"{path}.pattern_min_reps",
                "cannot be greater than pattern_max_reps",
            )
        )
    pattern = molecule.normalize_sequence(repeat.pattern)
    if repeat.likelihood > 0 and not pattern:
        issues.append(
            ValidationIssue(
                f"{path}.pattern",
                "cannot be empty when likelihood is greater than zero",
            )
        )
    if pattern:
        invalid = molecule.invalid_symbols(pattern)
        if invalid:
            issues.append(
                ValidationIssue(
                    f"{path}.pattern",
                    f"contains symbols outside the {molecule.label} alphabet: "
                    f"{', '.join(invalid)}",
                )
            )
    if repeat.likelihood > 0 and repeat.pattern_max_reps < 1:
        issues.append(
            ValidationIssue(
                f"{path}.pattern_max_reps",
                "should be at least 1 when likelihood is greater than zero",
                WARNING,
            )
        )
    return issues


def _validate_insert(
    insert: InsertSpec, batch: SequenceBatch, molecule_key: str, path: str
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    molecule = get_molecule(molecule_key)
    if insert.total < 0:
        issues.append(ValidationIssue(f"{path}.total", "must be zero or greater"))
    if insert.min_split < 0:
        issues.append(
            ValidationIssue(f"{path}.min_split", "must be zero or greater")
        )
    if insert.max_split < 0:
        issues.append(
            ValidationIssue(f"{path}.max_split", "must be zero or greater")
        )
    if insert.min_split > insert.max_split:
        issues.append(
            ValidationIssue(
                f"{path}.min_split", "cannot be greater than max_split"
            )
        )
    if insert.ave_gap < 0:
        issues.append(ValidationIssue(f"{path}.ave_gap", "must be zero or greater"))
    if insert.sd_gap < 0:
        issues.append(ValidationIssue(f"{path}.sd_gap", "must be zero or greater"))
    if not 0 <= insert.mutation_rate < 1:
        issues.append(
            ValidationIssue(
                f"{path}.mutation_rate", "must be greater than or equal to 0 and lower than 1"
            )
        )

    sequence = molecule.normalize_sequence(insert.sequence)
    if insert.total > 0 and not sequence:
        issues.append(
            ValidationIssue(
                f"{path}.sequence",
                "cannot be empty when total is greater than zero",
            )
        )
    if sequence:
        invalid = molecule.invalid_symbols(sequence)
        if invalid:
            issues.append(
                ValidationIssue(
                    f"{path}.sequence",
                    f"contains symbols outside the {molecule.label} alphabet: "
                    f"{', '.join(invalid)}",
                )
            )
        max_allowed_split = max(0, len(sequence) - 2)
        if insert.max_split > max_allowed_split:
            issues.append(
                ValidationIssue(
                    f"{path}.max_split",
                    f"cannot exceed {max_allowed_split} for an insert of "
                    f"length {len(sequence)}",
                )
            )
    elif insert.max_split > 0:
        issues.append(
            ValidationIssue(
                f"{path}.max_split",
                "must be zero when the insert sequence is empty",
            )
        )

    if insert.mutation_rate > 0 and len(batch.composition) < 2:
        issues.append(
            ValidationIssue(
                f"{path}.mutation_rate",
                "requires a composition with at least two symbols",
            )
        )
    return issues


def validate_batch(batch: SequenceBatch, molecule_key: str) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    path = f"sequences[{batch.base_id}]"
    if not batch.base_id or any(char.isspace() for char in batch.base_id):
        issues.append(
            ValidationIssue(
                f"{path}.base_id",
                "must be non-empty and cannot contain whitespace",
            )
        )
    if batch.generate < 0:
        issues.append(ValidationIssue(f"{path}.generate", "must be zero or greater"))
    if batch.min_len < 0:
        issues.append(ValidationIssue(f"{path}.min_len", "must be zero or greater"))
    if batch.max_len < 0:
        issues.append(ValidationIssue(f"{path}.max_len", "must be zero or greater"))
    if batch.min_len > batch.max_len:
        issues.append(
            ValidationIssue(
                f"{path}.min_len", "cannot be greater than max_len"
            )
        )
    issues.extend(
        _validate_composition(
            molecule_key, batch.composition, f"{path}.proportion"
        )
    )
    for index, repeat in enumerate(batch.repeats):
        issues.extend(
            _validate_repeat(
                repeat, molecule_key, f"{path}.repeats[{index}]"
            )
        )
    for index, insert in enumerate(batch.inserts):
        issues.extend(
            _validate_insert(
                insert, batch, molecule_key, f"{path}.inserts[{index}]"
            )
        )
    return issues


def validate_fastq_spec(spec: FastqSpec, molecule_key: str) -> list[ValidationIssue]:
    """Validate FASTQ settings against the molecule and encoding rules."""
    if not spec.enabled:
        return []
    issues: list[ValidationIssue] = []
    molecule = get_molecule(molecule_key)
    if not molecule.nucleic:
        issues.append(
            ValidationIssue(
                "fastq",
                "FASTQ output is only available for DNA or RNA, not " + molecule.label,
            )
        )
        return issues

    if spec.encoding not in ENCODINGS:
        issues.append(
            ValidationIssue(
                "fastq.encoding",
                "must be one of: " + ", ".join(ENCODINGS),
            )
        )
        return issues
    limit = quality_max(spec.encoding)
    adapter = spec.adapter_3prime.strip().upper()

    if adapter:
        if spec.cycles is None:
            issues.append(
                ValidationIssue(
                    "fastq.adapter_3prime",
                    "cycles is required when adapter_3prime is configured",
                )
            )
        invalid = molecule.invalid_symbols(adapter)
        if invalid:
            issues.append(
                ValidationIssue(
                    "fastq.adapter_3prime",
                    f"contains symbols outside the {molecule.label} alphabet: "
                    f"{', '.join(invalid)}",
                )
            )

    if spec.paired_end:
        if spec.cycles is None:
            issues.append(
                ValidationIssue(
                    "fastq.cycles",
                    "cycles is required for paired-end FASTQ",
                )
            )
        elif spec.cycles < 1:
            issues.append(ValidationIssue("fastq.cycles", "must be at least 1"))
        if spec.pairs_per_sequence < 1:
            issues.append(
                ValidationIssue("fastq.pairs_per_sequence", "must be at least 1")
            )
        if spec.insert_min < 1 or spec.insert_max < 1:
            issues.append(
                ValidationIssue("fastq.insert_size", "insert sizes must be at least 1")
            )
        if spec.insert_min > spec.insert_max:
            issues.append(
                ValidationIssue(
                    "fastq.insert_size.min",
                    "cannot be greater than insert_size.max",
                )
            )
        if not spec.insert_min <= spec.insert_mean <= spec.insert_max:
            issues.append(
                ValidationIssue(
                    "fastq.insert_size.mean",
                    "must be between insert_size.min and insert_size.max",
                )
            )
        if spec.cycles is not None and spec.insert_min < spec.cycles:
            if not adapter:
                issues.append(
                    ValidationIssue(
                        "fastq.insert_size.min",
                        "cannot be lower than cycles when adapter_3prime is empty",
                    )
                )
            else:
                needed = spec.cycles - spec.insert_min
                if len(adapter) < needed:
                    issues.append(
                        ValidationIssue(
                            "fastq.adapter_3prime",
                            f"must be at least {needed} bases to cover the "
                            "shortest insert (cycles - insert_size.min)",
                        )
                    )
    else:
        if spec.cycles is not None and spec.cycles < 1:
            issues.append(ValidationIssue("fastq.cycles", "must be at least 1"))
        if (
            adapter
            and spec.cycles is not None
            and len(adapter) < spec.cycles - 1
        ):
            issues.append(
                ValidationIssue(
                    "fastq.adapter_3prime",
                    "the final split read may need up to "
                    f"{spec.cycles - 1} adapter bases; the current adapter has "
                    f"{len(adapter)}. Short final segments may fail.",
                    WARNING,
                )
            )

    issues.extend(_validate_quality(spec, limit))

    if spec.simulate_errors:
        issues.append(
            ValidationIssue(
                "fastq.simulate_errors",
                "Simulated errors are written only to FASTQ reads; FASTA, genome "
                "and aligned outputs keep the error-free sequences, and 3' "
                "adapter bases are not mutated.",
                WARNING,
            )
        )
    return issues


def _validate_quality(spec: FastqSpec, limit: int) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    mode = spec.quality_mode
    if mode == "constant":
        if not 0 <= spec.quality_value <= limit:
            issues.append(
                ValidationIssue(
                    "fastq.quality.value",
                    f"must be between 0 and {limit} for {spec.encoding}",
                )
            )
    elif mode == "profile":
        if not spec.quality_scores:
            issues.append(
                ValidationIssue("fastq.quality.scores", "cannot be empty")
            )
        for position, score in enumerate(spec.quality_scores):
            if not 0 <= score <= limit:
                issues.append(
                    ValidationIssue(
                        f"fastq.quality.scores[{position}]",
                        f"must be between 0 and {limit} for {spec.encoding}",
                    )
                )
                break
    elif mode == "uniform":
        if spec.quality_min < 0 or spec.quality_max > limit:
            issues.append(
                ValidationIssue(
                    "fastq.quality",
                    f"must satisfy 0 <= min <= max <= {limit}",
                )
            )
        elif spec.quality_min > spec.quality_max:
            issues.append(
                ValidationIssue(
                    "fastq.quality.min",
                    "cannot be greater than quality max",
                )
            )
    elif mode == "normal":
        if spec.quality_sd < 0:
            issues.append(
                ValidationIssue("fastq.quality.sd", "must be zero or greater")
            )
        if spec.quality_min < 0 or spec.quality_max > limit:
            issues.append(
                ValidationIssue(
                    "fastq.quality",
                    f"must satisfy 0 <= min <= mean <= max <= {limit}",
                )
            )
        elif not spec.quality_min <= spec.quality_mean <= spec.quality_max:
            issues.append(
                ValidationIssue(
                    "fastq.quality.mean",
                    "must be between quality min and quality max",
                )
            )
    else:
        issues.append(
            ValidationIssue(
                "fastq.quality.mode",
                "must be constant, profile, uniform or normal",
            )
        )
    return issues


def validate_state(state: AppState) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    molecule_key = state.settings.molecule
    if molecule_key not in MOLECULES:
        issues.append(
            ValidationIssue(
                "molecule",
                f"unknown molecule '{molecule_key}'. Valid values: "
                f"{', '.join(sorted(MOLECULES))}",
            )
        )
        molecule_key = "dna"
    if state.settings.id_padding < 0:
        issues.append(
            ValidationIssue("id_padding", "must be zero or greater")
        )
    if state.settings.seq_wrap is not None and state.settings.seq_wrap < 1:
        issues.append(
            ValidationIssue("seq_wrap", "must be a positive integer or disabled")
        )
    if state.settings.seed is not None and state.settings.seed < 0:
        issues.append(ValidationIssue("seed", "must be zero or greater"))
    issues.extend(validate_fastq_spec(state.fastq, molecule_key))
    issues.extend(validate_annotations(state))
    if not state.batches:
        issues.append(ValidationIssue("sequences", "add at least one sequence batch"))
    for batch in state.batches.values():
        issues.extend(validate_batch(batch, molecule_key))
    return issues


def validate_output_paths(
    fasta: str | None, report: str | None, config: str | None
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    provided = [path for path in (fasta, report, config) if path]
    if not provided:
        issues.append(
            ValidationIssue(
                "output", "select at least one output file (FASTA, report or config)"
            )
        )
        return issues

    seen: dict[str, str] = {}
    for label, path in (("FASTA", fasta), ("report", report), ("config", config)):
        if not path:
            continue
        resolved = os.path.normcase(str(Path(path).expanduser().resolve()))
        if resolved in seen:
            issues.append(
                ValidationIssue(
                    "output",
                    f"the {label} and {seen[resolved]} outputs point to the same file",
                )
            )
        else:
            seen[resolved] = label
    return issues


_GROUP_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]+$")


def _validate_alignment_group(
    group, molecule_key: str, index: int, *, count_checks: bool = True
) -> list[ValidationIssue]:
    from .models import AlignmentGroup

    assert isinstance(group, AlignmentGroup)
    issues: list[ValidationIssue] = []
    path = f"groups[{index}]"
    if not _GROUP_ID_RE.fullmatch(group.group_id):
        issues.append(
            ValidationIssue(
                f"{path}.id",
                "may only contain letters, numbers, '.', '_', ':' and '-'",
            )
        )
    if count_checks and group.count < 1:
        issues.append(ValidationIssue(f"{path}.count", "must be at least 1"))
    for field, value in (
        ("identity", group.identity),
        ("gap_rate", group.gap_rate),
        ("indel_deletion_fraction", group.indel_deletion_fraction),
        ("variable_positions", group.variable_positions),
    ):
        if not 0 <= value <= 1:
            issues.append(
                ValidationIssue(f"{path}.{field}", "must be between 0 and 1")
            )
    if group.identity < 1 and len(group.composition) < 2:
        issues.append(
            ValidationIssue(
                f"{path}.proportion",
                "must contain at least two symbols to introduce substitutions",
            )
        )
    if count_checks and group.variable_positions > 0 and group.count == 1:
        issues.append(
            ValidationIssue(
                f"{path}.variable_positions",
                "must be 0 when count is 1",
            )
        )
    if (
        count_checks
        and group.count > 1
        and group.variable_positions > 0
    ):
        divergence = 1.0 - group.identity
        minimum_divergence = group.variable_positions / group.count
        maximum_divergence = 1.0 - minimum_divergence
        if (
            divergence < minimum_divergence - 1e-12
            or divergence > maximum_divergence + 1e-12
        ):
            issues.append(
                ValidationIssue(
                    f"{path}",
                    "identity and variable_positions are incompatible for "
                    f"{group.count} sequences; 1 - identity must be between "
                    f"{minimum_divergence:.4f} and {maximum_divergence:.4f}",
                )
            )

    if group.use_locus:
        if not group.locus_contig.strip():
            issues.append(
                ValidationIssue(f"{path}.locus.contig", "cannot be empty")
            )
        if group.locus_start < 1 or group.locus_end < 1:
            issues.append(
                ValidationIssue(f"{path}.locus", "coordinates must be at least 1")
            )
        if group.locus_end < group.locus_start:
            issues.append(
                ValidationIssue(
                    f"{path}.locus.end", "cannot be lower than start"
                )
            )
    else:
        if group.region_min < 1 or group.region_max < 1:
            issues.append(
                ValidationIssue(
                    f"{path}.region_len", "lengths must be at least 1"
                )
            )
        if group.region_min > group.region_max:
            issues.append(
                ValidationIssue(
                    f"{path}.region_len.min",
                    "cannot be greater than region_len.max",
                )
            )

    if group.gap_rate > 0:
        if group.gap_min < 1 or group.gap_max < 1:
            issues.append(
                ValidationIssue(
                    f"{path}.gap_length", "gap lengths must be at least 1"
                )
            )
        if group.gap_min > group.gap_max:
            issues.append(
                ValidationIssue(
                    f"{path}.gap_length.min",
                    "cannot be greater than gap_length.max",
                )
            )
        if not group.gap_min <= group.gap_mean <= group.gap_max:
            issues.append(
                ValidationIssue(
                    f"{path}.gap_length.mean",
                    "must be between gap_length.min and gap_length.max",
                )
            )
    issues.extend(
        _validate_composition(
            molecule_key, group.composition, f"{path}.proportion"
        )
    )
    return issues


_SAMPLE_ID_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


def validate_cohort(state: AppState) -> list[ValidationIssue]:
    """Validate per-sample identifiers, counts and seed settings."""
    issues: list[ValidationIssue] = []
    if state.mode != "alignment" or not state.samples:
        return issues
    if not any(sample.enabled for sample in state.samples):
        issues.append(
            ValidationIssue("samples", "enable at least one sample")
        )
    group_ids = {group.group_id for group in state.groups}
    seen: set[str] = set()
    for index, sample in enumerate(state.samples):
        path = f"samples[{sample.sample_id or index}]"
        if not sample.sample_id or not _SAMPLE_ID_RE.fullmatch(sample.sample_id):
            issues.append(
                ValidationIssue(
                    f"{path}.sample_id",
                    "must be non-empty and may only contain letters, numbers, "
                    "'.', '_' and '-'",
                )
            )
        if sample.sample_id in seen:
            issues.append(
                ValidationIssue(
                    f"{path}.sample_id",
                    f"duplicate sample id '{sample.sample_id}'",
                )
            )
        seen.add(sample.sample_id)
        if sample.seed is not None and sample.seed < 0:
            issues.append(
                ValidationIssue(f"{path}.seed", "must be zero or greater")
            )
        for group_id, count in sample.group_counts.items():
            if group_id not in group_ids:
                issues.append(
                    ValidationIssue(
                        f"{path}.group_counts.{group_id}",
                        "does not match an alignment group",
                        WARNING,
                    )
                )
            if count < 0:
                issues.append(
                    ValidationIssue(
                        f"{path}.group_counts.{group_id}",
                        "must be zero or greater",
                    )
                )
        if not sample.enabled:
            continue
        counts = state.sample_counts(sample)
        if sum(counts.values()) <= 0:
            issues.append(
                ValidationIssue(
                    path,
                    "define at least one group count greater than zero",
                )
            )
        for group in state.groups:
            count = sample.count_for(group.group_id)
            if count <= 0 or group.variable_positions <= 0:
                continue
            if count == 1:
                issues.append(
                    ValidationIssue(
                        f"{path}.group_counts.{group.group_id}",
                        "variable_positions must be 0 for a single sequence",
                    )
                )
                continue
            divergence = 1.0 - group.identity
            minimum_divergence = group.variable_positions / count
            maximum_divergence = 1.0 - minimum_divergence
            if (
                divergence < minimum_divergence - 1e-12
                or divergence > maximum_divergence + 1e-12
            ):
                issues.append(
                    ValidationIssue(
                        f"{path}.group_counts.{group.group_id}",
                        "identity and variable_positions are incompatible for "
                        f"{count} sequences; 1 - identity must be between "
                        f"{minimum_divergence:.4f} and {maximum_divergence:.4f}",
                    )
                )
    return issues


def validate_annotations(state: AppState) -> list[ValidationIssue]:
    """Validate reference-level GFF3/GTF annotation preferences."""
    issues: list[ValidationIssue] = []
    if not state.annotations.enabled:
        return issues
    if state.mode != "alignment":
        issues.append(
            ValidationIssue(
                "annotations",
                "GFF3/GTF annotations are only available for alignment experiments",
            )
        )
        return issues
    if not state.groups:
        issues.append(
            ValidationIssue(
                "annotations",
                "add at least one alignment group to annotate",
            )
        )
    if (
        state.sample_seed_mode == SAMPLE_SEED_INDEPENDENT
        and any(not group.use_locus for group in state.groups)
    ):
        issues.append(
            ValidationIssue(
                "annotations",
                "reference annotations use the base seed; independent sample "
                "seeds with random-region groups may resolve different loci per "
                "sample. Use fixed loci or shared sample seeds.",
                WARNING,
            )
        )
    return issues


def validate_alignment_state(state: AppState) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    molecule_key = state.settings.molecule
    if molecule_key not in MOLECULES:
        issues.append(
            ValidationIssue(
                "molecule",
                f"unknown molecule '{molecule_key}'. Valid values: "
                f"{', '.join(sorted(MOLECULES))}",
            )
        )
        molecule_key = "dna"
    if state.settings.id_padding < 0:
        issues.append(ValidationIssue("id_padding", "must be zero or greater"))
    if state.settings.seq_wrap is not None and state.settings.seq_wrap < 1:
        issues.append(
            ValidationIssue("seq_wrap", "must be a positive integer or disabled")
        )
    if state.settings.seed is not None and state.settings.seed < 0:
        issues.append(ValidationIssue("seed", "must be zero or greater"))
    issues.extend(validate_fastq_spec(state.fastq, molecule_key))

    if state.reference.source == "fasta":
        if not state.reference.path.strip():
            issues.append(
                ValidationIssue("genome.path", "select a reference FASTA file")
            )
        elif not Path(state.reference.path).expanduser().exists():
            issues.append(
                ValidationIssue(
                    "genome.path",
                    f"reference FASTA not found: {state.reference.path}",
                )
            )
    else:
        if not state.reference.batches:
            issues.append(
                ValidationIssue(
                    "genome.sequences",
                    "add at least one sequence batch for the generated reference",
                )
            )
        for batch in state.reference.batches.values():
            issues.extend(validate_batch(batch, molecule_key))

    if not state.groups:
        issues.append(ValidationIssue("groups", "add at least one alignment group"))
    seen: set[str] = set()
    for index, group in enumerate(state.groups):
        if group.group_id in seen:
            issues.append(
                ValidationIssue(
                    f"groups[{index}].id", f"duplicate group id '{group.group_id}'"
                )
            )
        seen.add(group.group_id)
        issues.extend(
            _validate_alignment_group(
                group,
                molecule_key,
                index,
                count_checks=not state.samples,
            )
        )

    if state.reference.source == "generate" and state.reference.batches:
        available = state.generated_reference_contigs()
        available_set = set(available)
        listing = ", ".join(available[:10])
        if len(available) > 10:
            listing += ", …"
        for index, group in enumerate(state.groups):
            if (
                group.use_locus
                and group.locus_contig.strip()
                and group.locus_contig not in available_set
            ):
                issues.append(
                    ValidationIssue(
                        f"groups[{index}].locus.contig",
                        f"'{group.locus_contig}' is not produced by the generated "
                        f"reference. Use the padded FASTA identifier. Available "
                        f"contigs: {listing or 'none'}",
                    )
                )
    issues.extend(validate_cohort(state))
    issues.extend(validate_annotations(state))
    return issues


def validate_experiment(state: AppState) -> list[ValidationIssue]:
    from .models import MODE_ALIGNMENT

    if state.mode == MODE_ALIGNMENT:
        return validate_alignment_state(state)
    return validate_state(state)
