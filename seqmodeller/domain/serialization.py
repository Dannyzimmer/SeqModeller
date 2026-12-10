"""Conversion between the GUI state and the fastamodeller JSON schema."""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from typing import Any

from ..errors import ConfigFormatError
from .fastq import DEFAULT_PROFILE, ENCODINGS, FastqSpec, quality_max
from .models import (
    MODE_ALIGNMENT,
    SAMPLE_SEED_INDEPENDENT,
    SAMPLE_SEED_SHARED,
    AlignmentGroup,
    AnnotationSpec,
    AppState,
    GeneralSettings,
    InsertSpec,
    ReferenceSpec,
    RepeatSpec,
    SampleSpec,
    SequenceBatch,
)
from .molecules import MOLECULES, get_molecule
from .validation import ValidationIssue


def _mapping(value: Any, field: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ConfigFormatError(f"'{field}' must be a JSON object")
    return value


def _sequence(value: Any, field: str) -> Sequence[Any]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise ConfigFormatError(f"'{field}' must be a JSON array")
    return value


def _to_int(
    value: Any,
    field: str,
    default: int,
    issues: list[ValidationIssue],
    *,
    minimum: int | None = None,
) -> int:
    if isinstance(value, bool):
        issues.append(ValidationIssue(field, "must be an integer, not a boolean"))
        return default
    try:
        result = int(value)
    except (TypeError, ValueError):
        issues.append(ValidationIssue(field, f"must be an integer, got {value!r}"))
        return default
    if minimum is not None and result < minimum:
        issues.append(
            ValidationIssue(field, f"must be greater than or equal to {minimum}")
        )
        return default
    return result


def _to_float(
    value: Any,
    field: str,
    default: float,
    issues: list[ValidationIssue],
    *,
    minimum: float | None = None,
) -> float:
    if isinstance(value, bool):
        issues.append(ValidationIssue(field, "must be a number, not a boolean"))
        return default
    try:
        result = float(value)
    except (TypeError, ValueError):
        issues.append(ValidationIssue(field, f"must be a number, got {value!r}"))
        return default
    if minimum is not None and result < minimum:
        issues.append(
            ValidationIssue(field, f"must be greater than or equal to {minimum}")
        )
        return default
    return result


def _parse_seed(value: Any, issues: list[ValidationIssue]) -> int | None:
    if value is None or value is False:
        return None
    if value is True:
        issues.append(ValidationIssue("seed", "must be an integer, not a boolean"))
        return None
    if isinstance(value, int):
        if value < 0:
            issues.append(ValidationIssue("seed", "must be zero or greater"))
            return None
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            parsed = int(text)
        except ValueError:
            issues.append(ValidationIssue("seed", f"must be an integer, got {value!r}"))
            return None
        if parsed < 0:
            issues.append(ValidationIssue("seed", "must be zero or greater"))
            return None
        return parsed
    issues.append(ValidationIssue("seed", f"must be an integer, got {value!r}"))
    return None


def _parse_seq_wrap(value: Any, issues: list[ValidationIssue]) -> int | None:
    if value is None or value is False or value == 0:
        return None
    if value is True:
        issues.append(ValidationIssue("seq_wrap", "must be a positive integer or false"))
        return None
    result = _to_int(value, "seq_wrap", 70, issues, minimum=1)
    return result


def _parse_composition(
    value: Any, molecule_key: str, issues: list[ValidationIssue], path: str
) -> dict[str, float]:
    molecule = get_molecule(molecule_key)
    if value is None:
        return molecule.default_composition()
    if not isinstance(value, Mapping):
        issues.append(
            ValidationIssue(path, "must be an object with one weight per symbol")
        )
        return molecule.default_composition()

    composition: dict[str, float] = {}
    for raw_symbol, raw_weight in value.items():
        symbol = str(raw_symbol).strip().upper()
        weight = _to_float(raw_weight, f"{path}.{symbol}", 1.0, issues, minimum=0.0)
        composition[symbol] = weight
    if not composition:
        issues.append(ValidationIssue(path, "cannot be empty"))
        return molecule.default_composition()
    return composition


def _parse_repeat(
    value: Any, issues: list[ValidationIssue], path: str
) -> RepeatSpec | None:
    if not isinstance(value, Mapping):
        issues.append(ValidationIssue(path, "must be an object"))
        return None
    return RepeatSpec(
        likelihood=_to_float(value.get("likelihood", 0.0), f"{path}.likelihood", 0.0, issues),
        pattern=str(value.get("pattern", "")),
        pattern_min_reps=_to_int(
            value.get("pattern_min_reps", 0), f"{path}.pattern_min_reps", 0, issues
        ),
        pattern_max_reps=_to_int(
            value.get("pattern_max_reps", 0), f"{path}.pattern_max_reps", 0, issues
        ),
    )


def _parse_insert(
    value: Any, issues: list[ValidationIssue], path: str
) -> InsertSpec | None:
    if not isinstance(value, Mapping):
        issues.append(ValidationIssue(path, "must be an object"))
        return None
    return InsertSpec(
        total=_to_int(value.get("total", 0), f"{path}.total", 0, issues),
        min_split=_to_int(value.get("min_split", 0), f"{path}.min_split", 0, issues),
        max_split=_to_int(value.get("max_split", 0), f"{path}.max_split", 0, issues),
        ave_gap=_to_float(value.get("ave_gap", 0.0), f"{path}.ave_gap", 0.0, issues),
        sd_gap=_to_float(value.get("sd_gap", 0.0), f"{path}.sd_gap", 0.0, issues),
        mutation_rate=_to_float(
            value.get("mutation_rate", 0.0),
            f"{path}.mutation_rate",
            0.0,
            issues,
        ),
        sequence=str(value.get("sequence", "")),
    )


def _to_bool(value: Any, field: str, default: bool, issues: list[ValidationIssue]) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, str):
        text = value.strip().lower()
        if text in {"true", "yes", "1"}:
            return True
        if text in {"false", "no", "0"}:
            return False
    issues.append(ValidationIssue(field, "must be a boolean"))
    return default


def _parse_fastq(value: Any, issues: list[ValidationIssue]) -> FastqSpec:
    """Parse the optional ``fastq`` block, tolerating legacy configs."""
    if value is None:
        return FastqSpec()
    if not isinstance(value, Mapping):
        issues.append(ValidationIssue("fastq", "must be an object"))
        return FastqSpec()

    spec = FastqSpec(enabled=True)
    encoding = str(value.get("encoding", spec.encoding)).strip().lower()
    if encoding not in ENCODINGS:
        issues.append(
            ValidationIssue(
                "fastq.encoding",
                "must be one of: " + ", ".join(ENCODINGS),
            )
        )
        encoding = spec.encoding
    spec.encoding = encoding
    limit = quality_max(encoding)
    spec.quality_max = limit

    cycles_raw = value.get("cycles")
    read_length_raw = value.get("read_length")
    cycles_present = cycles_raw is not None and cycles_raw is not False
    read_length_present = (
        read_length_raw is not None and read_length_raw is not False
    )
    spec.cycles = None
    if cycles_present or read_length_present:
        parsed_cycles: int | None = None
        parsed_read_length: int | None = None
        if cycles_present and cycles_raw is not None:
            try:
                parsed_cycles = int(cycles_raw)
            except (TypeError, ValueError):
                issues.append(
                    ValidationIssue(
                        "fastq.cycles",
                        f"must be an integer, got {cycles_raw!r}",
                    )
                )
            else:
                if parsed_cycles < 1:
                    issues.append(
                        ValidationIssue("fastq.cycles", "must be at least 1")
                    )
        if read_length_present and read_length_raw is not None:
            try:
                parsed_read_length = int(read_length_raw)
            except (TypeError, ValueError):
                issues.append(
                    ValidationIssue(
                        "fastq.read_length",
                        f"must be an integer, got {read_length_raw!r}",
                    )
                )
            else:
                if parsed_read_length < 1:
                    issues.append(
                        ValidationIssue(
                            "fastq.read_length", "must be at least 1"
                        )
                    )
        if (
            parsed_cycles is not None
            and parsed_read_length is not None
            and parsed_cycles != parsed_read_length
        ):
            issues.append(
                ValidationIssue(
                    "fastq.cycles",
                    "fastq.cycles and fastq.read_length must match",
                )
            )
        spec.cycles = (
            parsed_cycles
            if parsed_cycles is not None
            else parsed_read_length
        )

    spec.adapter_3prime = str(value.get("adapter_3prime") or "").strip().upper()

    spec.paired_end = _to_bool(value.get("paired_end"), "fastq.paired_end", False, issues)
    spec.pairs_per_sequence = _to_int(
        value.get("pairs_per_sequence", 1),
        "fastq.pairs_per_sequence",
        1,
        issues,
        minimum=1,
    )
    spec.simulate_errors = _to_bool(
        value.get("simulate_errors"), "fastq.simulate_errors", False, issues
    )

    quality_raw = value.get("quality")
    if isinstance(quality_raw, Mapping):
        mode = str(quality_raw.get("mode", "")).strip().lower()
        if not mode:
            if quality_raw.get("scores") is not None:
                mode = "profile"
            elif quality_raw.get("mean") is not None:
                mode = "normal"
            elif quality_raw.get("min") is not None or quality_raw.get("max") is not None:
                mode = "uniform"
            else:
                mode = "constant"
        if mode not in {"constant", "profile", "uniform", "normal"}:
            issues.append(
                ValidationIssue(
                    "fastq.quality.mode",
                    "must be constant, profile, uniform or normal",
                )
            )
            mode = "constant"
        spec.quality_mode = mode
        if mode == "constant":
            spec.quality_value = _to_int(
                quality_raw.get("value", 30),
                "fastq.quality.value",
                30,
                issues,
                minimum=0,
            )
        elif mode == "profile":
            raw_scores = quality_raw.get("scores")
            scores: list[int] = []
            if isinstance(raw_scores, Sequence) and not isinstance(raw_scores, (str, bytes)):
                for position, score in enumerate(raw_scores):
                    scores.append(
                        _to_int(
                            score,
                            f"fastq.quality.scores[{position}]",
                            30,
                            issues,
                            minimum=0,
                        )
                    )
            else:
                issues.append(
                    ValidationIssue("fastq.quality.scores", "must be a JSON array")
                )
            spec.quality_scores = scores or list(DEFAULT_PROFILE)
        elif mode == "uniform":
            spec.quality_min = _to_int(
                quality_raw.get("min", 0),
                "fastq.quality.min",
                0,
                issues,
                minimum=0,
            )
            spec.quality_max = _to_int(
                quality_raw.get("max", limit),
                "fastq.quality.max",
                limit,
                issues,
                minimum=0,
            )
        elif mode == "normal":
            spec.quality_mean = _to_float(
                quality_raw.get("mean", 35.0),
                "fastq.quality.mean",
                35.0,
                issues,
            )
            spec.quality_sd = _to_float(
                quality_raw.get("sd", 3.0),
                "fastq.quality.sd",
                3.0,
                issues,
                minimum=0.0,
            )
            spec.quality_min = _to_int(
                quality_raw.get("min", 0),
                "fastq.quality.min",
                0,
                issues,
                minimum=0,
            )
            spec.quality_max = _to_int(
                quality_raw.get("max", limit),
                "fastq.quality.max",
                limit,
                issues,
                minimum=0,
            )
    elif isinstance(quality_raw, (int, float)) and not isinstance(quality_raw, bool):
        spec.quality_mode = "constant"
        spec.quality_value = int(quality_raw)

    insert_raw = value.get("insert_size")
    if isinstance(insert_raw, Mapping):
        spec.insert_min = _to_int(
            insert_raw.get("min", spec.insert_min),
            "fastq.insert_size.min",
            spec.insert_min,
            issues,
            minimum=1,
        )
        spec.insert_max = _to_int(
            insert_raw.get("max", spec.insert_max),
            "fastq.insert_size.max",
            spec.insert_max,
            issues,
            minimum=1,
        )
        spec.insert_mean = _to_float(
            insert_raw.get("mean", spec.insert_mean),
            "fastq.insert_size.mean",
            spec.insert_mean,
            issues,
        )
    elif spec.paired_end:
        cycles = spec.cycles or 100
        spec.insert_min = cycles
        spec.insert_max = max(cycles * 2, cycles)
        spec.insert_mean = (spec.insert_min + spec.insert_max) / 2
    return spec


def config_to_state(
    raw: Mapping[str, Any] | Any,
) -> tuple[AppState, list[ValidationIssue]]:
    """Parse a configuration mapping, migrating old SeqModeller files."""
    data = _mapping(raw, "configuration")
    if "groups" in data:
        return alignment_config_to_state(data)
    issues: list[ValidationIssue] = []

    molecule_value = str(data.get("molecule", "dna")).strip().lower()
    if molecule_value not in MOLECULES:
        issues.append(
            ValidationIssue(
                "molecule",
                f"unknown molecule '{molecule_value}'. Valid values: "
                f"{', '.join(sorted(MOLECULES))}",
            )
        )
        molecule_value = "dna"

    settings = GeneralSettings(
        molecule=molecule_value,
        id_padding=_to_int(data.get("id_padding", 4), "id_padding", 4, issues),
        seq_wrap=_parse_seq_wrap(data.get("seq_wrap", 70), issues),
        seed=_parse_seed(data.get("seed", False), issues),
    )

    sequences_raw = _sequence(data.get("sequences"), "sequences")
    if not sequences_raw:
        raise ConfigFormatError("'sequences' must contain at least one batch")

    batches: dict[str, SequenceBatch] = {}
    for index, item in enumerate(sequences_raw):
        if not isinstance(item, Mapping):
            raise ConfigFormatError(f"'sequences[{index}]' must be an object")
        base_id = str(item.get("base_id", "")).strip()
        if not base_id:
            raise ConfigFormatError(f"'sequences[{index}].base_id' cannot be empty")
        if base_id in batches:
            raise ConfigFormatError(f"Duplicate base_id '{base_id}' in 'sequences'")
        path = f"sequences[{index}]"

        repeats_raw = item.get("repeats", [])
        if repeats_raw is None:
            repeats_raw = []
        repeats: list[RepeatSpec] = []
        for position, repeat_raw in enumerate(
            _sequence(repeats_raw, f"{path}.repeats")
        ):
            repeat = _parse_repeat(
                repeat_raw, issues, f"{path}.repeats[{position}]"
            )
            if repeat is not None:
                repeats.append(repeat)

        inserts_raw = item.get("inserts", [])
        if inserts_raw is None:
            inserts_raw = []
        inserts: list[InsertSpec] = []
        for position, insert_raw in enumerate(
            _sequence(inserts_raw, f"{path}.inserts")
        ):
            insert = _parse_insert(
                insert_raw, issues, f"{path}.inserts[{position}]"
            )
            if insert is not None:
                inserts.append(insert)

        batches[base_id] = SequenceBatch(
            base_id=base_id,
            generate=_to_int(item.get("generate", 1), f"{path}.generate", 1, issues),
            min_len=_to_int(item.get("min_len", 0), f"{path}.min_len", 0, issues),
            max_len=_to_int(item.get("max_len", 0), f"{path}.max_len", 0, issues),
            composition=_parse_composition(
                item.get("proportion"), molecule_value, issues, f"{path}.proportion"
            ),
            repeats=repeats,
            inserts=inserts,
        )

    state = AppState(settings=settings, batches=batches, fastq=_parse_fastq(data.get("fastq"), issues))
    _apply_seqmodeller_extensions(state, data, issues)
    return state, issues


def state_to_config(state: AppState) -> dict[str, Any]:
    """Serialize the application state to the fastamodeller schema."""
    molecule = state.settings.molecule_info
    config: dict[str, Any] = {
        "molecule": molecule.key,
        "id_padding": state.settings.id_padding,
        "seq_wrap": state.settings.seq_wrap if state.settings.seq_wrap is not None else False,
        "seed": state.settings.seed if state.settings.seed is not None else False,
        "sequences": [
            {
                "base_id": batch.base_id,
                "generate": batch.generate,
                "min_len": batch.min_len,
                "max_len": batch.max_len,
                "proportion": {
                    symbol: float(weight)
                    for symbol, weight in batch.composition.items()
                },
                "repeats": [
                    {
                        "likelihood": repeat.likelihood,
                        "pattern": molecule.normalize_sequence(repeat.pattern),
                        "pattern_min_reps": repeat.pattern_min_reps,
                        "pattern_max_reps": repeat.pattern_max_reps,
                    }
                    for repeat in batch.repeats
                ],
                "inserts": [
                    {
                        "total": insert.total,
                        "min_split": insert.min_split,
                        "max_split": insert.max_split,
                        "ave_gap": insert.ave_gap,
                        "sd_gap": insert.sd_gap,
                        "mutation_rate": insert.mutation_rate,
                        "sequence": molecule.normalize_sequence(insert.sequence),
                    }
                    for insert in batch.inserts
                ],
            }
            for batch in state.batches.values()
        ],
    }
    if state.fastq.enabled:
        config["fastq"] = state.fastq.to_config()
    return config


def _batch_to_config(batch: SequenceBatch, molecule_key: str) -> dict[str, Any]:
    molecule = get_molecule(molecule_key)
    return {
        "base_id": batch.base_id,
        "generate": batch.generate,
        "min_len": batch.min_len,
        "max_len": batch.max_len,
        "proportion": {
            symbol: float(weight) for symbol, weight in batch.composition.items()
        },
        "repeats": [
            {
                "likelihood": repeat.likelihood,
                "pattern": molecule.normalize_sequence(repeat.pattern),
                "pattern_min_reps": repeat.pattern_min_reps,
                "pattern_max_reps": repeat.pattern_max_reps,
            }
            for repeat in batch.repeats
        ],
        "inserts": [
            {
                "total": insert.total,
                "min_split": insert.min_split,
                "max_split": insert.max_split,
                "ave_gap": insert.ave_gap,
                "sd_gap": insert.sd_gap,
                "mutation_rate": insert.mutation_rate,
                "sequence": molecule.normalize_sequence(insert.sequence),
            }
            for insert in batch.inserts
        ],
    }


def alignment_config_to_state(
    raw: Mapping[str, Any] | Any,
) -> tuple[AppState, list[ValidationIssue]]:
    data = _mapping(raw, "configuration")
    issues: list[ValidationIssue] = []
    molecule_value = str(data.get("molecule", "dna")).strip().lower()
    if molecule_value not in MOLECULES:
        issues.append(
            ValidationIssue(
                "molecule",
                f"unknown molecule '{molecule_value}'. Valid values: "
                f"{', '.join(sorted(MOLECULES))}",
            )
        )
        molecule_value = "dna"

    settings = GeneralSettings(
        molecule=molecule_value,
        id_padding=_to_int(data.get("id_padding", 4), "id_padding", 4, issues),
        seq_wrap=_parse_seq_wrap(data.get("seq_wrap", 70), issues),
        seed=_parse_seed(data.get("seed", False), issues),
    )

    reference = ReferenceSpec()
    genome_raw = data.get("genome")
    if genome_raw is not None:
        genome = _mapping(genome_raw, "genome")
        source = str(genome.get("source", "")).strip().lower()
        if not source:
            source = "fasta" if genome.get("path") else "generate"
        if source == "fasta":
            reference.source = "fasta"
            reference.path = str(genome.get("path", "")).strip()
        elif source == "generate":
            reference.source = "generate"
            sequences_raw = genome.get("sequences", [])
            if not isinstance(sequences_raw, Sequence) or isinstance(
                sequences_raw, (str, bytes)
            ):
                issues.append(
                    ValidationIssue("genome.sequences", "must be a JSON array")
                )
                sequences_raw = []
            if sequences_raw:
                temp, batch_issues = config_to_state(
                    {
                        "molecule": molecule_value,
                        "id_padding": settings.id_padding,
                        "seq_wrap": settings.seq_wrap or False,
                        "seed": settings.seed or False,
                        "sequences": sequences_raw,
                    }
                )
                reference.batches = temp.batches
                issues.extend(batch_issues)
        else:
            issues.append(
                ValidationIssue(
                    "genome.source", "must be 'generate' or 'fasta'"
                )
            )
            reference.source = "generate"

    groups_raw = data.get("groups", [])
    if not isinstance(groups_raw, Sequence) or isinstance(
        groups_raw, (str, bytes)
    ):
        raise ConfigFormatError("'groups' must be a JSON array")
    groups: list[AlignmentGroup] = []
    seen: set[str] = set()
    for index, group_raw in enumerate(groups_raw):
        path = f"groups[{index}]"
        group_map = _mapping(group_raw, path)
        group_id = str(group_map.get("id", "")).strip()
        if not group_id:
            raise ConfigFormatError(f"'{path}.id' cannot be empty")
        if group_id in seen:
            raise ConfigFormatError(f"Duplicate group id '{group_id}'")
        seen.add(group_id)

        use_locus = group_map.get("locus") is not None
        contig = ""
        locus_start = 1
        locus_end = 1000
        region_min = 1000
        region_max = 2000
        if use_locus:
            locus = _mapping(group_map["locus"], f"{path}.locus")
            contig = str(locus.get("contig", "")).strip()
            locus_start = _to_int(
                locus.get("start", 1), f"{path}.locus.start", 1, issues, minimum=1
            )
            locus_end = _to_int(
                locus.get("end", 1000), f"{path}.locus.end", 1000, issues, minimum=1
            )
            region_min = max(1, locus_end - locus_start + 1)
            region_max = region_min
        else:
            region_map = _mapping(
                group_map.get("region_len", {"min": 1000, "max": 2000}),
                f"{path}.region_len",
            )
            region_min = _to_int(
                region_map.get("min", 1000),
                f"{path}.region_len.min",
                1000,
                issues,
                minimum=1,
            )
            region_max = _to_int(
                region_map.get("max", 2000),
                f"{path}.region_len.max",
                2000,
                issues,
                minimum=1,
            )

        gap_map = group_map.get("gap_length") or {}
        if not isinstance(gap_map, Mapping):
            gap_map = {}
            issues.append(
                ValidationIssue(f"{path}.gap_length", "must be an object")
            )

        groups.append(
            AlignmentGroup(
                group_id=group_id,
                count=_to_int(
                    group_map.get("count", 1), f"{path}.count", 1, issues, minimum=1
                ),
                region_min=region_min,
                region_max=region_max,
                use_locus=use_locus,
                locus_contig=contig,
                locus_start=locus_start,
                locus_end=locus_end,
                identity=_to_float(
                    group_map.get("identity", 0.95),
                    f"{path}.identity",
                    0.95,
                    issues,
                ),
                gap_rate=_to_float(
                    group_map.get("gap_rate", 0.0),
                    f"{path}.gap_rate",
                    0.0,
                    issues,
                ),
                indel_deletion_fraction=_to_float(
                    group_map.get("indel_deletion_fraction", 0.5),
                    f"{path}.indel_deletion_fraction",
                    0.5,
                    issues,
                ),
                gap_min=_to_int(
                    gap_map.get("min", 1), f"{path}.gap_length.min", 1, issues
                ),
                gap_max=_to_int(
                    gap_map.get("max", 10), f"{path}.gap_length.max", 10, issues
                ),
                gap_mean=_to_float(
                    gap_map.get("mean", 3.0), f"{path}.gap_length.mean", 3.0, issues
                ),
                variable_positions=_to_float(
                    group_map.get("variable_positions", 0.0),
                    f"{path}.variable_positions",
                    0.0,
                    issues,
                ),
                composition=_parse_composition(
                    group_map.get("proportion"),
                    molecule_value,
                    issues,
                    f"{path}.proportion",
                ),
            )
        )

    state = AppState(
        mode=MODE_ALIGNMENT,
        settings=settings,
        reference=reference,
        groups=groups,
        fastq=_parse_fastq(data.get("fastq"), issues),
    )
    _apply_seqmodeller_extensions(state, data, issues)
    if state.reference.source == "generate":
        for group in state.groups:
            if group.use_locus:
                group.locus_contig = state.remap_generated_locus_contig(
                    group.locus_contig
                )
    return state, issues


def state_to_alignment_config(state: AppState) -> dict[str, Any]:
    molecule_key = state.settings.molecule
    genome: dict[str, Any]
    if state.reference.source == "fasta":
        genome = {"source": "fasta", "path": state.reference.path}
    else:
        genome = {
            "source": "generate",
            "sequences": [
                _batch_to_config(batch, molecule_key)
                for batch in state.reference.batches.values()
            ],
        }

    groups = []
    for group in state.groups:
        item: dict[str, Any] = {
            "id": group.group_id,
            "count": group.count,
            "identity": group.identity,
            "gap_rate": group.gap_rate,
            "indel_deletion_fraction": group.indel_deletion_fraction,
            "variable_positions": group.variable_positions,
            "proportion": {
                symbol: float(weight)
                for symbol, weight in group.composition.items()
            },
        }
        if group.use_locus:
            item["locus"] = {
                "contig": group.locus_contig,
                "start": group.locus_start,
                "end": group.locus_end,
            }
        else:
            item["region_len"] = {"min": group.region_min, "max": group.region_max}
        if group.gap_rate > 0:
            item["gap_length"] = {
                "min": group.gap_min,
                "max": group.gap_max,
                "mean": group.gap_mean,
            }
        groups.append(item)

    config: dict[str, Any] = {
        "molecule": molecule_key,
        "seed": state.settings.seed if state.settings.seed is not None else False,
        "id_padding": state.settings.id_padding,
        "seq_wrap": state.settings.seq_wrap if state.settings.seq_wrap is not None else False,
        "genome": genome,
        "groups": groups,
    }
    if state.fastq.enabled:
        config["fastq"] = state.fastq.to_config()
    return config


def config_for_state(state: AppState) -> dict[str, Any]:
    if state.mode == MODE_ALIGNMENT:
        return state_to_alignment_config(state)
    return state_to_config(state)


def sample_to_alignment_config(
    state: AppState,
    sample: SampleSpec,
    seed: int,
) -> dict[str, Any]:
    """Build the engine configuration for one cohort sample."""
    config = state_to_alignment_config(state)
    config["seed"] = seed
    groups: list[dict[str, Any]] = []
    for item in config["groups"]:
        count = sample.count_for(str(item["id"]))
        if count <= 0:
            continue
        item = dict(item)
        item["count"] = count
        groups.append(item)
    config["groups"] = groups
    return config


def _sample_to_document(sample: SampleSpec) -> dict[str, Any]:
    return {
        "sample_id": sample.sample_id,
        "group_counts": {
            str(group_id): int(count)
            for group_id, count in sample.group_counts.items()
        },
        "seed": sample.seed,
        "metadata": {str(key): str(value) for key, value in sample.metadata.items()},
        "enabled": sample.enabled,
    }


def _parse_samples(value: Any, issues: list[ValidationIssue]) -> list[SampleSpec]:
    if value is None:
        return []
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        issues.append(ValidationIssue("samples", "must be a JSON array"))
        return []
    samples: list[SampleSpec] = []
    seen: set[str] = set()
    for index, item in enumerate(value):
        path = f"samples[{index}]"
        if not isinstance(item, Mapping):
            issues.append(ValidationIssue(path, "must be an object"))
            continue
        sample_id = str(item.get("sample_id", "")).strip()
        if not sample_id:
            issues.append(ValidationIssue(f"{path}.sample_id", "cannot be empty"))
            continue
        if sample_id in seen:
            issues.append(
                ValidationIssue(f"{path}.sample_id", f"duplicate sample '{sample_id}'")
            )
            continue
        seen.add(sample_id)

        counts: dict[str, int] = {}
        raw_counts = item.get("group_counts", {})
        if isinstance(raw_counts, Mapping):
            for group_id, count in raw_counts.items():
                key = str(group_id)
                if isinstance(count, bool) or not isinstance(count, (int, float)):
                    issues.append(
                        ValidationIssue(
                            f"{path}.group_counts.{key}",
                            "must be an integer",
                        )
                    )
                    continue
                counts[key] = int(count)
        elif raw_counts is not None:
            issues.append(
                ValidationIssue(f"{path}.group_counts", "must be an object")
            )

        seed: int | None = None
        raw_seed = item.get("seed")
        if raw_seed is not None:
            if isinstance(raw_seed, bool):
                issues.append(ValidationIssue(f"{path}.seed", "must be an integer"))
            else:
                try:
                    seed = int(raw_seed)
                except (TypeError, ValueError):
                    issues.append(
                        ValidationIssue(f"{path}.seed", "must be an integer")
                    )
        metadata_raw = item.get("metadata", {})
        metadata = (
            {str(key): str(value) for key, value in metadata_raw.items()}
            if isinstance(metadata_raw, Mapping)
            else {}
        )
        if metadata_raw is not None and not isinstance(metadata_raw, Mapping):
            issues.append(ValidationIssue(f"{path}.metadata", "must be an object"))
        samples.append(
            SampleSpec(
                sample_id=sample_id,
                group_counts=counts,
                seed=seed,
                metadata=metadata,
                enabled=bool(item.get("enabled", True)),
            )
        )
    return samples


def _parse_annotations(
    value: Any, issues: list[ValidationIssue]
) -> AnnotationSpec:
    if value is None:
        return AnnotationSpec()
    if not isinstance(value, Mapping):
        issues.append(ValidationIssue("annotations", "must be an object"))
        return AnnotationSpec()
    return AnnotationSpec(
        gff3=_to_bool(value.get("gff3"), "annotations.gff3", False, issues),
        gtf=_to_bool(value.get("gtf"), "annotations.gtf", False, issues),
    )


def _apply_seqmodeller_extensions(
    state: AppState, data: Mapping[str, Any], issues: list[ValidationIssue]
) -> None:
    raw = data.get("seqmodeller")
    if not isinstance(raw, Mapping):
        return
    state.name = str(raw.get("name", state.name))
    metadata_raw = raw.get("metadata")
    if isinstance(metadata_raw, Mapping):
        state.metadata = {
            str(key): str(value) for key, value in metadata_raw.items()
        }
    elif metadata_raw is not None:
        issues.append(ValidationIssue("seqmodeller.metadata", "must be an object"))
    mode = str(raw.get("sample_seed_mode", state.sample_seed_mode)).strip().lower()
    if mode in (SAMPLE_SEED_SHARED, SAMPLE_SEED_INDEPENDENT):
        state.sample_seed_mode = mode
    else:
        issues.append(
            ValidationIssue(
                "seqmodeller.sample_seed_mode",
                "must be 'shared' or 'independent'",
            )
        )
    state.samples = _parse_samples(raw.get("samples"), issues)
    state.annotations = _parse_annotations(raw.get("annotations"), issues)
    if "auto_preview" in raw:
        state.settings.auto_preview = bool(raw.get("auto_preview"))
    if "fastq_compressed" in raw:
        state.fastq.compressed = bool(raw.get("fastq_compressed"))


def state_to_saved_config(state: AppState) -> dict[str, Any]:
    """Engine config plus a SeqModeller metadata block for samples."""
    config = copy.deepcopy(config_for_state(state))
    config["seqmodeller"] = {
        "name": state.name,
        "mode": state.mode,
        "metadata": {str(key): str(value) for key, value in state.metadata.items()},
        "sample_seed_mode": state.sample_seed_mode,
        "samples": [_sample_to_document(sample) for sample in state.samples],
        "annotations": {
            "gff3": state.annotations.gff3,
            "gtf": state.annotations.gtf,
        },
        "auto_preview": state.settings.auto_preview,
        "fastq_compressed": state.fastq.compressed,
    }
    return config


def state_to_document(state: AppState) -> dict[str, Any]:
    return {
        "name": state.name,
        "mode": state.mode,
        "config": config_for_state(state),
        "auto_preview": state.settings.auto_preview,
        "fastq_compressed": state.fastq.compressed,
        "metadata": {str(key): str(value) for key, value in state.metadata.items()},
        "sample_seed_mode": state.sample_seed_mode,
        "samples": [_sample_to_document(sample) for sample in state.samples],
        "annotations": {
            "gff3": state.annotations.gff3,
            "gtf": state.annotations.gtf,
        },
    }


def state_from_document(raw: Mapping[str, Any] | Any) -> tuple[AppState, list[ValidationIssue]]:
    data = _mapping(raw, "document")
    state, issues = config_to_state(data.get("config", data))
    state.name = str(data.get("name", state.name))
    state.mode = str(data.get("mode", state.mode))
    state.settings.auto_preview = bool(data.get("auto_preview", True))
    state.fastq.compressed = bool(data.get("fastq_compressed", state.fastq.compressed))
    metadata_raw = data.get("metadata", {})
    if isinstance(metadata_raw, Mapping):
        state.metadata = {
            str(key): str(value) for key, value in metadata_raw.items()
        }
    elif metadata_raw is not None:
        issues.append(ValidationIssue("metadata", "must be an object"))
    mode = str(data.get("sample_seed_mode", SAMPLE_SEED_SHARED)).strip().lower()
    if mode not in (SAMPLE_SEED_SHARED, SAMPLE_SEED_INDEPENDENT):
        issues.append(
            ValidationIssue(
                "sample_seed_mode",
                "must be 'shared' or 'independent'",
            )
        )
        mode = SAMPLE_SEED_SHARED
    state.sample_seed_mode = mode
    state.samples = _parse_samples(data.get("samples"), issues)
    state.annotations = _parse_annotations(data.get("annotations"), issues)
    return state, issues
